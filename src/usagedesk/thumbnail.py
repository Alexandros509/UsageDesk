"""Windows DWM taskbar preview. Keep the normal window preview as fallback."""
import ctypes
from ctypes import wintypes

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter

from .applog import AppLog
from .formatting import reset_countdown
from .i18n import tr
from .quota_paint import countdown_width, draw_right, paint_heading, paint_pair, ui_font
from .quota_view import brief


def preview(pair, controller):
    bar = controller.bar
    light = bar.colors()[1].lightness() >= 128
    width = max(280, 198 + countdown_width(pair, ui_font(13)) + 14)
    image = QImage(width, 134, QImage.Format_ARGB32_Premultiplied)
    image.fill(QColor('#f8fbff' if light else '#111927'))
    with QPainter(image) as p:
        paint_pair(p, QRectF(15, 29, 76, 76), pair, bar)
        p.setPen(QColor('#192c40' if light else '#f1f6ff'))
        p.setFont(ui_font(17, True))
        mode = tr('잔량') if bar.options.quota_display == 'remaining' else tr('사용량')
        paint_heading(p, 105, 31, pair, mode, bar.options, light=light)
        for i, (period, quota) in enumerate((('5h', pair.five), ('7d', pair.week))):
            y = 65 + i * 33
            p.setPen(QColor('#506581' if light else '#9baec9'))
            p.setFont(ui_font(13))
            p.drawText(105, y, period)
            if quota:
                draw_right(p, width - 14, y, reset_countdown(quota))
            p.setPen(QColor('#192c40' if light else '#ffffff'))
            p.setFont(ui_font(16, True))
            draw_right(p, 184, y, brief(pair, quota, bar.options))
        if pair.snapshot is None:
            p.setFont(ui_font(12))
            p.drawText(14, 124, p.fontMetrics().elidedText(pair.status, Qt.ElideRight, width - 28))
    return image


class Thumbnail:
    def __init__(self, hwnd):
        self.hwnd = wintypes.HWND(hwnd)
        self.dwm = ctypes.windll.dwmapi
        self.enabled = False
        self.configure(True)

    def configure(self, enable):
        flag = wintypes.BOOL(enable)
        for attribute in (7, 10):  # FORCE_ICONIC_REPRESENTATION, HAS_ICONIC_BITMAP
            result = self.dwm.DwmSetWindowAttribute(self.hwnd, attribute, ctypes.byref(flag), ctypes.sizeof(flag))
            if result and enable:
                self.disable()
                return
        self.enabled = enable

    def disable(self):
        self.configure(False)
        AppLog.warning('Display', 'DWM thumbnail unavailable, using native window preview')

    def invalidate(self):
        if self.enabled and self.dwm.DwmInvalidateIconicBitmaps(self.hwnd):
            self.disable()

    def handle(self, message, pair, controller):
        if not self.enabled:
            return False
        msg = wintypes.MSG.from_address(int(message))
        if msg.message != 0x0323:  # WM_DWMSENDICONICTHUMBNAIL
            return False
        w, h = (msg.lParam >> 16) & 65535, msg.lParam & 65535
        if not w or not h:
            return False
        image = preview(pair, controller).scaled(w, h, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        handle = wintypes.HBITMAP(image.toHBITMAP())
        if handle:
            try:
                if not self.dwm.DwmSetIconicThumbnail(self.hwnd, handle, 0):
                    return True
            finally:
                ctypes.windll.gdi32.DeleteObject(handle)
        self.disable()
        return False
