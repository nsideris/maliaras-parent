import unittest

from report_viber import (format_viber_period, greek_clock, merge_consecutive_periods,
                          render_viber)


def period(number, start, end, subject):
    return {'period': number, 'start': start, 'end': end, 'subject': subject}


class GreekClockTests(unittest.TestCase):
    def test_school_slot_times(self):
        expected = {
            '08:30': '8 και μισή',
            '09:15': '9 και τέταρτο',
            '10:00': '10',
            '10:15': '10 και τέταρτο',
            '11:00': '11',
            '11:45': '12 παρά τέταρτο',
            '12:00': '12',
            '12:45': '1 παρά τέταρτο',
            '13:30': '1 και μισή',
            '16:00': '4',
            '16:50': '5 παρά δέκα',
            '17:35': '6 παρά είκοσι πέντε',
        }
        for value, spoken in expected.items():
            with self.subTest(value=value):
                self.assertEqual(greek_clock(value), spoken)


class MergePeriodsTests(unittest.TestCase):
    def test_merges_consecutive_identical_slots(self):
        blocks = merge_consecutive_periods([
            period(1, '08:30', '09:15', 'ΓΛΩΣΣΑ'),
            period(2, '09:15', '10:00', 'ΓΛΩΣΣΑ'),
            period(3, '10:15', '11:00', 'ΜΑΘΗΜΑΤΙΚΑ'),
        ])
        self.assertEqual(len(blocks), 2)
        self.assertEqual(blocks[0]['start'], '08:30')
        self.assertEqual(blocks[0]['end'], '10:00')
        self.assertEqual(blocks[0]['subject'], 'ΓΛΩΣΣΑ')
        self.assertEqual(blocks[1]['subject'], 'ΜΑΘΗΜΑΤΙΚΑ')

    def test_merges_across_the_short_break_between_periods(self):
        # Period 2 ends 10:00; period 3 starts 10:15. Same activity still merges,
        # and the range uses the first start and the last end.
        blocks = merge_consecutive_periods([
            period(2, '09:15', '10:00', 'ΓΛΩΣΣΑ'),
            period(3, '10:15', '11:00', 'ΓΛΩΣΣΑ'),
            period(4, '11:00', '11:45', 'ΓΛΩΣΣΑ'),
        ])
        self.assertEqual(len(blocks), 1)
        self.assertEqual((blocks[0]['start'], blocks[0]['end']), ('09:15', '11:45'))

    def test_single_slot_stays_one_block(self):
        blocks = merge_consecutive_periods([period(5, '12:00', '12:45', 'ΜΟΥΣΙΚΗ')])
        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0]['start'], '12:00')
        self.assertEqual(blocks[0]['end'], '12:45')

    def test_alternating_activities_are_not_merged(self):
        blocks = merge_consecutive_periods([
            period(1, '08:30', '09:15', 'ΓΛΩΣΣΑ'),
            period(2, '09:15', '10:00', 'ΜΑΘΗΜΑΤΙΚΑ'),
            period(3, '10:15', '11:00', 'ΓΛΩΣΣΑ'),
        ])
        self.assertEqual([b['subject'] for b in blocks], ['ΓΛΩΣΣΑ', 'ΜΑΘΗΜΑΤΙΚΑ', 'ΓΛΩΣΣΑ'])

    def test_skipped_period_is_not_consecutive(self):
        blocks = merge_consecutive_periods([
            period(1, '08:30', '09:15', 'ΓΛΩΣΣΑ'),
            period(3, '10:15', '11:00', 'ΓΛΩΣΣΑ'),
        ])
        self.assertEqual(len(blocks), 2)

    def test_last_slot_closes_the_range(self):
        blocks = merge_consecutive_periods([
            period(6, '12:45', '13:30', 'ΦΥΣΙΚΗ ΑΓΩΓΗ'),
            period(7, '13:30', '14:15', 'ΦΥΣΙΚΗ ΑΓΩΓΗ'),
        ])
        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0]['end'], '14:15')
        self.assertEqual(blocks[0]['last_period'], 7)

    def test_empty_periods(self):
        self.assertEqual(merge_consecutive_periods([]), [])
        self.assertEqual(merge_consecutive_periods(None), [])

    def test_accent_and_case_do_not_block_a_merge(self):
        blocks = merge_consecutive_periods([
            period(1, '08:30', '09:15', 'ΓΛΩΣΣΑ'),
            period(2, '09:15', '10:00', 'Γλώσσα'),
        ])
        self.assertEqual(len(blocks), 1)


