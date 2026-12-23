"""Claude usage through /usage of the official Claude Code, with a scripted program."""

import json
import sys
import threading
from datetime import UTC, datetime

import pytest

from usagedesk import claude_cli
from usagedesk.claude_cli import ClaudeSession, bundled, normalize_claude, read_report
from usagedesk.ports import ProviderError

REPORT = {'session': {}, 'rate_limits': {'limits': [
    {'kind': 'session', 'percent': 6, 'resets_at': '2026-12-23T04:00:00Z', 'scope': None},
    {'kind': 'weekly_all', 'percent': 88, 'resets_at': '2026-12-25T04:00:00Z'},
    {'kind': 'weekly_scoped', 'percent': 12, 'resets_at': None, 'scope': {'model': {'display_name': 'Fable'}}},
    {'kind': 'weekly_scoped', 'percent': 3, 'resets_at': None, 'scope': {'surface': {'display_name': 'Cowork'}}},
], 'extra_usage': None}}

PROGRAM = '''
import json, os, sys, time
with open({log!r}, 'w') as log:
    json.dump({{'args': sys.argv[1:], 'env': sorted(k for k in os.environ if k.startswith(('CLAUDE', 'ANTHROPIC')))}}, log)
mode = {mode!r}
if mode == 'hang':
    time.sleep(60)
if mode == 'exit':
    sys.exit(2)
message = {{'type': 'assistant', 'message': {{'content': 'secret 99%'}}}}
if mode in ('ok', 'model'):
    message['usage_report'] = json.loads({report!r})
print(json.dumps({{'type': 'system'}}))
print(json.dumps(message))
print(json.dumps({{'type': 'result', 'num_turns': 1 if mode == 'model' else 0,
                  'is_error': mode == 'failed'}}))
'''


class Vault(dict):
    save = dict.__setitem__
    load = dict.get

    def delete(self, key):
        self.pop(key, None)


@pytest.fixture
def program(tmp_path):
    def create(mode='ok'):
        script, log = tmp_path / 'program.py', tmp_path / 'call.json'
        script.write_text(PROGRAM.format(mode=mode, log=str(log), report=json.dumps(REPORT)), 'utf-8')
        cli = tmp_path / 'claude.cmd'
        cli.write_text(f'@"{sys.executable}" "{script}" %*\n', 'utf-8')
        return cli, log
    return create


def test_asks_only_for_usage_with_the_plan_sign_in(program, tmp_path, monkeypatch):
    for name in ('ANTHROPIC_API_KEY', 'CLAUDECODE', 'CLAUDE_CODE_OAUTH_TOKEN', 'CLAUDE_CONFIG_DIR'):
        monkeypatch.setenv(name, 'x')
    cli, log = program()
    assert read_report(cli, threading.Event(), tmp_path / 'work') == REPORT
    call = json.loads(log.read_text())
    assert call['args'][:2] == ['-p', '/usage'] and call['args'][-2:] == ['--tools', '']
    assert call['env'] == ['CLAUDE_CONFIG_DIR']


@pytest.mark.parametrize('mode,code', [
    ('text', 'CLAUDE_REPORT_MISSING'), ('model', 'CLAUDE_REPORT_MISSING'),
    ('exit', 'CLAUDE_COMMAND_FAILED'), ('failed', 'CLAUDE_COMMAND_FAILED'), ('hang', 'TIMEOUT')])
def test_text_model_calls_and_failures_are_not_usage(program, tmp_path, mode, code):
    cli, _ = program(mode)
    with pytest.raises(ProviderError) as caught:
        read_report(cli, threading.Event(), tmp_path / 'work', timeout=2 if mode == 'hang' else 30)
    assert caught.value.code == code


def test_report_keeps_windows_models_and_surfaces():
    snapshot = normalize_claude(REPORT, datetime(2026, 12, 23, tzinfo=UTC))
    assert [(q.key, q.label, q.used_percent, q.window_seconds) for q in snapshot.limits][2:] == [
        ('weekly_scoped:Fable', 'Fable', 12, 604800),
        ('limit:3:surface:Cowork', 'Cowork', 3, 604800)]
    five, week = snapshot.limits[:2]
    assert (five.key, five.used_percent, five.window_seconds) == ('five_hour', 6, 18000)
    assert (week.key, week.used_percent, week.reset_at_utc.day) == ('seven_day', 88, 25)


@pytest.mark.parametrize('report,code', [
    ([], 'PARSE_ERROR'), ({'rate_limits': []}, 'PARSE_ERROR'), ({'rate_limits': None}, 'USAGE_UNAVAILABLE'),
    ({'rate_limits': {'limits': None}}, 'USAGE_UNAVAILABLE'),
    ({'rate_limits': {'limits': [{'kind': 'session', 'percent': 'x'}]}}, 'PARSE_ERROR')])
def test_missing_usage_never_becomes_zero(report, code):
    with pytest.raises(ProviderError, match=code):
        normalize_claude(report)


