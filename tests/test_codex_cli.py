"""Codex usage through the official CLI, with a scripted app-server."""

import sys
import threading
from datetime import UTC, datetime

import pytest

from usagedesk.codex_cli import CodexSession, normalize_codex, read_limits, validate_cli
from usagedesk.ports import ProviderError

LIMITS = {'rateLimits': {
    'primary': {'usedPercent': 25, 'windowDurationMins': 300, 'resetsAt': 1900000000},
    'secondary': {'usedPercent': 60, 'windowDurationMins': 10080, 'resetsAt': 1900500000},
    'credits': {'hasCredits': True, 'unlimited': False, 'balance': '80'},
    'spendControlReached': None}}

SERVER = '''
import json, sys, time
mode = {mode!r}
for line in sys.stdin:
    message = json.loads(line)
    with open({log!r}, 'a') as log:
        log.write(message['method'] + '\\n')
    if 'id' not in message:
        continue
    if mode == 'hang' and message['id'] == 2:
        time.sleep(60)
    if mode == 'exit' and message['id'] == 2:
        break
    print(json.dumps({{'method': 'notice', 'params': {{}}}}), flush=True)
    if mode == 'error' and message['id'] == 2:
        print(json.dumps({{'id': 2, 'error': {{'code': 1, 'message': 'secret detail'}}}}), flush=True)
        continue
    account = None if mode == 'signed-out' else {{'type': 'chatgpt'}}
    result = {{0: {{}}, 1: {{'account': account}}, 2: {limits!r}}}[message['id']]
    print(json.dumps({{'id': message['id'], 'result': result}}), flush=True)
'''


@pytest.fixture
def server(tmp_path):
    def create(mode='ok'):
        script, log = tmp_path / 'server.py', tmp_path / 'calls.txt'
        script.write_text(SERVER.format(mode=mode, log=str(log), limits=LIMITS), 'utf-8')
        cli = tmp_path / 'codex.cmd'
        cli.write_text(f'@"{sys.executable}" "{script}" %*\n', 'utf-8')
        return cli, log
    return create


def test_reads_limits_in_protocol_order(server, tmp_path):
    cli, log = server()
    result = read_limits(cli, threading.Event(), tmp_path / 'work')
    assert result == LIMITS
    assert log.read_text().split() == [
        'initialize', 'initialized', 'account/read', 'account/rateLimits/read']


@pytest.mark.parametrize('mode,code', [
    ('signed-out', 'AUTH_REQUIRED'), ('error', 'CODEX_COMMAND_FAILED'),
    ('exit', 'CODEX_COMMAND_FAILED'), ('hang', 'TIMEOUT')])
def test_failures_have_their_own_codes(server, tmp_path, mode, code):
    cli, _ = server(mode)
    with pytest.raises(ProviderError) as caught:
        read_limits(cli, threading.Event(), tmp_path / 'work', timeout=2 if mode == 'hang' else 30)
    assert caught.value.code == code and 'secret detail' not in str(caught.value)


def test_limits_keep_periods_resets_and_credits():
    now = datetime(2026, 12, 23, tzinfo=UTC)
    snapshot = normalize_codex(LIMITS, now)
    values = {q.key: (q.used_percent, q.window_seconds, q.reset_at_utc.timestamp())
              for q in snapshot.limits if q.reset_at_utc}
    assert values == {'five_hour': (25, 18000, 1900000000), 'seven_day': (60, 604800, 1900500000)}
    assert snapshot.codex_credits.badge_text == '80'
    with pytest.raises(ProviderError, match='PARSE_ERROR'):
        normalize_codex({})


