"""Pace graph pure math (with weekday-only mode & label collision avoidance) and Qt widget.

Adapted from Usage4Claude UsagePaceGraphMath and PaceGraphView (MIT);
see licenses/Usage4Claude-MIT.txt.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPen
from PySide6.QtWidgets import QWidget

from .appearance import dark_windows
from .formatting import limit_color_hex, limit_shape
from .shapes import shape_path

FIVE_HOUR_WINDOW = 5 * 3600
SEVEN_DAY_WINDOW = 7 * 24 * 3600


@dataclass(frozen=True)
class Point2D:
    x: float
    y: float


@dataclass(frozen=True)
class Size2D:
    width: float
    height: float


@dataclass(frozen=True)
class Rect2D:
    x: float
    y: float
    width: float
    height: float

    @property
    def min_x(self) -> float:
        return self.x

    @property
    def max_x(self) -> float:
        return self.x + self.width

    @property
    def min_y(self) -> float:
        return self.y

    @property
    def max_y(self) -> float:
        return self.y + self.height

    @property
    def mid_y(self) -> float:
        return self.y + self.height / 2.0

    def intersects(self, other: Rect2D) -> bool:
        return not (
            self.max_x <= other.min_x
            or other.max_x <= self.min_x
            or self.max_y <= other.min_y
            or other.max_y <= self.min_y
        )


def elapsed_ratio(
    reset_at_utc: datetime | None,
    window_seconds: float,
    now: datetime | None = None,
) -> float:
    """Fraction of quota window elapsed in [0.0, 1.0]."""
    if reset_at_utc is None or window_seconds <= 0:
        return 0.0
    current = now or datetime.now(UTC)
    elapsed = window_seconds - (reset_at_utc - current).total_seconds()
    return min(1.0, max(0.0, elapsed / window_seconds))


def weekday_seconds(start_local: datetime, end_local: datetime) -> float:
    """Elapsed seconds falling on Mon-Fri (respecting local timezone & DST day lengths)."""
    if end_local <= start_local:
        return 0.0
    total = 0.0
    day_start = start_local.replace(hour=0, minute=0, second=0, microsecond=0)
    while day_start < end_local:
        next_day_naive = (day_start.replace(tzinfo=None) + timedelta(days=1))
        next_day = (
            next_day_naive.replace(tzinfo=day_start.tzinfo)
            if day_start.tzinfo is not None
            else next_day_naive
        )
        if day_start.weekday() < 5:
            seg_start = max(start_local, day_start)
            seg_end = min(end_local, next_day)
            if seg_end > seg_start:
                total += (seg_end - seg_start).total_seconds()
        day_start = next_day
    return total


def weekday_elapsed_ratio(
    reset_at_utc: datetime | None,
    window_seconds: float,
    now: datetime | None = None,
    tz=None,
) -> float:
    """Fraction of weekly window elapsed counting weekdays only (Mon-Fri)."""
    if reset_at_utc is None or window_seconds <= 0:
        return 0.0
    current = now or datetime.now(UTC)
    reset_local = reset_at_utc.astimezone(tz) if tz is not None else reset_at_utc.astimezone()
    now_local = current.astimezone(tz) if tz is not None else current.astimezone()
    window_start = reset_local - timedelta(seconds=window_seconds)
    total = weekday_seconds(window_start, reset_local)
    if total <= 0:
        return elapsed_ratio(reset_at_utc, window_seconds, current)
    clamped_now = min(reset_local, max(window_start, now_local))
    elapsed = weekday_seconds(window_start, clamped_now)
    return min(1.0, max(0.0, elapsed / total))


def clamped_percentage(percentage: float) -> float:
    return min(100.0, max(0.0, float(percentage)))


def point_position(elapsed: float, percentage: float, rect: Rect2D) -> Point2D:
    x = rect.min_x + min(1.0, max(0.0, elapsed)) * rect.width
    y = rect.max_y - (clamped_percentage(percentage) / 100.0) * rect.height
    return Point2D(x, y)


def _displacement(frame: Rect2D, dot: Point2D, placed: list[Rect2D]) -> float:
    if any(p.intersects(frame) for p in placed):
        return float("inf")
    return abs(frame.mid_y - dot.y)


def _stacked_frame(
    x: float,
    dot: Point2D,
    size: Size2D,
    placed: list[Rect2D],
    bounds: Rect2D,
) -> Rect2D:
    min_y = bounds.min_y
    max_y = bounds.max_y - size.height
    y = min(max_y, max(min_y, dot.y - size.height / 2.0))
    frame = Rect2D(x, y, size.width, size.height)
    moving_up = False
    for _ in range(len(placed) + 4):
        hit = next((p for p in placed if p.intersects(frame)), None)
        if hit is None:
            break
        if not moving_up and hit.max_y + 1.0 <= max_y:
            frame = Rect2D(x, hit.max_y + 1.0, size.width, size.height)
            continue
        moving_up = True
        above = hit.min_y - size.height - 1.0
        if above < min_y:
            break
        frame = Rect2D(x, above, size.width, size.height)
    return frame


DEFAULT_LABEL_BOUNDS = Rect2D(0, 0, 260, 100)


def label_frames(
    dots: list[Point2D],
    sizes: list[Size2D],
    marker_radius: float = 5.0,
    gap: float = 3.0,
    bounds: Rect2D = DEFAULT_LABEL_BOUNDS,
) -> list[Rect2D]:
    """Place percentage labels beside dots while resolving same-column collisions."""
    if len(dots) != len(sizes):
        raise ValueError("dots and sizes must have identical lengths")
    frames: list[Rect2D] = [Rect2D(0, 0, 0, 0)] * len(dots)
    placed: list[Rect2D] = []
    order = sorted(range(len(dots)), key=lambda idx: dots[idx].y)

    for idx in order:
        dot = dots[idx]
        size = sizes[idx]
        right_x = dot.x + marker_radius + gap
        left_x = dot.x - marker_radius - gap - size.width
        preferred_x = max(bounds.min_x, left_x) if right_x + size.width > bounds.max_x else right_x
        frame = _stacked_frame(preferred_x, dot, size, placed, bounds)

        other_x = left_x if preferred_x == right_x else right_x
        if (
            _displacement(frame, dot, placed) > size.height
            and other_x >= bounds.min_x
            and other_x + size.width <= bounds.max_x
        ):
            other = _stacked_frame(other_x, dot, size, placed, bounds)
            if _displacement(other, dot, placed) < _displacement(frame, dot, placed):
                frame = other
        frames[idx] = frame
        placed.append(frame)
    return frames


@dataclass(frozen=True)
class PacePoint:
    shape: str
    used_percent: float
    reset_at_utc: datetime | None
    window_seconds: int
    color_hex: str
    label: str


def build_pace_points(provider: str, snapshot) -> list[PacePoint]:
    """Extract pace-eligible window quotas (excludes extra usage / credits without windows)."""
    if snapshot is None:
        return []
    points: list[PacePoint] = []
    model_idx = 0
    for quota in snapshot.limits:
        if quota.used_percent is None or quota.key in {"extra", "codex_credits"}:
            continue
        window = quota.window_seconds
        if window is None:
            if quota.key == "five_hour":
                window = FIVE_HOUR_WINDOW
            elif quota.key == "seven_day" or quota.key.startswith(("seven_day_", "weekly_scoped:")):
                window = SEVEN_DAY_WINDOW
            else:
                continue
        shape = limit_shape(quota, provider, model_idx)
        if shape in {"rounded_square", "chamfered_square"}:
            model_idx += 1
        points.append(
            PacePoint(
                shape=shape,
                used_percent=quota.used_percent,
                reset_at_utc=quota.reset_at_utc,
                window_seconds=window,
                color_hex=limit_color_hex(quota, provider, snapshot, model_index=max(0, model_idx - 1)),
                label=quota.label,
            )
        )
    return points


class PaceGraphWidget(QWidget):
    """Linear pace graph plotting each limit against elapsed window share & ideal diagonal."""

    def __init__(
        self,
        points: list[PacePoint],
        *,
        show_remaining: bool = False,
        weekdays_only: bool = False,
        now: datetime | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.points = points
        self.show_remaining = show_remaining
        self.weekdays_only = weekdays_only
        self.now = now
        self.setMinimumSize(QSize(240, 108))
        self.setMaximumHeight(116)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        dark = dark_windows()
        bg_color = QColor("#292f38" if dark else "#ffffff")
        grid_color = QColor("#ffffff" if dark else "#303747")
        grid_color.setAlpha(38)
        border_color = QColor("#ffffff" if dark else "#303747")
        border_color.setAlpha(75)
        diag_color = QColor("#a1adbf" if dark else "#64748b")
        diag_color.setAlpha(140)
        text_color = QColor("#e7edf5" if dark else "#202633")

        pad = 9.0
        area = Rect2D(
            pad,
            pad,
            max(40.0, float(self.width()) - pad * 2.0),
            max(30.0, float(self.height()) - pad * 2.0),
        )
        qarea = QRectF(area.x, area.y, area.width, area.height)

        # Background grid (25/50/75/100% horizontal & quarter vertical lines).
        painter.setPen(QPen(grid_color, 0.7))
        for pct in (25.0, 50.0, 75.0):
            y = area.max_y - (pct / 100.0) * area.height
            painter.drawLine(QPointF(area.min_x, y), QPointF(area.max_x, y))
        for frac in (0.25, 0.50, 0.75):
            x = area.min_x + frac * area.width
            painter.drawLine(QPointF(x, area.min_y), QPointF(x, area.max_y))
        painter.setPen(QPen(border_color, 0.9))
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(qarea)

        # Dotted ideal pace diagonal: (window start, 0%) -> (reset, 100%).
        diag_pen = QPen(diag_color, 1.5, Qt.CustomDashLine, Qt.RoundCap)
        diag_pen.setDashPattern([0.5, 4.0])
        painter.setPen(diag_pen)
        painter.drawLine(QPointF(area.min_x, area.max_y), QPointF(area.max_x, area.min_y))

        if not self.points:
            painter.setPen(text_color)
            painter.drawText(qarea, Qt.AlignCenter, "—")
            return

        now = self.now or datetime.now(UTC)
        positions: list[Point2D] = []
        for pt in self.points:
            if self.weekdays_only and pt.window_seconds > FIVE_HOUR_WINDOW:
                ratio = weekday_elapsed_ratio(pt.reset_at_utc, pt.window_seconds, now)
            else:
                ratio = elapsed_ratio(pt.reset_at_utc, pt.window_seconds, now)
            positions.append(point_position(ratio, pt.used_percent, area))

        marker_box = 11.0
        for pt, pos in zip(self.points, positions, strict=True):
            box = QRectF(
                pos.x - marker_box / 2.0,
                pos.y - marker_box / 2.0,
                marker_box,
                marker_box,
            )
            marker = shape_path(pt.shape, box)
            # Background-colored knockout outline keeps overlapping same-column markers distinct.
            painter.setPen(QPen(bg_color, 2.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            painter.setBrush(Qt.NoBrush)
            painter.drawPath(marker)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(pt.color_hex))
            painter.drawPath(marker)

        font = QFont(self.font())
        font.setPointSizeF(8.0)
        font.setBold(True)
        painter.setFont(font)
        fm = QFontMetricsF(font)

        texts = [
            f"{round(100.0 - clamped_percentage(pt.used_percent) if self.show_remaining else clamped_percentage(pt.used_percent))}%"
            for pt in self.points
        ]
        sizes = [Size2D(fm.horizontalAdvance(t) + 2.0, fm.height()) for t in texts]
        frames = label_frames(positions, sizes, marker_radius=5.5, gap=3.0, bounds=area)
        painter.setPen(text_color)
        for text, frame in zip(texts, frames, strict=True):
            painter.drawText(QRectF(frame.x, frame.y, frame.width, frame.height), Qt.AlignCenter, text)
