from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen

from .formatting import reset_countdown, resolve_limit_color_hex
from .quota_view import value
from .shapes import paint_double_gauge

SERVICE_COLORS = {'claude': '#ffa373', 'codex': '#60dfcb', 'antigravity': '#77adff',
                  'grok': '#d1b0ff'}
_LIGHT_COLORS = {'claude': '#a64013', 'codex': '#00695d', 'antigravity': '#2158ab',
                 'grok': '#7041a5'}


def label_color(provider, options, *, light=False):
    default = '#202633' if light else '#f3f5f8'
    palette = _LIGHT_COLORS if light else SERVICE_COLORS
    return QColor(default if options.theme == 'mono' else palette.get(provider, default))


def paint_heading(painter, x, y, pair, mode, options, *, light=False):
    painter.setPen(label_color(pair.provider, options, light=light))
    painter.drawText(x, y, pair.label)
    painter.setPen(QColor('#485c74' if light else '#d2dbea'))
    painter.drawText(x + painter.fontMetrics().horizontalAdvance(pair.label), y, '  ·  ' + mode)


def ui_font(size, bold=False):
    font = QFont('Segoe UI')
    font.setPixelSize(size)
    font.setWeight(QFont.DemiBold if bold else QFont.Normal)
    return font


def draw_right(painter, right, baseline, text):
    """Align values to the same right edge regardless of digit count."""
    painter.drawText(right - painter.fontMetrics().horizontalAdvance(text), baseline, text)


def countdown_width(pair, font):
    metrics = QFontMetrics(font)
    return max((metrics.horizontalAdvance(reset_countdown(q))
                for q in (pair.five, pair.week) if q), default=0)


def panel(widget, radius):
    fg, bg, border = widget.controller.bar.colors()
    painter = QPainter(widget)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(QPen(border, 1))
    painter.setBrush(bg)
    painter.drawRoundedRect(QRectF(widget.rect()).adjusted(.5, .5, -.5, -.5), radius, radius)
    painter.end()


def service_image(bar, pair):
    return bar.service_images[pair.provider]


def gauge_icon_ratio(provider, five_present):
    # Optical sizes on a 36 px gauge. Gemini's open star fits closer to the inner
    # ring than the rounded square tiles, whose corners need extra clearance.
    if five_present:
        return (14 if provider == 'antigravity' else 10) / 36
    return (14 if provider == 'codex' else 15) / 36


def paint_pair(painter, rect, pair, bar, *, raised=False):
    foreground, background, border = bar.colors()
    if raised and background.lightness() >= 128:
        border = QColor('#b9c7d7')
    elif raised:
        foreground, border = QColor('#f3f7ff'), QColor('#3c485c')
    def color(quota, default):
        if quota is None:
            return QColor(default)
        options = bar.options
        return QColor(resolve_limit_color_hex(
            quota, pair.provider, pair.snapshot,
            color_mode='mono' if options.theme == 'mono' else options.ring_color_mode,
            custom_colors={'5h': options.color_5h, '7d': options.color_7d,
                           'model': options.color_model, 'extra': options.color_extra},
            mono_hex=foreground.name(),
        ))
    paint_double_gauge(
        painter, QRectF(rect), value(pair, pair.five, bar.options), value(pair, pair.week, bar.options),
        five_present=pair.five is not None, week_present=pair.week is not None,
        five_color=color(pair.five, '#63d9bc'), week_color=color(pair.week, '#a3b8f5'),
        track_color=border, image=service_image(bar, pair), bold=raised,
        icon_ratio=gauge_icon_ratio(pair.provider, pair.five is not None),
    )
    painter.setPen(foreground)
