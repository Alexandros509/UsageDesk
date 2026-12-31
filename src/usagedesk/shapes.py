"""Vector shape paths for quota gauges and pace-graph markers.

Geometry adapted from Usage4Claude IconShapePaths (MIT); see licenses/Usage4Claude-MIT.txt.
"""

from __future__ import annotations

import math
from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen


def _color_sector(painter, bounds, start, span, color):
    """Recolor an opaque track without adding coverage at antialiased edges."""
    if span <= 0:
        return
    painter.setCompositionMode(QPainter.CompositionMode_SourceIn)
    painter.setPen(Qt.NoPen)
    painter.setBrush(color)
    painter.drawPie(bounds.adjusted(-2, -2, 2, 2), start, -span)


def _physical_size(painter, size):
    scale = painter.deviceTransform()
    return max(1, round(size * math.hypot(scale.m11(), scale.m12())))


@lru_cache(maxsize=128)
def _ring_layer(pixels, bold, track, rings):
    """Cut both progress and track from the same disk, including at quadrant seams."""
    size = pixels * 4
    layer = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
    layer.fill(Qt.transparent)
    with QPainter(layer) as p:
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        for weekly, amount, color in rings:
            radius = size * (.42 if weekly else .26)
            width = size * ((.08 if bold else .055) if weekly else (.09 if bold else .065))
            outer = size / 2 - radius - width / 2
            disk = QRectF(outer, outer, size - 2 * outer, size - 2 * outer)
            p.setCompositionMode(QPainter.CompositionMode_Source)
            p.setBrush(QColor.fromRgba(track))
            p.drawEllipse(disk)
            _color_sector(p, disk, 90 * 16, amount, QColor.fromRgba(color))
            p.setCompositionMode(QPainter.CompositionMode_Clear)
            if weekly:
                for angle in range(0, 360, 90):
                    p.drawPie(disk.adjusted(-2, -2, 2, 2), angle * 16 - 52, 104)
            p.drawEllipse(disk.adjusted(width, width, -width, -width))
    return layer.scaled(pixels, pixels, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)


@lru_cache(maxsize=128)
def _icon_layer(image, pixels, ratio):
    """Downsample the artwork on a transparent square with the same center as the rings."""
    size = pixels * 4
    layer = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
    layer.fill(Qt.transparent)
    side = 2 * round(size * ratio / 2)
    offset = (size - side) // 2
    with QPainter(layer) as painter:
        painter.drawPixmap(offset, offset, image.scaled(side, side, Qt.IgnoreAspectRatio,
                                                       Qt.SmoothTransformation))
    return layer.scaled(pixels, pixels, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)


def paint_double_gauge(painter, rect, five, week, *, five_present=True, week_present=True,
                       five_color=None, week_color=None, track_color=None, image=None, bold=False,
                       icon_ratio=None):
    """Inner solid 5h and outer segmented weekly arcs; missing periods stay absent."""
    painter.save()
    five_color = five_color or QColor('#63d9bc')
    week_color = week_color or QColor('#a3b8f5')
    track_color = track_color or QColor('#46505f')
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setBrush(Qt.NoBrush)
    size = min(rect.width(), rect.height())
    rect = QRectF(rect.center().x() - size / 2, rect.center().y() - size / 2, size, size)
    rings = tuple(
        (weekly, round(min(100, max(0, value or 0)) * 3.6 * 16), color.rgba())
        for weekly, present, value, color in (
            (True, week_present, week, week_color), (False, five_present, five, five_color)
        ) if present
    )
    pixels = _physical_size(painter, size)
    painter.setRenderHint(QPainter.SmoothPixmapTransform)
    painter.drawImage(rect, _ring_layer(pixels, bold, track_color.rgba(), rings))
    if image is not None:
        ratio = icon_ratio if icon_ratio is not None else (.28 if five_present else .42)
        painter.drawImage(rect, _icon_layer(image, pixels, ratio))
    painter.restore()


def circle_path(rect: QRectF) -> QPainterPath:
    """Clockwise circle starting at 12 o'clock."""
    path = QPainterPath()
    path.arcMoveTo(rect, 90.0)
    path.arcTo(rect, 90.0, -360.0)
    return path


