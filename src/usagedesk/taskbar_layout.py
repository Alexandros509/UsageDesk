"""Taskbar placement in logical pixels. Bounds are (x, y, width, height)."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Taskbar:
    bar: tuple[int, int, int, int]
    tray: int
    occupied: int
    hidden: bool = False
    fullscreen: bool = False


def plan_taskbar(screen: tuple[int, int, int, int], shell: Taskbar, count: int, options):
    if (
        not count
        or (shell.fullscreen and options.dock_fullscreen)
        or (shell.hidden and options.dock_hide)
    ):
        return None
    left, top, width, height = screen
    _, bar_y, _, bar_height = shell.bar
    gap = options.dock_gap
    right = min(left + width, shell.tray) - options.dock_margin
    size = min(options.dock_size, max(20, bar_height - 4))
    free = right - shell.occupied
    candidate = (free - (count - 1) * gap) // count
    if options.dock_shrink and 20 <= candidate < size:
        size = candidate
    span = count * size + (count - 1) * gap
    x = max(left, right - span)
    if span <= free and not shell.hidden and bar_height >= size:
        y = bar_y + (bar_height - size) // 2
    # QRect centers use inclusive edges and truncate towards zero on negative monitors.
    elif int((2 * bar_y + bar_height - 1) / 2) < int((2 * top + height - 1) / 2):
        y = bar_y + bar_height + 4
    else:
        y = bar_y - size - 4
    return x, min(top + height - size, max(top, y)), span, size
