"""Convert Windows shell coordinates to Qt logical pixels."""

from dataclasses import dataclass

from PySide6.QtCore import QRect
from PySide6.QtWidgets import QApplication


@dataclass(frozen=True)
class Shell:
    bar: QRect
    tray: int
    occupied: int
    hidden: bool = False
    fullscreen: bool = False


def restore_if_covered(hwnd: int) -> None:
    """Restore the strip only when Explorer covers it, without stealing focus."""
    import pywintypes
    import win32con as flags
    import win32gui as win

    try:
        left, top, _, bottom = win.GetWindowRect(hwnd)
        # First button center in native pixels, including on mixed-DPI monitors.
        hit = win.WindowFromPoint((left + (bottom - top) // 2, (top + bottom) // 2))
        if not hit or hit == hwnd:
            return
        if win.GetAncestor(hit, flags.GA_ROOT) == win.FindWindow("Shell_TrayWnd", None):
            win.SetWindowPos(hwnd, flags.HWND_TOPMOST, 0, 0, 0, 0,
                             flags.SWP_NOSIZE | flags.SWP_NOMOVE | flags.SWP_NOACTIVATE)
    except pywintypes.error as exc:
        raise OSError("Taskbar hit test unavailable") from exc


def read_shell(screen):
    if QApplication.platformName() != "windows":
        return None
    import pywintypes

    try:
        return _read_windows_shell(screen)
    except pywintypes.error as exc:
        raise OSError("Windows taskbar unavailable") from exc


def _read_windows_shell(screen):
    import win32gui as win

    bounds = screen.geometry()
    scale = screen.devicePixelRatio()
    handle = win.FindWindow("Shell_TrayWnd", None)
    if not handle:
        return None

    def rect(hwnd):
        x, y, right, bottom = win.GetWindowRect(hwnd)
        return QRect(
            bounds.x() + round((x - bounds.x()) / scale),
            bounds.y() + round((y - bounds.y()) / scale),
            round((right - x) / scale),
            round((bottom - y) / scale),
        )

    bar = rect(handle)
    hidden = not win.IsWindowVisible(handle) or bar.intersected(bounds).height() < 5
    tray = win.FindWindowEx(handle, 0, "TrayNotifyWnd", None)
    tasks = win.FindWindowEx(handle, 0, "ReBarWindow32", None)
    tray_x = rect(tray).left() if tray else bounds.right() + 1
    busy = tray_x
    if tasks and tray and win.IsWindowVisible(tasks):
        row = rect(tasks)
        busy = row.right() + 5
        # On centered Windows 11 bars the legacy task list can omit pinned items.
        if row.left() - bounds.left() > 80:
            busy = max(busy, bounds.right() - (row.left() - bounds.left()) + 5)
    foreground = win.GetForegroundWindow()
    full = bool(
        foreground
        and win.GetClassName(foreground) not in ("WorkerW", "Progman", "Shell_TrayWnd")
        and rect(foreground).contains(bounds)
    )
    if bar.height() > bar.width() or not tray:
        bar = QRect(bounds.x(), screen.availableGeometry().bottom() + 1, bounds.width(), 44)
        tray_x = busy = screen.availableGeometry().right() + 1
    return Shell(bar, tray_x, busy, hidden, full)