class FormatPeriodTests(unittest.TestCase):
    def test_merged_range_uses_spoken_greek(self):
        text = format_viber_period({
            'subject': 'ΓΛΩΣΣΑ', 'start': '10:15', 'end': '12:00',
            'first_period': 3, 'last_period': 4,
        })
        self.assertEqual(text, '   • από τις 10 και τέταρτο μέχρι τις 12 έχουν 📖 Γλώσσα')

    def test_single_slot_uses_the_same_range_form(self):
        text = format_viber_period({
            'subject': 'ΜΑΘΗΜΑΤΙΚΑ', 'start': '08:30', 'end': '09:15',
            'first_period': 1, 'last_period': 1,
        })
        self.assertEqual(text, '   • από τις 8 και μισή μέχρι τις 9 και τέταρτο έχουν 🔢 Μαθηματικά')

    def test_missing_times_fall_back_to_period_labels(self):
        text = format_viber_period({
            'subject': 'ΑΓΓΛΙΚΑ', 'start': None, 'end': None,
            'first_period': 1, 'last_period': 2,
        })
        self.assertEqual(text, '   • 1η–2η 🇬🇧 Αγγλικά')


class ViberTests(unittest.TestCase):
    def report(self):
        return {'student_name': 'Άννα', 'date': '2026-11-10', 'school_year': '2026-2027',
                'retrieved_at': '2026-11-10T18:00:00+02:00', 'subjects': [
                    {'subject': 'ΓΛΩΣΣΑ', 'source': 'https://erp.maliaras.gr/eclass/lesson/1',
                     'entries': [{'name': 'Μάθημα', 'description': '<p>1) σελ. 48-49</p>',
                                  'fornextime': '<p>1) Ανάγνωση σελ. 48</p><script>bad()</script>'}]},
                    {'subject': 'ΑΓΓΛΙΚΑ', 'source': 'https://erp.maliaras.gr/eclass/lesson/2',
                     'entries': []}]}

    def days(self):
        return [
            {'date': '2026-11-10', 'day_name': 'Τρίτη', 'periods': [
                period(1, '08:30', '09:15', 'ΓΛΩΣΣΑ'),
            ]},
            {'date': '2026-11-11', 'day_name': 'Τετάρτη', 'periods': [
                period(1, '08:30', '09:15', 'ΓΛΩΣΣΑ'),
                period(2, '09:15', '10:00', 'ΓΛΩΣΣΑ'),
                period(3, '10:15', '11:00', 'ΜΑΘΗΜΑΤΙΚΑ'),
            ]},
        ]

    def test_no_name_links_or_notes(self):
        text = render_viber(self.report(), self.days())
        self.assertNotIn('Άννα', text)
        self.assertNotIn('http', text)
        self.assertNotIn('Πηγές', text)
        self.assertNotIn('bad()', text)
        self.assertTrue(text.startswith('📋 *Αναφορά — Τρίτη 10/11*'))
        self.assertIn('• Ανάγνωση σελ. 48', text)
        self.assertIn('• σελ. 48-49', text)

    def test_timetable_merges_consecutive_identical_slots(self):
        text = render_viber(self.report(), self.days())
        self.assertIn('_Τρίτη 10/11_', text)
        self.assertIn('   • από τις 8 και μισή μέχρι τις 9 και τέταρτο έχουν 📖 Γλώσσα', text)
        self.assertIn('_Τετάρτη 11/11_', text)
        self.assertIn('   • από τις 8 και μισή μέχρι τις 10 έχουν 📖 Γλώσσα', text)
        self.assertIn('   • από τις 10 και τέταρτο μέχρι τις 11 έχουν 🔢 Μαθηματικά', text)
        self.assertNotIn('1η 08:30', text)
        self.assertNotIn('2η 09:15', text)
        self.assertTrue(text.endswith('έχουν 🔢 Μαθηματικά'))
        # Two homework/lesson headings plus two merged Γλώσσα bullets.
        self.assertEqual(text.count('📖 Γλώσσα'), 4)

    def test_empty_day_in_timetable(self):
        days = [{'date': '2026-11-14', 'day_name': 'Σάββατο', 'periods': []}]
        text = render_viber(self.report(), days)
        self.assertIn('Χωρίς μαθήματα στο εβδομαδιαίο πρόγραμμα', text)

    def test_no_records(self):
        self.assertIn('Δεν βρέθηκαν', render_viber(dict(self.report(), date=None), []))

    def test_alternating_and_boundary_slots_in_the_message(self):
        days = [{'date': '2026-11-10', 'day_name': 'Τρίτη', 'periods': [
            period(1, '08:30', '09:15', 'ΓΛΩΣΣΑ'),
            period(2, '09:15', '10:00', 'ΜΑΘΗΜΑΤΙΚΑ'),
            period(3, '10:15', '11:00', 'ΓΛΩΣΣΑ'),
            period(4, '11:00', '11:45', 'ΓΛΩΣΣΑ'),
            period(7, '13:30', '14:15', 'ΜΟΥΣΙΚΗ'),
        ]}]
        text = render_viber(self.report(), days)
        self.assertIn('από τις 8 και μισή μέχρι τις 9 και τέταρτο έχουν 📖 Γλώσσα', text)
        self.assertIn('από τις 9 και τέταρτο μέχρι τις 10 έχουν 🔢 Μαθηματικά', text)
        self.assertIn('από τις 10 και τέταρτο μέχρι τις 12 παρά τέταρτο έχουν 📖 Γλώσσα', text)
        self.assertIn('από τις 1 και μισή μέχρι τις 2 και τέταρτο έχουν 🎵 Μουσική', text)
        self.assertEqual(text.count('έχουν 📖 Γλώσσα'), 2)


