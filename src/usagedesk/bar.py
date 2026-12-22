"""A compact Windows companion bar. It does not modify the Explorer taskbar."""

from __future__ import annotations

import time
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from PySide6.QtCore import QEvent, QPoint, QRect, Qt, QTimer, QUrl
from PySide6.QtGui import (
    QDesktopServices,
    QPainter,
    QPixmap,
)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QMenu,
    QMessageBox,
    QToolTip,
)

from .appbar import TopDock
from .bar_canvas import BarCanvas
from .compact import CompactSurfaces
from .display_editor import DisplayDialog
from .display_options import DisplayOptions as DisplayOptions
from .display_options import visible_limits as visible_limits
from .display_store import DisplayStore as DisplayStore
from .formatting import PROVIDER_NAMES as PROVIDER_NAMES
from .formatting import (
    SPRING_DURATION,
    STATUS_PAGE_URLS,
    format_clock_time,
    weekly_explanation,
)
from .formatting import display_percent as display_percent
from .formatting import percentage_text as percentage_text
from .formatting import quota_caption as quota_caption
from .formatting import reset_countdown as reset_countdown
from .formatting import short_label as short_label
from .i18n import tr
from .monitors import choose_screen, keep_on_screen, screen_at, screen_id, screen_label
from .quota_view import snapshot_key

WM_POWERBROADCAST = 0x0218
PBT_APMRESUMESUSPEND = 0x0007
PBT_APMRESUMEAUTOMATIC = 0x0012


def service_icon(provider):
    """Render the complete service artwork, including any tile background."""
    filename = {
        "claude": "claude.svg",
        "codex": "openai.svg",
        "grok": "grok.svg",
        "grokbot": "grok.svg",
        "antigravity": "antigravity.svg",
    }[provider]
    renderer = QSvgRenderer((Path(__file__).parent / "assets" / filename).read_bytes())
    pixmap = QPixmap(96, 96)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    renderer.render(painter)
    painter.end()
    return pixmap


