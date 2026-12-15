"""Vector shape paths for quota gauges and pace-graph markers.

Geometry adapted from Usage4Claude IconShapePaths (MIT); see licenses/Usage4Claude-MIT.txt.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen


def paint_double_gauge(painter, rect, five, week, *, five_present=True, week_present=True,
                       five_color=None, week_color=None, track_color=None, image=None, bold=False):
    """Inner solid 5h and outer segmented weekly arcs; missing periods stay absent."""
    painter.save()
    five_color = five_color or QColor('#63d9bc')
    week_color = week_color or QColor('#a3b8f5')
    track_color = track_color or QColor('#46505f')
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setBrush(Qt.NoBrush)
    size = min(rect.width(), rect.height())
    for present, value, inset, width, color, segmented in (
        (week_present, week, size * .08, size * (.08 if bold else .055), week_color, True),
        (five_present, five, size * .24, size * (.09 if bold else .065), five_color, False),
    ):
        if not present:
            continue
        arc = rect.adjusted(inset, inset, -inset, -inset)
        segments = [(i / 4 + .009, (i + 1) / 4 - .009) for i in range(4)] if segmented else [(0, 1)]
        painter.setPen(QPen(track_color, max(.8, width), Qt.SolidLine, Qt.RoundCap))
        for a, b in segments:
            _draw_arc_fraction(painter, arc, a, b)
        if value is not None:
            end = max(0., min(1., value / 100))
            painter.setPen(QPen(color, max(.8, width), Qt.SolidLine, Qt.RoundCap))
            for a, b in segments:
                _draw_arc_fraction(painter, arc, a, min(b, end))
    if image is not None:
        inset = size * (.36 if five_present else .29)
        painter.drawPixmap(rect.adjusted(inset, inset, -inset, -inset).toRect(), image)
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


def _paint_split_circle(
    painter: QPainter,
    rect: QRectF,
    mode: str,
    track_color: QColor,
    fill_color: QColor,
    start_frac: float | None,
    end_frac: float | None,
    stroke_width: float,
) -> None:
    radius = min(rect.width(), rect.height()) / 2.0
    segments = split_circle_segments(mode, radius, stroke_width)

    track_pen = QPen(track_color, stroke_width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    painter.setPen(track_pen)
    if mode == "split_x":
        # Merge the wrap-around top arc so 12 o'clock has no extra round-cap seam.
        top_start = segments[-1][0] - 1.0
        top_end = segments[0][1]
        _draw_arc_fraction(painter, rect, top_start, top_end)
        for seg_a, seg_b in segments[1:-1]:
            _draw_arc_fraction(painter, rect, seg_a, seg_b)
    else:
        for seg_a, seg_b in segments:
            _draw_arc_fraction(painter, rect, seg_a, seg_b)

    if start_frac is None or end_frac is None or (end_frac - start_frac) <= 0.002:
        return

    a = min(1.0, max(0.0, start_frac))
    b = min(1.0, max(0.0, end_frac))
    fill_pen = QPen(fill_color, stroke_width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    painter.setPen(fill_pen)
    if mode == "split_x" and a <= 0.002 and b >= 0.998:
        top_start = segments[-1][0] - 1.0
        top_end = segments[0][1]
        _draw_arc_fraction(painter, rect, top_start, top_end)
        for seg_a, seg_b in segments[1:-1]:
            _draw_arc_fraction(painter, rect, seg_a, seg_b)
        return
    for seg_a, seg_b in segments:
        clip_a = max(a, seg_a)
        clip_b = min(b, seg_b)
        if clip_b - clip_a > 0.002:
            _draw_arc_fraction(painter, rect, clip_a, clip_b)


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

    if badge_text is None and shape in {"split_plus", "split_x", "dashed_circle"}:
        mode = "split_x" if shape == "split_x" else "split_plus"
        _paint_split_circle(
            painter, rect, mode, track_color, fill_color, start_frac, end_frac, stroke_width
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
        if shape == "circle":
            _draw_arc_fraction(painter, rect, start_frac, end_frac)
        else:
            painter.drawPath(_subpath_trim(path, start_frac, end_frac))

    painter.restore()
