"""Tests for NotificationDecisionEngine and NotificationCoordinator."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from usagedesk.domain import QuotaLimit
from usagedesk.notifications import (
    NotificationAction,
    NotificationCoordinator,
    NotificationThresholdConfig,
    evaluate_limit_notifications,
    limit_prefix,
    silence_reached_thresholds,
)
from usagedesk.rules.reading import CodexCreditsInfo, Snapshot


def test_threshold_config_sanitizes_bounds_steps_and_ordering():
    cfg = NotificationThresholdConfig(
        five_hour=42,
        weekly_lower=93,
        weekly_upper=72,
        extra_lower=105,
        extra_upper=61,
    ).sanitized()
    assert cfg.five_hour == 50
    assert (cfg.weekly_lower, cfg.weekly_upper) == (70, 95)
    assert (cfg.extra_lower, cfg.extra_upper) == (60, 100)
    assert cfg.thresholds_for("weekly") == [70, 95]


def test_multi_threshold_jump_emits_once_and_clears_on_new_cycle():
    cycle1 = datetime(2026, 10, 5, 15, 0, tzinfo=UTC)
    cycle2 = cycle1 + timedelta(days=7)
    prefix = limit_prefix("claude", "acc1", "seven_day")

    # Jump 10% -> 95% crosses both 75 and 90, but emits only 1 warning.
    actions, warnings = evaluate_limit_notifications(
        current=95.0,
        previous=10.0,
        current_reset=cycle1,
        previous_reset=cycle1,
        has_reset_time=True,
        prefix=prefix,
        thresholds=[75, 90],
        notified_warnings={},
    )
    assert actions == [NotificationAction("warning", percentage=95.0)]
    assert f"{prefix}75" in warnings and f"{prefix}90" in warnings

    # Same cycle: no duplicate warning.
    actions2, _ = evaluate_limit_notifications(
        current=96.0,
        previous=95.0,
        current_reset=cycle1,
        previous_reset=cycle1,
        has_reset_time=True,
        prefix=prefix,
        thresholds=[75, 90],
        notified_warnings=warnings,
    )
    assert actions2 == []

    # App was closed during reset; first reading in new cycle is 80% (previous=None).
    actions3, warnings3 = evaluate_limit_notifications(
        current=80.0,
        previous=None,
        current_reset=cycle2,
        previous_reset=None,
        has_reset_time=True,
        prefix=prefix,
        thresholds=[75, 90],
        notified_warnings=warnings,
    )
    assert actions3 == [NotificationAction("warning", percentage=80.0)]
    assert f"{prefix}75" in warnings3 and f"{prefix}90" not in warnings3


def test_reset_detection_and_silence_reached_and_extra_rearm():
    t1 = datetime(2026, 10, 5, 15, 0, tzinfo=UTC)
    prefix = limit_prefix("claude", "acc1", "five_hour")
    warnings = {f"{prefix}90": t1.timestamp()}

    # Drop from 92% -> 5% triggers reset notification and clears recorded warnings.
    actions, updated = evaluate_limit_notifications(
        current=5.0,
        previous=92.0,
        current_reset=t1 + timedelta(hours=5),
        previous_reset=t1,
        has_reset_time=True,
        prefix=prefix,
        thresholds=[90],
        notified_warnings=warnings,
    )
    assert actions == [NotificationAction("reset")]
    assert updated == {}

    # Lowering threshold below current usage silences it for this cycle (no replay on restart).
    silenced = silence_reached_thresholds(
        current=82.0,
        current_reset=t1,
        prefix=prefix,
        thresholds=[75, 90],
        notified_warnings={},
    )
    assert f"{prefix}75" in silenced and f"{prefix}90" not in silenced

    # Extra usage (no reset time) re-arms once usage drops below threshold.
    extra_prefix = limit_prefix("claude", "acc1", "extra")
    extra_warn = {f"{extra_prefix}75": 0.0}
    actions_low, after_low = evaluate_limit_notifications(
        current=20.0,
        previous=80.0,
        current_reset=None,
        previous_reset=None,
        has_reset_time=False,
        prefix=extra_prefix,
        thresholds=[75, 90],
        notified_warnings=extra_warn,
    )
    assert actions_low == []
    assert after_low == {}


def test_coordinator_persists_silences_when_disabled_and_tracks_codex_credits(tmp_path):
    emitted = []
    coord = NotificationCoordinator(tmp_path, emit=lambda t, b: emitted.append((t, b)))
    now = datetime.now(UTC)
    snap_low = Snapshot(now, [QuotaLimit("five_hour", "5시간", 20.0, now + timedelta(hours=3), 18000)])
    snap_high = Snapshot(now, [QuotaLimit("five_hour", "5시간", 92.0, now + timedelta(hours=3), 18000)])

    # While disabled, state is still recorded so re-enabling does not replay old crossings.
    coord.update_config(NotificationThresholdConfig(enabled=False, five_hour=90))
    assert coord.check_snapshot("claude", "Claude", "default", snap_high, snap_low) == []
    assert emitted == []

    coord.update_config(NotificationThresholdConfig(enabled=True, five_hour=90))
    assert coord.check_snapshot("claude", "Claude", "default", snap_high, None) == []

    # Codex credits exhaustion triggers alert.
    c_ok = Snapshot(now, [], codex_credits=CodexCreditsInfo(has_credits=True, balance=Decimal("50")))
    c_zero = Snapshot(now, [], codex_credits=CodexCreditsInfo(has_credits=True, balance=Decimal("0")))
    alerts = coord.check_snapshot("codex", "Codex", "default", c_zero, c_ok)
    assert len(alerts) == 1
    assert "Codex" in alerts[0][0]
    assert len(emitted) == 1

    # Reloaded coordinator remembers previously notified keys.
    reloaded = NotificationCoordinator(tmp_path)
    assert reloaded.notified_warnings == coord.notified_warnings