def test_session_stores_only_the_cli_path(server, tmp_path):
    cli, _ = server()
    saved = {}

    class Vault:
        def save(self, key, value):
            saved[key] = value

        def load(self, key):
            return saved.get(key)

        def delete(self, key):
            saved.pop(key, None)

    session = CodexSession(Vault(), tmp_path, lambda *args: LIMITS)
    assert session.connect(0, cli).limits[0].used_percent == 25
    assert saved == {'codex': {'cli_link': True, 'cli_path': str(cli)}}
    again = CodexSession(Vault(), tmp_path, lambda *args: LIMITS)
    assert again.restore(0) and again.fetch(0).limits[1].used_percent == 60
    again.reset(delete=True)
    assert not saved
    with pytest.raises(ProviderError, match='AUTH_REQUIRED'):
        again.fetch(1)


def test_cli_must_be_an_existing_launcher(tmp_path):
    other = tmp_path / 'codex.txt'
    other.write_text('')
    for value in ('', 'codex.cmd', other, tmp_path / 'codex.exe', None):
        with pytest.raises(ProviderError, match='CODEX_NOT_FOUND'):
            validate_cli(value)


def test_codex_desktop_and_npm_without_path(tmp_path, monkeypatch):
    from usagedesk import codex_cli

    monkeypatch.delenv('CODEX_BIN', raising=False)
    monkeypatch.setenv('APPDATA', str(tmp_path))
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    monkeypatch.setattr(codex_cli.Path, 'home', lambda: tmp_path)
    monkeypatch.setattr(codex_cli.shutil, 'which', lambda name: None)
    app = tmp_path / 'app'
    monkeypatch.setattr(codex_cli, 'desktop_roots', lambda: [app])
    resources = app / 'resources'
    resources.mkdir(parents=True)
    (resources / 'app.asar').touch()
    gui = app / 'Codex.exe'
    gui.touch()
    assert codex_cli.find_cli() is None
    with pytest.raises(ProviderError):
        validate_cli(gui)
    cli = resources / 'codex.exe'
    cli.touch()
    assert codex_cli.find_cli() == cli
    assert validate_cli(f'"{gui}"') == cli
    npm = tmp_path / 'npm' / 'codex.cmd'
    npm.parent.mkdir()
    npm.touch()
    assert codex_cli.find_cli() == npm


def test_store_update_recovers_saved_cli(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from usagedesk import codex_cli

    old = tmp_path / 'OpenAI.Codex_1_x64__2p2nqsd0c76g0' / 'app' / 'resources' / 'codex.exe'
    new = tmp_path / 'OpenAI.Codex_2_x64__2p2nqsd0c76g0' / 'app' / 'resources' / 'codex.exe'
    new.parent.mkdir(parents=True)
    new.touch()
    saved = {'codex': {'cli_link': True, 'cli_path': str(old)}}
    vault = SimpleNamespace(save=saved.__setitem__, load=saved.get)
    monkeypatch.setattr(codex_cli, 'desktop_roots', lambda: [new.parent.parent])
    session = CodexSession(vault, tmp_path, lambda *args: LIMITS)
    assert session.restore(0)
    session.fetch(0)
    assert session.cli_path == new
    assert saved['codex']['cli_path'] == str(new)


def test_dialog_recovers_missing_path_without_reopening(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    from usagedesk import codex_cli
    from usagedesk.usage_ui import CliLoginDialog

    app = QApplication.instance() or QApplication([])
    cli = tmp_path / 'codex.exe'
    monkeypatch.setattr(codex_cli, 'find_cli', lambda: cli if cli.exists() else None)
    dialog = CliLoginDialog('codex', path=tmp_path / 'old' / 'codex.exe')
    try:
        dialog.show()
        app.processEvents()
        assert dialog.install.isVisible() and not dialog.login_button.isVisible()
        assert not dialog.connect_button.isEnabled()
        cli.touch()
        dialog.retry.click()
        assert not dialog.install.isVisible() and dialog.login_button.isVisible()
        assert dialog.connect_button.isEnabled()
        dialog.connect_button.click()
        assert dialog.cli_path == cli
    finally:
        dialog.close()
        dialog.deleteLater()
        app.processEvents()
