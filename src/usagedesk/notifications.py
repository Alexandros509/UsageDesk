"""Pure usage notification decision engine and persisted Windows notification coordinator.

Adapted from Usage4Claude NotificationDecisionEngine & NotificationManager (MIT);
see licenses/Usage4Claude-MIT.txt.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal

from .applog import AppLog
from .i18n import tr
from .storage import atomic_write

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


@dataclass
class _Reading:
    category: NotificationCategory
    percentage: float
    reset_at_utc: datetime | None


class NotificationCoordinator:
    """Persists notification config & dedup records, and dispatches Windows tray alerts."""

    def __init__(self, directory: Path, emit=None) -> None:
        self.path = Path(directory) / "notifications.json"
        self.emit = emit  # Callable[[str, str], None]
        self.config = NotificationThresholdConfig()
        self.notified_warnings: dict[str, float] = {}
        self._latest_readings: dict[str, _Reading] = {}
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                self.config = NotificationThresholdConfig.from_dict(data.get("config"))
                raw_warnings = data.get("notified_warnings")
                if isinstance(raw_warnings, dict):
                    self.notified_warnings = {
                        str(k): float(v)
                        for k, v in raw_warnings.items()
                        if isinstance(v, (int, float)) and not isinstance(v, bool)
                    }
        except (OSError, ValueError, TypeError):
            self.config = NotificationThresholdConfig()
            self.notified_warnings = {}

    def save(self) -> None:
        payload = {
            "version": 1,
            "config": self.config.to_dict(),
            "notified_warnings": self.notified_warnings,
        }
        try:
            atomic_write(
                self.path,
                (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
            )
        except OSError:
            AppLog.warning("Notifications", "Failed to persist notification state")

    def update_config(self, config: NotificationThresholdConfig) -> None:
        clean = config.sanitized()
        self.config = clean
        warnings = dict(self.notified_warnings)
        for prefix, reading in self._latest_readings.items():
            warnings = silence_reached_thresholds(
                current=reading.percentage,
                current_reset=reading.reset_at_utc,
                prefix=prefix,
                thresholds=clean.thresholds_for(reading.category),
                notified_warnings=warnings,
            )
        self.notified_warnings = warnings
        self.save()

    def reset_account_states(self, provider: str, account_id: str | None) -> None:
        prefix = account_prefix(provider, account_id)
        before = len(self.notified_warnings)
        self.notified_warnings = {
            k: v for k, v in self.notified_warnings.items() if not k.startswith(prefix)
        }
        for key in [k for k in self._latest_readings if k.startswith(prefix)]:
            self._latest_readings.pop(key, None)
        if len(self.notified_warnings) != before:
            self.save()

    def reset_defaults(self) -> None:
        self.update_config(NotificationThresholdConfig())

    def check_snapshot(
        self,
        provider: str,
        provider_name: str,
        account_id: str | None,
        current_snapshot,
        previous_snapshot,
    ) -> list[tuple[str, str]]:
        """Evaluate all limits on a snapshot; returns emitted (title, message) pairs."""
        emitted: list[tuple[str, str]] = []
        if current_snapshot is None:
            return emitted
        prev_by_key = {
            q.key: q for q in (previous_snapshot.limits if previous_snapshot is not None else [])
        }
        changed = False
        for quota in current_snapshot.limits:
            if quota.used_percent is None:
                continue
            prev_quota = prev_by_key.get(quota.key)
            category = classify_limit_category(quota.key, quota.window_seconds)
            prefix = limit_prefix(provider, account_id, quota.key)
            self._latest_readings[prefix] = _Reading(
                category, quota.used_percent, quota.reset_at_utc
            )
            actions, updated = evaluate_limit_notifications(
                current=quota.used_percent,
                previous=prev_quota.used_percent if prev_quota is not None else None,
                current_reset=quota.reset_at_utc,
                previous_reset=prev_quota.reset_at_utc if prev_quota is not None else None,
                has_reset_time=category != "extra_usage",
                prefix=prefix,
                thresholds=self.config.thresholds_for(category),
                notified_warnings=self.notified_warnings,
            )
            if updated != self.notified_warnings:
                self.notified_warnings = updated
                changed = True
            for action in actions:
                msg = self._build_message(provider_name, quota.label, action)
                if msg is not None:
                    emitted.append(msg)

        # Codex prepaid credits exhaustion binary signal.
        credits = getattr(current_snapshot, "codex_credits", None)
        prev_credits = getattr(previous_snapshot, "codex_credits", None) if previous_snapshot else None
        if credits is not None and credits.notification_percentage is not None:
            prefix = limit_prefix(provider, account_id, "codex_credits")
            self._latest_readings[prefix] = _Reading(
                "extra_usage", credits.notification_percentage, None
            )
            actions, updated = evaluate_limit_notifications(
                current=credits.notification_percentage,
                previous=prev_credits.notification_percentage if prev_credits else None,
                current_reset=None,
                previous_reset=None,
                has_reset_time=False,
                prefix=prefix,
                thresholds=self.config.thresholds_for("extra_usage"),
                notified_warnings=self.notified_warnings,
            )
            if updated != self.notified_warnings:
                self.notified_warnings = updated
                changed = True
            for action in actions:
                msg = self._build_message(provider_name, tr("크레딧"), action)
                if msg is not None:
                    emitted.append(msg)

        if changed:
            self.save()
        for title, body in emitted:
            AppLog.event("Notifications", f"Emitting alert: {title} — {body}")
            if self.emit is not None:
                self.emit(title, body)
        return emitted

    def _build_message(
        self,
        provider_name: str,
        limit_label: str,
        action: NotificationAction,
    ) -> tuple[str, str] | None:
        if not self.config.enabled:
            return None
        if action.kind == "reset":
            if not self.config.reset_enabled:
                return None
            return (
                tr("{p0} 한도 초기화", p0=provider_name),
                tr("{p0} 사용 한도가 초기화되었습니다.", p0=limit_label),
            )
        pct = 0 if action.percentage is None else round(action.percentage)
        return (
            tr("{p0} 사용량 알림", p0=provider_name),
            tr("{p0} 사용량이 {p1}%에 도달했습니다.", p0=limit_label, p1=pct),
        )
