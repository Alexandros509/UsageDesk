"""A non-activating companion to the primary Windows taskbar."""
from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QApplication, QToolButton, QWidget

from .applog import AppLog
from .formatting import reset_countdown
from .i18n import tr
from .monitors import keep_on_screen
from .quota_paint import countdown_width, draw_right, paint_heading, paint_pair, ui_font
from .quota_view import brief, pair_tooltip
from .taskbar_layout import Taskbar, plan_taskbar
from .windows_shell import Shell, read_shell, restore_if_covered, watch_taskbar_activation


def layout(screen, shell, count, options):
    state = Taskbar(shell.bar.getRect(), shell.tray, shell.occupied, shell.hidden, shell.fullscreen)
    result = plan_taskbar(screen.getRect(), state, count, options)
    return QRect(*result) if result else None


def paint_backplate(painter, rect, *, light=False):
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setBrush(QColor('#fbfdff' if light else '#0e1624'))
    painter.setPen(QPen(QColor('#859bb4' if light else '#53637a'), 1))
    painter.drawRoundedRect(QRectF(rect).adjusted(.5, .5, -.5, -.5), 12, 12)
    painter.restore()


def usage_width(pair):
    return max(190, 96 + countdown_width(pair, ui_font(13, True)) + 14)


def paint_usage(p, pair, bar):
    light = bar.colors()[1].lightness() >= 128
    width = usage_width(pair)
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    p.setPen(QColor('#008674' if light else '#54cfba'))
    p.setBrush(QColor('#ffffff' if light else '#151e2e'))
    p.drawRoundedRect(QRectF(.5, .5, width - 1, 107), 12, 12)
    paint_pair(p, QRectF(10, 10, 34, 34), pair, bar, raised=True)
    p.setPen(QColor('#192c40' if light else '#f4f8ff'))
    p.setFont(ui_font(13, True))
    mode = tr('잔량') if bar.options.quota_display == 'remaining' else tr('사용량')
    paint_heading(p, 54, 31, pair, mode, bar.options, light=light)
    for j, (label, quota) in enumerate((('5h', pair.five), ('7d', pair.week))):
        top = 65+j*24
        p.setPen(QColor('#506581' if light else '#a4b8d3'))
        p.drawText(14, top, label)
        p.setPen(QColor('#192c40' if light else '#f4f8ff'))
        draw_right(p, 86, top, brief(pair, quota, bar.options))
        countdown = reset_countdown(quota) if quota else '—'
        draw_right(p, width - 14, top, countdown)
    p.restore()


class UsageTip(QWidget):
    def __init__(self, strip):
        super().__init__(strip, Qt.ToolTip | Qt.FramelessWindowHint | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setFixedSize(190, 108)
        self.controller = strip.controller

    def paintEvent(self, event):
        with QPainter(self) as painter:
            paint_usage(painter, self.pair, self.controller.bar)


class ServiceButton(QToolButton):
    def __init__(self, strip, key):
        super().__init__(strip)
        self.strip, self.key = strip, key
        self.setCursor(Qt.PointingHandCursor)
        self.clicked.connect(lambda: strip.open_detail(key))

    def paintEvent(self, event):
        controller = self.strip.controller
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setRenderHint(QPainter.SmoothPixmapTransform)
            if self.underMouse():
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor(127, 151, 180, 75))
                painter.drawRoundedRect(self.rect(), 8, 8)
            paint_pair(painter, QRectF(self.rect()), controller.task_services[self.key],
                       controller.bar, raised=self.strip.raised)

    def event(self, event):
        if event.type() == QEvent.ToolTip:
            return True  # The strip owns one hover card shared by all buttons.
        return super().event(event)

    def enterEvent(self, event):
        super().enterEvent(event)
        self.strip.dismiss()
        self.strip.hovered = self
        self.strip.delay.start()

    def leaveEvent(self, event):
        if self.strip.hovered is self:
            self.strip.dismiss()
        super().leaveEvent(event)


