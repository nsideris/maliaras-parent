from datetime import date

import httpx
import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError

from server import ProxyTokenVerifier, create_server
from service import LessonService, SecretClient

TOKEN = 'test-only-token-' * 4


class FakeERP:
    instances = []

    def __init__(self, student):
        self.student = student
        self.calls = []
        self.__class__.instances.append(self)

    def login(self):
        self.calls.append('login')
        return {'studentid': 99}

    def post(self, path, payload):
        self.calls.append(path)
        if path == '/api/eclass/calculateSchedule':
            assert payload == {'yearid': 1, 'studentid': 99}
            slot = {'id': 10, 'lesson': {'name': 'ΓΛΩΣΣΑ'},
                    'lesson_schedule_teachers': [{'teacher': {'name': 'secret-teacher'}}]}
            return {'1': {'1': {'lesson_schedules': [slot]}}, '2': {'1': {'lesson_schedules': []}}}
        if path == '/api/eclass/grades/getGrades':
            assert payload['semester'] == 'Α ΤΡΙΜΗΝΟ' and payload['enrollid'] == 5
            return [{'students': [{'name': 'secret-student'}], 'eclass_grades': [{
                'grade': 0, 'absences': 2, 'notes': '', 'old_perigrafiki': '',
                'extragrades': {'e1': 'Συχνά'},
                'grades_collect': {
                    'class': {'masterteacher': {'name': 'secret-teacher'}},
                    'lesson': {'name': 'ΓΛΩΣΣΑ', 'lesson_extragrades': [
                        {'name': 'e1', 'title': 'Διαβάζει.'}]}}}]}]
        raise AssertionError(path)

    def get(self, path):
        self.calls.append(path)
        if path == '/api/defaultYear':
            return {'id': 1, 'name': 'test-year'}
        if path == '/api/eclass/mylessons/1':
            return [{'id': 10, 'lesson': {'name': 'ΓΛΩΣΣΑ'}},
                    {'id': 20, 'lesson': {'name': 'ΜΑΘΗΜΑΤΙΚΑ'}}]
        if path == '/api/eclass/grades/getGradesInfo/1':
            return {'id': 5, 'level': {'id': 3}, 'classes': [{'id': 7}]}
        if path == '/api/eclass/level_semesters/3':
            return [{'name': 'Α ΤΡΙΜΗΝΟ', 'available_grades': [{'yearid': 1, 'is_available': True}]},
                    {'name': 'Β ΤΡΙΜΗΝΟ', 'available_grades': [{'yearid': 1, 'is_available': False}]}]
        if path == '/api/eclass/lesson_schedule/10':
            return {'announcements': [
                        {'date': '2020-01-03', 'name': 'trip', 'description': 'bring hat',
                         'teacher': 'secret-teacher'}],
                    'lessons': [
                {'date': '2020-01-02', 'name': 'a', 'fornextime': 'page 7', 'private': 'hidden'},
                {'date': '2020-01-02', 'name': 'b'},
                {'date': '2020-01-01', 'name': 'old'},
                {'date': '2999-01-01', 'name': 'future'}]}
        if path == '/api/eclass/lesson_schedule/20':
            return {'announcements': [], 'lessons': [{'date': '2020-01-01', 'name': 'math'}]}
        raise AssertionError(path)


@pytest.fixture
def service():
    FakeERP.instances.clear()
    return LessonService(FakeERP)


def test_report_one_day_and_projection(service):
    result = service.fetch('anna', 'report')
    assert result['date'] == '2020-01-02'
    assert result['student_name'] == 'Άννα'
    assert len(result['subjects'][0]['entries']) == 2
    assert 'private' not in result['subjects'][0]['entries'][0]
    assert result['subjects'][1]['entries'] == []
    assert FakeERP.instances[0].calls.count('login') == 1


def test_subject_and_missing_date(service):
    result = service.fetch('nikos', 'subject', subject='γλώσσα')
    assert result['student_name'] == 'Νίκος'
    assert len(result['subjects']) == 1
    missing = service.fetch('anna', 'report', date(2020, 2, 1))
    assert missing['date'] == '2020-02-01'
    assert missing['has_entries'] is False
    assert service.fetch('anna', 'subject', subject='')['error']
    assert service.fetch('anna', 'subject', subject='unknown')['error']


def test_secret_login_and_isolation(monkeypatch):
    for student in ('anna', 'nikos'):
        prefix = f'MALIARAS_{student.upper()}'
        monkeypatch.setenv(prefix + '_USERNAME', student)
        monkeypatch.setenv(prefix + '_PASSWORD', 'fake-password')
    calls = []
    monkeypatch.setattr(SecretClient, '_request', lambda self, path, payload: calls.append((self.student, path, payload)))
    a, b = SecretClient('anna'), SecretClient('nikos')
    a.login()
    b.login()
    assert a.cookies is not b.cookies
    assert [call[2]['username'] for call in calls] == ['anna', 'nikos']
    monkeypatch.delenv('MALIARAS_ANNA_PASSWORD')
    with pytest.raises(RuntimeError, match='Missing Kubernetes'):
        a.login()
    assert len(calls) == 2


