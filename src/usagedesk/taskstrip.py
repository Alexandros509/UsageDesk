"""A non-activating companion to the primary Windows taskbar."""
from dataclasses import dataclass

from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QApplication, QToolButton, QWidget

from .applog import AppLog
from .formatting import reset_countdown
from .i18n import tr
from .monitors import keep_on_screen
from .quota_paint import paint_pair, ui_font
from .quota_view import brief, pair_tooltip


@dataclass(frozen=True)
class Shell:
    bar: QRect
    tray: int
    occupied: int
    hidden: bool = False
    fullscreen: bool = False


def layout(screen, shell, count, options):
    if not count or (shell.fullscreen and options.dock_fullscreen) or (shell.hidden and options.dock_hide):
        return None
    bar = shell.bar
    gap = options.dock_gap
    right = min(screen.right()+1, shell.tray) - options.dock_margin
    size = min(options.dock_size, max(20, bar.height()-4))
    free = right-shell.occupied
    candidate = (free-(count-1)*gap)//count
    if options.dock_shrink and 20 <= candidate < size:
        size = candidate
    width = count*size+(count-1)*gap
    x = max(screen.left(), right-width)
    if width <= free and not shell.hidden and bar.height() >= size:
        y = bar.y()+(bar.height()-size)//2
    elif bar.center().y() < screen.center().y():
        y = bar.bottom()+5
    else:
        y = bar.top()-size-4
    y = min(screen.bottom()-size+1, max(screen.top(), y))
    return QRect(x, y, width, size)


def read_shell(screen):
    import win32gui as win

    bounds = screen.geometry()
    scale = screen.devicePixelRatio()
    handle = win.FindWindow('Shell_TrayWnd', None)
    if not handle:
        return None

    def rect(hwnd):
        x, y, right, bottom = win.GetWindowRect(hwnd)
        return QRect(bounds.x()+round((x-bounds.x())/scale), bounds.y()+round((y-bounds.y())/scale),
                     round((right-x)/scale), round((bottom-y)/scale))

    bar = rect(handle)
    hidden = not win.IsWindowVisible(handle) or bar.intersected(bounds).height() < 5
    tray = win.FindWindowEx(handle, 0, 'TrayNotifyWnd', None)
    tasks = win.FindWindowEx(handle, 0, 'ReBarWindow32', None)
    tray_x = rect(tray).left() if tray else bounds.right()+1
    busy = tray_x
    if tasks and tray and win.IsWindowVisible(tasks):
        row = rect(tasks)
        busy = row.right()+5
        # On centered Windows 11 bars the legacy task list can omit pinned items.
        if row.left()-bounds.left() > 80:
            busy = max(busy, bounds.right()-(row.left()-bounds.left())+5)
    foreground = win.GetForegroundWindow()
    full = bool(foreground and win.GetClassName(foreground) not in
                ('WorkerW', 'Progman', 'Shell_TrayWnd') and rect(foreground).contains(bounds))
    if bar.height() > bar.width() or not tray:
        bar = QRect(bounds.x(), screen.availableGeometry().bottom()+1, bounds.width(), 44)
        tray_x = busy = screen.availableGeometry().right()+1
    return Shell(bar, tray_x, busy, hidden, full)


def paint_backplate(painter, rect):
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setBrush(QColor('#0e1624'))
    painter.setPen(QPen(QColor('#53637a'), 1))
    painter.drawRoundedRect(QRectF(rect).adjusted(.5, .5, -.5, -.5), 12, 12)
    painter.restore()


def paint_usage(p, pair, bar):
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    p.setPen(QColor('#54cfba'))
    p.setBrush(QColor('#151e2e'))
    p.drawRoundedRect(QRectF(.5, .5, 219, 107), 12, 12)
    paint_pair(p, QRectF(10, 10, 34, 34), pair, bar, raised=True)
    p.setPen(QColor('#f4f8ff'))
    p.setFont(ui_font(13, True))
    mode = tr('잔량') if bar.options.quota_display == 'remaining' else tr('사용량')
    p.drawText(54, 31, pair.label+'  ·  '+mode)
    for j, (label, quota) in enumerate((('5h', pair.five), ('7d', pair.week))):
        top = 65+j*24
        p.setPen(QColor('#a4b8d3'))
        p.drawText(14, top, label)
        p.setPen(QColor('#f4f8ff'))
        p.drawText(50, top, brief(pair, quota, bar.options))
        countdown = reset_countdown(quota) if quota else '—'
        p.drawText(104, top, p.fontMetrics().elidedText(countdown, Qt.ElideRight, 108))
    p.restore()


class UsageTip(QWidget):
    def __init__(self, strip):
        super().__init__(strip, Qt.ToolTip | Qt.FramelessWindowHint | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setFixedSize(220, 108)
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
            paint_pair(painter, QRectF(self.rect()), controller.services[self.key],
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
    def __init__(self, controller):
        super().__init__(controller.bar.owner, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint |
                         Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.controller = controller
        self.raised = False
        self.hovered = None
        self.delay = QTimer(self, singleShot=True, interval=220)
        self.delay.timeout.connect(self.show_usage)
        self.tip = UsageTip(self)
        self.buttons = {}
        self.timer = QTimer(self, interval=750)
        self.timer.timeout.connect(self.place)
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
            pair = self.controller.services[key]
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
        self.tip.pair = self.controller.services[button.key]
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

    def hideEvent(self, event):
        self.dismiss()
        super().hideEvent(event)

    def paintEvent(self, event):
        if self.raised:
            with QPainter(self) as painter:
                paint_backplate(painter, self.rect())

    def open_detail(self, key):
        self.dismiss()
        self.controller.show_popup('service:'+key, self.buttons[key].mapToGlobal(QPoint()))

    def place(self):
        screen = QApplication.primaryScreen()
        if not screen or not self.buttons:
            self.hide()
            return
        bounds = screen.geometry()
        shell = None
        if QApplication.platformName() == 'windows':
            import pywintypes
            try:
                shell = read_shell(screen)
                self.failed = False
            except (pywintypes.error, OSError) as exc:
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
        if moved and QApplication.platformName() == 'windows' and not QApplication.activePopupWidget():
            self.raise_()
