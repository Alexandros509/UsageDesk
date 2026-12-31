from dataclasses import replace
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PySide6.QtWidgets import QApplication

from usagedesk.profiles import COLORS, Profiles, environment
from usagedesk.rules.reading import Snapshot


@pytest.mark.parametrize(
    "provider,key",
    [
        ("claude", "CLAUDE_CONFIG_DIR"),
        ("codex", "CODEX_HOME"),
        ("antigravity", "USERPROFILE"),
        ("grok", "GROK_HOME"),
    ],
)
def test_profile_environment(provider, key, tmp_path):
    source = {"OPENAI_API_KEY": "test", "PATH": "ok", key: "original"}
    env = environment(provider, tmp_path, source)
    assert env[key] == str(tmp_path) and source[key] == "original"
    assert "OPENAI_API_KEY" not in env and env["PATH"] == "ok"


def make_book(tmp_path):
    pane = SimpleNamespace(directory=tmp_path, changed=Mock(), snapshots={}, errors={})
    vault = Mock()
    vault.load.return_value = None
    return Profiles(pane, vault)


def test_profile_reorder_disable_and_late_delivery(tmp_path):
    b = make_book(tmp_path)
    a = b.new("codex", "Work", COLORS[2])
    b.save([a, *b.rows])
    old = b.cancel[a.uid]
    b.update(a, enabled=False)
    assert old.is_set()
    b.complete(SimpleNamespace(key=a.uid, epoch=old), Snapshot(datetime.now(UTC)), None)
    assert not b.values
    with pytest.raises(ValueError):
        b.new("codex", " work ", COLORS[0])
    b.vault.load.return_value = b.vault.save.call_args.args[1]
    assert Profiles(b.pane, b.vault).rows[0] == replace(a, enabled=False)


def test_duplicate_identity_prefers_original(tmp_path):
    b = make_book(tmp_path)
    a = b.new("codex", "Work", COLORS[2])
    b.save([a, *b.rows])
    b.pane.snapshots["codex"] = b.values[a.uid] = Snapshot(datetime.now(UTC), identity="same")
    b.deduplicate("codex")
    assert not b.values and b.policies[a.uid].halted


def test_profile_dialog(tmp_path):
    from usagedesk.profile_ui import AccountDialog
    from usagedesk.usage_ui import UsagePane

    app = QApplication.instance() or QApplication([])
    pane = UsagePane(tmp_path, autoload=False)
    pane.timer.stop()
    dialog = AccountDialog(pane)
    assert dialog.tree.topLevelItemCount() == 4
    assert len(dialog.items) == 4
    from PySide6.QtCore import QTimer

    QTimer.singleShot(30, lambda: app.activeModalWidget().reject())
    dialog.matrix()
    dialog.close()
    pane.shutdown()
    pane.deleteLater()
    app.processEvents()


def test_primary_modes(tmp_path):
    from usagedesk.domain import QuotaLimit

    b = make_book(tmp_path)
    a = b.new("codex", "Work", COLORS[1])
    b.save([*b.rows, a], {"policy_codex": "most", "gap": 5, "cooldown": 2})

    def snap(v):
        return Snapshot(datetime.now(UTC), [QuotaLimit("week", "7d", v, None, 604800)])

    b.pane.snapshots["codex"] = snap(50)
    b.values[a.uid] = snap(55)
    assert b.choose("codex", "orbit", 10).original
    b.values[a.uid] = snap(25)
    assert b.choose("codex", "orbit", 50).original
    assert b.choose("codex", "orbit", 150) == a
    b.errors[a.uid] = "LOGIN"
    assert b.choose("codex", "orbit", 160).original
    b.update(a, modes=("tray",))
    assert len(b.active("codex", "orbit")) == 1 and len(b.active("codex", "tray")) == 2


def test_history_separation_archive(tmp_path):
    from usagedesk.domain import QuotaLimit

    b = make_book(tmp_path)
    a = b.rows[0]
    for i, v in enumerate([10, 30, None, 1]):
        now = datetime.fromtimestamp(100 + i, UTC)
        b.observe(a, Snapshot(now, [QuotaLimit("w", "7d", v, None, 604800)]))
    h = b.history
    (key,) = h.keys()
    assert h.read(key) == [(103, 1, None)]
    h.detach(a.uid)
    (archived,) = h.keys(True)
    assert not h.keys() and len(h.read(archived, 7)) == 3
    h.detach(archived[0], True)
    assert not h.keys(True)


