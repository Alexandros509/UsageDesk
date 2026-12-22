"""Circular quota tracks must not grow as progress crosses a quadrant."""

import pytest
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter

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