def test_newest_bundled_version_is_found_again_after_an_update(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    monkeypatch.setattr(claude_cli.shutil, 'which', lambda name: None)
    monkeypatch.setattr(claude_cli.Path, 'home', lambda: tmp_path / 'home')

    def add(version):
        path = tmp_path / 'Claude-Data' / 'claude_x' / 'claude-code' / version / 'abc' / 'claude.exe'
        path.parent.mkdir(parents=True)
        path.write_text('')
        return path

    old, new = add('2.1.99'), add('2.1.355')
    assert bundled() == [new, old]
    seen = []
    session = ClaudeSession(Vault(), tmp_path / 'data', lambda path, *rest: (seen.append(path), REPORT)[1])
    session.connect(0, old)
    old.unlink()
    session.fetch(0)
    assert seen == [old, new]


ORIGINAL = {'type': 'command', 'command': 'mine', 'padding': 2}


@pytest.fixture
def linked(tmp_path, monkeypatch):
    """The files that beta.12 left behind on a PC with its own status line."""
    folder = tmp_path / 'claude-statusline'
    folder.mkdir()
    script = folder / 'bridge.ps1'
    script.write_text('')
    (folder / 'usage.json').write_text('{}')
    (folder / 'previous.json').write_text(json.dumps(ORIGINAL))
    settings = tmp_path / 'settings.json'
    ours = f'powershell -NoProfile -ExecutionPolicy Bypass -File "{script.absolute().as_posix()}"'
    settings.write_text(json.dumps({'model': '모델', 'statusLine': {**ORIGINAL, 'command': ours}}), 'utf-8')
    cli = tmp_path / 'claude.exe'
    cli.write_text('')
    monkeypatch.setattr(claude_cli, 'find_cli', lambda: cli)
    vault = Vault(claude={'statusline_link': True, 'settings': str(settings)})
    return ClaudeSession(vault, tmp_path, lambda *args: REPORT), settings, folder, cli


@pytest.mark.parametrize('before', [ORIGINAL, {}])
def test_beta_12_link_moves_over_and_gives_the_status_line_back(linked, before):
    session, settings, folder, cli = linked
    (folder / 'previous.json').write_text(json.dumps(before))
    assert session.restore(0) and session.fetch(0).limits
    assert json.loads(settings.read_text('utf-8')) == {'model': '모델', **({'statusLine': before} if before else {})}
    assert not folder.exists()
    assert session.vault == {'claude': {'cli_link': True, 'cli_path': str(cli)}}
    changed = settings.read_bytes()
    assert session.restore(0) and settings.read_bytes() == changed


def test_a_status_line_set_later_stays(linked):
    session, settings, folder, _ = linked
    settings.write_text('{"statusLine": {"command": "newer"}}')
    before = settings.read_bytes()
    assert session.restore(0) and settings.read_bytes() == before
    assert json.loads((folder / 'previous.json').read_text()) == ORIGINAL


def test_another_tool_that_runs_the_script_keeps_it(linked):
    session, settings, folder, _ = linked
    line = {'command': f'tool "{(folder / "bridge.ps1").absolute().as_posix()}"'}
    settings.write_text(json.dumps({'statusLine': line}))
    assert session.restore(0)
    assert json.loads(settings.read_text())['statusLine'] == line and (folder / 'bridge.ps1').exists()


def test_a_missing_settings_file_keeps_the_original_line(linked):
    session, settings, folder, _ = linked
    settings.unlink()
    assert session.restore(0) and not settings.exists()
    assert json.loads((folder / 'previous.json').read_text()) == ORIGINAL and (folder / 'bridge.ps1').exists()


def test_a_moved_data_folder_still_gives_the_status_line_back(linked, tmp_path):
    session, settings, folder, _ = linked
    session.directory = tmp_path / 'moved'
    session.directory.mkdir()
    folder.rename(session.directory / folder.name)
    assert session.restore(0) and json.loads(settings.read_text('utf-8'))['statusLine'] == ORIGINAL


def test_the_status_line_of_another_data_folder_stays(linked, tmp_path):
    session, settings, folder, _ = linked
    session.directory = tmp_path / 'other'
    before = settings.read_bytes()
    assert session.restore(0) and settings.read_bytes() == before and (folder / 'previous.json').exists()


@pytest.mark.parametrize('broken,text,code', [
    ('claude-statusline/previous.json', '', 'CLAUDE_BACKUP_INVALID'),
    ('settings.json', '{', 'CLAUDE_SETTINGS_INVALID'), ('claude-statusline/previous.json', '{', 'CLAUDE_BACKUP_INVALID')])
def test_unreadable_files_change_nothing_and_are_tried_again(linked, tmp_path, broken, text, code):
    session, settings, folder, _ = linked
    good = (tmp_path / broken).read_bytes()
    (tmp_path / broken).write_text(text)
    before = settings.read_bytes()
    with pytest.raises(ProviderError, match=code):
        session.restore(0)
    assert settings.read_bytes() == before and folder.exists() and 'statusline_link' in session.vault['claude']
    (tmp_path / broken).write_bytes(good)
    assert session.restore(0) and not folder.exists()


def test_status_line_is_given_back_without_a_program_or_on_disconnect(linked, monkeypatch):
    session, settings, folder, _ = linked
    installed = settings.read_bytes()
    session.reset(delete=True)
    assert json.loads(settings.read_text('utf-8'))['statusLine'] == ORIGINAL and not session.vault
    folder.mkdir(exist_ok=True)
    (folder / 'previous.json').write_text(json.dumps(ORIGINAL))
    settings.write_bytes(installed)
    session.vault['claude'] = {'statusline_link': True, 'settings': str(settings)}
    monkeypatch.setattr(claude_cli, 'find_cli', lambda: None)
    with pytest.raises(ProviderError, match='CLAUDE_NOT_FOUND'):
        session.restore(1)
    assert json.loads(settings.read_text('utf-8'))['statusLine'] == ORIGINAL and session.tokens is None
