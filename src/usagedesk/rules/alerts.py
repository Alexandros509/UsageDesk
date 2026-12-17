"""Pure usage notification decision engine and persisted Windows notification coordinator.

Adapted from Usage4Claude NotificationDecisionEngine & NotificationManager (MIT);
see licenses/Usage4Claude-MIT.txt.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

THRESHOLD_MIN = 50
THRESHOLD_MAX = 100
THRESHOLD_STEP = 5
RESET_DROP_FLOOR = 90.0
RESET_MINIMUM_DROP = 30.0

NotificationCategory = Literal["five_hour", "weekly", "extra_usage"]


@dataclass(frozen=True)
class NotificationAction:
    kind: Literal["reset", "warning"]
    percentage: float | None = None


@dataclass(frozen=True)
class NotificationThresholdConfig:
    enabled: bool = True
    reset_enabled: bool = True
    five_hour: int = 90
    weekly_lower: int = 75
    weekly_upper: int = 90
    extra_lower: int = 75
    extra_upper: int = 90

    @staticmethod
    def sanitize_value(value: int | float) -> int:
        snapped = int(round(float(value) / THRESHOLD_STEP)) * THRESHOLD_STEP
        return min(THRESHOLD_MAX, max(THRESHOLD_MIN, snapped))

    def sanitized(self) -> NotificationThresholdConfig:
        wl, wu = sorted((self.sanitize_value(self.weekly_lower), self.sanitize_value(self.weekly_upper)))
        el, eu = sorted((self.sanitize_value(self.extra_lower), self.sanitize_value(self.extra_upper)))
        return NotificationThresholdConfig(
            enabled=bool(self.enabled),
            reset_enabled=bool(self.reset_enabled),
            five_hour=self.sanitize_value(self.five_hour),
            weekly_lower=wl,
            weekly_upper=wu,
            extra_lower=el,
            extra_upper=eu,
        )

    def thresholds_for(self, category: NotificationCategory) -> list[int]:
        clean = self.sanitized()
        if category == "five_hour":
            return [clean.five_hour]
        if category == "weekly":
            return sorted({clean.weekly_lower, clean.weekly_upper})
        return sorted({clean.extra_lower, clean.extra_upper})

    def to_dict(self) -> dict:
        clean = self.sanitized()
        return {
            "enabled": clean.enabled,
            "reset_enabled": clean.reset_enabled,
            "five_hour": clean.five_hour,
            "weekly_lower": clean.weekly_lower,
            "weekly_upper": clean.weekly_upper,
            "extra_lower": clean.extra_lower,
            "extra_upper": clean.extra_upper,
        }

    @classmethod
    def from_dict(cls, data: dict | None) -> NotificationThresholdConfig:
        if not isinstance(data, dict):
            return cls()
        def _int(key: str, default: int) -> int:
            val = data.get(key, default)
            return int(val) if isinstance(val, (int, float)) and not isinstance(val, bool) else default
        return cls(
            enabled=bool(data.get("enabled", True)),
            reset_enabled=bool(data.get("reset_enabled", True)),
            five_hour=_int("five_hour", 90),
            weekly_lower=_int("weekly_lower", 75),
            weekly_upper=_int("weekly_upper", 90),
            extra_lower=_int("extra_lower", 75),
            extra_upper=_int("extra_upper", 90),
        ).sanitized()


def account_prefix(provider: str, account_id: str | None) -> str:
    return f"{provider}:{account_id or 'default'}:"


def limit_prefix(provider: str, account_id: str | None, limit_id: str) -> str:
    return f"{account_prefix(provider, account_id)}{limit_id}:"


def threshold_key(prefix: str, threshold: int) -> str:
    return f"{prefix}{threshold}"


def parse_key_threshold(key: str, prefix: str) -> int | None:
    if not key.startswith(prefix):
        return None
    tail = key[len(prefix):]
    return int(tail) if tail.isdigit() else None


def _is_stale_cycle(fired_cycle: float, current_cycle: float) -> bool:
    return current_cycle != 0.0 and fired_cycle != 0.0 and abs(fired_cycle - current_cycle) > 1.0


def _remove_orphans(warnings: dict[str, float], prefix: str, thresholds: list[int]) -> None:
    allowed = set(thresholds)
    orphans = [
        k for k in warnings
        if (t := parse_key_threshold(k, prefix)) is not None and t not in allowed
    ]
    for key in orphans:
        warnings.pop(key, None)


def is_quota_reset(
    current_pct: float,
    previous_pct: float,
    current_reset: datetime | None,
    previous_reset: datetime | None,
) -> bool:
    """Decoupled reset detection independent of user-selected warning thresholds."""
    if previous_pct >= RESET_DROP_FLOOR and (previous_pct - current_pct) > RESET_MINIMUM_DROP:
        return True
    if (
        current_reset is not None
        and previous_reset is not None
        and abs((current_reset - previous_reset).total_seconds()) > 1.0
        and current_pct < previous_pct
    ):
        return True
    return False


def evaluate_limit_notifications(
    *,
    current: float | None,
    previous: float | None,
    current_reset: datetime | None,
    previous_reset: datetime | None,
    has_reset_time: bool,
    prefix: str,
    thresholds: list[int],
    notified_warnings: dict[str, float],
) -> tuple[list[NotificationAction], dict[str, float]]:
    """Pure decision engine returning actions and updated persisted warning state."""
    if current is None:
        return [], dict(notified_warnings)
    warnings = dict(notified_warnings)

    if previous is not None and is_quota_reset(current, previous, current_reset, previous_reset):
        for key in [k for k in warnings if k.startswith(prefix)]:
            warnings.pop(key, None)
        return [NotificationAction("reset")], warnings

    _remove_orphans(warnings, prefix, thresholds)

    previous_pct = 0.0 if previous is None else previous
    current_cycle = current_reset.timestamp() if current_reset is not None else 0.0
    crossed: list[int] = []

    for threshold in thresholds:
        key = threshold_key(prefix, threshold)
        value = float(threshold)
        if key in warnings:
            fired_cycle = warnings[key]
            if _is_stale_cycle(fired_cycle, current_cycle) or (
                not has_reset_time and current < value
            ):
                warnings.pop(key, None)
            else:
                continue
        if previous_pct < value <= current:
            crossed.append(threshold)

    if not crossed:
        return [], warnings
    for threshold in crossed:
        warnings[threshold_key(prefix, threshold)] = current_cycle
    # Multiple tiers crossed in one jump emit only a single warning notification.
    return [NotificationAction("warning", percentage=current)], warnings


def silence_reached_thresholds(
    *,
    current: float,
    current_reset: datetime | None,
    prefix: str,
    thresholds: list[int],
    notified_warnings: dict[str, float],
) -> dict[str, float]:
    """Mark thresholds already <= current usage as notified for the active cycle."""
    warnings = dict(notified_warnings)
    _remove_orphans(warnings, prefix, thresholds)
    current_cycle = current_reset.timestamp() if current_reset is not None else 0.0
    for threshold in thresholds:
        if current >= float(threshold):
            key = threshold_key(prefix, threshold)
            if key in warnings and not _is_stale_cycle(warnings[key], current_cycle):
                continue
            warnings[key] = current_cycle
    return warnings


def classify_limit_category(key: str, window_seconds: int | None) -> NotificationCategory:
    if key in {"extra", "codex_credits"}:
        return "extra_usage"
    if window_seconds == 18000 or key == "five_hour":
        return "five_hour"
    return "weekly"
