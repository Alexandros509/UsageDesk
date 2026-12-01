"""Tests for smart refresh, upgraded backoff, reset verification, and token/response resilience."""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx
import pytest

from usagedesk.domain import (
    RefreshPolicy,
    ResetVerificationSchedule,
    SmartRefreshPolicy,
    compute_backoff_delay,
    has_reset_time_changed,
    retry_after_seconds,
)
from usagedesk.oauth import CONFIGS, ProviderError
from usagedesk.providers import (
    AccountSession,
    Tokens,
    Transport,
    format_codex_balance,
    is_dead_oauth_grant,
    looks_like_cloudflare_challenge,
    normalize_usage,
)


def test_smart_refresh_steps_down_and_promotes_immediately_on_change():
    smart = SmartRefreshPolicy()
    assert smart.current_mode == "active"
    assert smart.effective_interval("smart") == 60
    assert smart.effective_interval("fixed", 300) == 300

    # 3 unchanged ticks -> idle_short (180s)
    assert not smart.update({"claude": 20.0})
    assert not smart.update({"claude": 20.0})
    assert smart.update({"claude": 20.0})
    assert smart.current_mode == "idle_short"
    assert smart.effective_interval("smart") == 180

    # 6 unchanged ticks -> idle_medium (300s)
    for _ in range(5):
        assert not smart.update({"claude": 20.0})
    assert smart.update({"claude": 20.0})
    assert smart.current_mode == "idle_medium"
    assert smart.effective_interval("smart") == 300

    # 12 unchanged ticks -> idle_long (600s)
    for _ in range(11):
        assert not smart.update({"claude": 20.0})
    assert smart.update({"claude": 20.0})
    assert smart.current_mode == "idle_long"
    assert smart.effective_interval("smart") == 600

    # Any provider utilization delta > 0.01% jumps back to active immediately
    assert smart.update({"claude": 20.0, "codex": 10.0}) is False  # first codex reading
    assert smart.update({"claude": 20.0, "codex": 10.5}) is True
    assert smart.current_mode == "active"
    assert smart.effective_interval("smart") == 60


def test_backoff_caps_retry_after_zero_and_proportional_jitter():
    now = datetime(2026, 10, 5, tzinfo=UTC)
    assert retry_after_seconds("0", now) is None
    assert compute_backoff_delay(1, "RATE_LIMITED", retry_after=0.0, jitter_fraction=0.0) == 60.0
    assert compute_backoff_delay(1, "RATE_LIMITED", retry_after=99999.0, jitter_fraction=0.0) == 3600.0
    assert compute_backoff_delay(2, "RATE_LIMITED", retry_after=90.0, jitter_fraction=0.0) == 120.0
    assert compute_backoff_delay(1, "SERVER_ERROR", jitter_fraction=0.2) == pytest.approx(72.0)
    assert compute_backoff_delay(6, "OFFLINE", jitter_fraction=0.0) == 300.0
    assert compute_backoff_delay(6, "CLOUDFLARE_BLOCKED", jitter_fraction=0.0) == 1800.0


def test_cancelled_does_not_count_as_failure_and_cloudflare_backs_off():
    policy = RefreshPolicy()
    policy.reconnect()
    gen = policy.begin(0.0)
    assert policy.finish(gen, 1.0, "CANCELLED")
    assert policy.failures == 0
    assert policy.retry_at == 0.0

    gen2 = policy.begin(20.0)
    assert policy.finish(gen2, 21.0, "CLOUDFLARE_BLOCKED", jitter_fraction=0.1)
    assert not policy.halted
    assert policy.failures == 1
    assert policy.retry_at == pytest.approx(21.0 + 66.0)


def test_reset_verification_schedule_fires_and_cancels_on_change():
    now_utc = datetime(2026, 10, 5, 12, 0, 0, tzinfo=UTC)
    reset_at = now_utc + timedelta(seconds=100)
    sched = ResetVerificationSchedule()
    sched.update(reset_at, now_utc, now_mono=10.0)
    assert sched.pending_times == [111.0, 120.0, 140.0]
    assert not sched.pop_due(110.5)
    assert sched.pop_due(111.0)
    assert sched.pending_times == [120.0, 140.0]

    # When server moves reset time to next cycle, old probes cancel and new ones schedule.
    next_reset = reset_at + timedelta(hours=5)
    assert has_reset_time_changed(reset_at, next_reset)
    sched.update(next_reset, now_utc + timedelta(seconds=101), now_mono=111.0)
    assert len(sched.pending_times) == 3
    assert sched.pending_times[0] > 10000.0