async def test_tools_and_validation(service):
    async with Client(create_server(service, TOKEN)) as client:
        tools = await client.list_tools()
        assert {tool.name for tool in tools} == {
            'list_subjects', 'get_report', 'get_report_markdown', 'get_subject_lessons',
            'get_schedule', 'get_announcements', 'get_grades', 'get_homework_due'}
        for tool in tools:
            assert 'student' in tool.inputSchema['required']
            assert tool.inputSchema['properties']['student']['enum'] == ['anna', 'nikos']
        result = await client.call_tool('get_report', {'student': 'anna'})
        assert result.data['date'] == '2020-01-02'
        assert '🗓️ Πρόγραμμα' in result.data['presentation']
        assert [d['date'] for d in result.data['schedule']['days']] == ['2020-01-02', '2020-01-06']
        assert result.data['subjects_without_entries'] == ['ΜΑΘΗΜΑΤΙΚΑ']
        assert [s['subject'] for s in result.data['subjects']] == ['ΓΛΩΣΣΑ']
        for tool in tools:
            assert tool.name == 'get_report_markdown' or 'presentation' in tool.description
        before = len(FakeERP.instances)
        for arguments in ({}, {'student': 'other'}, {'student': 'anna', 'lesson_date': 'not-a-date'}):
            with pytest.raises(ToolError):
                await client.call_tool('get_report', arguments)
        assert len(FakeERP.instances) == before


def test_schedule_announcements_and_grades(service):
    monday = service.fetch('anna', 'schedule', date(2020, 1, 6), options={'week': False})
    assert [d['date'] for d in monday['days']] == ['2020-01-06', '2020-01-13']
    assert monday['days'][0]['periods'][0]['subject'] == 'ΓΛΩΣΣΑ'
    week = service.fetch('anna', 'schedule', options={'week': True})
    assert [d['day_name'] for d in week['days']] == ['Δευτέρα', 'Τρίτη']
    news = service.fetch('anna', 'announcements', options={'limit': 5})
    assert [e['name'] for e in news['entries']] == ['trip']
    assert service.fetch('anna', 'announcements', subject='άγνωστο')['error']
    assert service.fetch('anna', 'announcements', date(2020, 1, 4))['entries'] == []
    grades = service.fetch('nikos', 'grades')
    assert grades['student_name'] == 'Νίκος'
    assert [t['semester'] for t in grades['terms']] == ['Α ΤΡΙΜΗΝΟ']
    assert grades['terms'][0]['subjects'][0]['criteria'] == [
        {'criterion': 'Διαβάζει.', 'value': 'Συχνά'}]
    closed = service.fetch('anna', 'grades', options={'semester': 'β τρίμηνο'})
    assert closed['terms'][0]['subjects'] == []
    assert service.fetch('anna', 'grades', options={'semester': 'Ω'})['error']
    assert 'secret' not in repr([monday, week, news, grades])


async def test_new_tools_over_mcp(service):
    async with Client(create_server(service, TOKEN)) as client:
        result = await client.call_tool('get_grades', {'student': 'anna'})
        assert result.data['terms'][0]['subjects'][0]['absences'] == 2
        assert '📊 Βαθμοί' in result.data['presentation']
        result = await client.call_tool('get_schedule', {'student': 'anna', 'week': True})
        assert len(result.data['days']) == 2
        result = await client.call_tool('get_announcements', {'student': 'anna', 'subject': 'γλώσσα'})
        assert result.data['total_matching'] == 1
        before = len(FakeERP.instances)
        with pytest.raises(ToolError):
            await client.call_tool('get_announcements', {'student': 'anna', 'limit': 0})
        assert len(FakeERP.instances) == before


async def test_skill_prompt(service):
    async with Client(create_server(service, TOKEN)) as client:
        prompts = await client.list_prompts()
        assert [p.name for p in prompts] == ['maliaras-parent']
        result = await client.get_prompt('maliaras-parent', {'request': 'βαθμοί Άννας'})
        text = result.messages[0].content.text
        assert 'get_report' in text and '📊 Βαθμοί' in text and 'βαθμοί Άννας' in text
        assert FakeERP.instances == []


