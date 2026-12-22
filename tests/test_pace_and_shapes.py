"""Tests for Pace Graph math, collision avoidance, vector shapes, 3-tier colors, and spring math."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import QApplication

from usagedesk.domain import QuotaLimit
from usagedesk.formatting import (
    fill_range,
    format_clock_time,
    interpolate_fill,
    limit_color_hex,
    limit_shape,
    spring_progress,
)
from usagedesk.pace import (
    FIVE_HOUR_WINDOW,
    SEVEN_DAY_WINDOW,
    PaceGraphWidget,
    Point2D,
    Rect2D,
    Size2D,
    build_pace_points,
    elapsed_ratio,
    label_frames,
    weekday_elapsed_ratio,
    weekday_seconds,
)
from usagedesk.rules.reading import Snapshot
from usagedesk.shapes import paint_quota_gauge


def test_pace_elapsed_and_weekday_only_math():
    # Monday 2026-10-05 00:00 UTC -> Monday 2026-10-12 00:00 UTC (exact 7-day window).
    reset = datetime(2026, 10, 12, 0, 0, tzinfo=UTC)
    # Wednesday noon -> 2.5 / 7 natural days, 2.5 / 5 = 0.5 weekdays.
    wed_noon = datetime(2026, 10, 7, 12, 0, tzinfo=UTC)
    assert elapsed_ratio(reset, SEVEN_DAY_WINDOW, wed_noon) == pytest.approx(2.5 / 7.0)
    assert weekday_elapsed_ratio(reset, SEVEN_DAY_WINDOW, wed_noon, tz=UTC) == pytest.approx(0.5)

    # Saturday noon & Sunday noon both stay frozen at 1.0 (all 5 weekdays elapsed).
    sat_noon = datetime(2026, 10, 10, 12, 0, tzinfo=UTC)
    sun_noon = datetime(2026, 10, 11, 12, 0, tzinfo=UTC)
    assert weekday_elapsed_ratio(reset, SEVEN_DAY_WINDOW, sat_noon, tz=UTC) == pytest.approx(1.0)
    assert weekday_elapsed_ratio(reset, SEVEN_DAY_WINDOW, sun_noon, tz=UTC) == pytest.approx(1.0)
    assert weekday_seconds(sat_noon, sun_noon) == 0.0

    # Clamped out-of-bounds timestamps stay within [0, 1].
    assert elapsed_ratio(reset, FIVE_HOUR_WINDOW, reset + timedelta(hours=1)) == 1.0
    assert elapsed_ratio(None, FIVE_HOUR_WINDOW, wed_noon) == 0.0


def test_label_frames_resolves_same_column_overlaps():
    bounds = Rect2D(0, 0, 200, 100)
    dots = [Point2D(100, 50), Point2D(100, 52), Point2D(100, 54)]
    sizes = [Size2D(26, 12), Size2D(26, 12), Size2D(26, 12)]
    frames = label_frames(dots, sizes, marker_radius=5.0, gap=3.0, bounds=bounds)
    for i in range(len(frames)):
        assert bounds.min_x <= frames[i].min_x and frames[i].max_x <= bounds.max_x
        assert bounds.min_y <= frames[i].min_y and frames[i].max_y <= bounds.max_y
        for j in range(i + 1, len(frames)):
            assert not frames[i].intersects(frames[j])


def test_shapes_three_tier_colors_spring_and_painting():
    q5 = QuotaLimit("five_hour", "5시간", 20.0, window_seconds=18000)
    q7 = QuotaLimit("seven_day", "7일", 80.0, window_seconds=604800)
    q_opus = QuotaLimit("seven_day_opus", "Opus · 7일", 95.0, window_seconds=604800)
    q_sonnet = QuotaLimit("seven_day_sonnet", "Sonnet · 7일", 40.0, window_seconds=604800)
    q_extra = QuotaLimit("extra", "추가 사용량", 75.0)
    assert limit_shape(q5, "claude") == "circle"
    assert limit_shape(q7, "claude") == "dashed_circle"
    assert limit_shape(q_opus, "claude", 0) == "rounded_square"
    assert limit_shape(q_sonnet, "claude", 1) == "chamfered_square"
    assert limit_shape(q_extra, "claude") == "hexagon"

    # Distinct hue progressions per limit even at high usage.
    assert limit_color_hex(q5, "claude") == "#28b446"
    assert limit_color_hex(q7, "claude") == "#b450f0"
    assert limit_color_hex(q_opus, "claude") == "#ff6432"
    assert limit_color_hex(q_sonnet, "claude") == "#64c8ff"
    assert limit_color_hex(q_extra, "claude") == "#ec4899"

    # Spring curve starts at 0 and settles near 1.
    assert spring_progress(0.0) == 0.0
    assert abs(spring_progress(0.55) - 1.0) < 0.01
    mid = interpolate_fill(fill_range(40, False), fill_range(40, True), 0.5)
    assert mid.start == pytest.approx(0.2) and mid.end == pytest.approx(0.7)

    # Time formats.
    dt = datetime(2026, 10, 5, 14, 5, tzinfo=UTC)
    assert "AM" in format_clock_time(dt, "12h") or "PM" in format_clock_time(dt, "12h")
    assert "AM" not in format_clock_time(dt, "24h") and "PM" not in format_clock_time(dt, "24h")

    # Exercise actual Qt rendering for all 5 shapes + PaceGraphWidget.
    app = QApplication.instance() or QApplication([])
    pm = QPixmap(120, 40)
    pm.fill(QColor("#ffffff"))
    painter = QPainter(pm)
    for idx, shape in enumerate(("circle", "dashed_circle", "rounded_square", "chamfered_square", "hexagon")):
        paint_quota_gauge(
            painter,
            QRectF(idx * 22 + 2, 10, 19, 19),
            shape,
            QColor("#dce1e9"),
            QColor("#28b446"),
            0.0,
            0.65,
            badge_text="2.5k" if shape == "hexagon" else None,
        )
    painter.end()
    assert not pm.isNull()

    snap = Snapshot(
        datetime.now(UTC),
        [
            QuotaLimit("five_hour", "5시간", 45.0, datetime.now(UTC) + timedelta(hours=2), 18000),
            QuotaLimit("seven_day", "7일", 60.0, datetime.now(UTC) + timedelta(days=3), 604800),
            q_extra,  # Excluded from pace graph (no reset window).
        ],
    )
    pts = build_pace_points("claude", snap)
    assert len(pts) == 2
    widget = PaceGraphWidget(pts, show_remaining=True, weekdays_only=True)
    widget.resize(280, 110)
    assert not widget.grab().isNull()
    widget.deleteLater()
    app.processEvents()


def test_ring_split_modes_color_modes_and_persistence(tmp_path):
    from usagedesk.bar import DisplayOptions, DisplayStore
    from usagedesk.formatting import (
        quota_caption,
        resolve_gauge_shape,
        resolve_limit_color_hex,
    )
    from usagedesk.shapes import split_circle_segments

    now = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
    q5 = QuotaLimit("five_hour", "5시간", 30.0, now + timedelta(hours=3, minutes=20), 18000)
    q7 = QuotaLimit("seven_day", "7일", 50.0, now + timedelta(days=6, hours=21), 604800)
    q_sonnet = QuotaLimit("seven_day_sonnet", "7일 Sonnet", 40.0, now + timedelta(days=2), 604800)
    q_extra = QuotaLimit("extra", "추가 사용량", 25.0)

    # Numerator/denominator caption format: remaining time left, window right, no '초기화' prefix.
    opts_inline = DisplayOptions(reset_display="inline")
    assert quota_caption(q7, opts_inline, now) == "6d 21hr │ 7d"
    assert quota_caption(q5, opts_inline, now) == "3hr 20min │ 5h"

    # Ring style mapping (+ cross vs x diagonal vs all split vs solid).
    assert resolve_gauge_shape(q7, "claude", ring_style="split_plus") == "split_plus"
    assert resolve_gauge_shape(q5, "claude", ring_style="split_plus") == "circle"
    assert resolve_gauge_shape(q7, "claude", ring_style="split_x") == "split_x"
    assert resolve_gauge_shape(q5, "claude", ring_style="all_split_plus") == "split_plus"
    assert resolve_gauge_shape(q5, "claude", ring_style="all_split_x") == "split_x"
    assert resolve_gauge_shape(q7, "claude", ring_style="solid_weekly") == "circle"
    assert resolve_gauge_shape(q_sonnet, "claude", ring_style="solid_weekly") == "chamfered_square"
    assert resolve_gauge_shape(q_sonnet, "claude", ring_style="all_solid") == "circle"

    # Split geometry: + cross leaves gaps at 0.0, 0.25, 0.50, 0.75; x diagonal leaves gaps at 0.125, 0.375, ...
    plus_segs = split_circle_segments("split_plus", 9.5, 2.8)
    assert len(plus_segs) == 4
    assert plus_segs[0][0] > 0.0 and plus_segs[0][1] < 0.25
    assert plus_segs[1][0] > 0.25 and plus_segs[1][1] < 0.50
    x_segs = split_circle_segments("split_x", 9.5, 2.8)
    assert len(x_segs) == 5
    assert x_segs[0][0] == 0.0 and x_segs[0][1] < 0.125
    assert x_segs[1][0] > 0.125 and x_segs[1][1] < 0.375

    # Color modes: severity, provider, limit, mono, and custom per-element colors.
    custom = {"5h": "#112233", "7d": "#445566", "model": "#778899", "extra": "#aabbcc"}
    assert resolve_limit_color_hex(q5, "claude", color_mode="provider") == "#d97757"
    assert resolve_limit_color_hex(q5, "codex", color_mode="provider") == "#10a37f"
    assert resolve_limit_color_hex(q7, "claude", color_mode="limit") == "#a855f7"
    assert resolve_limit_color_hex(q5, "claude", color_mode="mono", mono_hex="#ffffff") == "#ffffff"
    assert resolve_limit_color_hex(q5, "claude", color_mode="custom", custom_colors=custom) == "#112233"
    assert resolve_limit_color_hex(q7, "claude", color_mode="custom", custom_colors=custom) == "#445566"
    assert resolve_limit_color_hex(q_sonnet, "claude", color_mode="custom", custom_colors=custom) == "#778899"
    assert resolve_limit_color_hex(q_extra, "claude", color_mode="custom", custom_colors=custom) == "#aabbcc"

    # Persistence round-trip through DisplayStore.
    saved = DisplayOptions(
        ring_style="all_split_plus",
        ring_color_mode="custom",
        color_5h="#112233",
        color_7d="#445566",
        color_model="#778899",
        color_extra="#aabbcc",
    )
    store = DisplayStore(tmp_path)
    store.save(saved)
    loaded = store.load()
    assert loaded.ring_style == "all_split_plus"
    assert loaded.ring_color_mode == "custom"
    assert (loaded.color_5h, loaded.color_7d, loaded.color_model, loaded.color_extra) == (
        "#112233",
        "#445566",
        "#778899",
        "#aabbcc",
    )

    # Render split_plus and split_x on a real QPixmap.
    app = QApplication.instance() or QApplication([])
    pm = QPixmap(64, 32)
    pm.fill(QColor("#111111"))
    painter = QPainter(pm)
    paint_quota_gauge(painter, QRectF(4, 6, 19, 19), "split_plus", QColor("#334155"), QColor("#22c55e"), 0.0, 0.72)
    paint_quota_gauge(painter, QRectF(32, 6, 19, 19), "split_x", QColor("#334155"), QColor("#a855f7"), 0.25, 1.0)
    painter.end()
    assert not pm.isNull()
    app.processEvents()