class UsageBar(BarCanvas):
    def __init__(self, owner, pane, directory):
        super().__init__(owner, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.owner = owner
        self.pane = pane
        self.store = DisplayStore(directory)
        self.options = self.store.load()
        self.setWindowTitle(tr('UsageDesk · 사용량 바'))
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_AlwaysShowToolTips)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.items = []
        self._press_global = None
        self.drag_offset = None
        self._positioned = False
        self._signature = None
        self._moving_monitor = False
        self._drag_screen = None
        self._active_monitor_id = None
        self._transition_start: float | None = None
        self._transition_from_remaining: bool = self.options.quota_display == "remaining"
        self._transition_to_remaining: bool = self.options.quota_display == "remaining"
        self._transition_timer = QTimer(self)
        self._transition_timer.setInterval(16)
        self._transition_timer.timeout.connect(self._tick_transition)
        self._spinner_angle = 0.0
        self._spinner_timer = QTimer(self)
        self._spinner_timer.setInterval(60)
        self._spinner_timer.timeout.connect(self._tick_spinner)
        self.dock = TopDock(self)
        QApplication.instance().aboutToQuit.connect(self.dock.remove)
        self.service_images = {
            key: service_icon(key)
            for key in PROVIDER_NAMES
        }
        self.compact = CompactSurfaces(self, visible_limits)
        self.pane.changed.connect(self.refresh)
        app = QApplication.instance()
        app.screenAdded.connect(self.screen_added)
        app.screenRemoved.connect(self.monitors_changed)
        app.primaryScreenChanged.connect(self.monitors_changed)
        app.paletteChanged.connect(self.refresh)
        for screen in app.screens():
            self.screen_added(screen)
        self.refresh()

    def screen_added(self, screen):
        screen.availableGeometryChanged.connect(self.relayout)
        screen.geometryChanged.connect(self.monitors_changed)
        self.monitors_changed()

    def screens(self):
        return QApplication.screens()

    def primary_screen(self):
        return QApplication.primaryScreen()

    def target_screen(self):
        screens = self.screens()
        if self._drag_screen in screens:
            return self._drag_screen
        return choose_screen(screens, self.primary_screen(), self.options.monitor_mode,
                             self.options.monitor_id, self.store.position(),
                             self.screen() if self._positioned else None)

    def monitors_changed(self, *_):
        self._active_monitor_id = None
        QTimer.singleShot(0, self.sync_monitor)

    def sync_monitor(self):
        if self.compact.orbit:
            self.compact.orbit.restore()
        if self._moving_monitor or not self._positioned or getattr(self.owner, 'quitting', False):
            return
        screen = self.target_screen()
        if screen is None:
            return
        identifier = screen_id(screen)
        if (self.options.monitor_mode != 'primary' and self.options.monitor_id
                and not self.options.return_to_monitor
                and not any(screen_id(s) == self.options.monitor_id for s in self.screens())):
            options = replace(self.options, monitor_id=identifier)
            try:
                self.store.save(options)
            except OSError:
                self.setToolTip(tr('모니터 위치 저장 실패 · 이번 실행에서만 적용됩니다.'))
            self.options = options
        if self._active_monitor_id != identifier:
            self.dock.remove()
            self.place_on_screen(screen)
            self._signature = None
        self.relayout()

    def place_on_screen(self, screen, position=None):
        self._moving_monitor = True
        try:
            self._active_monitor_id = screen_id(screen)
            # Set Qt's target first; its old DPI can lag while crossing displays.
            if QApplication.platformName() == 'windows':
                self.winId()
                self.windowHandle().setScreen(screen)
            area = screen.geometry() if self.options.placement in ('top', 'bottom') else screen.availableGeometry()
            if self.options.placement in ('top', 'bottom'):
                self.setFixedWidth(area.width())
                self.move(area.left(), area.bottom() - self.height() + 1
                          if self.options.placement == 'bottom' else area.top())
            else:
                position = position if position is not None else self.pos()
                self.move(keep_on_screen(QRect(position, self.size()), area))
        finally:
            self._moving_monitor = False

    def populate_monitor_menu(self, menu):
        menu.clear()
        target = self.target_screen()
        for screen in self.screens():
            identifier = screen_id(screen)
            action = menu.addAction(screen_label(screen, self.primary_screen()).replace('&', '&&'))
            action.setCheckable(True)
            action.setChecked(screen is target)
            action.setData(identifier)
            action.triggered.connect(lambda checked=False, key=identifier: self.move_to_monitor(key))
        if not self.screens():
            menu.addAction(tr('사용 가능한 모니터가 없습니다.')).setEnabled(False)

    def move_to_monitor(self, identifier):
        screen = next((s for s in self.screens() if screen_id(s) == identifier), None)
        if screen is None:
            QMessageBox.warning(self, tr('모니터 이동'), tr('선택한 모니터가 분리되었습니다. 목록을 다시 열어 주세요.'))
            return False
        options = replace(self.options, monitor_mode='selected', monitor_id=identifier)
        if not self.apply_options(options):
            return False
        self.persist_position()
        editor = getattr(self.owner, 'display_editor', None)
        if editor is not None:
            editor.set_monitor_options(self.options)
        return True

    def relayout(self, *_):
        for ribbon in self.compact.ribbons.values():
            if ribbon.isVisible():
                ribbon.refresh()
        if self.compact.orbit:
            self.compact.orbit.restore()
        if self._moving_monitor:
            return
        if self.dock.busy:  # Never drop a display change: run it after the dock pass.
            QTimer.singleShot(0, self.relayout)
            return
        self._signature = None
        self.refresh()

    def refresh_theme(self):
        if self.owner.quitting:
            return
        self._signature = None
        self.compact.last_signature = None
        self.refresh()
        self.update()

    def refresh(self, *_, refresh_compact=True):
        # Snapshot lists can change in place. Compare their contents once per tick.
        snapshot_state = snapshot_key(self.pane.snapshots)
        if refresh_compact:
            self.compact.refresh(snapshot_state)
        if 'classic' not in self.options.active_modes:
            return
        # Keep pointer targets stable on the one-second controller tick.
        stale = tuple(
            (key, bool(self.pane.errors.get(key)) or
             (datetime.now(UTC) - snapshot.fetched_at).total_seconds() > 360)
            for key, snapshot in self.pane.snapshots.items()
        )
        signature = (self.options, snapshot_state, tuple(self.pane.errors.items()),
                     int(datetime.now(UTC).timestamp()) // 60
                     if self.options.reset_display != "off" else None,
                     tuple(self.pane.tasks), stale,
                     tuple(card[0].text() for card in self.pane.cards.values()),
                     tuple(getattr(self.owner, "entries", ())))
        if self.pane.is_visually_refreshing():
            if not self._spinner_timer.isActive():
                self._spinner_timer.start()
        elif self._spinner_timer.isActive():
            self._spinner_timer.stop()
            self._spinner_angle = 0.0
        if signature != self._signature:
            self._signature = signature
            self.rebuild(dict(stale))
            self.update()

    def _tick_transition(self):
        if self._transition_start is None:
            self._transition_timer.stop()
            return
        if time.monotonic() - self._transition_start >= SPRING_DURATION:
            self._transition_start = None
            self._transition_timer.stop()
        self.update()

    def _tick_spinner(self):
        if not self.pane.is_visually_refreshing():
            self._spinner_timer.stop()
            self._spinner_angle = 0.0
            self.update()
            return
        self._spinner_angle = (self._spinner_angle + 28.0) % 360.0
        self.update()

    def toggle_quota_display(self):
        """One-click used <-> remaining toggle with spring arc animation."""
        was_remaining = self.options.quota_display == "remaining"
        next_mode = "used" if was_remaining else "remaining"
        options = replace(self.options, quota_display=next_mode)
        try:
            self.store.save(options)
        except OSError:
            self.setToolTip(tr("표시 설정을 저장할 수 없습니다."))
            return False
        self.options = options
        self._transition_from_remaining = was_remaining
        self._transition_to_remaining = not was_remaining
        self._transition_start = time.monotonic()
        self._transition_timer.start()
        self._signature = None
        self.refresh()
        self.pane.render()
        if hasattr(self.owner, "reset_display_editor"):
            self.owner.reset_display_editor()
        if hasattr(self.owner, "render"):
            self.owner.render()
        return True

    def available_geometry(self):
        screen = self.target_screen()
        if self.options.placement in ("top", "bottom"):
            return screen.geometry()
        return screen.availableGeometry()

    def reposition(self, *_):
        if self.options.tray_mode:
            return
        if self._positioned and not self._moving_monitor:
            target = self.target_screen()
            if target is not None and self._active_monitor_id != screen_id(target):
                self.dock.remove()
                self.place_on_screen(target)
        if self.options.placement in ("top", "bottom"):
            self.dock.schedule()
            return
        if self._positioned:
            self.move(keep_on_screen(self.geometry(), self.available_geometry()))

    def tray_only(self):
        if not getattr(self.owner, "tray_available", True):
            QMessageBox.warning(self, tr('트레이 사용 불가'), tr('시스템 트레이를 사용할 수 없어 바를 유지합니다.'))
            return
        if self.options.active_modes == ('tray',):
            return
        options = replace(self.options, tray_mode=True, surface_mode='tray',
                          enabled_modes=None, resume_modes=self.options.enabled_modes,
                          taskbar_enabled=False, resume_taskbar=self.options.taskbar_enabled,
                          resume_surface=self.options.surface_mode
                          if self.options.surface_mode in ('classic', 'capsule', 'orbit')
                          else self.options.resume_surface)
        try:
            if self.isVisible():
                self.store.save_position(self.pos())
            self.store.save(options)
        except OSError:
            QMessageBox.warning(self, tr('저장 실패'), tr('트레이 모드를 저장할 수 없습니다.'))
            return
        self.options = options
        self.compact.show()
        self.dock.remove()
        self.hide()
        self.owner.hide()

    def restore_bar(self):
        if not set(self.options.active_modes).difference(('tray', 'taskbar')):
            modes = self.options.resume_modes
            if modes is not None and not set(modes).difference(('tray', 'taskbar')):
                modes = (*modes, self.options.resume_surface)
            if modes is None and self.options.enabled_modes is not None:
                modes = (*self.options.active_modes, self.options.resume_surface)
            options = replace(self.options, tray_mode=False, surface_mode=self.options.resume_surface,
                              enabled_modes=modes, resume_modes=None,
                              taskbar_enabled=self.options.taskbar_enabled or self.options.resume_taskbar,
                              resume_taskbar=False)
            try:
                self.store.save(options)
            except OSError:
                QMessageBox.warning(self, tr('저장 실패'), tr('바 표시 설정을 저장할 수 없습니다.'))
                return
            self.options = options
            self.refresh()
        self.show_bar()

    def show_bar(self):
        self.compact.show()
        if 'classic' not in self.options.active_modes:
            self.dock.remove()
            return
        if not self._positioned:
            position = self.store.position()
            screen = self.target_screen()
            area = screen.availableGeometry()
            if position is None:
                position = QPoint(area.right() - self.width() - 12, area.top() + 10)
            self._positioned = True
            self.place_on_screen(screen, position)
            if self.options.monitor_mode == 'last' and not self.options.monitor_id:
                options = replace(self.options, monitor_id=screen_id(screen))
                try:
                    self.store.save(options)
                    self.options = options
                except OSError:
                    self.setToolTip(tr('모니터 위치 저장 실패 · 이번 실행에서만 적용됩니다.'))
            self.relayout()
            self.sync_monitor()
        self.reposition()
        self.show()
        self.raise_()
        if self.options.placement in ("top", "bottom"):
            self.dock.update()

    def reset_position(self):
        primary = self.primary_screen()
        options = replace(self.options, monitor_mode='last', monitor_id=screen_id(primary))
        if not self.apply_options(options):
            return
        area = primary.availableGeometry()
        self.move(area.right() - self.width() - 12, area.top() + 10)
        self.reposition()
        self.persist_position()
        self.show_bar()

    def persist_position(self):
        try:
            self.store.save_position(self.pos())
        except OSError:
            self.setToolTip(tr('위치 저장 실패 · 이번 실행에서만 적용됩니다.'))

    def settings_dialog(self):
        if hasattr(self.owner, "open_settings"):
            self.owner.open_settings(4)
            return
        dialog = DisplayDialog(self, self.options, self.pane.snapshots,
                               getattr(self.owner, "entries", ()))
        if dialog.exec() == QDialog.Accepted:
            self.apply_options(dialog.value(), dialog)
        dialog.deleteLater()

    def apply_options(self, options, dialog=None):
        if 'tray' in options.active_modes and not getattr(self.owner, "tray_available", True):
            QMessageBox.warning(dialog, tr('트레이 사용 불가'), tr('시스템 트레이를 사용할 수 없어 기존 배치를 유지합니다.'))
            return False
        if (options.monitor_mode != 'primary' and options.monitor_id
                and not options.return_to_monitor
                and not any(screen_id(s) == options.monitor_id for s in self.screens())):
            options = replace(options, monitor_id=screen_id(self.primary_screen()))
        try:
            if 'classic' not in options.active_modes and self.isVisible() and self.options.placement == 'floating':
                self.store.save_position(self.pos())
            self.store.save(options)
        except OSError:
            QMessageBox.warning(dialog, tr('저장 실패'), tr('표시 설정을 저장할 수 없습니다.'))
            return False
        # Releasing a live AppBar resizes other maximized windows twice.
        keep_edge = ('classic' in options.active_modes and self.isVisible()
                     and options.placement in ('top', 'bottom')
                     and options.placement == self.options.placement)
        if not keep_edge:
            self.dock.remove()
            self._active_monitor_id = None
        self.options = options
        if 'classic' not in options.active_modes:
            self.hide()
            self.compact.show()
            return True
        target = self.target_screen()
        if target is not None and not options.tray_mode and self._active_monitor_id != screen_id(target):
            if keep_edge:
                self.dock.remove()
            self.place_on_screen(target)
        # show_bar also refreshes the compact surfaces and updates the AppBar.
        self.refresh(refresh_compact=False)
        self.show_bar()
        if self.options.placement not in ("top", "bottom"):
            position = self.store.position()
            if position is not None:
                self.move(position)
            self.reposition()
        return True

    def display_visible(self):
        if self.compact.orbit and self.compact.orbit.isVisible():
            return True
        ribbons = self.compact.ribbons.values()
        return self.isVisible() or any(w.isVisible() for w in ribbons) or bool(self.compact.windows) or bool(
            self.compact.strip and self.compact.strip.isVisible())

    def tooltip_at(self, position, now=None):
        time_format = getattr(getattr(self.pane, "prefs", None), "time_format", "system")
        for rect, _action, _text, quota, provider, tooltip in self.items:
            if not rect.contains(position):
                continue
            if quota is None:
                return tooltip, rect
            now = now or datetime.now(UTC)
            name = PROVIDER_NAMES.get(provider, provider.title())
            if quota.badge_text is not None:
                text = tr("{p0} · {p1}\n잔액 {p2}", p0=name, p1=quota.label, p2=quota.badge_text)
            else:
                text = (
                    tr("{p0} · {p1}\n사용률 미제공 · 인증 연결됨", p0=name, p1=quota.label)
                    if quota.used_percent is None
                    else tr(
                        "{p0} · {p1}\n사용 {p2:g}% · 남음 {p3:g}%",
                        p0=name,
                        p1=quota.label,
                        p2=quota.used_percent,
                        p3=quota.remaining_percent,
                    )
                )
            if quota.detail:
                text += f"\n{quota.detail}"
            if quota.reset_at_utc:
                seconds = max(0, int((quota.reset_at_utc - now).total_seconds()))
                remaining = (
                    tr(
                        "{p0}일 {p1}시간 {p2}분 남음",
                        p0=seconds // 86400,
                        p1=seconds % 86400 // 3600,
                        p2=seconds % 3600 // 60,
                    )
                    if seconds >= 60
                    else tr("{p0}초 남음", p0=seconds)
                    if seconds
                    else tr("초기화 확인 대기")
                )
                formatted = format_clock_time(quota.reset_at_utc, time_format, include_date=True)
                tz = quota.reset_at_utc.astimezone().tzname() or ""
                text += tr(
                    "\n초기화 {p0}\n{p1}",
                    p0=f"{quota.reset_at_utc.astimezone():%Y-}{formatted}" + (f" {tz}" if tz else ""),
                    p1=remaining,
                )
            elif quota.badge_text is None:
                text += tr("\n초기화 시간 미제공")
            text += weekly_explanation(
                quota, provider, self.pane.snapshots.get(provider), time_format=time_format
            )
            text += "\n" + self.pane.cards[provider][0].text()
            return text, rect
        return (
            tr("고정된 바 · 표시 설정에서 배치 변경")
            if self.options.placement in ("top", "bottom")
            else tr("드래그하여 이동 · 오른쪽 클릭으로 메뉴 열기")
        ), QRect(0, 0, 28, self.height())

    def _popup_context_menu(self, local_pos, global_pos):
        target_provider = None
        for rect, action, _text, _quota, provider, _tooltip in self.items:
            if rect.contains(local_pos) and action in ("provider", "detail") and provider:
                target_provider = provider
                break
        if target_provider is None:
            self.owner.tray_menu.popup(global_pos)
            return
        previous = getattr(self, "_provider_context_menu", None)
        if previous is not None:
            previous.deleteLater()
        menu = QMenu(self)
        pname = PROVIDER_NAMES.get(target_provider, target_provider.title())
        menu.addAction(
            tr("{p0}만 새로고침", p0=pname),
            lambda k=target_provider: self.pane.refresh(k, True),
        )
        menu.addAction(tr("사용량 / 잔량 전환"), self.toggle_quota_display)
        session = self.pane.sessions.get(target_provider)
        if session is not None and hasattr(session, "list_accounts"):
            accounts = session.list_accounts()
            if len(accounts) > 1:
                acc_menu = menu.addMenu(tr("{p0} 계정 전환", p0=pname))
                active = session.active_account()
                for rec in accounts:
                    act = acc_menu.addAction(rec.display_name.replace("&", "&&"))
                    act.setCheckable(True)
                    act.setChecked(active is not None and rec.id == active.id)
                    act.triggered.connect(
                        lambda checked=False, k=target_provider, aid=rec.id: self.pane.switch_account(k, aid)
                    )
        status_url = STATUS_PAGE_URLS.get(target_provider)
        if status_url:
            menu.addAction(
                tr("{p0} 상태 페이지", p0=pname),
                lambda u=status_url: QDesktopServices.openUrl(QUrl(u)),
            )
        menu.addSeparator()
        for act in self.owner.tray_menu.actions():
            menu.addAction(act)
        self._provider_context_menu = menu
        menu.popup(global_pos)

    def event(self, event):
        if event.type() in (QEvent.Hide, QEvent.UngrabMouse) and self._press_global is not None:
            self._press_global = self.drag_offset = self._drag_screen = None
            self.unsetCursor()
        if event.type() == QEvent.ToolTip and hasattr(self, "items"):
            if self._press_global is None:
                text, rect = self.tooltip_at(event.pos())
                QToolTip.showText(event.globalPos(), text, self, rect, 20000)
                event.accept()
            else:
                QToolTip.hideText()
                event.ignore()
            return True
        if event.type() in (QEvent.Leave, QEvent.Hide, QEvent.MouseButtonPress):
            QToolTip.hideText()
        return super().event(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.RightButton:
            self._popup_context_menu(event.position().toPoint(), event.globalPosition().toPoint())
        elif event.button() == Qt.MiddleButton:
            for rect, action, _text, quota, _provider, _tooltip in self.items:
                if rect.contains(event.position().toPoint()) and action == "detail" and quota is not None:
                    self.toggle_quota_display()
                    return
        elif event.button() == Qt.LeftButton:
            self._press_global = event.globalPosition().toPoint()

    def _drag_to(self, pointer):
        if self.options.placement != "floating":
            return
        if self.drag_offset is None:
            if (pointer - self._press_global).manhattanLength() < QApplication.startDragDistance():
                return
            self.drag_offset = self._press_global - self.pos()
            self.setCursor(Qt.ClosedHandCursor)
        position = pointer - self.drag_offset
        screen = QApplication.screenAt(pointer)
        if screen:
            self._drag_screen = screen
            position = keep_on_screen(QRect(position, self.size()), screen.availableGeometry())
        self.move(position)

    def mouseMoveEvent(self, event):
        if self._press_global is not None and event.buttons() & Qt.LeftButton:
            self._drag_to(event.globalPosition().toPoint())
            return
        self.setCursor(Qt.OpenHandCursor if event.position().x() < 28
                       and self.options.placement == "floating" else Qt.PointingHandCursor)
        for rect, _action, _text, _quota, _provider, tooltip in self.items:
            if rect.contains(event.position().toPoint()):
                self.setToolTip(tooltip)
                return
        self.setToolTip(tr('고정된 바 · 표시 설정에서 배치 변경') if self.options.placement in ("top", "bottom")
                        else tr('드래그하여 이동 · 오른쪽 클릭으로 메뉴 열기'))

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.LeftButton or self._press_global is None:
            return
        # Windows may coalesce moves during a quick flick.
        self._drag_to(event.globalPosition().toPoint())
        pressed = self.mapFromGlobal(self._press_global)
        self._press_global = None
        if self.drag_offset is not None:
            screen = self._drag_screen or screen_at(self.frameGeometry().center(), self.screens())
            if screen is not None:
                options = replace(self.options, monitor_mode='last', monitor_id=screen_id(screen))
                try:
                    self.store.save(options)
                    self.options = options
                    self._active_monitor_id = screen_id(screen)
                except OSError:
                    self.setToolTip(tr('모니터 위치 저장 실패 · 이번 실행에서만 적용됩니다.'))
            self.drag_offset = None
            self._drag_screen = None
            self._positioned = True
            self.relayout()
            self.persist_position()
            self.unsetCursor()
            return
        for rect, action, _text, _quota, provider, _tooltip in self.items:
            if rect.contains(pressed) and rect.contains(event.position().toPoint()):
                if action == "detail" and _text == tr('기본 한도 표시') and provider:
                    prefix = f'classic/{provider}/'
                    periods = tuple(x for x in self.options.periods if not x.startswith(prefix))
                    self.apply_options(replace(self.options, periods=periods + (prefix + ('2' if provider == 'grokbot' else '3'),)))
                elif action == "detail" and _text in (tr('재연결'), tr('Cursor 재연결')):
                    self.owner.open_tab(0)
                    self.pane.login(provider)
                elif action == "detail" and _text == tr('다시 시도'):
                    self.pane.refresh(provider, True)
                elif action in ("detail", "provider"):
                    self.owner.open_tab(0)
                elif action == "program":
                    entry = next((e for e in getattr(self.owner, "entries", ())
                                  if e.id == provider), None)
                    if entry is not None:
                        self.owner.launch(entry)
                elif action == "programs":
                    previous_menu = getattr(self, "program_menu", None)
                    if previous_menu is not None:
                        previous_menu.deleteLater()
                    self.program_menu = QMenu(self)
                    for entry in self.hidden_programs:
                        self.program_menu.addAction(entry.name.replace("&", "&&"),
                                                    lambda e=entry: self.owner.launch(e))
                    self.program_menu.popup(event.globalPosition().toPoint())
                elif action == "refresh":
                    self.pane.refresh_all()
                elif action == "settings":
                    self.settings_dialog()
                elif action == "menu":
                    self.owner.tray_menu.popup(event.globalPosition().toPoint())
                break

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.owner.open_tab(0)
        elif event.key() == Qt.Key_Menu:
            self.owner.tray_menu.popup(self.mapToGlobal(QPoint(0, self.height())))
        else:
            super().keyPressEvent(event)

    def closeEvent(self, event):
        if not self.owner.quitting:
            event.ignore()
            self.owner.open_tab(0)
        else:
            self.dock.remove()
            event.accept()

    def nativeEvent(self, event_type, message):
        if hasattr(self, "dock"):
            self.dock.native_event(message)
        try:
            import ctypes
            import sys
            from ctypes import wintypes

            if sys.platform == "win32":
                msg = ctypes.cast(int(message), ctypes.POINTER(wintypes.MSG)).contents
                if msg.message == WM_POWERBROADCAST and msg.wParam in (
                    PBT_APMRESUMEAUTOMATIC,
                    PBT_APMRESUMESUSPEND,
                ):
                    QTimer.singleShot(3000, self.pane.refresh_on_wake)
        except Exception:
            pass
        return super().nativeEvent(event_type, message)

    def hideEvent(self, event):
        if hasattr(self, "dock"):
            self.dock.remove()
        super().hideEvent(event)
