"""Single source of truth for quota formatting, shapes, 3-tier colors, and spring animation.

Color progression, display-mode conversion, shape mapping, and spring curve adapted from
Usage4Claude ColorScheme, UsageDisplayMode, and IconShapePaths (MIT);
see licenses/Usage4Claude-MIT.txt.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, datetime

from .i18n import tr

PROVIDER_NAMES: dict[str, str] = {
    "claude": "Claude",
    "codex": "Codex",
    "grok": "Grok",
    "grokbot": "Grok Bot",
    "antigravity": "Antigravity",
}

STATUS_PAGE_URLS: dict[str, str] = {
    "claude": "https://status.claude.com",
    "codex": "https://status.openai.com/",
    "grok": "https://status.x.ai/",
    "grokbot": "https://status.cursor.com/",
    "antigravity": "https://status.cloud.google.com/",
}


PROVIDER_ACCENT_HEX: dict[str, str] = {
    "claude": "#d97757",
    "codex": "#10a37f",
    "grok": "#38bdf8",
    "grokbot": "#818cf8",
    "antigravity": "#4ade80",
}

DEFAULT_ELEMENT_COLORS: dict[str, str] = {
    "5h": "#28b446",
    "7d": "#a855f7",
    "model": "#38bdf8",
    "extra": "#f59e0b",
}

RING_STYLES: tuple[str, ...] = (
    "split_plus",
    "split_x",
    "all_split_plus",
    "all_split_x",
    "solid_weekly",
    "all_solid",
)

RING_COLOR_MODES: tuple[str, ...] = (
    "severity",
    "provider",
    "limit",
    "mono",
    "custom",
)


def limit_shape(quota, provider: str = "", model_index: int = 0) -> str:
    """Return canonical shape identifier for a quota limit.

    Shapes remain distinguishable in monochrome and icon-focused modes:
    - circle: 5-hour / primary short window
    - dashed_circle: 7-day / weekly account window
    - rounded_square: per-model weekly limit slot 1 (e.g. Opus / Fable)
    - chamfered_square: per-model weekly limit slot 2 (e.g. Sonnet)
    - hexagon: Extra Usage / Codex credits
    """
    key = quota.key
    if key in {"extra", "extra_usage", "codex_credits", "credits"}:
        return "hexagon"
    if key == "seven_day_opus":
        return "rounded_square"
    if key == "seven_day_sonnet":
        return "chamfered_square"
    if key.startswith("weekly_scoped:") or key.startswith("seven_day_"):
        return "rounded_square" if model_index % 2 == 0 else "chamfered_square"
    if quota.window_seconds and quota.window_seconds >= 86400 or key == "seven_day":
        return "dashed_circle"
    return "circle"


def resolve_gauge_shape(
    quota,
    provider: str = "",
    model_index: int = 0,
    *,
    ring_style: str = "split_plus",
) -> str:
    """Resolve concrete painter shape from canonical limit shape and user ring_style."""
    base = limit_shape(quota, provider, model_index)
    if getattr(quota, "badge_text", None) is not None:
        return "hexagon"
    if ring_style == "all_solid":
        return "circle"
    if ring_style == "solid_weekly":
        return "circle" if base == "dashed_circle" else base
    if ring_style == "all_split_plus":
        return "split_plus" if base in {"circle", "dashed_circle"} else base
    if ring_style == "all_split_x":
        return "split_x" if base in {"circle", "dashed_circle"} else base
    if ring_style == "split_x":
        return "split_x" if base == "dashed_circle" else base
    # Default: split_plus (+ cross 4-way split for weekly/7d rings)
    return "split_plus" if base == "dashed_circle" else base


def limit_element_key(quota, provider: str = "", model_index: int = 0) -> str:
    """Group a quota into one of the four user-customizable ring color elements."""
    shape = limit_shape(quota, provider, model_index)
    if shape == "hexagon":
        return "extra"
    if shape in {"rounded_square", "chamfered_square"}:
        return "model"
    if shape == "dashed_circle":
        return "7d"
    return "5h"


def resolve_limit_color_hex(
    quota,
    provider: str,
    snapshot=None,
    *,
    model_index: int = 0,
    color_mode: str = "severity",
    custom_colors: dict[str, str] | None = None,
    mono_hex: str | None = None,
) -> str:
    """Resolve ring & caption color according to the user's selected color mode."""
    if color_mode == "mono":
        return mono_hex or "#94a3b8"
    if color_mode == "provider":
        return PROVIDER_ACCENT_HEX.get(provider, "#3b82f6")
    if color_mode == "limit":
        elem = limit_element_key(quota, provider, model_index)
        return DEFAULT_ELEMENT_COLORS.get(elem, "#28b446")
    if color_mode == "custom":
        elem = limit_element_key(quota, provider, model_index)
        chosen = (custom_colors or {}).get(elem, "")
        if isinstance(chosen, str) and len(chosen) == 7 and chosen.startswith("#"):
            return chosen
        return DEFAULT_ELEMENT_COLORS.get(elem, "#28b446")
    return limit_color_hex(quota, provider, snapshot, model_index=model_index)


