"""A non-activating companion to the primary Windows taskbar."""
from dataclasses import dataclass

from PySide6.QtCore import QPoint, QRect, Qt, QTimer
from PySide6.QtWidgets import QApplication, QToolButton, QWidget

from .applog import AppLog
from .quota_view import pair_tooltip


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
    if options.dock_shrink and count*size+(count-1)*gap > free:
        size = max(20, min(size, (free-(count-1)*gap)//count))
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


class TaskStrip(QWidget):
    def __init__(self, controller):
        super().__init__(controller.bar.owner, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint |
                         Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.controller = controller
        self.buttons = {}
        self.timer = QTimer(self, interval=750)
        self.timer.timeout.connect(self.place)
        self.failed = False

    def sync(self, keys):
        if tuple(keys) != tuple(self.buttons):
            for button in self.buttons.values():
                button.hide()
                button.deleteLater()
            self.buttons.clear()
            for key in keys:
                button = QToolButton(self)
                button.setCursor(Qt.PointingHandCursor)
                button.setStyleSheet('QToolButton{background:transparent;border:0;padding:0}'
                                     'QToolButton:hover{background:rgba(127,151,180,75);border-radius:8px}')
                button.clicked.connect(lambda _, k=key: self.open_detail(k))
                self.buttons[key] = button
                button.show()
        for key, button in self.buttons.items():
            pair = self.controller.services[key]
            button.setToolTip(pair_tooltip(pair, self.controller.bar.options))
            button.setAccessibleName(button.toolTip())
            button.setIcon(self.controller.icon(pair))
        self.place()
        if keys:
            self.timer.start()
        else:
            self.timer.stop()

    def open_detail(self, key):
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
        moved = self.geometry() != target or not self.isVisible()
        if self.geometry() != target:
            self.setGeometry(target)
        side = target.height()
        for i, button in enumerate(self.buttons.values()):
            button.setGeometry(i*(side+options.dock_gap), 0, side, side)
            button.setIconSize(button.size())
        if not self.isVisible():
            self.show()
        if moved and QApplication.platformName() == 'windows' and not QApplication.activePopupWidget():
            self.raise_()