def test_forecast_with_partial_history():
    from usagedesk.history import pace, projection

    rows = [(0, 20, 14400), (3600, 50, 14400)]
    assert pace(rows, 60) == 30 and pace(rows, 10) is None
    assert projection(rows, 30) == (50 / 3, 0, 9600)
    assert projection(rows, None) == (50 / 3, None, None)
    assert projection([(1, 10, None)], 2) == (None, None, None)


def test_dashboard(tmp_path):
    from PySide6.QtWidgets import QWidget

    from usagedesk.analytics import Analysis
    from usagedesk.domain import QuotaLimit

    app = QApplication.instance() or QApplication([])
    pane = QWidget()
    b = pane.profiles = make_book(tmp_path)
    b.observe(b.rows[0], Snapshot(datetime.now(UTC), [QuotaLimit("w", "7d", 10, None, 604800)]))
    d = Analysis(pane)
    d.show()
    app.processEvents()
    assert d.table.topLevelItemCount() == 1 and "90.00%" in d.stats.text()
    d.period.setCurrentIndex(1)
    d.slider.setValue(15)
    assert d.compare.topLevelItemCount() == 5 and "1.5" in d.factor.text()
    assert not d.grab().isNull()
    d.close()


def test_hourly_prediction_walk_forward():
    from usagedesk.history import personal

    rows = [(i * 3600, i * 0.5, None) for i in range(121)]
    assert personal(rows[:24]) == (None, None, 0)
    p, mae, n = personal(rows)
    assert p == 0.5 and mae == 0 and n > 0


def test_alert_once_per_reset(tmp_path):
    from usagedesk.domain import QuotaLimit

    b = make_book(tmp_path)
    owner = Mock()
    b.pane.window = lambda: owner
    b.settings["warn"] = True
    now = datetime.now(UTC).timestamp()
    reset = datetime.fromtimestamp(now + 7200, UTC)
    for seconds, value in [(-3600, 20), (-10, 80), (0, 85)]:
        b.observe(
            b.rows[0],
            Snapshot(
                datetime.fromtimestamp(now + seconds, UTC),
                [QuotaLimit("w", "7d", value, reset, 604800)],
            ),
        )
    owner.show_tray_notification.assert_called_once()


def test_identity_switch_separates_history(tmp_path):
    from usagedesk.domain import QuotaLimit

    b = make_book(tmp_path)
    for id_ in ["one", "two"]:
        b.observe(b.rows[0], Snapshot(datetime.now(UTC), [QuotaLimit("w", "7d", 30)], identity=id_))
    assert len(b.history.keys(True)) == 2
    assert len(b.history.keys()) == 1


def test_split_and_extra_only_modes(tmp_path):
    from usagedesk.quota_view import service_pairs

    book = make_book(tmp_path)
    extra = book.new("codex", "Work", COLORS[0])
    book.save([*book.rows, extra], {"split": True})
    options = SimpleNamespace(mask=lambda *_: None, hide_unselected=False)
    initial = service_pairs({}, {}, {})
    assert len(book.slots("taskbar", options, initial)) == 5
    assert len(book.slots("orbit", options, initial)) == 5
    book.update(next(a for a in book.rows if a.uid == "codex"), enabled=False)
    assert book.slots("orbit", options, initial)["codex"].label == "Codex"
    assert len(book.ribbons("tray", options, lambda *_: [], [])) == 1


def test_account_advice_uses_lower_limit(tmp_path):
    from usagedesk.domain import QuotaLimit

    b = make_book(tmp_path)
    a = b.new("codex", "Work", COLORS[0])
    b.save([*b.rows, a])
    b.pane.snapshots["codex"] = Snapshot(
        datetime.now(UTC),
        [QuotaLimit("a", "5h", 5, None, 18000), QuotaLimit("b", "7d", 85, None, 604800)],
    )
    b.values[a.uid] = Snapshot(datetime.now(UTC), [QuotaLimit("b", "7d", 40, None, 604800)])
    assert b.suggested("codex", "codex") == ("Work", 60)
    b.errors[a.uid] = "LOGIN"
    assert b.suggested("codex", "codex") is None