def rounded_square_path(rect: QRectF) -> QPainterPath:
    """Clockwise rounded square starting from top midpoint (Model 1, e.g. Opus/Fable)."""
    cx, cy = rect.center().x(), rect.center().y()
    s = min(rect.width(), rect.height()) / 2.0
    r = s * 0.4
    path = QPainterPath()
    path.moveTo(cx, cy - s)
    path.lineTo(cx + s - r, cy - s)
    path.arcTo(QRectF(cx + s - 2 * r, cy - s, 2 * r, 2 * r), 90.0, -90.0)
    path.lineTo(cx + s, cy + s - r)
    path.arcTo(QRectF(cx + s - 2 * r, cy + s - 2 * r, 2 * r, 2 * r), 0.0, -90.0)
    path.lineTo(cx - s + r, cy + s)
    path.arcTo(QRectF(cx - s, cy + s - 2 * r, 2 * r, 2 * r), -90.0, -90.0)
    path.lineTo(cx - s, cy - s + r)
    path.arcTo(QRectF(cx - s, cy - s, 2 * r, 2 * r), 180.0, -90.0)
    path.closeSubpath()
    return path


def chamfered_square_path(rect: QRectF) -> QPainterPath:
    """Clockwise rounded square with chamfered top-right corner (Model 2, e.g. Sonnet)."""
    cx, cy = rect.center().x(), rect.center().y()
    s = min(rect.width(), rect.height()) / 2.0
    r = s * 0.4
    cut = s * 0.55
    path = QPainterPath()
    path.moveTo(cx, cy - s)
    path.lineTo(cx + s - cut, cy - s)
    path.lineTo(cx + s, cy - s + cut)
    path.lineTo(cx + s, cy + s - r)
    path.arcTo(QRectF(cx + s - 2 * r, cy + s - 2 * r, 2 * r, 2 * r), 0.0, -90.0)
    path.lineTo(cx - s + r, cy + s)
    path.arcTo(QRectF(cx - s, cy + s - 2 * r, 2 * r, 2 * r), -90.0, -90.0)
    path.lineTo(cx - s, cy - s + r)
    path.arcTo(QRectF(cx - s, cy - s, 2 * r, 2 * r), 180.0, -90.0)
    path.closeSubpath()
    return path


def hexagon_path(rect: QRectF) -> QPainterPath:
    """Flat-top clockwise hexagon (Extra Usage / Codex credits)."""
    cx, cy = rect.center().x(), rect.center().y()
    radius = min(rect.width(), rect.height()) / 2.0
    path = QPainterPath()
    for i in range(6):
        angle = math.radians(-60.0 + i * 60.0)
        pt = QPointF(cx + radius * math.cos(angle), cy + radius * math.sin(angle))
        if i == 0:
            path.moveTo(pt)
        else:
            path.lineTo(pt)
    path.closeSubpath()
    return path


def shape_path(shape: str, rect: QRectF) -> QPainterPath:
    if shape == "rounded_square":
        return rounded_square_path(rect)
    if shape == "chamfered_square":
        return chamfered_square_path(rect)
    if shape == "hexagon":
        return hexagon_path(rect)
    return circle_path(rect)


def split_circle_segments(
    mode: str,
    radius: float,
    stroke_width: float,
) -> list[tuple[float, float]]:
    """Return clockwise normalized [start, end] arc segments in [0, 1] (0 = 12 o'clock).

    - split_plus: 4 quadrants with crisp gaps centered on 12, 3, 6, 9 o'clock (+ cross)
    - split_x: 4 arcs with crisp gaps centered on 45, 135, 225, 315 degrees (X diagonal)
    """
    desired_open = max(1.9, stroke_width * 0.72)
    gap_deg = min(44.0, max(26.0, math.degrees((stroke_width + desired_open) / max(radius, 1.0))))
    h = (gap_deg / 2.0) / 360.0
    if mode == "split_x":
        return [
            (0.0, 0.125 - h),
            (0.125 + h, 0.375 - h),
            (0.375 + h, 0.625 - h),
            (0.625 + h, 0.875 - h),
            (0.875 + h, 1.0),
        ]
    # split_plus (+ cross): gaps at 0.0 (12h), 0.25 (3h), 0.50 (6h), 0.75 (9h)
    return [
        (h, 0.25 - h),
        (0.25 + h, 0.50 - h),
        (0.50 + h, 0.75 - h),
        (0.75 + h, 1.0 - h),
    ]


def _draw_arc_fraction(painter: QPainter, rect: QRectF, a: float, b: float) -> None:
    if b - a <= 0.002:
        return
    start_deg = 90.0 - a * 360.0
    span_deg = -(b - a) * 360.0
    painter.drawArc(rect, round(start_deg * 16), round(span_deg * 16))