class ClipboardTests(unittest.TestCase):
    TEXT = '📋 *Αναφορά — Τρίτη 10/11*\n   • Γλώσσα σελ. 48'

    def test_windows_uses_powershell_with_utf8_payload(self):
        import base64
        from unittest.mock import patch
        import report_viber
        with patch.object(report_viber.sys, 'platform', 'win32'), \
                patch.object(report_viber.subprocess, 'run') as run, \
                patch.object(report_viber.os, 'startfile', create=True) as startfile, \
                patch.dict('os.environ', {'MALIARAS_VIBER_CHAT': 'Γονείς Β2'}):
            status = report_viber.open_in_viber(self.TEXT)
        command = run.call_args.args[0]
        self.assertEqual(command[0], 'powershell')
        self.assertIn('Set-Clipboard', command[-1])
        payload = run.call_args.kwargs['env']['MALIARAS_CLIPBOARD_B64']
        self.assertEqual(base64.b64decode(payload).decode('utf-8'), self.TEXT)
        startfile.assert_called_once_with('viber://')
        self.assertIn('Ctrl+V', status)
        self.assertIn('«Γονείς Β2»', status)

    def test_windows_viber_missing_keeps_clipboard(self):
        from unittest.mock import patch
        import report_viber
        with patch.object(report_viber.sys, 'platform', 'win32'), \
                patch.object(report_viber.subprocess, 'run'), \
                patch.object(report_viber.os, 'startfile', create=True, side_effect=OSError):
            status = report_viber.open_in_viber(self.TEXT)
        self.assertIn('Viber did not open', status)

    def test_macos_uses_pbcopy_and_cmd_v(self):
        from unittest.mock import patch
        import report_viber
        with patch.object(report_viber.sys, 'platform', 'darwin'), \
                patch.object(report_viber.subprocess, 'run') as run:
            status = report_viber.open_in_viber(self.TEXT)
        self.assertEqual(run.call_args_list[0].args[0], ['pbcopy'])
        self.assertEqual(run.call_args_list[0].kwargs['input'], self.TEXT.encode('utf-8'))
        self.assertEqual(run.call_args_list[1].args[0], ['open', '-a', 'Viber'])
        self.assertIn('Cmd+V', status)

    def test_linux_is_refused_clearly(self):
        from unittest.mock import patch
        import report_viber
        with patch.object(report_viber.sys, 'platform', 'linux'), \
                patch.object(report_viber.subprocess, 'run') as run:
            with self.assertRaisesRegex(RuntimeError, 'macOS and Windows'):
                report_viber.open_in_viber(self.TEXT)
            run.assert_not_called()


if __name__ == '__main__':
    unittest.main()
