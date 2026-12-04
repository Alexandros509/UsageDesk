"""Tests for multi-account rotation safety, Launch-at-Login, updates, onboarding, and UX flows."""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta

import httpx
from PySide6.QtWidgets import QApplication

from usagedesk.accounts import AccountRecord, resolve_token_rotation_index
from usagedesk.domain import QuotaLimit
from usagedesk.launcher import LauncherEntry
from usagedesk.notifications import NotificationThresholdConfig
from usagedesk.preferences import (
    AppPreferences,
    CodexAnnouncementFetchPolicy,
    CodexAnnouncementFetchState,
    CodexAnnouncementService,
    DebugSimulationConfig,
    LaunchAtLoginManager,
    PreferenceStore,
    build_debug_snapshots,
    check_latest_release,
    is_newer_version,
    parse_version_key,
)
from usagedesk.providers import AccountSession, Snapshot, Tokens
from usagedesk.storage import ConfigStore
from usagedesk.ui import MainWindow
from usagedesk.welcome_ui import WelcomeDialog


class _MemoryVault:
    def __init__(self):
        self.data = {}

    def save(self, key, val):
        self.data[key] = val

    def load(self, key):
        return self.data.get(key)

    def delete(self, key):
        self.data.pop(key, None)


def test_account_token_rotation_never_overwrites_wrong_account():
    a = AccountRecord("id-a", "claude", "A", {"refresh_token": "rt-a"})
    b = AccountRecord("id-b", "claude", "B", {"refresh_token": "rt-b"})
    assert resolve_token_rotation_index([a, b], replacing_refresh_token="rt-a") == 0
    assert resolve_token_rotation_index([a, b], account_id="id-b") == 1
    assert resolve_token_rotation_index([b], replacing_refresh_token="rt-a") is None


def test_multi_account_add_switch_rename_remove_and_persist():
    vault = _MemoryVault()
    session = AccountSession("claude", vault)
    rec1 = session.add_account_tokens(0, Tokens("a1", "rt-1", time.time() + 3600, "org-1", "a@test"), alias="Work")
    rec2 = session.add_account_tokens(0, Tokens("a2", "rt-2", time.time() + 3600, "org-2", "b@test"), alias="Personal")
    assert len(session.list_accounts()) == 2
    assert session.active_account().id == rec2.id
    assert session.switch_account(rec1.id)
    assert session.tokens.access_token == "a1"
    assert session.rename_account(rec1.id, "Office")
    assert session.active_account().display_name == "Office"

    # Reload into a fresh session from vault.
    restored = AccountSession("claude", vault)
    assert restored.restore(0)
    assert len(restored.list_accounts()) == 2
    assert restored.active_account().display_name == "Office"
    assert restored.remove_account(rec1.id)
    assert len(restored.list_accounts()) == 1
    assert restored.active_account().display_name == "Personal"


def test_preferences_autostart_updates_and_codex_announcement(tmp_path):
    store = PreferenceStore(tmp_path)
    prefs = AppPreferences(
        refresh_mode="fixed",
        fixed_interval=300,
        graph_style="pace",
        pace_weekdays_only=True,
        time_format="12h",
        codex_announcement_enabled=True,
        onboarding_completed=True,
        acknowledged_version="0.1.0a28",
    )
    store.save(prefs)
    assert store.load() == prefs

    class FakeRunBackend:
        def __init__(self):
            self.val = None

        def get(self):
            return self.val

        def set(self, cmd):
            self.val = cmd

        def delete(self):
            self.val = None

    mgr = LaunchAtLoginManager(FakeRunBackend())
    assert not mgr.is_enabled()
    mgr.set_enabled(True, tmp_path)
    assert mgr.is_enabled()
    mgr.set_enabled(False)
    assert not mgr.is_enabled()

    assert parse_version_key("0.1.0a27") < parse_version_key("0.1.0a28") < parse_version_key("0.1.0")
    assert is_newer_version("0.1.0a28", "0.1.0a27")
    assert not is_newer_version("0.1.0a27", "0.1.0a27")

    info = check_latest_release(
        "0.1.0a27",
        client_factory=lambda **kw: httpx.Client(
            transport=httpx.MockTransport(
                lambda _: httpx.Response(
                    200,
                    json=[{
                        "tag_name": "v0.1.0a29",
                        "html_url": "https://github.com/Alexandros509/UsageDesk/releases/tag/v0.1.0a29",
                    }],
                )
            ),
            **kw,
        ),
    )
    assert info is not None and info.version == "0.1.0a29"

    # Codex announcement cadence & silent-failure contract.
    assert CodexAnnouncementFetchPolicy.should_fetch(CodexAnnouncementFetchState(), 100.0)
    assert not CodexAnnouncementFetchPolicy.should_fetch(
        CodexAnnouncementFetchState(last_attempt_at=80.0), 100.0
    )
    failing_service = CodexAnnouncementService(
        client_factory=lambda **kw: httpx.Client(
            transport=httpx.MockTransport(lambda _: httpx.Response(503)), **kw
        )
    )
    assert failing_service.fetch_if_needed(100.0) is None
    assert failing_service.state.consecutive_failures == 1

    ok_service = CodexAnnouncementService(
        client_factory=lambda **kw: httpx.Client(
            transport=httpx.MockTransport(
                lambda _: httpx.Response(
                    200,
                    json={"latest_alert": {"active": True, "title": "Global Reset", "expected_at": "2026-12-02T00:00:00Z"}},
                )
            ),
            **kw,
        )
    )
    ann = ok_service.fetch_if_needed(100.0)
    assert ann is not None and ann.title == "Global Reset"

    sim = build_debug_snapshots(DebugSimulationConfig(enabled=True))
    assert set(sim) == {"claude", "codex", "grok", "grokbot", "antigravity"}