@lru_cache(maxsize=128)
def _bar_ring(pixels, width_ratio, segments, track, color, start, span):
    size = pixels * 4
    layer = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
    layer.fill(Qt.transparent)
    with QPainter(layer) as p:
        p.setRenderHint(QPainter.Antialiasing)
        width = size * width_ratio
        bounds = QRectF(0, 0, size, size)
        arc = bounds.adjusted(width / 2, width / 2, -width / 2, -width / 2)
        p.setPen(QPen(QColor.fromRgba(track), width, Qt.SolidLine, Qt.RoundCap))
        if segments:
            for a, b in segments:
                _draw_arc_fraction(p, arc, a, b)
        else:
            p.drawEllipse(arc)
        _color_sector(p, bounds, start, span, QColor.fromRgba(color))
    return layer.scaled(pixels, pixels, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)


def _paint_bar_ring(painter, rect, mode, track, color, start, end, width):
    radius = min(rect.width(), rect.height()) / 2
    segments = []
    if mode != "circle":
        segments = split_circle_segments(mode, radius, width)
        if mode == "split_x":
            # Keep the top arc continuous across 12 o'clock.
            segments = [(segments[-1][0] - 1, segments[0][1]), *segments[1:-1]]
    if start is None or end is None:
        start = end = 0
    size = radius * 2 + width
    bounds = QRectF(0, 0, size, size)
    bounds.moveCenter(rect.center())
    layer = _bar_ring(_physical_size(painter, size), width / size, tuple(segments),
                      track.rgba(), color.rgba(), round((90 - 360 * start) * 16),
                      round((end - start) * 360 * 16))
    painter.setRenderHint(QPainter.SmoothPixmapTransform)
    painter.drawImage(bounds, layer)


def _subpath_trim(path: QPainterPath, start_frac: float, end_frac: float) -> QPainterPath:
    """Extract a proportional segment [start_frac, end_frac] along any closed QPainterPath."""
    a = min(1.0, max(0.0, start_frac))
    b = min(1.0, max(0.0, end_frac))
    if b - a <= 0.002:
        return QPainterPath()
    if b - a >= 0.998:
        return path
    steps = max(24, int(round((b - a) * 72)))
    result = QPainterPath()
    for i in range(steps + 1):
        t = a + (b - a) * (i / steps)
        pt = path.pointAtPercent(min(1.0, max(0.0, t)))
        if i == 0:
            result.moveTo(pt)
        else:
            result.lineTo(pt)
    return result


def paint_quota_gauge(
    painter: QPainter,
    rect: QRectF,
    shape: str,
    track_color: QColor,
    fill_color: QColor,
    start_frac: float | None,
    end_frac: float | None,
    *,
    stroke_width: float = 2.8,
    badge_text: str | None = None,
    text_color: QColor | None = None,
) -> None:
    """Paint a shape-coded progress gauge (circle/split_plus/split_x/square/chamfered/hexagon)."""
    painter.save()
    painter.setBrush(Qt.NoBrush)

    if badge_text is None and shape in {"circle", "split_plus", "split_x", "dashed_circle"}:
        _paint_bar_ring(
            painter, rect, shape, track_color, fill_color, start_frac, end_frac, stroke_width
        )
        painter.restore()
        return

    path = shape_path(shape, rect)
    track_pen = QPen(track_color, stroke_width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    painter.setPen(track_pen)
    painter.drawPath(path)

    if badge_text is not None:
        # Prepaid credit balance hexagon (no percentage arc; solid/tinted outline + balance text).
        outline_pen = QPen(fill_color, stroke_width * 0.85, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        painter.setPen(outline_pen)
        painter.drawPath(path)
        font = QFont(painter.font())
        size_pt = max(6.0, rect.height() * (0.34 if len(badge_text) <= 2 else 0.27))
        font.setPointSizeF(size_pt)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(text_color or fill_color)
        painter.drawText(rect, Qt.AlignCenter, badge_text)
        painter.restore()
        return

    if start_frac is not None and end_frac is not None and (end_frac - start_frac) > 0.002:
        fill_pen = QPen(fill_color, stroke_width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        painter.setPen(fill_pen)
        painter.drawPath(_subpath_trim(path, start_frac, end_frac))

    painter.restore()
