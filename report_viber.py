"""Plain-text report for pasting into Viber.

Deliberately leaves out the child's name, notes and source links: the message
ends with the timetable. Nothing is sent; the parent pastes and sends it.
"""
import base64
from datetime import date
import os
import subprocess
import sys

from lessons import normalize
from report_md import subject_emoji
from report_pdf import note_lines
from report_format import formatted_lines

WEEKDAYS = ('Δευτέρα', 'Τρίτη', 'Τετάρτη', 'Πέμπτη', 'Παρασκευή', 'Σάββατο', 'Κυριακή')


def day_label(value):
    day = date.fromisoformat(value)
    return f'{WEEKDAYS[day.weekday()]} {day.day}/{day.month}'


# ERP names are unaccented capitals; show the usual accented names.
SUBJECT_NAMES = {
    'γλωσσα': 'Γλώσσα', 'μαθηματικα': 'Μαθηματικά', 'αγγλικα': 'Αγγλικά',
    'μελετη περιβαλλοντοσ': 'Μελέτη Περιβάλλοντος', 'πληροφορικη': 'Πληροφορική',
    'μουσικη': 'Μουσική', 'εικαστικα': 'Εικαστικά', 'φυσικη αγωγη': 'Φυσική Αγωγή',
    'εργαστηρια δεξιοτητων': 'Εργαστήρια Δεξιοτήτων', 'θεατρικη αγωγη': 'Θεατρική Αγωγή',
}


def subject_title(name):
    key = normalize(name)
    known = next((title for prefix, title in SUBJECT_NAMES.items() if key.startswith(prefix)), None)
    return known or ' '.join(w if '.' in w else w.capitalize() for w in name.split())


# Spoken Greek clock, matching how a parent would read the timetable aloud.
_MINUTE_WORDS = {
    5: 'πέντε', 10: 'δέκα', 20: 'είκοσι', 25: 'είκοσι πέντε',
}


def _hour12(hour):
    return hour % 12 or 12


def greek_clock(value):
    """Turn 'HH:MM' into spoken Greek, e.g. 10:15 -> '10 και τέταρτο'."""
    hour, minute = (int(part) for part in value.split(':'))
    spoken_hour = _hour12(hour)
    if minute == 0:
        return str(spoken_hour)
    if minute == 15:
        return f'{spoken_hour} και τέταρτο'
    if minute == 30:
        return f'{spoken_hour} και μισή'
    if minute == 45:
        return f'{_hour12(hour + 1)} παρά τέταρτο'
    if minute > 30:
        remain = 60 - minute
        word = _MINUTE_WORDS.get(remain, str(remain))
        return f'{_hour12(hour + 1)} παρά {word}'
    word = _MINUTE_WORDS.get(minute, str(minute))
    return f'{spoken_hour} και {word}'


def _same_activity(left, right):
    return normalize(left.get('subject') or '') == normalize(right.get('subject') or '')


def _consecutive_slots(previous, current):
    """True only for neighbouring period numbers of the same activity.

    A 15-minute break between period 2 (ends 10:00) and period 3 (starts 10:15)
    still counts as consecutive: they are adjacent hours of the same school day.
    A skipped period number does not.
    """
    try:
        last = previous.get('last_period', previous.get('period'))
        return int(current['period']) == int(last) + 1
    except (KeyError, TypeError, ValueError):
        return False


def merge_consecutive_periods(periods):
    """Collapse neighbouring slots with the same subject into one time range.

    The merged block keeps the first slot's start and the last slot's end, so
    breaks that sit inside a double period stay inside the spoken range.
    """
    blocks = []
    for period in periods or []:
        if (blocks and _same_activity(blocks[-1], period)
                and _consecutive_slots(blocks[-1], period)):
            blocks[-1]['end'] = period.get('end')
            blocks[-1]['period'] = period.get('period')
            blocks[-1]['last_period'] = period.get('period')
            continue
        blocks.append({
            'period': period.get('period'),
            'first_period': period.get('period'),
            'last_period': period.get('period'),
            'start': period.get('start'),
            'end': period.get('end'),
            'subject': period.get('subject'),
        })
    return blocks


