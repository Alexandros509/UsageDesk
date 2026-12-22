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
        revision=lambda key: None,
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


def test_changed_source_is_read_again_without_waiting_for_the_interval():
    s, _ = create("claude")
    current = [1]
    s.revision = lambda key: current[0]

    def due(now):
        list(s.tick((), now))
        return s.begin("claude", PREFS, now) is not None

    def done(now):
        s.finish("claude", 7, None, ProviderError("CLAUDE_LINK_REPLACED"), PREFS, now, NOW)

    assert due(0)
    done(0)
    assert not due(11)  # Unchanged.
    current[0] = 2
    assert not due(9)  # At most one read in ten seconds.
    assert due(12)  # A change also restarts a source that had stopped.
    done(12)
    assert s.errors["claude"] == "CLAUDE_LINK_REPLACED" and not due(30)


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


def test_partial_snapshot_never_carries_across_a_reset():
    key = "antigravity"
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


def test_ended_claude_windows_are_not_shown_and_the_reset_is_still_reported(tmp_path):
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
    s.finish("claude", 7, None, ProviderError("USAGE_UNAVAILABLE"), PREFS, 21, NOW)
    assert "claude" not in s.snapshots
    s.begin("claude", PREFS, 40, True)
    s.finish("claude", 7, reading(2, NOW + timedelta(hours=5)), None, PREFS, 41, NOW)
    assert [kind for kind, _ in seen[-1]] == ["reset"]