async def test_markdown_is_opt_in_and_never_written(service, monkeypatch):
    import report_md
    import report_pdf

    def forbidden(*args, **kwargs):
        raise AssertionError('No file exports allowed')

    monkeypatch.setattr(report_md, 'write_report_md', forbidden)
    monkeypatch.setattr(report_pdf, 'write_report_pdf', forbidden)
    async with Client(create_server(service, TOKEN)) as client:
        result = await client.call_tool('get_report_markdown', {
            'student': 'anna', 'lesson_date': '2020-01-02'})
        text = result.content[0].text
        assert '# 📋 Αναφορά — Άννα' in text
        assert '2020' in text and 'page 7' in text
        assert 'https://erp.maliaras.gr/eclass/lesson/10' in text
        assert 'hidden' not in text and 'future' not in text
        assert len(FakeERP.instances) == 1


def test_cache_reuses_one_sweep_per_child(service):
    service.fetch('anna', 'report')
    service.fetch('anna', 'subject', subject='γλώσσα')
    service.fetch('anna', 'announcements')
    service.fetch('anna', 'list')
    assert len(FakeERP.instances) == 1
    assert FakeERP.instances[0].calls.count('/api/eclass/lesson_schedule/10') == 1
    service.fetch('nikos', 'report')
    assert [erp.student for erp in FakeERP.instances] == ['anna', 'nikos']
    service.clock = lambda: 10 ** 9
    service.fetch('anna', 'report')
    assert len(FakeERP.instances) == 3


def test_failures_are_not_cached(service):
    class Flaky(FakeERP):
        fail = True

        def get(self, path):
            if Flaky.fail:
                raise RuntimeError('down')
            return super().get(path)

    service.client_factory = Flaky
    with pytest.raises(RuntimeError):
        service.fetch('anna', 'list')
    Flaky.fail = False
    assert service.fetch('anna', 'list')['subjects'] == ['ΓΛΩΣΣΑ', 'ΜΑΘΗΜΑΤΙΚΑ']


async def test_homework_due(service):
    async with Client(create_server(service, TOKEN)) as client:
        result = (await client.call_tool('get_homework_due', {
            'student': 'anna', 'due_date': '2020-01-06'})).data
    assert result['subjects_on_due_date'] == ['ΓΛΩΣΣΑ']
    assert result['window_start'] == '2019-12-23'
    assert [(e['subject'], e['fornextime'], e['subject_on_due_date']) for e in result['entries']] \
        == [('ΓΛΩΣΣΑ', 'page 7', True)]
    assert '📅 Τι έχει για' in result['presentation']
    assert 'private' not in repr(result) and 'future' not in repr(result)


def test_plain_text_and_compact():
    from presentation import compact, plain_text
    assert plain_text('<p><strong>Σελ. 7</strong></p><p>a&amp;b</p>') == '**Σελ. 7**\na&b'
    out = compact({'entries': [{'name': 'x', 'nextdate': None, 'fornextime': ''}]})
    assert out['entries'] == [{'name': 'x'}]


def test_skill_text_is_complete():
    from presentation import GUIDES, skill_text
    text = skill_text()
    assert all(guide in text for guide in GUIDES.values())
    assert 'get_homework_due' in text


def test_instructions_fit_proxy_limit():
    from pathlib import Path
    assert len(Path(__file__).parent.parent.joinpath('instructions.md').read_bytes()) <= 4096


async def test_sanitized_failure_no_retry():
    class Broken:
        calls = 0

        def fetch(self, *args):
            self.calls += 1
            raise RuntimeError('SECRET upstream body')

    broken = Broken()
    async with Client(create_server(broken, TOKEN)) as client:
        with pytest.raises(ToolError) as error:
            await client.call_tool('get_report', {'student': 'anna'})
        assert 'SECRET' not in str(error.value)
        assert 'Stop' in str(error.value)
    assert broken.calls == 1


async def test_auth_and_health(service, monkeypatch):
    monkeypatch.delenv('MALIARAS_MCP_TOKEN', raising=False)
    with pytest.raises(ValueError):
        create_server(service)
    auth = ProxyTokenVerifier(TOKEN)
    assert await auth.verify_token('wrong') is None
    assert (await auth.verify_token(TOKEN)).client_id == 'parent-proxy'
    app = create_server(service, TOKEN).http_app(stateless_http=True)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
            assert (await client.get('/healthz')).text == 'ok'
            for headers in ({}, {'Authorization': 'Bearer wrong'}):
                assert (await client.post('/mcp', headers=headers)).status_code == 401
            response = await client.post('/mcp', headers={
                'Authorization': f'Bearer {TOKEN}',
                'Accept': 'application/json, text/event-stream'}, json={
                    'jsonrpc': '2.0', 'id': 1, 'method': 'initialize',
                    'params': {'protocolVersion': '2025-03-26', 'capabilities': {},
                               'clientInfo': {'name': 'test', 'version': '1'}}})
            assert response.status_code == 200
    assert not FakeERP.instances
