"""Compact surfaces preserve quota pools, settings, and native-window lifecycle."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton

from usagedesk.bar import DisplayDialog, DisplayOptions, DisplayStore
from usagedesk.domain import QuotaLimit
from usagedesk.providers import Snapshot
from usagedesk.quota_view import pair_quotas, pair_tooltip, value
from usagedesk.storage import ConfigStore
from usagedesk.ui import MainWindow


def quota(key, used, period, label=None):
    return QuotaLimit(key, label or key, used, datetime.now(UTC) + timedelta(hours=2), period)


def test_only_account_weekly_quota_is_paired_and_model_limits_are_retained():
    limits = [quota('five_hour', 28, 18000), quota('seven_day', 54, 604800),
              quota('seven_day_opus', 64, 604800)]
    snapshot = Snapshot(datetime.now(UTC), limits)
    pair, = pair_quotas('claude', snapshot, limits)
    assert pair.five is limits[0] and pair.week is limits[1]
    assert pair.extras == (limits[2],)


def test_antigravity_groups_are_independent_and_weekly_exhaustion_stays_in_its_pool():
    limits = [quota('agy/f5', 0, 18000, 'Gemini · 5h'),
              quota('agy/f7', 100, 604800, 'Gemini · 7d'),
              quota('agy/p5', 44, 18000, 'Claude/GPT · 5h'),
              quota('agy/p7', 65, 604800, 'Claude/GPT · 7d')]
    snapshot = Snapshot(datetime.now(UTC), limits,
                        quota_groups={q.key: 'gemini' if '/f' in q.key else 'partner' for q in limits})
    first, second = pair_quotas('antigravity', snapshot, limits)
    options = DisplayOptions(quota_display='remaining')
    assert first.key != second.key and first.label.endswith('Gemini')
    assert value(first, first.five, options) == 0
    assert value(second, second.five, options) == 56


def test_missing_and_unknown_periods_remain_unknown():
    weekly = quota('account', 0, 604800)
    snapshot = Snapshot(datetime.now(UTC), [weekly])
    pair, = pair_quotas('grok', snapshot, snapshot.limits)
    assert pair.five is None and value(pair, pair.five, DisplayOptions()) is None
    assert value(pair, weekly, DisplayOptions()) == 0
    assert '5h · 한도 미제공' in pair_tooltip(pair, DisplayOptions())
    unknown = quota('five_hour', None, 18000)
    other, = pair_quotas('codex', Snapshot(datetime.now(UTC), [unknown]), [unknown])
    assert other.five is not None and value(other, unknown, DisplayOptions()) is None


@pytest.fixture
def window(tmp_path):
    app = QApplication.instance() or QApplication([])
    widget = MainWindow(ConfigStore(tmp_path), tray_enabled=False)
    widget.timer.stop()
    widget.usage.timer.stop()
    widget.usage.pool.waitForDone()
    widget.tray_available = True
    for provider in ('claude', 'codex'):
        widget.usage.snapshots[provider] = Snapshot(datetime.now(UTC), [
            quota('five_hour', 28, 18000), quota('seven_day', 54, 604800)])
    widget.bar.refresh()
    yield widget, app
    widget.quitting = True
    widget.bar.compact.shutdown()
    widget.bar.dock.remove()
    widget.hotkeys.close()
    widget.usage.shutdown()
    widget.usage.pool.waitForDone()
    widget.pool.waitForDone()
    widget.hide()
    widget.deleteLater()
    app.processEvents()


def test_new_fields_roundtrip_and_old_settings_still_open(tmp_path):
    store = DisplayStore(tmp_path)
    assert store.load().surface_mode == 'classic'
    options = DisplayOptions(surface_mode='capsule', focus_key='codex:account', resume_surface='orbit')
    store.save(options)
    assert DisplayStore(tmp_path).load() == options
    store.settings.setValue('surface_mode', 'corrupt-mode')
    assert store.load().surface_mode == 'classic'


def test_display_editor_exposes_all_modes_and_preserves_previous_placement(window):
    widget, app = window
    dialog = DisplayDialog(None, DisplayOptions(placement='bottom'), widget.usage.snapshots)
    try:
        for mode in ('classic', 'capsule', 'tray', 'taskbar', 'orbit'):
            dialog.surface_mode.setCurrentIndex(dialog.surface_mode.findData(mode))
            result = dialog.value()
            assert result.surface_mode == mode and result.placement == 'bottom'
            assert result.tray_mode == (mode == 'tray')
        dialog.slots[0].setCurrentIndex(1)
        assert dialog.value().orbit_order == ('codex', 'claude', 'antigravity', 'grokbot')
        dialog.taskbar_enabled.setChecked(True)
        assert dialog.value().taskbar_enabled
    finally:
        dialog.deleteLater()
        app.processEvents()


@pytest.mark.parametrize("appearance", ["light", "dark"])
def test_bar_and_capsule_paint_service_names_with_orbit_palette(window, monkeypatch, appearance):
    from PySide6.QtGui import QPainter

    from usagedesk.quota_paint import label_color

    widget, app = window
    bar = widget.bar
    assert bar.apply_options(replace(bar.options, enabled_modes=("classic", "capsule"),
                                     appearance=appearance, provider_names=True))
    app.processEvents()
    chip = bar.compact.ribbon.chips[0]
    drawn = []
    draw = QPainter.drawText

    def record(painter, *args):
        drawn.append((args[-1], painter.pen().color()))
        return draw(painter, *args)

    monkeypatch.setattr(QPainter, "drawText", record)
    expected = label_color(chip.pair.provider, bar.options, light=appearance == "light")
    for surface in (bar, chip):
        drawn.clear()
        surface.grab()
        assert (chip.pair.label, expected) in drawn


def test_capsule_collapses_and_restores_without_reserving_the_entire_screen(window):
    widget, app = window
    bar = widget.bar
    assert bar.apply_options(replace(bar.options, surface_mode='capsule', placement='bottom'))
    app.processEvents()
    ribbon = bar.compact.ribbon
    assert ribbon.isVisible() and not bar.isVisible() and not bar.dock.registered
    pixels = ribbon.grab().toImage()
    assert pixels.pixelColor(0, 0).alpha() == 0
    assert pixels.pixelColor(pixels.width() // 2, 5).alpha() > 200
    assert ribbon.width() < bar.target_screen().availableGeometry().width()
    bar.tray_only()
    assert not ribbon.isVisible() and bar.store.load().surface_mode == 'tray'
    assert not widget.tray.icon().isNull()
    bar.restore_bar()
    assert bar.options.surface_mode == 'capsule' and ribbon.isVisible()


def test_capsule_focus_cycles_and_is_saved(window):
    widget, app = window
    bar = widget.bar
    assert bar.apply_options(replace(bar.options, surface_mode='capsule'))
    app.processEvents()
    assert 180 <= bar.compact.ribbon.width() < 430
    before = bar.compact.focused_pair().key
    next_button = next(button for button in bar.compact.ribbon.findChildren(QPushButton)
                       if button.accessibleName() == '다음 서비스')
    QTest.mouseClick(next_button, Qt.LeftButton)
    assert bar.compact.focused_pair().key != before
    assert bar.store.load().focus_key == bar.compact.focused_pair().key


def test_popup_details_and_native_windows_reuse_existing_snapshots(window):
    widget, app = window
    bar = widget.bar
    assert bar.apply_options(replace(bar.options, surface_mode='tray', tray_mode=True,
                                     appearance='dark'))
    bar.compact.show_popup('claude:account')
    app.processEvents()
    assert bar.compact.popup.key == 'claude:account'
    assert bar.compact.popup.isVisible()
    popup_image = bar.compact.popup.grab().toImage()
    assert popup_image.pixelColor(0, 0).alpha() == 0
    background = popup_image.pixelColor(20, 10)
    assert background.alpha() > 200
    # Translucent backgrounds blend with the viewport, but must keep dark contrast.
    assert background.lightness() < 90
    bar.compact.popup.hide()
    assert bar.apply_options(replace(bar.options, surface_mode='taskbar', tray_mode=False))
    app.processEvents()
    assert set(bar.compact.windows) == {'claude', 'codex'}
    for window in bar.compact.windows.values():
        assert window.isMinimized() and not window.windowIcon().isNull()
        window.close()
        assert window.isMinimized()
    assert bar.apply_options(replace(bar.options, surface_mode='capsule'))
    assert not bar.compact.windows


def test_taskbar_identity_failure_is_reported_and_never_leaves_partial_windows(window, monkeypatch):
    import usagedesk.compact as compact
    widget, app = window
    def fail(*args, **kwargs):
        raise OSError('synthetic shell failure')
    monkeypatch.setattr(compact, 'ServiceWindow', fail)
    widget.bar.apply_options(replace(widget.bar.options, surface_mode='taskbar'))
    app.processEvents()
    assert widget.bar.compact.taskbar_error and not widget.bar.compact.windows
    assert '작업 표시줄 버튼을 만들 수 없습니다' in widget.tray.toolTip()
    widget.bar.compact.last_signature = None
    widget.bar.compact.refresh()
    assert '작업 표시줄 버튼을 만들 수 없습니다' in widget.tray.toolTip()


def test_saved_tray_mode_keeps_a_visible_recovery_window_when_tray_is_unavailable(window):
    widget, app = window
    widget.tray_available = False
    widget.bar.options = replace(widget.bar.options, surface_mode='tray', tray_mode=True)
    widget.hide()
    widget.bar.show_bar()
    app.processEvents()
    assert widget.isVisible() and widget.tabs.currentIndex() == 0


def test_upper_fan_is_compact_and_flips_at_top():
    from PySide6.QtCore import QRect

    from usagedesk.orbit import placement

    area = QRect(0, 0, 1280, 800)
    for mode, y, direction in [('auto', 340, -1), ('fan', 340, -1), ('fan', 0, 1)]:
        anchor = QRect(600, y, 60, 60)
        items, scroll = placement(anchor, area, 4, mode, ())
        assert scroll is None
        offsets = [item.center() - anchor.center() for item in items]
        assert sorted((p.x(), p.y()) for p in offsets) == [
            (-64, 0), (-32, direction*55), (32, direction*55), (64, 0)]


def test_orbit_placement():
    from PySide6.QtCore import QRect

    from usagedesk.orbit import placement
    area = QRect(-1500, -300, 1440, 900)
    for x in (-1500, -800, -120):
        for y in (-300, 100, 540):
            anchor = QRect(x, y, 60, 60)
            for mode in ('auto', 'fan', 'horizontal', 'vertical'):
                for numbers in (('horizontal', 'vertical'), ('fan',)):
                    rects, scroll = placement(anchor, area, 4, mode, numbers)
                    assert not scroll and len(rects) == 4
                    for i, rect in enumerate(rects):
                        assert area.contains(rect) and not rect.intersects(anchor)
                        assert not any(rect.intersects(other) for other in rects[:i])


def test_taskbar_values_share_right_edges(window, monkeypatch):
    from PySide6.QtGui import QImage, QPainter

    from usagedesk import taskstrip, thumbnail

    widget, _ = window
    bar = widget.bar
    bar.compact.refresh()
    pair = bar.compact.services["claude"]
    draw = QPainter.drawText
    edges = {}

    def record(painter, *args):
        if len(args) == 3 and isinstance(args[0], int):
            x, _, text = args
            edges[text] = x + painter.fontMetrics().horizontalAdvance(text)
        return draw(painter, *args)

    monkeypatch.setattr(QPainter, "drawText", record)
    for module, right in ((taskstrip, 86), (thumbnail, 184)):
        edges.clear()
        monkeypatch.setattr(module, "brief", lambda p, q, o: "9%" if q is pair.five else "100%")
        monkeypatch.setattr(module, "reset_countdown", lambda q: "1d" if q is pair.five else "12hr 59min")
        if module is thumbnail:
            image = thumbnail.preview(pair, bar.compact)
        else:
            image = QImage(taskstrip.usage_width(pair), 108, QImage.Format_ARGB32)
            with QPainter(image) as painter:
                taskstrip.paint_usage(painter, pair, bar)
        assert edges["9%"] == edges["100%"] == right
        assert edges["1d"] == edges["12hr 59min"] == image.width() - 14


def test_expanded_quota_columns_align_values_above_countdowns(window, monkeypatch):
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QPainter

    from usagedesk.compact import QuotaChip

    widget, _ = window
    controller = widget.bar.compact
    controller.refresh()
    chip = QuotaChip(controller, controller.services["claude"], expanded=True, parent=widget)
    chip.resize(278, 68)
    draw = QPainter.drawText
    edges = []

    def record(painter, *args):
        if len(args) == 3 and isinstance(args[0], QRect) and args[1] & Qt.AlignRight:
            edges.append(args[0].right())
        return draw(painter, *args)

    monkeypatch.setattr(QPainter, "drawText", record)
    chip.grab()
    assert len(edges) == 4
    assert edges[0] == edges[1] < edges[2] == edges[3]


def test_taskbar_preview_width_tracks_reset_text(window, monkeypatch):
    from usagedesk import quota_paint, taskstrip, thumbnail

    widget, _ = window
    controller = widget.bar.compact
    pair, = pair_quotas('claude', widget.usage.snapshots['claude'],
                        [quota('five_hour', 28, 18000), quota('seven_day', 54, 604800)])
    for module in (quota_paint, taskstrip, thumbnail):
        monkeypatch.setattr(module, 'reset_countdown', lambda q: '1d')
    assert taskstrip.usage_width(pair) == 190
    assert thumbnail.preview(pair, controller).width() == 280
    for module in (quota_paint, taskstrip, thumbnail):
        monkeypatch.setattr(module, 'reset_countdown', lambda q: 'Time unavailable')
    assert taskstrip.usage_width(pair) > 190
    assert thumbnail.preview(pair, controller).width() > 280


def test_orbit_and_taskbar(window):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    from usagedesk.orbit import Item
    from usagedesk.thumbnail import preview
    widget, app = window
    bar = widget.bar
    options = replace(bar.options, surface_mode='orbit', taskbar_enabled=True,
                      taskbar_services=('codex', 'grokbot'), orbit_numbers=())
    assert bar.apply_options(options)
    app.processEvents()
    assert bar.store.load() == options
    surface = bar.compact
    orbit = surface.orbit
    assert orbit.isVisible() and set(surface.windows) == {'codex', 'grokbot'}
    assert orbit.grab().toImage().pixelColor(0, 0).alpha() == 0
    assert not preview(surface.services['codex'], surface).isNull()
    orbit.zone = 'all'
    orbit.show_preview()
    assert len(orbit.preview.rows) == 4
    orbit.zone = 'grokbot'
    orbit.show_preview()
    assert len(orbit.preview.rows) == 1 and 'Cursor' in orbit.preview.rows[0].status
    QTest.mouseClick(orbit, Qt.LeftButton)
    app.processEvents()
    assert len(orbit.expansion.findChildren(Item)) == 4
    QTest.keyClick(orbit.expansion, Qt.Key_Escape)
    assert orbit.expansion is None
    QTest.mouseClick(orbit, Qt.LeftButton)
    QTest.mouseClick(orbit.expansion.findChildren(Item)[0], Qt.LeftButton)
    assert surface.popup.key == 'service:claude'
    bar.tray_only()
    assert not orbit.isVisible() and not surface.windows
    bar.restore_bar()
    assert orbit.isVisible() and surface.windows
    assert bar.apply_options(replace(options, surface_mode='classic'))
    assert not orbit.isVisible() and surface.windows


@pytest.mark.parametrize("modes", [("orbit", "tray"), ("orbit", "classic", "tray", "taskbar")])
def test_orbit_survives_settings_close_and_minimize(window, modes):
    widget, app = window
    widget.show()
    bar = widget.bar
    assert bar.apply_options(replace(bar.options, enabled_modes=modes, taskbar_style="dock",
                                     taskbar_services=("claude",)))
    app.processEvents()
    orbit = bar.compact.orbit
    assert orbit.parentWidget() is None
    orbit.move(app.primaryScreen().availableGeometry().center())
    before = orbit.pos()
    for action in (widget.showMinimized, widget.showNormal, widget.close):
        action()
        app.processEvents()
        assert orbit.isVisible() and orbit.pos() == before
        if QApplication.platformName() == "windows":
            import win32gui

            assert win32gui.IsWindowVisible(int(orbit.winId()))
    assert not widget.isVisible()
    QTest.mouseClick(orbit, Qt.LeftButton)
    assert orbit.expansion.isVisible()
    bar.compact.shutdown()
    assert not orbit.isVisible()


def test_service_name_colors_follow_orbit_on_dark_and_keep_contrast_on_light():
    from usagedesk.quota_paint import SERVICE_COLORS, label_color

    for provider, color in SERVICE_COLORS.items():
        assert label_color(provider, DisplayOptions()).name() == color
        assert label_color(provider, DisplayOptions(), light=True).lightness() < 128
        assert label_color(provider, DisplayOptions(theme="mono")).name() == "#f3f5f8"


def test_orbit_cursor_only(window):
    from usagedesk.quota_view import service_pairs
    widget, _ = window
    pane = widget.usage
    pane.snapshots['grok'] = pane.snapshots['claude']
    assert service_pairs(pane.snapshots, pane.errors, {})['grokbot'].week is None
    pane.snapshots['grokbot'] = pane.snapshots['codex']
    grok = service_pairs(pane.snapshots, pane.errors, {})['grokbot']
    assert grok.label == 'Grok' and not grok.five and grok.week
    pane.errors['grokbot'] = 'AUTH_REQUIRED'
    assert not service_pairs(pane.snapshots, pane.errors, {})['grokbot'].week


def test_strip_geometry_and_overflow():
    from PySide6.QtCore import QRect

    from usagedesk.taskstrip import Shell, layout
    screen = QRect(0, 0, 1600, 900)
    shell = Shell(QRect(0, 852, 1600, 48), 1400, 900)
    o = DisplayOptions(taskbar_style='dock')
    target = layout(screen, shell, 4, o)
    assert target.right()+1 == 1400-8 and target.width() == 138 and target.height() == 30
    assert shell.bar.contains(target)
    crowded = replace(shell, occupied=1280)
    assert layout(screen, crowded, 4, o).bottom() < shell.bar.top()
    small = layout(screen, crowded, 4, replace(o, dock_shrink=True))
    assert shell.bar.contains(small) and small.left() >= crowded.occupied
    raised = layout(screen, replace(shell, occupied=shell.tray), 4, replace(o, dock_shrink=True))
    assert raised.height() == o.dock_size and raised.bottom() < shell.bar.top()
    assert layout(screen, replace(shell, hidden=True), 4, o) is None
    assert layout(screen, replace(shell, fullscreen=True), 4, o) is None
    assert layout(screen, shell, 0, o) is None


def test_strip_storage_and_fallback(tmp_path):
    store = DisplayStore(tmp_path)
    o = DisplayOptions(taskbar_style='dock', dock_size=34, dock_gap=10, dock_margin=0,
                       dock_hide=False, dock_fullscreen=False, dock_shrink=True)
    store.save(o)
    assert DisplayStore(tmp_path).load() == o
    store.settings.setValue('taskbar_style', '?')
    store.settings.setValue('dock_margin', '-1')
    store.settings.setValue('dock_size', '5000')
    assert store.load() == replace(o, taskbar_style='native', dock_size=30, dock_margin=8)


def test_strip_recovers_after_shell_probe_error(window):
    widget, app = window
    bar = widget.bar
    assert bar.apply_options(replace(bar.options, taskbar_enabled=True, taskbar_style="dock",
                                     taskbar_services=("codex",)))
    app.processEvents()
    strip = bar.compact.strip

    def unavailable(screen):
        raise OSError("Explorer restarting")

    strip.probe = unavailable
    strip.place()
    assert strip.failed and strip.raised and strip.isVisible()
    strip.probe = lambda screen: None
    strip.place()
    assert not strip.failed and strip.isVisible()


def test_strip_switch_and_popup(window):
    widget, app = window
    bar = widget.bar
    options = replace(bar.options, surface_mode='orbit', taskbar_enabled=True,
                      taskbar_style='dock', taskbar_services=('codex', 'claude'))
    assert bar.apply_options(options)
    app.processEvents()
    c = bar.compact
    strip = c.strip
    assert set(strip.buttons) == {'claude', 'codex'} and not c.windows
    assert '5h' in strip.buttons['codex'].toolTip()
    strip.buttons['codex'].click()
    assert c.popup.key == 'service:codex'
    c.popup.hide()
    assert bar.apply_options(replace(options, taskbar_style='native'))
    assert c.strip is None and set(c.windows) == {'claude', 'codex'}
    assert not strip.timer.isActive()


def test_strip_survives_minimizing_settings_and_closes_with_controller(window):
    widget, app = window
    bar = widget.bar
    widget.show()
    assert bar.apply_options(replace(bar.options, enabled_modes=("taskbar",),
                                     taskbar_style="dock", taskbar_services=("codex",),
                                     dock_hide=False, dock_fullscreen=False))
    strip = bar.compact.strip
    widget.showMinimized()
    app.processEvents()
    assert strip.parentWidget() is None and strip.isVisible()
    if QApplication.platformName() == "windows":
        import win32gui

        assert win32gui.IsWindowVisible(int(strip.winId()))
    bar.compact.shutdown()
    assert not strip.timer.isActive() and not strip.isVisible()


def test_strip_activation_checks_once_and_cancels_on_hide(window, monkeypatch):
    from usagedesk import taskstrip

    widget, app = window
    calls = []
    monkeypatch.setattr(taskstrip, "restore_if_covered", calls.append)
    bar = widget.bar
    assert bar.apply_options(replace(bar.options, enabled_modes=("taskbar",),
                                     taskbar_style="dock", taskbar_services=("codex",),
                                     dock_hide=False, dock_fullscreen=False))
    strip = bar.compact.strip
    app.processEvents()
    calls.clear()
    strip.timer.stop()
    strip.raised = False
    strip.activation.start()
    strip.activation.start()
    app.processEvents()
    assert calls == [int(strip.winId())]
    strip.raised = True
    strip.check_coverage()
    strip.raised = False
    if strip.stop_watching:
        strip.stop_watching()
    strip.stop_watching = lambda: calls.append("unhook")
    strip.activation.start()
    strip.hide()
    app.processEvents()
    assert calls == [int(strip.winId()), "unhook"]
    assert not strip.activation.isActive() and strip.stop_watching is None


def test_strip_reclaims_z_order_only_from_explorer(monkeypatch):
    import win32con
    import win32gui

    from usagedesk.windows_shell import restore_if_covered

    moves = []
    monkeypatch.setattr(win32gui, "GetWindowRect", lambda _: (100, 200, 300, 240))
    monkeypatch.setattr(win32gui, "GetAncestor", lambda h, _: h)
    monkeypatch.setattr(win32gui, "FindWindow", lambda *_: 22)
    monkeypatch.setattr(win32gui, "SetWindowPos", lambda *args: moves.append(args))
    for hit in (11, 33, 22):
        monkeypatch.setattr(win32gui, "WindowFromPoint", lambda _, h=hit: h)
        restore_if_covered(11)
    assert moves == [(11, win32con.HWND_TOPMOST, 0, 0, 0, 0,
                      win32con.SWP_NOSIZE | win32con.SWP_NOMOVE | win32con.SWP_NOACTIVATE)]


def test_strip_hover_and_dismiss(window):
    from PySide6.QtCore import QEvent, QPointF
    from PySide6.QtGui import QEnterEvent
    from PySide6.QtTest import QSignalSpy

    widget, app = window
    bar = widget.bar
    assert bar.apply_options(replace(bar.options, surface_mode='taskbar',
                                     taskbar_style='dock', taskbar_services=('codex', 'claude')))
    app.processEvents()
    strip = bar.compact.strip
    # Keep a synthetic pointer over one stationary strip, independent of shell polling.
    strip.timer.stop()
    assert strip.delay.interval() == 220
    for key in ('claude', 'codex'):
        button = strip.buttons[key]
        app.sendEvent(button, QEnterEvent(QPointF(), QPointF(), QPointF()))
        assert strip.delay.isActive()
        fired = QSignalSpy(strip.delay.timeout)
        assert fired.wait(2000)
        assert strip.tip.isVisible()
        assert not strip.delay.isActive()
        assert strip.tip.accessibleName() == button.toolTip()
        assert '5h' in strip.tip.accessibleName() and '7d' in strip.tip.accessibleName()
        assert strip.tip.grab().toImage().pixelColor(6, 20).alpha() == 255
        assert not strip.geometry().intersects(strip.tip.geometry())
        app.sendEvent(button, QEvent(QEvent.Leave))
        assert not strip.tip.isVisible() and strip.hovered is None
    app.sendEvent(button, QEnterEvent(QPointF(), QPointF(), QPointF()))
    strip.hide()
    assert not strip.delay.isActive() and not strip.tip.isVisible()


def test_live_preview_does_not_change_active_surface(window):
    widget, app = window
    widget.open_settings(4)
    app.processEvents()
    editor = widget.display_editor
    original = widget.bar.options
    for mode in ('capsule', 'tray', 'classic', 'orbit', 'taskbar'):
        editor.surface_mode.setCurrentIndex(editor.surface_mode.findData(mode))
        app.processEvents()
        assert editor.preview.image.pixmap().width() > 100
        assert editor.preview.bar.options.surface_mode == mode
        assert widget.bar.options == original and not widget.bar.compact.windows
    editor.tabs.setCurrentIndex(1)
    center = editor.preview.image.pixmap().toImage()
    editor.preview.position.setCurrentIndex(8)
    assert editor.preview.image.pixmap().toImage() != center
    editor.tabs.setCurrentIndex(3)
    editor.taskbar_style.setCurrentIndex(1)
    first = editor.preview.image.pixmap().toImage()
    editor.dock_gap.setCurrentIndex(0)
    assert first != editor.preview.image.pixmap().toImage()


def test_search_navigation_and_draft_filter(window):
    widget, app = window
    widget.show()
    app.processEvents()
    search = widget.search
    search.query.setText('트레이 왼쪽 밀착')
    assert search.targets
    search.first()
    editor = widget.display_editor
    assert widget.tabs.currentIndex() == 4 and editor.tabs.currentIndex() == 3
    editor.taskbar_style.setCurrentIndex(1)
    widget.tabs.setCurrentIndex(2)
    search.changed.setChecked(True)
    assert any(t[2] is editor.taskbar_style for t in search.targets)
    search.first()
    assert widget.display_editor is editor
    editor.validate()
    search.changed.setChecked(True)
    assert not search.targets


def test_studio_sidebar_all_pages_and_scenarios(window):
    widget, app = window
    widget.show()
    widget.resize(1000, 800)
    before = widget.bar.options
    assert len(widget.pages) == 14
    assert "mini" not in widget.display_editor.mode_checks
    assert widget.display_editor.surface_mode.findData("mini") == -1
    for i, (_, label) in widget.pages.items():
        widget._nav_sections[i].setChecked(True)
        widget._nav_buttons[i].click()
        app.processEvents()
        assert widget._page_title.text() == label and widget._nav_buttons[i].isChecked()
        assert widget.bar.options == before
        if i in (4, 8, 9, 10, 11, 12, 13):
            assert widget.display_editor.preview.isVisible()
        if i == 14:
            assert widget.data_page.graph_style.isVisible()
            assert not widget.data_page.refresh_mode.isVisible()
    widget.navigate(11)
    app.processEvents()
    editor = widget.display_editor
    assert editor.styles[0].height() >= 90
    editor.styles[1].click()
    editor.enable_strip.click()
    editor.task_auto.setChecked(False)
    editor.task_toggles['claude'].setChecked(True)
    assert editor.value().taskbar_style == 'dock'
    assert editor.value().taskbar_enabled and 'claude' in editor.value().taskbar_services
    preview = editor.preview
    assert preview.hits
    point = preview.hits['claude'].center().toPoint()
    QTest.mouseClick(preview.image, Qt.LeftButton, pos=point)
    assert preview.pinned and preview.peek == 'claude'
    preview.set_scene(3)
    assert not preview.hits
    preview.set_scene(0)
    assert preview.hits
    widget.navigate(12)
    assert editor.task_checks['claude'].isChecked()
    assert widget.bar.options == before


@pytest.mark.parametrize('style', ['native', 'dock'])
def test_taskbar_default_button_preserves_style(window, style):
    widget, app = window
    widget.show()
    widget.navigate(11)
    editor = widget.display_editor
    editor.styles[int(style == 'dock')].click()
    editor.task_auto.setChecked(False)
    editor.task_checks['claude'].setChecked(True)
    app.processEvents()
    assert not editor.default_choice.isVisible()
    widget.navigate(12)
    assert editor.default_choice.isVisible()
    editor.default_choice.setCurrentIndex(editor.default_choice.findData('taskbar'))
    assert editor.enable_strip.isChecked()
    assert editor.value().surface_mode == 'taskbar'
    assert editor.value().taskbar_style == style
    editor.validate()
    saved = DisplayStore(widget.store.directory).load()
    assert saved.surface_mode == 'taskbar' and saved.taskbar_style == style


def test_floating_draft_commit_and_restart_preferences(window):
    widget, app = window
    widget.show()
    widget.navigate(10)
    app.processEvents()
    editor = widget.display_editor
    widget.navigate(12)
    editor.default_choice.setCurrentIndex(editor.default_choice.findData('orbit'))
    widget.navigate(10)
    editor.orbit_layout.setCurrentIndex(editor.orbit_layout.findData('fan'))
    editor.number_checks['fan'].setChecked(True)
    editor.hover.setChecked(False)
    widget.navigate(12)
    editor.slots[0].setCurrentIndex(2)
    widget.navigate(11)
    editor.styles[1].click()
    editor.enable_strip.click()
    editor.validate()
    saved = DisplayStore(widget.store.directory).load()
    assert saved.surface_mode == 'orbit' and saved.orbit_order[2] == 'claude'
    assert saved.orbit_layout == 'fan' and 'fan' in saved.orbit_numbers and not saved.orbit_hover
    assert saved.taskbar_style == 'dock' and saved.taskbar_enabled
    assert widget.bar.compact.orbit.isVisible() and widget.bar.compact.strip.buttons


def test_orbit_hover_zones_and_missing_monitor(window):
    from PySide6.QtCore import QPoint
    widget, app = window
    bar = widget.bar
    bar.store.settings.setValue('orbit_screen', 'removed')
    bar.store.settings.setValue('orbit_offset', QPoint(-8000, 9000))
    assert bar.apply_options(replace(bar.options, surface_mode='orbit'))
    orbit = bar.compact.orbit
    app.processEvents()
    assert app.primaryScreen().availableGeometry().contains(orbit.geometry())
    for point, key in ((QPoint(30, 30), 'all'), (QPoint(30, 5), 'claude'),
                       (QPoint(55, 30), 'codex'), (QPoint(30, 55), 'antigravity'),
                       (QPoint(5, 30), 'grokbot')):
        QTest.mouseMove(orbit, point)
        app.processEvents()
        assert orbit.zone == key
        orbit.show_preview()
        assert len(orbit.preview.rows) == (4 if key == 'all' else 1)


def test_narrow_preview_wraps_without_changing_live_bar(window):
    from PySide6.QtCore import QRect

    widget, app = window
    widget.show()
    widget.navigate(4)
    editor = widget.display_editor
    preview = editor.preview
    preview.bar.available_geometry = lambda: QRect(0, 0, 2560, 1440)
    editor.length.setCurrentIndex(editor.length.findData('full'))
    before = widget.bar.options
    for width, height in ((760, 600), (1040, 880), (720, 480)):
        widget.resize(width, height)
        for _ in range(4):
            app.processEvents()
        preview.refresh()
        assert preview.image.width() <= preview.scroll.viewport().width()
        assert preview.scroll.geometry().bottom() < preview.height()
        assert [item[1:] for row in preview.rows for item in row] == [
            item[1:] for item in preview.bar.items]
        assert all(item[0].right() < preview.image.width() for row in preview.rows for item in row)
        assert widget.bar.options == before


def test_small_taskbar_preview_preserves_all_hit_targets(window):
    widget, app = window
    widget.resize(760, 600)
    widget.show()
    widget.navigate(11)
    editor = widget.display_editor
    editor.task_auto.setChecked(False)
    for check in editor.task_checks.values():
        check.setChecked(True)
    preview = editor.preview
    for style in editor.styles:
        style.click()
        for scene in (0, 1):
            preview.set_scene(scene)
            preview.peek = 'claude'
            for _ in range(4):
                app.processEvents()
            preview.refresh()
            assert preview.scroll.geometry().bottom() < preview.height()
            assert preview.image.width() <= preview.scroll.viewport().width()
            assert len(preview.hits) == 4
            for rect in preview.hits.values():
                assert preview.scroll.viewport().rect().contains(rect.toAlignedRect())


def test_multi_selection_is_visible_on_every_surface_and_survives_navigation(window):
    widget, app = window
    widget.show()
    widget.navigate(4)
    ed = widget.display_editor
    for index, key in ((8, "capsule"), (9, "tray"), (10, "orbit"), (11, "taskbar")):
        widget.navigate(index)
        app.processEvents()
        assert all(c.isVisible() and c.isEnabled() for c in ed.mode_checks.values())
        ed.mode_checks[key].click()
        assert ed.mode_checks["classic"].isChecked()
        assert key in ed.value().active_modes
    assert "5/5" in ed.mode_count.text()
    widget.navigate(12)
    ed.default_choice.setCurrentIndex(ed.default_choice.findData('taskbar'))
    assert len(ed.value().active_modes) == 5
    ed.mode_checks["taskbar"].click()
    assert not ed.enable_strip.isChecked()
    ed.enable_strip.click()
    assert len(ed.value().active_modes) == 5
    ed.validate()
    assert len(widget.bar.store.load().active_modes) == 5


def test_five_modes_independent_and_restore(window):
    from usagedesk.display_options import BAR_MODES

    widget, app = window
    widget.show()
    widget.navigate(12)
    ed, bar = widget.display_editor, widget.bar
    for check in ed.mode_checks.values():
        check.setChecked(True)
    ed.styles[1].click()
    ed.task_auto.setChecked(False)
    ed.task_checks['claude'].setChecked(True)
    ed.validate()
    app.processEvents()
    c = bar.compact
    assert bar.store.load().active_modes == BAR_MODES
    assert bar.isVisible() and c.orbit.isVisible() and c.strip.isVisible()
    assert set(c.ribbons) == {'capsule'} and c.ribbons['capsule'].isVisible()
    fold = next(b for b in c.ribbon.findChildren(QPushButton) if b.symbol == 'tray')
    fold.click()
    bar.show_bar()
    assert not c.ribbons['capsule'].isVisible()
    assert bar.isVisible() and c.orbit.isVisible() and c.strip.isVisible()
    assert bar.store.load().active_modes == BAR_MODES
    widget.tray_menu.aboutToShow.emit()
    restore = next(a for a in widget.tray_menu.actions() if a.text() == '집중 캡슐 다시 표시')
    assert restore.isVisible()
    restore.trigger()
    assert c.ribbon.isVisible() and bar.isVisible() and c.orbit.isVisible() and c.strip.isVisible()
    bar.tray_only()
    assert bar.options.active_modes == ('tray',)
    assert not bar.display_visible()
    bar.options = bar.store.load()
    bar.restore_bar()
    assert bar.store.load().active_modes == BAR_MODES
    assert c.orbit.isVisible() and bar.isVisible()
    for key in BAR_MODES:
        ed.mode_checks[key].setChecked(False)
        ed.validate()
        app.processEvents()
        assert key not in bar.store.load().active_modes
    assert bar.store.load().active_modes == ()
    assert not bar.display_visible()
    widget.navigate(8)
    ed.current_check.click()
    ed.validate()
    assert bar.store.load().active_modes == ('capsule',)
    assert c.ribbons['capsule'].isVisible()


def test_saved_ribbons_have_independent_positions(window):
    from PySide6.QtCore import QPoint

    widget, app = window
    bar = widget.bar
    options = replace(bar.options, enabled_modes=('classic', 'capsule', 'orbit'))
    assert bar.apply_options(options)
    app.processEvents()
    before = bar.store.position()
    points = {}
    for index, (key, ribbon) in enumerate(bar.compact.ribbons.items()):
        ribbon.move(QPoint(14, 90 + 100*index))
        ribbon.save_location()
        points[key] = ribbon.pos()
        ribbon.move(0, 0)
    assert bar.store.position() == before
    assert bar.apply_options(replace(options, enabled_modes=()))
    assert bar.apply_options(options)
    app.processEvents()
    assert set(points) == {'capsule'}
    for key, ribbon in bar.compact.ribbons.items():
        assert ribbon.pos() == points[key]
        assert DisplayStore(widget.store.directory).ribbon_position(key) == points[key]


def test_legacy_ribbon_location_migration(tmp_path):
    from PySide6.QtCore import QPoint

    store = DisplayStore(tmp_path)
    store.settings.setValue('surface_mode', 'mini')
    store.settings.setValue('taskbar_enabled', True)
    store.save_position(QPoint(32, 55))
    old = store.load()
    assert old.active_modes == ('taskbar',)
    store.save(replace(old, enabled_modes=('capsule', 'taskbar')))
    store.save_position(QPoint(70, 80))
    assert store.ribbon_position('mini') == QPoint(32, 55)
    assert store.ribbon_position('capsule') is None
    store.settings.setValue('enabled_modes', ['mini'])
    store.settings.setValue('surface_mode', 'mini')
    assert store.load().active_modes == ('capsule',)
    store.settings.setValue('enabled_modes', ['mini', 'orbit', 'classic'])
    assert store.load().active_modes == ('orbit', 'classic')
    assert store.load().surface_mode == 'orbit'


def test_default_button_keeps_other_modes_and_preview_updates(window):
    widget, app = window
    widget.show()
    widget.navigate(8)
    ed = widget.display_editor
    ed.current_check.click()
    widget.navigate(12)
    ed.default_choice.setCurrentIndex(ed.default_choice.findData('orbit'))
    ed.default_choice.setCurrentIndex(ed.default_choice.findData('taskbar'))
    assert ed.value().surface_mode == 'taskbar'
    assert set(ed.value().active_modes) == {'classic', 'capsule', 'orbit', 'taskbar'}
    widget.navigate(12)
    app.processEvents()
    assert ed.preview.mode == 'all'
    height = ed.preview.image.height()
    ed.mode_checks['capsule'].click()
    assert ed.preview.image.height() < height
    assert widget.bar.options.active_modes == ('classic',)
    ed.validate()
    assert set(widget.bar.store.load().active_modes) == {'classic', 'orbit', 'taskbar'}


def test_refresh_detects_in_place_changes_and_disconnects(window):
    widget, app = window
    bar, pane = widget.bar, widget.usage
    surface = bar.compact
    snap = pane.snapshots['claude']
    bar.refresh()
    assert surface.services['claude'].five.used_percent == 28
    snap.limits[0] = replace(snap.limits[0], used_percent=67)
    bar.refresh()
    assert surface.services['claude'].five.used_percent == 67
    assert next(p for p in surface.pairs if p.provider == 'claude').five.used_percent == 67
    pane.snapshots['grokbot'] = snap
    bar.refresh()
    assert surface.services['grokbot'].week
    pane.errors['grokbot'] = 'AUTH_REQUIRED'
    bar.refresh()
    assert surface.services['grokbot'].week is None
    pane.snapshots.pop('claude')
    bar.refresh()
    assert surface.services['claude'].five is None
    assert not any(p.provider == 'claude' for p in surface.pairs)


def test_unchanged_refresh_reuses_pairs_until_connection_changes(window, monkeypatch):
    from unittest.mock import Mock

    clock = Mock()
    clock.now.return_value = datetime.now(UTC)
    monkeypatch.setattr('usagedesk.compact.datetime', clock)
    widget, app = window
    bar, pane = widget.bar, widget.usage
    assert bar.apply_options(replace(bar.options, surface_mode='capsule', taskbar_enabled=True,
                                     taskbar_style='dock', taskbar_services=('auto',)))
    bar.refresh()
    previous = bar.compact.pairs
    bar.refresh()
    assert bar.compact.pairs is previous
    clock.now.return_value += timedelta(minutes=1)
    bar.refresh()
    assert bar.compact.pairs is not previous
    assert 'grokbot' not in bar.compact.strip.buttons
    pane.sessions['grokbot'].tokens = True
    bar.refresh()
    assert 'grokbot' in bar.compact.strip.buttons
    pane.sessions['grokbot'].tokens = None
    bar.refresh()
    assert 'grokbot' not in bar.compact.strip.buttons


def test_card_reuses_rows_and_advances_pace_without_duplicate_clicks(window):
    from usagedesk.pace import PaceGraphWidget

    pane = window[0].usage
    layout = pane.cards['claude'][1]
    pane.render()
    first = layout.itemAt(0).widget()
    clicked = []
    pane.toggle_quota_display_requested.connect(lambda: clicked.append(True))
    for _ in range(5):
        pane.render()
    assert layout.itemAt(0).widget() is first
    QTest.mouseClick(first, Qt.LeftButton)
    assert clicked == [True]
    pane.set_preferences(replace(pane.prefs, graph_style='pace'))
    graph = layout.itemAt(0).widget()
    assert isinstance(graph, PaceGraphWidget)
    now = datetime.now(UTC)
    graph.now = now - timedelta(days=1)
    pane.render()
    assert layout.itemAt(0).widget() is graph and graph.now >= now
    pane.snapshots['claude'].warnings.append('warning')
    pane.render()
    assert layout.itemAt(layout.count()-1).widget().text() == 'warning'
    pane.set_preferences(replace(pane.prefs, pace_weekdays_only=True))
    assert layout.itemAt(0).widget().weekdays_only


def test_account_picker_does_not_reset_on_timer_and_updates_on_edit(window):
    from usagedesk.accounts import AccountRecord

    pane = window[0].usage
    session = pane.sessions['claude']
    session.accounts = [AccountRecord('a', 'claude', 'A', {}), AccountRecord('b', 'claude', 'B', {})]
    combo = pane.account_bars['claude'][1]
    pane.render()
    resets = []
    combo.model().modelReset.connect(lambda: resets.append(True))
    session.active_account_id = 'b'
    pane.render()
    assert not resets and combo.currentData() == 'b'
    session.accounts[1].alias = 'Work'
    pane.render()
    assert combo.currentText() == 'Work'
    session.accounts.clear()
    pane.render()
    assert combo.count() == 0


def test_missing_five_hour_value_stays_unknown_during_weekly_exhaustion():
    from usagedesk.quota_rules import effective_usage

    five = quota('five_hour', None, 18000)
    snap = Snapshot(datetime.now(UTC), [five, quota('seven_day', 100, 604800)])
    assert effective_usage(five, 'claude', snap) == (None, None, False)


def test_all_five_mode_subsets_round_trip(tmp_path):
    from usagedesk.display_options import BAR_MODES

    store = DisplayStore(tmp_path)
    for mask in range(1 << len(BAR_MODES)):
        enabled = tuple(key for i, key in enumerate(BAR_MODES) if mask & (1 << i))
        store.save(DisplayOptions(enabled_modes=enabled, surface_mode=next(iter(enabled), "classic")))
        assert store.load().active_modes == enabled


def test_service_matrix_scopes_all_five_modes(window):
    widget, app = window
    widget.show()
    widget.navigate(12)
    ed = widget.display_editor
    app.processEvents()
    ed.task_auto.setChecked(False)
    ed.task_checks['claude'].setChecked(True)
    for mode in ed.mode_names:
        ed.preview.select_mode(mode)
        assert ed.preview.mode == mode
        ed.period_boxes['claude', 1].click()
        assert ed.value().mask(mode, 'claude') == 1
    ed.columns['tray']['claude'].click()
    assert ed.preview.mode == 'tray'
    assert ed.value().mask('tray', 'claude') == 0
    assert ed.value().mask('classic', 'claude') == 1
    assert widget.bar.options.periods == ()
    ed.accept()
    app.processEvents()
    assert widget.bar.store.load().periods == ed.value().periods
    assert all(pair.provider != 'claude' for pair in widget.bar.compact.tray_pairs)
    assert widget.bar.compact.services['claude'].week is None
    assert widget.bar.compact.task_services['claude'].week is None
    assert widget.bar.compact.focused_pair().five


def test_tray_preview_defaults_to_list_without_polluting_live_data(window):
    widget, app = window
    widget.show()
    before = dict(widget.usage.snapshots)
    widget.navigate(9)
    app.processEvents()
    preview = widget.display_editor.preview
    assert preview.mode == 'tray' and preview.states['tray'].currentIndex() == 2
    assert len(preview.rows_hit) == 4 and not preview.hits
    assert 'Gemini' in preview.source.text()
    point = next(iter(preview.rows_hit.values())).center()
    QTest.mouseClick(preview.image, Qt.LeftButton, pos=point)
    assert preview.states['tray'].currentIndex() == 3
    assert widget.usage.snapshots == before
    assert 'grokbot' not in widget.usage.snapshots


def test_sidebar_independent_and_remembered_folds(window):
    widget, app = window
    widget.show()
    for group in widget.sections:
        group.setChecked(True)
    widget.navigate(4)
    app.processEvents()
    ed = widget.display_editor
    assert all(g.isChecked() for g in widget.sections)
    ed.basic.fold_button.click()
    assert ed.basic.isHidden()
    widget.navigate(9)
    assert ed.basic.fold_button.isChecked()
    widget.navigate(4)
    assert not ed.basic.fold_button.isChecked()
    assert widget._nav_sections[12] == widget.sections[1]


def test_display_report_excludes_values_and_private_text(window):
    widget, _ = window
    widget.usage.snapshots['claude'].notes.append('someone@example.com')
    report = widget.diagnostics_page.display_report()
    assert 'Claude' in report and 'someone' not in report and '%' not in report


def test_display_backup_and_explicit_hide_roundtrip(tmp_path):
    store = DisplayStore(tmp_path)
    original = DisplayOptions(mode='custom', selected=('claude/five_hour',))
    store.save(original)
    store.save(replace(original, periods=('classic/claude/0', 'tray/claude/2')))
    assert store.load().mask('classic', 'claude') == 0
    assert store.restore_backup()
    assert store.load() == original


def test_empty_selection_credits_not_substituted(window):
    widget, _ = window
    pane = widget.usage
    pane.tasks.clear()
    pane.snapshots['codex'].notes.append('남은 크레딧: 0')
    widget.bar.options = replace(widget.bar.options, mode='custom', selected=())
    widget.bar.refresh()
    details = [item[2] for item in widget.bar.items if item[1] == 'detail']
    assert details.count('기본 한도 표시') == 2
    assert widget.bar.compact.services['claude'].five.used_percent == 28


def test_account_overview_preserves_every_detail(window):
    widget, app = window
    widget.resize(1040, 840)
    widget.show()
    widget.navigate(0)
    app.processEvents()
    overview = widget.usage.overview
    assert len(overview.cells) == 4
    assert set(overview.buttons) == set(overview.cards)
    for key, button in overview.buttons.items():
        assert not button.visibleRegion().isEmpty()
        button.click()
        app.processEvents()
        assert [k for k, card in overview.cards.items() if card.isVisible()] == [key]
    overview.detail.click()
    assert not any(card.isVisible() for card in overview.cards.values())
    overview.buttons['claude'].click()
    assert overview.cards['claude'].isVisible()
    overview.links['claude'].click()
    assert widget.display_editor.view == 'services'
    widget.navigate(6)
    app.processEvents()
    widget.diagnostics_page.open_badge(0)
    assert overview.cards['grok'].isVisible()


def test_overview_and_graph_layout(window):
    widget, app = window
    widget.resize(1480, 980)
    widget.show()
    widget.navigate(12)
    app.processEvents()
    editor = widget.display_editor
    editor.enable_all.click()
    app.processEvents()
    assert all(box.isChecked() for box in editor.mode_checks.values())
    assert editor.preview.mode == 'all'
    widget.navigate(14)
    app.processEvents()
    left, right, _ = widget.data_page.graph_sections
    assert left.isVisible() and right.isVisible()
    assert (left.y(), left.height()) == (right.y(), right.height())