class TaskStrip(QWidget):
    def __init__(self, controller, probe=read_shell):
        # Windows hides owned tools on minimize without updating Qt's isVisible().
        # CompactSurfaces owns the strip's lifetime independently of the settings window.
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint |
                         Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_QuitOnClose, False)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.probe = probe
        self.controller = controller
        self.raised = False
        self.hovered = None
        self.delay = QTimer(self, singleShot=True, interval=220)
        self.delay.timeout.connect(self.show_usage)
        self.tip = UsageTip(self)
        self.buttons = {}
        self.timer = QTimer(self, interval=750)
        self.timer.timeout.connect(self.place)
        self.activation = QTimer(self, singleShot=True, interval=0)
        self.activation.timeout.connect(self.check_coverage)
        self.stop_watching = None
        self.failed = False

    def sync(self, keys):
        if tuple(keys) != tuple(self.buttons):
            self.dismiss()
            for button in self.buttons.values():
                button.hide()
                button.deleteLater()
            self.buttons.clear()
            for key in keys:
                button = ServiceButton(self, key)
                self.buttons[key] = button
                button.show()
        for key, button in self.buttons.items():
            pair = self.controller.task_services[key]
            button.setToolTip(pair_tooltip(pair, self.controller.bar.options))
            button.setAccessibleName(button.toolTip())
            button.update()
        self.place()
        if self.tip.isVisible():
            self.show_usage()
        if keys:
            self.timer.start()
        else:
            self.timer.stop()

    def dismiss(self):
        self.delay.stop()
        self.hovered = None
        self.tip.hide()

    def show_usage(self):
        button = self.hovered
        if button is None or not button.isVisible():
            return
        self.tip.pair = self.controller.task_services[button.key]
        self.tip.setFixedSize(usage_width(self.tip.pair), 108)
        self.tip.setAccessibleName(button.toolTip())
        self.tip.update()
        area = self.screen().availableGeometry()
        rect = self.tip.rect()
        rect.moveCenter(button.mapToGlobal(button.rect().center()))
        rect.moveBottom(self.geometry().top()-7)
        if rect.top() < area.top():
            rect.moveTop(self.geometry().bottom()+7)
        self.tip.move(keep_on_screen(rect, area))
        self.tip.show()

    def showEvent(self, event):
        super().showEvent(event)
        if QApplication.platformName() == 'windows' and not self.stop_watching:
            try:
                self.stop_watching = watch_taskbar_activation(self.activation.start)
            except OSError:
                AppLog.warning('Display', 'Taskbar activation unavailable, using periodic checks')

    def hideEvent(self, event):
        if self.stop_watching:
            self.stop_watching()
            self.stop_watching = None
        self.activation.stop()
        self.dismiss()
        super().hideEvent(event)

    def check_coverage(self):
        if self.raised or not self.isVisible() or QApplication.activePopupWidget():
            return
        try:
            restore_if_covered(int(self.winId()))
        except OSError:
            # Explorer can restart between the geometry probe and the hit test.
            return

    def paintEvent(self, event):
        if self.raised:
            with QPainter(self) as painter:
                paint_backplate(painter, self.rect(), light=self.controller.bar.colors()[1].lightness() >= 128)

    def open_detail(self, key):
        self.dismiss()
        self.controller.show_popup('service:'+key, self.buttons[key].mapToGlobal(QPoint()), 'taskbar')

    def place(self):
        screen = QApplication.primaryScreen()
        if not screen or not self.buttons:
            self.hide()
            return
        bounds = screen.geometry()
        try:
            shell = self.probe(screen)
            self.failed = False
        except OSError as exc:
            shell = None
            if not self.failed:
                AppLog.warning('Display', f'Taskbar geometry unavailable: {type(exc).__name__}')
                self.failed = True
        if shell is None:
            area = screen.availableGeometry()
            shell = Shell(QRect(area.left(), area.bottom()+1, area.width(), 44), area.right(), area.right())
        options = self.controller.bar.options
        target = layout(bounds, shell, len(self.buttons), options)
        if target is None:
            self.hide()
            return
        self.raised = not shell.bar.intersects(target)
        frame = target.adjusted(-4, -3, 4, 3).intersected(bounds) if self.raised else target
        moved = self.geometry() != frame or not self.isVisible()
        if moved:
            self.dismiss()
            self.setGeometry(frame)
            self.update()
        side = target.height()
        for i, button in enumerate(self.buttons.values()):
            button.setGeometry(target.x()-frame.x()+i*(side+options.dock_gap), target.y()-frame.y(), side, side)
        if not self.isVisible():
            self.show()
        if QApplication.platformName() == 'windows' and not QApplication.activePopupWidget():
            if moved:
                self.raise_()
            else:
                self.check_coverage()
