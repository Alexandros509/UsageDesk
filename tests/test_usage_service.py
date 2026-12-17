"""Exercise the application without a GUI, network, real vault or wall-clock waits."""

import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from usagedesk.account_repository import AccountRepository
from usagedesk.accounts import upsert_account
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
from usagedesk import usage_service, taskbar_layout, account_repository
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
    source.active_account.return_value = SimpleNamespace(id="first")
    service = UsageService(
        {key: source},
        {key: source} if key == "codex" else {},
        Mock(),
        {},
        Mock(),
        revision=lambda key: "a",
        uses_cursor=lambda: True,
        uniform=lambda lo, hi: lo,
    )
    assert service.restored(key, 7, True, None)
    return service, source


def test_switch_drops_late_results_and_isolates_notifications():
    s, source = create("codex")
    operation = s.begin("codex", PREFS, 0)
    assert not source.fetch.called
    old = operation()
    source.fetch.assert_called_once_with(7)
    source.switch_account.return_value = True
    source.epoch = 8
    source.active_account.return_value = SimpleNamespace(id="second")
    assert s.switch_account("codex", "second")
    assert not s.restored("codex", 7, False, ProviderError("AUTH_REQUIRED"))
    assert not s.finish("codex", 7, old, None, PREFS, 1, NOW)
    assert not s.snapshots and not s.errors
    current = s.begin("codex", PREFS, 2)()
    assert s.finish("codex", 8, current, None, PREFS, 3, NOW)
    s.notifications.check_snapshot.assert_called_once_with(
        "codex", "Codex", "second", current, None
    )
    source.tokens = None
    assert not s.remove_account("codex", "second")
    s.notifications.reset_account_states.assert_called_once_with("codex", "second")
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


@pytest.mark.parametrize("key", ["grok", "grokbot", "antigravity"])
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


def test_vault_round_trip_legacy_multi_empty_and_error():
    store = Mock()
    repo = AccountRepository("codex", store)
    raw = {"access_token": "synthetic-secret", "account_id": "a"}
    store.load.return_value = raw
    records, active = repo.load()
    assert "synthetic-secret" not in repr(records)
    repo.save(records, active)
    store.save.assert_called_once_with("codex", raw)
    new = upsert_account(records, "codex", dict(raw, account_id="b"), "other", adding=True)
    repo.save(records, new.id)
    store.load.return_value = store.save.call_args.args[1]
    assert store.load.return_value["version"] == 2
    assert repo.load() == (records, new.id)
    repo.save([], None)
    store.delete.assert_called_once_with("codex")
    store.save.side_effect = ProviderError("STORAGE_ERROR")
    with pytest.raises(ProviderError, match="STORAGE_ERROR"):
        repo.save(records, active)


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


def test_worker_resolves_current_connection_and_never_logs_cookie():
    s, source = create("grokbot")
    s.connections = {"grokbot": source}
    source.reset.return_value = 8
    op = s.connect("grokbot", 5, "cursor", "fake-cookie")
    source.connect = Mock(return_value=reading(12))
    assert op().limits[0].used_percent == 12
    source.connect.assert_called_once_with(8, "cursor", "fake-cookie")
    assert "fake-cookie" not in repr(op) + repr(s.log.mock_calls)
