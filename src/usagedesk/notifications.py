"""Pure usage notification decision engine and persisted Windows notification coordinator.

Adapted from Usage4Claude NotificationDecisionEngine & NotificationManager (MIT);
see licenses/Usage4Claude-MIT.txt.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .applog import AppLog
from .i18n import tr
from .rules.alerts import (
    RESET_DROP_FLOOR,
    RESET_MINIMUM_DROP,
    THRESHOLD_MAX,
    THRESHOLD_MIN,
    THRESHOLD_STEP,
    NotificationAction,
    NotificationCategory,
    NotificationThresholdConfig,
    account_prefix,
    classify_limit_category,
    evaluate_limit_notifications,
    is_quota_reset,
    limit_prefix,
    parse_key_threshold,
    silence_reached_thresholds,
    threshold_key,
)
from .storage import atomic_write

__all__ = [
    "NotificationAction",
    "NotificationCategory",
    "NotificationCoordinator",
    "NotificationThresholdConfig",
    "RESET_DROP_FLOOR",
    "RESET_MINIMUM_DROP",
    "THRESHOLD_MAX",
    "THRESHOLD_MIN",
    "THRESHOLD_STEP",
    "account_prefix",
    "classify_limit_category",
    "evaluate_limit_notifications",
    "is_quota_reset",
    "limit_prefix",
    "parse_key_threshold",
    "silence_reached_thresholds",
    "threshold_key",
]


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
            previous = (prev_quota.used_percent, prev_quota.reset_at_utc) if prev_quota else (None, None)
            if prev_quota is None and (last := self._latest_readings.get(prefix)):
                # A limit can be absent between two windows. Compare with its last reading.
                previous = (last.percentage, last.reset_at_utc)
            self._latest_readings[prefix] = _Reading(
                category, quota.used_percent, quota.reset_at_utc
            )
            actions, updated = evaluate_limit_notifications(
                current=quota.used_percent,
                previous=previous[0],
                current_reset=quota.reset_at_utc,
                previous_reset=previous[1],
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