def test_cloudflare_html_403_and_dead_oauth_grant_classification():
    html = "<!DOCTYPE html><html><head><title>Just a moment...</title></head><body>Cloudflare</body></html>"
    assert looks_like_cloudflare_challenge(html, 403)
    assert not looks_like_cloudflare_challenge('{"error": "x"}', 403)
    assert is_dead_oauth_grant(400, '{"error": "invalid_grant"}')
    assert is_dead_oauth_grant(400, "The refresh token has already been used")
    assert not is_dead_oauth_grant(400, '{"error": "temporarily_unavailable"}')

    transport = Transport(
        lambda **kw: httpx.Client(
            transport=httpx.MockTransport(lambda _: httpx.Response(403, text=html)),
            **kw,
        )
    )
    with pytest.raises(ProviderError, match="CLOUDFLARE_BLOCKED"):
        transport.request("GET", CONFIGS["claude"].usage_url)


def test_claude_dashboard_unavailable_and_extra_usage_amounts():
    with pytest.raises(ProviderError, match="USAGE_DASHBOARD_UNAVAILABLE"):
        normalize_usage("claude", {"five_hour": None, "seven_day": None, "member_dashboard_available": False})

    snap = normalize_usage(
        "claude",
        {
            "five_hour": {"utilization": 25},
            "extra_usage": {
                "is_enabled": True,
                "monthly_limit": 5000,
                "used_credits": 1250.0,
                "currency": "USD",
            },
        },
    )
    assert snap.extra_usage is not None
    assert snap.extra_usage.used == pytest.approx(12.5)
    assert snap.extra_usage.limit == pytest.approx(50.0)
    assert snap.extra_usage.formatted_amount == "$12.50 / $50.00"
    extra_quota = next(q for q in snap.limits if q.key == "extra")
    assert extra_quota.used_percent == pytest.approx(25.0)
    assert extra_quota.detail == "$12.50 / $50.00"


def test_codex_semantic_window_keys_and_credits_formatting():
    snap = normalize_usage(
        "codex",
        {
            "rate_limit": {
                "primary_window": {"used_percent": 40, "limit_window_seconds": 604800},
                "secondary_window": {"used_percent": 15, "limit_window_seconds": 18000},
            },
            "credits": {"has_credits": True, "balance": "2540.5"},
        },
    )
    keys = {q.key: q.used_percent for q in snap.limits}
    assert keys == {"seven_day": 40, "five_hour": 15}
    assert snap.aliases["primary_window"] == "seven_day"
    assert snap.aliases["secondary_window"] == "five_hour"
    assert snap.codex_credits is not None
    assert snap.codex_credits.badge_text == "2.5k"
    assert format_codex_balance(Decimal("0.4")) == "<1"
    assert format_codex_balance(Decimal("0")) == "0"
    assert format_codex_balance(Decimal("80")) == "80"
    assert format_codex_balance(Decimal("25400")) == "25k"
    assert format_codex_balance(None, unlimited=True) == "∞"


def test_proactive_refresh_transient_failure_falls_back_to_unexpired_token():
    class FakeVault:
        def __init__(self):
            self.data = {}

        def save(self, key, val):
            self.data[key] = val

        def load(self, key):
            return self.data.get(key)

        def delete(self, key):
            self.data.pop(key, None)

    class FakeProvider:
        def refresh(self, tokens, cancel):
            raise ProviderError("OFFLINE")

        def usage(self, tokens, cancel):
            assert tokens.access_token == "still-valid"
            return normalize_usage("claude", {"five_hour": {"utilization": 12}})

    session = AccountSession("claude", FakeVault(), FakeProvider())
    # Expires in 15s -> triggers proactive refresh (<30s margin), but NOT actually expired yet.
    session.commit(0, Tokens("still-valid", "rt-1", time.time() + 15))
    snap = session.fetch(0)
    assert snap.limits[0].used_percent == 12
    assert "expires at" in session.token_timing_description().lower()
