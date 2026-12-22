"""Claude usage from the Claude Code status line, including the real bridge script."""

import json
import os
import shutil
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest

from usagedesk.claude_statusline import ClaudeSession, normalize_claude
from usagedesk.ports import ProviderError

FUTURE = int(time.time()) + 7200
MESSAGE = {'model': {'display_name': '클로드'}, 'session_id': 'private-session',
           'rate_limits': {'five_hour': {'used_percentage': 23.5, 'resets_at': FUTURE},
                           'seven_day': {'used_percentage': 41, 'resets_at': FUTURE + 9000}}}


class Vault(dict):
    save = dict.__setitem__
    load = dict.get

    def delete(self, key):
        self.pop(key, None)


@pytest.fixture
def session(tmp_path):
    folder = tmp_path / '사용자 폴더'
    folder.mkdir()
    return ClaudeSession(Vault(), folder, folder / 'settings.json')


def settings(session):
    return json.loads(session.settings.read_text('utf-8'))


def run(session, shell, message=MESSAGE):
    body = json.dumps(message, ensure_ascii=False).encode()
    environment = {k: v for k, v in os.environ.items() if k != 'MSYSTEM'}
    if shell == 'bash':
        git = shutil.which('git')
        found = [p / 'bin' / 'bash.exe' for p in Path(git).parents
                 if (p / 'bin' / 'bash.exe').is_file()] if git else []
        if not found:
            pytest.skip('Git Bash is not installed')
        command = [str(found[-1]), '-c', session.command]
    else:
        command = ['powershell', '-NoProfile', '-Command', session.command]
    return subprocess.run(command, input=body, capture_output=True, env=environment, timeout=60)


@pytest.mark.parametrize('shell', ['bash', 'powershell'])
def test_bridge_saves_only_limits_and_runs_the_previous_line(session, shell):
    copy = session.folder.parent / 'seen.json'
    if shell == 'bash':
        before = f"cat > '{copy.as_posix()}'; printf 'mine \"%s\"' \"$((1+1))\"; exit 3"
    else:
        before = (f"$t = [Console]::In.ReadToEnd(); [IO.File]::WriteAllText('{copy}', $t); "
                  "[Console]::Write('mine \"{0}\"' -f (1+1)); exit 3")
    session.settings.write_text(json.dumps({'model': 'x', 'statusLine': {
        'type': 'command', 'command': before, 'padding': 2}}), 'utf-8')
    with pytest.raises(ProviderError, match='USAGE_UNAVAILABLE'):
        session.connect(0)
    assert settings(session)['statusLine'] == {
        'type': 'command', 'command': session.command, 'padding': 2}
    result = run(session, shell)
    # powershell -Command turns every failure of its last program into 1.
    code = 3 if shell == 'bash' else 1
    assert (result.stdout.decode(), result.returncode) == ('mine "2"', code), result.stderr
    assert json.loads(copy.read_text('utf-8-sig')) == MESSAGE
    saved = json.loads(session.usage.read_text('utf-8'))
    assert set(saved) == {'received_at', 'five_hour', 'seven_day'}
    assert {q.key: q.used_percent for q in session.fetch(0).limits} == {
        'five_hour': 23.5, 'seven_day': 41}
    session.reset(delete=True)
    assert settings(session) == {'model': 'x', 'statusLine': {
        'type': 'command', 'command': before, 'padding': 2}}
    assert not session.usage.exists() and not session.vault


def test_bridge_without_a_previous_line_stays_silent_and_keeps_old_numbers(session):
    with pytest.raises(ProviderError, match='USAGE_UNAVAILABLE'):
        session.connect(0)
    result = run(session, 'powershell')
    assert (result.returncode, result.stdout, result.stderr) == (0, b'', b'')
    before = session.usage.read_bytes()
    # API-key users and the first message of a session have no rate_limits.
    assert run(session, 'powershell', {'model': {}}).returncode == 0
    assert session.usage.read_bytes() == before
    older = json.loads(json.dumps(MESSAGE))
    older['rate_limits']['five_hour']['used_percentage'] = 11  # An idle session repeats this.
    older['rate_limits']['seven_day'] = {'used_percentage': 5, 'resets_at': FUTURE + 90000}
    assert run(session, 'powershell', older).returncode == 0
    assert {q.key: q.used_percent for q in session.fetch(0).limits} == {
        'five_hour': 23.5, 'seven_day': 5}
    session.reset(delete=True)
    assert settings(session) == {}


