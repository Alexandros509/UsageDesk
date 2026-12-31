"""Exercise the application without a GUI, network, real vault or wall-clock waits."""

import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from usagedesk.domain import QuotaLimit
from usagedesk.ports import ProviderError
from usagedesk.usage_service import UsageService

NOW = datetime(2026, 1, 1, tzinfo=UTC)
PREFS = SimpleNamespace(refresh_mode="fixed", fixed_interval=180)


def test_core_runs_without_site_packages():
    result = subprocess.run(
        [
            sys.executable,
            "-I",
            "-S",
            "-c",
            """
import sys
sys.path.insert(0, sys.argv[1])
from usagedesk import usage_service, taskbar_layout
assert not any(name.startswith(("PySide6", "win32", "httpx", "ctypes")) for name in sys.modules)
""",
            str(Path(__file__).resolve().parents[1] / "src"),
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


def reading(percent, reset=NOW):
    return SimpleNamespace(limits=[QuotaLimit("weekly", "7d", percent, reset)])


def create(key):
    source = Mock(epoch=7, tokens=object())
    source.fetch.return_value = reading(30)
    service = UsageService(
        {key: source},
        Mock(),
        {},
        Mock(),
        uniform=lambda lo, hi: lo,
    )
    assert service.restored(key, 7, True, None)
    return service, source


def test_reconnect_drops_late_results_and_disconnect_clears():
    s, source = create("codex")
    old = s.begin("codex", PREFS, 0)()
    source.fetch.assert_called_once_with(7)
    source.reset.return_value = source.epoch = 8
    source.connect.return_value = reading(12)
    current = s.connect("codex", 1, "path")()
    source.connect.assert_called_once_with(8, "path")
    assert not s.restored("codex", 7, False, ProviderError("AUTH_REQUIRED"))
    assert not s.finish("codex", 7, old, None, PREFS, 1, NOW)
    assert not s.snapshots and not s.errors
    assert s.finish("codex", 8, current, None, PREFS, 3, NOW)
    s.notifications.check_snapshot.assert_called_once_with(
        "codex", "Codex", "default", current, None
    )
    source.tokens = None
    s.disconnect("codex")
    source.reset.assert_called_with(delete=True)
    s.notifications.reset_account_states.assert_called_once_with("codex", "default")
    assert not s.snapshots and not list(s.wake_targets())


def test_rate_limit_resume_debounce_and_manual_override():
    s, source = create("codex")
    assert s.begin("codex", PREFS, 0)
    assert s.begin("codex", PREFS, 12, True) is None
    assert not s.window_opened(PREFS, 9)
    assert s.window_opened(PREFS, 10)
    assert not s.finish("codex", 7, None, ProviderError("RATE_LIMITED", 120), PREFS, 15, NOW)
    assert s.login_blocked("codex", 50)
    assert s.begin("codex", PREFS, 50, True, bypass_backoff=False) is None
    assert s.begin("codex", PREFS, 50, True)
    assert s.finish("codex", 7, reading(50), None, PREFS, 51, NOW)
    assert s.policies["codex"].next_auto == 231
    assert not s.login_blocked("codex", 52)


def test_a_missing_claude_report_stops_polling_until_reconnect():
    s, source = create("claude")
    assert s.begin("claude", PREFS, 0)
    assert not s.finish("claude", 7, None, ProviderError("CLAUDE_REPORT_MISSING"), PREFS, 1, NOW)
    assert s.begin("claude", PREFS, 100000) is None and not list(s.wake_targets())
    s.connect("claude", 100001, "path")
    assert not s.policies["claude"].halted


@pytest.mark.parametrize("error", ["AUTH_REQUIRED", "AGY_UPDATE_REQUIRED"])
def test_antigravity_halts_without_forgetting_link_or_last_reading(error):
    s, source = create("antigravity")
    previous = reading(40)
    s.snapshots["antigravity"] = previous
    assert s.begin("antigravity", PREFS, 0)
    s.finish("antigravity", 7, None, ProviderError(error), PREFS, 10, NOW)
    assert not list(s.wake_targets()) and not s.begin("antigravity", PREFS, 100000)
    assert s.snapshots["antigravity"] is previous
    source.reset.assert_not_called()


@pytest.mark.parametrize("key,cap", [("antigravity", 900), ("codex", 300)])
def test_repeated_timeout_backoff_and_recovery(key, cap):
    s, _ = create(key)
    now = 0
    for _ in range(6):
        assert s.begin(key, PREFS, now)
        s.finish(key, 7, None, ProviderError("TIMEOUT"), PREFS, now, NOW)
        delay = s.policies[key].retry_at - now
        now += delay
    assert delay == cap
    assert s.begin(key, PREFS, now)
    assert s.finish(key, 7, reading(40), None, PREFS, now, NOW)
    assert s.policies[key].failures == 0


@pytest.mark.parametrize("key", ["antigravity", "grok"])
def test_partial_snapshot_never_carries_across_a_reset(key):
    s, _ = create(key)
    for t, percent, reset, expected in [
        (0, 30, NOW, 30),
        (20, None, NOW, 30),
        (40, None, NOW + timedelta(days=7), None),
    ]:
        assert s.begin(key, PREFS, t, True)
        s.finish(key, 7, reading(percent, reset), None, PREFS, t + 1, NOW)
        assert s.snapshots[key].limits[0].used_percent == expected
    assert s.errors[key] == "USAGE_UNAVAILABLE"
    s.notifications.check_snapshot.assert_called_once()


def test_settings_failure_does_not_apply_alerts():
    from usagedesk.application.settings import SettingsService
    from usagedesk.rules.settings import AppPreferences

    store, alerts = Mock(), Mock()
    service = SettingsService(store, alerts)
    store.save.side_effect = OSError("write failed")
    prefs = AppPreferences(onboarding_completed=True, acknowledged_version="0.2.0-alpha.5")
    with pytest.raises(OSError):
        service.save(prefs, Mock())
    alerts.update_config.assert_not_called()
    store.save.side_effect = None
    reset = service.reset(prefs)
    assert reset.onboarding_completed and reset.acknowledged_version == prefs.acknowledged_version
    alerts.reset_defaults.assert_called_once()


def test_a_window_missing_between_two_periods_still_reports_the_reset(tmp_path):
    from usagedesk.notifications import NotificationCoordinator

    s, _ = create("claude")
    s.notifications = NotificationCoordinator(tmp_path)
    s.notifications._build_message = lambda name, label, action: (action.kind, label)
    seen = []
    check = s.notifications.check_snapshot
    s.notifications.check_snapshot = lambda *args: seen.append(check(*args))
    s.begin("claude", PREFS, 0)
    s.finish("claude", 7, reading(95, NOW), None, PREFS, 1, NOW)
    s.begin("claude", PREFS, 20, True)
    s.finish("claude", 7, SimpleNamespace(limits=[]), None, PREFS, 21, NOW)
    s.begin("claude", PREFS, 40, True)
    s.finish("claude", 7, reading(2, NOW + timedelta(hours=5)), None, PREFS, 41, NOW)
    assert [kind for kind, _ in seen[-1]] == ["reset"]
