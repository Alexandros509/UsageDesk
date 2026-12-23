"""Grok usage through the official CLI's agent mode, with a scripted agent."""

import json
import sys
import threading
from datetime import UTC, datetime

import pytest

from usagedesk import grok_cli
from usagedesk.grok_cli import GrokSession, normalize_grok, read_billing
from usagedesk.ports import ProviderError


def quota(percent=37):
    return {"config": {"creditUsagePercent": percent, "isUnifiedBillingUser": True,
                       "currentPeriod": {"type": "USAGE_PERIOD_TYPE_WEEKLY",
                                         "end": "2026-10-08T00:10:06Z"}}}


def test_weekly_quota_is_account_percent_not_session_tokens():
    snapshot = normalize_grok(quota(100))
    limit, = snapshot.limits
    assert limit.used_percent == 100
    assert limit.remaining_percent == 0
    assert limit.window_seconds == 604800
    assert limit.reset_at_utc == datetime(2026, 10, 8, 0, 10, 6, tzinfo=UTC)
    assert "통합" in limit.label
    assert "공유" in snapshot.notes[0]
    assert normalize_grok(quota(0)).limits[0].used_percent == 0


@pytest.mark.parametrize("body", [{}, {"config": None}, {"config": {}},
                                  {"config": {"creditUsagePercent": None}},
                                  {"config": {"monthlyLimit": {}, "used": {}}}])
def test_missing_quota_never_becomes_zero(body):
    with pytest.raises(ProviderError, match="UNSUPPORTED" if (body.get("config") or {}).get("monthlyLimit") == {} else "USAGE_UNAVAILABLE"):
        normalize_grok(body)


@pytest.mark.parametrize("value", [True, "42", -1, float("inf"), float("nan")])
def test_malformed_percent_rejected(value):
    with pytest.raises(ProviderError, match="PARSE_ERROR"):
        normalize_grok(quota(value))


def test_legacy_cents_and_invalid_reset():
    snapshot = normalize_grok({"config": {"monthlyLimit": {"val": "2000"},
                                         "used": {"val": "500"}}})
    assert snapshot.limits[0].used_percent == 25
    assert snapshot.limits[0].window_seconds is None  # A month is not 30 days by assumption.
    bad = quota()
    bad["config"]["currentPeriod"]["end"] = "2026-10-08"
    snapshot = normalize_grok(bad)
    assert snapshot.limits[0].reset_at_utc is None
    assert snapshot.warnings


AGENT = '''
import json, sys
mode, log = {mode!r}, open({log!r}, 'a')
for line in sys.stdin:
    message = json.loads(line)
    print(message['jsonrpc'], message['method'], file=log, flush=True)
    if message['id'] == 1 and mode != 'ok':
        code = -32000 if mode == 'signed-out' else -32603
        print(json.dumps({{'id': 1, 'error': {{'code': code, 'message': 'secret'}}}}), flush=True)
        continue
    print(json.dumps({{'id': message['id'], 'result': json.loads({body!r})}}), flush=True)
'''


@pytest.mark.parametrize('mode,code', [
    ('ok', None), ('signed-out', 'AUTH_REQUIRED'), ('error', 'GROK_COMMAND_FAILED')])
def test_agent_mode_is_asked_for_billing_only(tmp_path, monkeypatch, mode, code):
    script, log = tmp_path / 'agent.py', tmp_path / 'calls.txt'
    script.write_text(AGENT.format(mode=mode, log=str(log), body=json.dumps(quota())), 'utf-8')
    cli = tmp_path / 'grok.cmd'
    cli.write_text(f'@"{sys.executable}" "{script}"\n', 'utf-8')
    monkeypatch.setattr(grok_cli, 'validate_cli', lambda value: value)
    if code:
        with pytest.raises(ProviderError) as caught:
            read_billing(cli, threading.Event(), tmp_path / 'work')
        assert caught.value.code == code and 'secret' not in str(caught.value)
    else:
        assert read_billing(cli, threading.Event(), tmp_path / 'work') == quota()
    assert log.read_text().split('\n')[:2] == ['2.0 initialize', '2.0 _x.ai/billing']


def test_session_stores_only_the_cli_path(tmp_path):
    cli, saved = tmp_path / 'grok.exe', {}
    cli.write_text('')

    class Vault:
        save, load = saved.__setitem__, saved.get

    session = GrokSession(Vault, tmp_path, lambda *args: quota())
    assert session.connect(0, cli).limits[0].used_percent == 37
    assert saved == {'grok': {'cli_link': True, 'cli_path': str(cli)}}
    with pytest.raises(ProviderError, match='GROK_NOT_FOUND'):
        session.connect(0, tmp_path / 'grok.cmd')