def _tier_index(used_percent: float) -> int:
    if used_percent < 70:
        return 0
    if used_percent < 90:
        return 1
    return 2


def limit_color_hex(
    quota,
    provider: str,
    snapshot=None,
    *,
    model_index: int = 0,
) -> str:
    """Per-limit 3-tier color hex, always keyed off USED percentage (never inverted).

    Preserves distinct hue families per limit/provider even at warning/critical levels.
    """
    exhausted = exhausted_weekly(quota, provider, snapshot) is not None
    used = 100.0 if exhausted else float(quota.used_percent or 0.0)
    tier = _tier_index(used)
    shape = limit_shape(quota, provider, model_index)

    if provider == "claude":
        if shape == "hexagon":
            return ("#ff9ecd", "#ec4899", "#d946ef")[tier]
        if shape == "rounded_square":
            return ("#fbbf24", "#ff9500", "#ff6432")[tier]
        if shape == "chamfered_square":
            return ("#64c8ff", "#007aff", "#4f46e5")[tier]
        if shape == "dashed_circle":
            return ("#c084fc", "#b450f0", "#b41ea0")[tier]
        return ("#28b446", "#ff9500", "#ff3b30")[tier]

    if provider == "codex":
        if shape == "hexagon":
            credits = getattr(snapshot, "codex_credits", None)
            return "#78350f" if (credits and credits.is_exhausted) else "#f59e0b"
        if shape == "dashed_circle":
            return ("#60a5fa", "#2563eb", "#1e3a8a")[tier]
        return ("#2dd4bf", "#0d9488", "#134e4a")[tier]

    if provider == "grok":
        return ("#34d399", "#f59e0b", "#ef4444")[tier]

    if provider == "grokbot":
        return ("#818cf8", "#6366f1", "#be123c")[tier]

    if provider == "antigravity":
        if shape == "dashed_circle":
            return ("#38bdf8", "#0284c7", "#dc2626")[tier]
        return ("#4ade80", "#f59e0b", "#ef4444")[tier]

    return ("#28b446", "#ff9500", "#ff3b30")[tier]


def exhausted_weekly(quota, provider: str | None, snapshot):
    """Account-wide weekly exhaustion limits the five-hour subscription pool."""
    if snapshot is None:
        return None
    if provider == "antigravity":
        if quota.window_seconds != 18000 or quota.used_percent is None:
            return None
        pool = snapshot.quota_groups.get(quota.key)
        if not pool:
            return None
        return next(
            (
                q
                for q in snapshot.limits
                if q.window_seconds == 604800
                and snapshot.quota_groups.get(q.key) == pool
                and q.used_percent is not None
                and q.used_percent >= 100
            ),
            None,
        )
    if provider == "codex":
        if quota.window_seconds != 18000 or quota.used_percent is None:
            return None
        return next(
            (
                q
                for q in snapshot.limits
                if q.window_seconds == 604800
                and q.used_percent is not None
                and q.used_percent >= 100
            ),
            None,
        )
    if provider != "claude" or quota.key != "five_hour":
        return None
    return next(
        (
            q
            for q in snapshot.limits
            if q.key == "seven_day" and q.used_percent is not None and q.used_percent >= 100
        ),
        None,
    )


def display_percent(quota, options, *, provider=None, snapshot=None):
    if exhausted_weekly(quota, provider, snapshot) is not None:
        return 0 if options.quota_display == "remaining" else 100
    return quota.remaining_percent if options.quota_display == "remaining" else quota.used_percent


def percentage_text(quota, options, provider=None, snapshot=None) -> str:
    if quota.badge_text is not None:
        return quota.badge_text
    if not options.percentages:
        return ""
    value = display_percent(quota, options, provider=provider, snapshot=snapshot)
    if provider == "antigravity" and value is not None:
        return f"{value:.1f}".rstrip("0").rstrip(".") + "%"
    return "—" if value is None else f"{value:g}%"


def short_label(quota) -> str:
    if quota.key == "codex_credits":
        return tr("크레딧")
    if quota.key == "extra":
        return tr("추가")
    if quota.key.startswith(("weekly_scoped:", "seven_day_")):
        return quota.label.split(" · ")[0][:10]
    if quota.window_seconds:
        hours = quota.window_seconds / 3600
        return f"{hours / 24:g}d" if hours >= 24 else f"{hours:g}h"
    if quota.key.startswith("agy/"):
        return tr("한도")
    if "five_hour" in quota.key:
        return "5h"
    if quota.key == "seven_day":
        return "7d"
    return quota.label[:8]


