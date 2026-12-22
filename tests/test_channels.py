import json
import subprocess
from datetime import datetime

import httpx
import pytest

from usagedesk.adapters import channels
from usagedesk.adapters.channels import CHANNELS_URL, CheckFailure, ReleaseChecker, channel_rows


def read_feed(payload, verify):
    def respond(request):
        assert str(request.url) == CHANNELS_URL
        return httpx.Response(200, json={"payload": payload, "signature": "test"})

    return channel_rows(client_factory=lambda **kw: httpx.Client(
        transport=httpx.MockTransport(respond), **kw), verify=verify)


def test_signed_index_selects_by_channel_and_expires(monkeypatch):
    calls = []
    now = [10]
    monkeypatch.setattr(channels.time, 'monotonic', lambda: now[0])
    payload = json.dumps({"product": "UsageDesk-windows-x64", "schema": 1,
                          "stable": {"version": "0.2.1", "notes": "정식"},
                          "beta": {"version": "0.3.0-beta.11", "notes": "시험"}})

    def verify(stage):
        assert (stage / "channels.payload").read_bytes() == payload.encode()
        assert (stage / "channels.payload.sig").read_bytes() == b"test"
        calls.append(1)

    checker = ReleaseChecker(lambda: read_feed(payload, verify))
    assert checker.check("0.2.0", "stable").notes == "정식"
    assert checker.check("0.2.0", "beta").version == "0.3.0-beta.11"
    assert checker.check("0.3.0-beta.11", "beta") is None
    assert len(calls) == 1 and checker.cached
    now[0] += 301
    assert checker.check("0.2.0", "beta").url.endswith("/tag/v0.3.0-beta.11")
    assert len(calls) == 2 and not checker.cached


def test_invalid_signature_prevents_selection_and_caching():
    def reject(stage):
        raise subprocess.CalledProcessError(1, "verify")
    checker = ReleaseChecker(lambda: read_feed("invalid", reject))
    assert isinstance(checker.check("0.2.0", "beta"), CheckFailure)
    assert not checker.expires


@pytest.mark.parametrize("code,headers", [(429, {"Retry-After": "80"}),
    (403, {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "1700000080"})])
def test_rate_limit_retry_and_local_reset_time(monkeypatch, code, headers):
    now = [1700000000]
    monkeypatch.setattr(channels.time, "time", lambda: now[0])
    calls = []

    def load():
        calls.append(1)
        if len(calls) == 1:
            httpx.Response(code, headers=headers, request=httpx.Request("GET", CHANNELS_URL)).raise_for_status()
        return []

    checker = ReleaseChecker(load)
    result = checker.check("0.2.0", "stable")
    assert datetime.fromtimestamp(now[0]+80).strftime("%Y-%m-%d %H:%M:%S") in result.message
    assert checker.check("0.2.0", "beta") == result and len(calls) == 1
    now[0] += 81
    assert checker.check("0.2.0", "beta") is None and len(calls) == 2


def test_network_error_differs_from_http_and_limit():
    def failure():
        raise httpx.ConnectError("offline")
    def denied():
        httpx.Response(403, request=httpx.Request("GET", CHANNELS_URL)).raise_for_status()
    network = ReleaseChecker(failure).check("0.2.0", "stable")
    forbidden = ReleaseChecker(denied).check("0.2.0", "stable")
    assert network.message != forbidden.message and "403" in forbidden.message


@pytest.mark.parametrize("version", ["1.0.0-beta.1", "../bad", "0.1.0a34"])
def test_bad_stable_slot_is_not_an_empty_channel(version):
    item = {"version": version, "notes": ""}
    payload = json.dumps({"product": "UsageDesk-windows-x64", "schema": 1,
                          "stable": item, "beta": item})
    with pytest.raises(ValueError):
        read_feed(payload, lambda stage: None)
