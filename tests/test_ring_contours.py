"""Circular quota tracks must not grow as progress crosses a quadrant."""

import pytest
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication

from usagedesk.bar import service_icon
from usagedesk.quota_paint import gauge_icon_ratio
from usagedesk.shapes import paint_double_gauge, paint_quota_gauge


def render(size, amount, *, bold=False, shape=None, dpr=1):
    pixels = round(size * dpr)
    image = QImage(pixels, pixels, QImage.Format_ARGB32_Premultiplied)
    image.setDevicePixelRatio(dpr)
    image.fill(Qt.transparent)
    with QPainter(image) as p:
        rect = QRectF(0, 0, size, size)
        if shape:
            paint_quota_gauge(p, rect.adjusted(3, 3, -3, -3), shape, QColor('gray'),
                              QColor('red'), 0, amount / 100)
        else:
            paint_double_gauge(p, rect, amount, amount, bold=bold, week_color=QColor('red'))
    return image


@pytest.mark.parametrize('size', [16, 24, 32, 34, 36, 38, 48, 50, 64, 76])
@pytest.mark.parametrize('bold,dpr', [(False, 1), (True, 1.25), (False, 1.5), (True, 2)])
def test_progress_preserves_both_contours(size, bold, dpr):
    def mask(value):
        return render(size, value, bold=bold, dpr=dpr).convertToFormat(QImage.Format_Alpha8)
    empty = mask(0)
    for amount in (1, 24, 25, 26, 27, 28, 49, 50, 51, 74, 75, 76, 99, 100):
        assert mask(amount) == empty


@pytest.mark.parametrize('shape', ['circle', 'split_plus', 'split_x', 'dashed_circle'])
def test_bar_track_keeps_its_outline(shape):
    def mask(value):
        return render(25, value, shape=shape).convertToFormat(QImage.Format_Alpha8)
    for value in (25, 27, 39, 75, 100):
        assert mask(0) == mask(value)


def test_weekly_clockwise_fill_and_four_gaps():
    image = render(64, 25)
    for x, y in [(32, 5), (58, 32), (32, 58), (5, 32)]:
        assert image.pixelColor(x, y).alpha() < 64
    assert image.pixelColor(51, 13) == QColor('red')
    assert image.pixelColor(51, 51).alpha() > 220
    assert image.pixelColor(51, 51).red() < 150


@pytest.mark.parametrize('provider,five,side', [
    ('claude', True, 10), ('codex', False, 14), ('antigravity', True, 14), ('grok', False, 15),
])
def test_service_artwork_stays_centered_across_surfaces(provider, five, side):
    _app = QApplication.instance() or QApplication([])
    icon = service_icon(provider)
    ratio = gauge_icon_ratio(provider, five)
    assert ratio * 36 == pytest.approx(side)
    clear = QColor(Qt.transparent)
    for size in (16, 24, 30, 34, 35, 36, 38, 48, 50, 76):
        for dpr in (1, 1.25, 1.5, 2):
            n = round(size * dpr)
            image = QImage(n, n, QImage.Format_ARGB32_Premultiplied)
            image.setDevicePixelRatio(dpr)
            image.fill(Qt.transparent)
            with QPainter(image) as painter:
                paint_double_gauge(painter, QRectF(0, 0, size, size), 35, 74, image=icon,
                                   icon_ratio=ratio, five_present=five, track_color=clear,
                                   five_color=clear, week_color=clear)
            mask = image.convertToFormat(QImage.Format_Alpha8)
            alpha = bytes(mask.constBits())
            rows = [alpha[i:i+n] for i in range(0, len(alpha), mask.bytesPerLine())]
            for axis in (rows, zip(*rows, strict=True)):
                weights = list(map(sum, axis))
                center = sum((i + .5) * w for i, w in enumerate(weights)) / sum(weights)
                assert center == pytest.approx(size * dpr / 2, abs=.1)
