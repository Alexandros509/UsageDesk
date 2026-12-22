import time
from dataclasses import replace
from datetime import UTC, datetime

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from usagedesk.domain import QuotaLimit
from usagedesk.ports import ProviderError
from usagedesk.rules.reading import Snapshot
from usagedesk.usage_ui import UsagePane


@pytest.mark.parametrize("provider", ["claude", "codex", "antigravity"])
@pytest.mark.parametrize("index,method,arguments", [
    (0, "login", ()), (1, "refresh", (True,)), (2, "disconnect", ()),
])
def test_account_buttons_dispatch_provider_key(tmp_path, monkeypatch, provider, index, method,
                                              arguments):
    app = QApplication.instance() or QApplication([])
    pane = UsagePane(tmp_path, autoload=False)
    calls = []
    monkeypatch.setattr(pane, method, lambda *args: calls.append(args))
    try:
        button = pane.cards[provider][2][index]
        button.setEnabled(True)
        QTest.mouseClick(button, Qt.LeftButton)
        assert calls == [(provider, *arguments)]
    finally:
        pane.shutdown()
        pane.pool.waitForDone()
        pane.deleteLater()
        app.processEvents()


def pump(app, pane):
    end = time.monotonic() + 3
    while pane.tasks and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)
    assert not pane.tasks


def test_live_controller_shows_snapshot_preserves_stale_and_logout(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    pane = UsagePane(tmp_path, autoload=False)
    session = pane.sessions["claude"]
    session.tokens = True
    pane.policies["claude"].reconnect()
    snapshot = Snapshot(datetime.now(UTC), [QuotaLimit("short", "5시간", 42.5)])
    monkeypatch.setattr(session, "fetch", lambda _: snapshot)
    try:
        pane.refresh("claude", True)
        pump(app, pane)
        assert pane.snapshots["claude"] == snapshot
        assert "마지막 Claude Code 응답" in pane.cards["claude"][0].text()
        assert "42.5%" in pane.cards["claude"][1].itemAt(0).widget().text()

        def fail(_):
            raise ProviderError("RATE_LIMITED", 3600)

        monkeypatch.setattr(session, "fetch", fail)
        pane.policies["claude"].last_start -= 11
        pane.refresh("claude", True)
        pump(app, pane)
        assert pane.snapshots["claude"] == snapshot
        assert "이전 데이터" in pane.cards["claude"][0].text()
        assert not pane.cards["claude"][2][1].isEnabled()
        assert not pane.cards["claude"][2][0].isEnabled()
        pane.disconnect("claude")
        assert "claude" not in pane.snapshots
        assert pane.sessions["claude"].tokens is None
        assert pane.cards["claude"][1].itemAt(0).widget().text() == "—"
    finally:
        pane.shutdown()
        pane.pool.waitForDone()
        pane.deleteLater()
        app.processEvents()


def test_card_updates_weekly_exhaustion_reset_and_disconnect(tmp_path, monkeypatch):
    from datetime import timedelta
    from unittest.mock import Mock

    from PySide6.QtWidgets import QProgressBar

    app = QApplication.instance() or QApplication([])
    pane = UsagePane(tmp_path, autoload=False)
    pane.timer.stop()
    clock = Mock()
    now = datetime.now(UTC)
    clock.now.return_value = now
    monkeypatch.setattr('usagedesk.usage_ui.datetime', clock)
    snap = Snapshot(now, [QuotaLimit('five_hour', '5h', 23, now+timedelta(minutes=61), 18000),
                          QuotaLimit('seven_day', '7d', 100, None, 604800)])
    pane.snapshots['claude'] = snap
    layout = pane.cards['claude'][1]

    def row(i):
        return layout.itemAt(i).widget()

    try:
        pane.render()
        assert isinstance(row(1), QProgressBar) and row(1).value() == 100
        assert '주간 한도 소진' in row(0).text()
        assert '1시간 1분' in row(2).text()
        clock.now.return_value += timedelta(seconds=1)
        pane.render()
        assert '1시간 0분' in row(2).text()
        snap.limits[1] = replace(snap.limits[1], used_percent=99)
        snap.notes.append('note')
        pane.render()
        assert row(1).value() == 23 and row(layout.count()-1).text() == 'note'
        monkeypatch.setattr(pane, '_quota_display_mode', lambda: 'remaining')
        clock.now.return_value = now + timedelta(minutes=61)
        pane.render()
        assert row(1).value() == 77 and '초기화 확인 대기' in row(2).text()
        pane.snapshots.clear()
        pane.render()
        assert layout.count() == 1 and row(0).text() == '—'
    finally:
        pane.shutdown()
        pane.pool.waitForDone()
        pane.deleteLater()
        app.processEvents()