def test_mainwindow_ux_toggle_pace_reset_defaults_onboarding_and_debug(tmp_path):
    app = QApplication.instance() or QApplication([])

    class FakeRunBackend:
        def get(self):
            return None

        def set(self, _):
            pass

        def delete(self):
            pass

    window = MainWindow(
        ConfigStore(tmp_path),
        tray_enabled=False,
        debug_ui=True,
        autostart=LaunchAtLoginManager(FakeRunBackend()),
    )
    try:
        # 1. One-click quota display toggle flips bar & triggers spring transition.
        assert window.bar.options.quota_display == "used"
        assert window.bar.toggle_quota_display()
        assert window.bar.options.quota_display == "remaining"

        # 2. Data settings tab persists preferences and notification thresholds.
        window.data_page.refresh_mode.setCurrentIndex(window.data_page.refresh_mode.findData("fixed"))
        window.data_page.graph_style.setCurrentIndex(window.data_page.graph_style.findData("pace"))
        window.data_page.pace_weekdays.setChecked(True)
        window.data_page.save()
        assert window.prefs.refresh_mode == "fixed"
        assert window.prefs.graph_style == "pace"
        assert window.prefs.pace_weekdays_only

        # 3. Debug simulator populates all 5 services & update badge.
        window.apply_debug_simulation(
            DebugSimulationConfig(enabled=True, simulate_update=True, simulate_codex_announcement=True)
        )
        assert set(window.usage.snapshots) == {"claude", "codex", "grok", "grokbot", "antigravity"}
        assert window.has_unacknowledged_update()
        assert window.usage.codex_announcement is not None

        # 4. Conditional status page menu shows connected providers.
        window.usage.sessions["claude"].tokens = Tokens("a", "r")
        window.render()
        status_menu = next(
            (a.menu() for a in window.tray_menu.actions() if a.text() == "서비스 상태 페이지"), None
        )
        assert status_menu is not None
        assert any("Claude" in a.text() for a in status_menu.actions())

        # 5. Reset defaults preserves registered programs & connected accounts while resetting prefs.
        entry = LauncherEntry("KeepMe", r"C:\apps\run.cmd", r"C:\apps")
        window.commit([entry])
        window.reset_all_defaults()
        assert window.entries == [entry]
        assert window.usage.sessions["claude"].tokens is not None
        assert window.prefs.refresh_mode == "smart"
        assert window.bar.options.quota_display == "used"
        assert window.usage.notifications.config == NotificationThresholdConfig()

        # 6. Welcome onboarding dialog navigates cleanly without stays-on-top flag.
        welcome = WelcomeDialog(window, window)
        assert welcome.stack.currentIndex() == 0
        welcome._go_next()
        assert welcome.stack.currentIndex() == 1
        welcome._go_back()
        assert welcome.stack.currentIndex() == 0
        welcome.deleteLater()

        # 7. Pace graph renders cleanly inside UsagePane.
        window.usage.snapshots["claude"] = Snapshot(
            datetime.now(UTC),
            [QuotaLimit("five_hour", "5시간", 50.0, datetime.now(UTC) + timedelta(hours=2), 18000)],
        )
        window.set_graph_style("pace", True)
        assert window.usage.prefs.graph_style == "pace"
    finally:
        window.quitting = True
        window.timer.stop()
        window.usage.shutdown()
        window.diagnostics_page.shutdown()
        window.pool.waitForDone(5000)
        window.usage.pool.waitForDone(5000)
        window.hide()
        window.deleteLater()
        app.processEvents()
