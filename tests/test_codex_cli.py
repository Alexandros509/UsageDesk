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