def format_viber_period(block):
    """One Viber timetable bullet: a single slot or a merged consecutive range."""
    subject = f'{subject_emoji(block["subject"])} {subject_title(block["subject"])}'
    start, end = block.get('start'), block.get('end')
    if start and end:
        return (f'   • από τις {greek_clock(start)} μέχρι τις {greek_clock(end)} '
                f'έχουν {subject}')
    first, last = block.get('first_period'), block.get('last_period')
    if first and last and first != last:
        label = f'{first}η–{last}η'
    elif first:
        label = f'{first}η'
    else:
        label = ''
    prefix = f'{label} ' if label else ''
    return f'   • {prefix}{subject}'.rstrip()


def render_viber(report, days):
    """`days` is schedule.select_days() output for the report date (may be empty)."""
    day = report.get('date')
    if not day:
        return '📋 Δεν βρέθηκαν καταχωρισμένα μαθήματα.'
    lines = [f'📋 *Αναφορά — {day_label(day)}*', '']
    subjects = [s for s in report['subjects'] if s['entries']]
    if not subjects:
        lines += ['Δεν υπάρχει καταχώριση για αυτή την ημερομηνία.', '']
    for emoji, label, field, fallback in (
        ('🎒', 'Για το σπίτι / τσάντα', 'fornextime', 'Δεν έχει καταχωριστεί εργασία.'),
        ('📝', 'Τι έκαναν', 'description', 'Δεν έχει καταχωριστεί περιγραφή.'),
    ):
        if not subjects:
            break
        lines += [f'{emoji} *{label}*']
        for subject in subjects:
            lines.append(f'{subject_emoji(subject["subject"])} {subject_title(subject["subject"])}')
            for entry in subject['entries']:
                for kind, text, marker in formatted_lines(note_lines(entry.get(field)) or [fallback]):
                    lines.append(f'   {text}' if kind == 'heading' else f'   • {text}')
        lines.append('')
    if days:
        lines.append('🗓️ *Πρόγραμμα*')
        for scheduled in days:
            lines.append(f'_{day_label(scheduled["date"])}_')
            periods = scheduled.get('periods') or []
            if not periods:
                lines.append('   • Χωρίς μαθήματα στο εβδομαδιαίο πρόγραμμα')
            for block in merge_consecutive_periods(periods):
                lines.append(format_viber_period(block))
    return '\n'.join(lines).rstrip()


def copy_to_clipboard(text):
    if sys.platform == 'darwin':
        subprocess.run(['pbcopy'], input=text.encode('utf-8'), check=True, timeout=10)
    elif sys.platform == 'win32':
        # Base64 in an environment variable keeps Greek and emojis intact; the
        # Windows console code page would otherwise mangle them on stdin.
        script = ('Set-Clipboard -Value ([Text.Encoding]::UTF8.GetString('
                  '[Convert]::FromBase64String($env:MALIARAS_CLIPBOARD_B64)))')
        subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command', script],
                       env={**os.environ, 'MALIARAS_CLIPBOARD_B64':
                            base64.b64encode(text.encode('utf-8')).decode('ascii')},
                       check=True, timeout=30)
    else:
        raise RuntimeError('Viber clipboard support is available on macOS and Windows only')


def launch_viber():
    """Best effort: the text is already on the clipboard even if Viber does not open."""
    try:
        if sys.platform == 'darwin':
            subprocess.run(['open', '-a', 'Viber'], check=True, timeout=10)
        else:
            os.startfile('viber://')  # Windows: Viber Desktop registers this link
        return True
    except (OSError, subprocess.SubprocessError):
        return False


def open_in_viber(text):
    """Copy to the clipboard and bring Viber forward; the parent pastes and sends."""
    copy_to_clipboard(text)
    opened = launch_viber()
    paste = 'Cmd+V' if sys.platform == 'darwin' else 'Ctrl+V'
    chat = os.environ.get('MALIARAS_VIBER_CHAT', '').strip()
    where = f' into «{chat}»' if chat else ''
    return (('Copied to clipboard and opened Viber' if opened else
             'Copied to clipboard; Viber did not open, open it manually')
            + f'; paste{where} with {paste} and send manually.')


if __name__ == '__main__':
    # Text already written for the parent (e.g. the chat report) arrives on stdin as UTF-8.
    message = sys.stdin.buffer.read().decode('utf-8-sig').strip()
    if not message:
        raise SystemExit('No message on stdin')
    try:
        print(open_in_viber(message))
    except (RuntimeError, subprocess.SubprocessError, OSError) as error:
        raise SystemExit(f'Could not copy to clipboard: {error}')