def test_reconnecting_keeps_the_original_line(session):
    session.settings.write_text('{"statusLine": {"type": "command", "command": "mine"}}', 'utf-8')
    for _ in range(2):
        with pytest.raises(ProviderError, match='USAGE_UNAVAILABLE'):
            session.connect(0)
    assert json.loads(session.previous.read_text('utf-8'))['command'] == 'mine'


def test_a_line_set_by_someone_else_is_reported_and_kept(session):
    with pytest.raises(ProviderError, match='USAGE_UNAVAILABLE'):
        session.connect(0)
    old = session.revision()
    session.settings.write_text('{"statusLine": {"type": "command", "command": "other tool"}}', 'utf-8')
    assert session.revision() != old
    with pytest.raises(ProviderError, match='CLAUDE_LINK_REPLACED'):
        session.fetch(0)
    session.reset(delete=True)
    assert settings(session)['statusLine']['command'] == 'other tool'


@pytest.mark.parametrize('text', ['{broken', '[]'])
def test_unreadable_settings_are_never_overwritten(session, text):
    session.settings.write_text(text, 'utf-8')
    with pytest.raises(ProviderError, match='CLAUDE_SETTINGS_INVALID'):
        session.connect(0)
    assert session.settings.read_text('utf-8') == text and not session.vault


def test_numbers_expire_with_their_window():
    body = {'received_at': 1000, 'five_hour': {'used_percentage': 90, 'resets_at': 2000},
            'seven_day': {'used_percentage': 10, 'resets_at': 9000}}
    snapshot = normalize_claude(body, datetime.fromtimestamp(3000, UTC))
    assert [q.key for q in snapshot.limits] == ['seven_day']
    assert snapshot.fetched_at == datetime.fromtimestamp(1000, UTC)
    with pytest.raises(ProviderError, match='USAGE_UNAVAILABLE'):
        normalize_claude(body, datetime.fromtimestamp(9001, UTC))
    with pytest.raises(ProviderError, match='PARSE_ERROR'):
        normalize_claude({'received_at': 'x'})


def connect(session):
    try:
        session.connect(session.epoch)
    except ProviderError as error:
        assert error.code == 'USAGE_UNAVAILABLE'


def test_two_data_folders_never_run_each_other(session, tmp_path):
    line = {'type': 'command', 'command': 'mine'}
    session.settings.write_text(json.dumps({'statusLine': line}), 'utf-8')
    other = ClaudeSession(Vault(), tmp_path / 'other', session.settings)
    for item in (session, other, session):
        connect(item)
        assert json.loads(item.previous.read_text('utf-8')) == line
    session.reset(delete=True)
    assert settings(session)['statusLine'] == line


def test_moved_data_folder_keeps_the_original_line(session, tmp_path):
    line = {'type': 'command', 'command': 'mine'}
    session.settings.write_text(json.dumps({'statusLine': line}), 'utf-8')
    connect(session)
    config = tmp_path / 'settings.json'
    shutil.copy(session.settings, config)
    session.folder.parent.rename(tmp_path / 'moved')
    moved = ClaudeSession(Vault(), tmp_path / 'moved', config)
    connect(moved)
    moved.reset(delete=True)
    assert json.loads(config.read_text('utf-8'))['statusLine'] == line


def test_wrapped_script_survives_disconnect_and_other_config_dir_is_restored(session, tmp_path):
    connect(session)
    again = ClaudeSession(session.vault, session.folder.parent, tmp_path / 'elsewhere.json')
    assert again.restore(0) and again.settings == session.settings
    original = settings(session)
    session.settings.write_text(json.dumps({'statusLine': {
        'type': 'command', 'command': f'wrapper {session.command}'}}), 'utf-8')
    wrapped = settings(session)
    connect(again)  # The wrapper still runs our script, so it stays.
    assert settings(session) == wrapped
    again.reset(delete=True)
    assert settings(session) == wrapped
    assert session.script.exists() and session.previous.exists()
    session.settings.write_text(json.dumps(original), 'utf-8')
    session.reset(delete=True)
    assert settings(session) == {} and not session.script.exists()


def test_unreadable_original_line_is_reported_and_nothing_is_lost(session):
    connect(session)
    session.previous.write_text('{broken', 'utf-8')
    before = session.settings.read_text('utf-8')
    with pytest.raises(ProviderError, match='CLAUDE_BACKUP_INVALID'):
        session.reset(delete=True)
    assert session.settings.read_text('utf-8') == before
    session.settings.write_text('{}', 'utf-8')  # The message asks for this.
    connect(session)
    session.reset(delete=True)
    assert settings(session) == {}