def reset_countdown(quota, now: datetime | None = None) -> str:
    if quota.reset_at_utc is None:
        return tr("시간 미제공")
    seconds = (quota.reset_at_utc - (now or datetime.now(UTC))).total_seconds()
    if seconds <= 0:
        return tr("초기화 확인 중")
    minutes = int(seconds // 60)
    if minutes >= 7 * 1440:
        return f"{minutes // (7 * 1440)}wk {(minutes % (7 * 1440)) // 1440}d"
    if minutes >= 1440:
        return f"{minutes // 1440}d {(minutes % 1440) // 60}hr"
    if minutes >= 60:
        return f"{minutes // 60}hr {minutes % 60}min"
    return f"{minutes}min" if minutes else "<1min"


def format_clock_time(dt: datetime, time_format: str = "system", *, include_date: bool = True) -> str:
    local = dt.astimezone()
    if time_format == "12h":
        hour12 = local.hour % 12 or 12
        ampm = "AM" if local.hour < 12 else "PM"
        clock = f"{hour12}:{local.minute:02d} {ampm}"
    else:
        clock = f"{local.hour:02d}:{local.minute:02d}"
    if include_date:
        return f"{local:%m-%d} {clock}"
    return clock


def quota_caption(quota, options, now=None, *, provider=None, snapshot=None) -> str:
    caption = short_label(quota)
    if quota.key in {"codex_credits", "credits"}:
        return caption
    if exhausted_weekly(quota, provider, snapshot) is not None:
        suffix = tr(" · 추가 사용 활성") if snapshot and snapshot.extra_usage_enabled else ""
        return tr("주간 한도 소진") + suffix + f" │ {caption}"
    if options.reset_display == "inline":
        countdown = reset_countdown(quota, now)
        return f"{countdown} │ {caption}"
    return caption


def weekly_explanation(quota, provider, snapshot, *, time_format: str = "system") -> str:
    weekly = exhausted_weekly(quota, provider, snapshot)
    if weekly is None:
        return ""
    text = tr(
        "\n5시간 한도 자체: 사용 {p0:g}% · 남음 {p1:g}%\n"
        "주간 한도 소진으로 구독 잔량 0% · 소진 상태 100%로 표시합니다.",
        p0=quota.used_percent,
        p1=quota.remaining_percent,
    )
    if snapshot.extra_usage_enabled:
        text += tr("\n추가 사용 활성 · 추가 사용 가능 여부는 별도 한도와 결제 상태에 따릅니다.")
    else:
        text += tr("\n주간 한도로 인해 구독 사용이 제한됩니다.")
    if weekly.reset_at_utc:
        formatted = format_clock_time(weekly.reset_at_utc, time_format, include_date=True)
        tz = weekly.reset_at_utc.astimezone().tzname() or ""
        text += tr(
            "\n주간 초기화 예정 {p0}",
            p0=f"{weekly.reset_at_utc.astimezone():%Y-}{formatted}" + (f" {tz}" if tz else ""),
        )
    else:
        text += tr("\n주간 초기화 시간 미제공")
    return text


@dataclass(frozen=True)
class FillRange:
    start: float
    end: float

    @property
    def length(self) -> float:
        return max(0.0, self.end - self.start)


SPRING_RESPONSE = 0.42
SPRING_DAMPING = 0.78
SPRING_DURATION = 0.55


def fill_range(used_percent: float, show_remaining: bool) -> FillRange:
    clamped = min(100.0, max(0.0, used_percent)) / 100.0
    return FillRange(clamped, 1.0) if show_remaining else FillRange(0.0, clamped)


def spring_progress(
    elapsed: float,
    response: float = SPRING_RESPONSE,
    damping_fraction: float = SPRING_DAMPING,
) -> float:
    """Normalized damped spring curve matching Usage4Claude UsageDisplayMode.Spring."""
    if elapsed <= 0:
        return 0.0
    if response <= 0:
        return 1.0
    omega0 = 2.0 * math.pi / response
    zeta = max(0.0, damping_fraction)
    if zeta < 1.0:
        omega_d = omega0 * math.sqrt(1.0 - zeta * zeta)
        decay = math.exp(-zeta * omega0 * elapsed)
        return 1.0 - decay * (
            math.cos(omega_d * elapsed) + (zeta * omega0 / omega_d) * math.sin(omega_d * elapsed)
        )
    decay = math.exp(-omega0 * elapsed)
    return 1.0 - decay * (1.0 + omega0 * elapsed)


def interpolate_fill(start: FillRange, end: FillRange, progress: float) -> FillRange:
    raw_from = start.start + (end.start - start.start) * progress
    raw_to = start.end + (end.end - start.end) * progress
    return FillRange(min(1.0, max(0.0, raw_from)), min(1.0, max(0.0, raw_to)))
