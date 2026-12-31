"""Pure domain models, smart refresh, backoff, and reset verification policies.

Backoff, smart refresh, and reset-change logic adapted from Usage4Claude (MIT);
see licenses/Usage4Claude-MIT.txt.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

from .messages import tr

MAX_RETRY_AFTER = 3600.0
BASE_BACKOFF_DELAY = 60.0
MAX_BACKOFF_DELAY = 30 * 60.0
MAX_NETWORK_BACKOFF_DELAY = 5 * 60.0
MAX_JITTER_FRACTION = 0.2
MANUAL_COOLDOWN_SECONDS = 10.0

MONITORING_INTERVALS: dict[str, int] = {
    "active": 60,
    "idle_short": 180,
    "idle_medium": 300,
    "idle_long": 600,
}
FIXED_REFRESH_INTERVALS: tuple[int, ...] = (60, 180, 300, 600)
RESET_VERIFY_OFFSETS: tuple[float, ...] = (1.0, 10.0, 30.0)


@dataclass(frozen=True)
class QuotaLimit:
    key: str
    label: str
    used_percent: float | None
    reset_at_utc: datetime | None = None
    window_seconds: int | None = None
    badge_text: str | None = None
    detail: str = ""

    def __post_init__(self) -> None:
        value = self.used_percent
        if value is not None and (
            type(value) not in (int, float) or not math.isfinite(value) or value < 0
        ):
            raise ValueError(tr("사용률은 0 이상의 유한 숫자여야 합니다."))
        if self.reset_at_utc is not None:
            if self.reset_at_utc.utcoffset() is None:
                raise ValueError(tr("초기화 시각에는 시간대가 필요합니다."))
            object.__setattr__(self, "reset_at_utc", self.reset_at_utc.astimezone(UTC))
        if self.window_seconds is not None and (
            type(self.window_seconds) is not int or self.window_seconds <= 0
        ):
            raise ValueError(tr("사용량 창은 양의 정수 초여야 합니다."))

    @property
    def remaining_percent(self) -> float | None:
        return None if self.used_percent is None else max(0.0, 100.0 - self.used_percent)


def retry_after_seconds(header: str | None, received_at: datetime) -> float | None:
    """Parse RFC 9110 Retry-After (delta-seconds or IMF-fixdate).

    Returns None when absent, invalid, or <= 0 (Anthropic returns 'Retry-After: 0'
    during sustained 429 limits; treating 0 as absent prevents immediate retry loops).
    """
    if not header:
        return None
    raw = header.strip()
    if not raw:
        return None
    try:
        if raw.isascii() and raw.isdigit():
            seconds = float(raw)
        else:
            when = parsedate_to_datetime(raw)
            if when.utcoffset() is None:
                return None
            seconds = (when - received_at).total_seconds()
        if not math.isfinite(seconds) or seconds <= 0:
            return None
        return seconds
    except (ValueError, TypeError, OverflowError):
        return None


def has_reset_time_changed(old_time: datetime | None, new_time: datetime | None) -> bool:
    """Detect whether a quota's reset timestamp changed by more than 1 second."""
    if old_time is None and new_time is None:
        return False
    if (old_time is None) != (new_time is None):
        return True
    assert old_time is not None and new_time is not None
    return abs((new_time - old_time).total_seconds()) > 1.0


class SmartRefreshPolicy:
    """4-tier adaptive polling state machine (1m -> 3m -> 5m -> 10m).

    Any provider utilization change (> 0.01%) switches immediately back to active.
    All providers must remain unchanged to step down through idle tiers.
    """

    def __init__(self) -> None:
        self.current_mode: str = "active"
        self.unchanged_count: int = 0
        self.last_utilization_by_provider: dict[str, float] = {}

    def update(self, provider_utilizations: dict[str, float]) -> bool:
        """Process one completed refresh round. Returns True if monitoring mode changed."""
        if not provider_utilizations:
            return False
        changed = any(
            provider in self.last_utilization_by_provider
            and abs(util - self.last_utilization_by_provider[provider]) > 0.01
            for provider, util in provider_utilizations.items()
        )
        if changed:
            mode_changed = self._switch_to_active()
        else:
            mode_changed = self._handle_no_change()
        for provider, util in provider_utilizations.items():
            self.last_utilization_by_provider[provider] = util
        return mode_changed

    def promote_active(self) -> bool:
        """Force active mode (e.g. detail window opened or manual refresh)."""
        self.unchanged_count = 0
        if self.current_mode == "active":
            return False
        self.current_mode = "active"
        return True

    def reset(self) -> None:
        self.last_utilization_by_provider.clear()
        self.unchanged_count = 0
        self.current_mode = "active"

    def effective_interval(self, mode: str = "smart", fixed_interval: int = 180) -> int:
        if mode == "fixed":
            return fixed_interval if fixed_interval in FIXED_REFRESH_INTERVALS else 180
        return MONITORING_INTERVALS.get(self.current_mode, 60)

    def _switch_to_active(self) -> bool:
        self.unchanged_count = 0
        if self.current_mode == "active":
            return False
        self.current_mode = "active"
        return True

    def _handle_no_change(self) -> bool:
        self.unchanged_count += 1
        next_mode = self._next_idle_mode()
        if next_mode is None:
            return False
        self.current_mode = next_mode
        self.unchanged_count = 0
        return True

    def _next_idle_mode(self) -> str | None:
        if self.current_mode == "active" and self.unchanged_count >= 3:
            return "idle_short"
        if self.current_mode == "idle_short" and self.unchanged_count >= 6:
            return "idle_medium"
        if self.current_mode == "idle_medium" and self.unchanged_count >= 12:
            return "idle_long"
        return None


class ResetVerificationSchedule:
    """Schedules one-shot +1s, +10s, +30s probes after a quota's reset timestamp."""

    def __init__(self) -> None:
        self.tracked_reset: datetime | None = None
        self.pending_times: list[float] = []

    def update(
        self,
        reset_at_utc: datetime | None,
        now_utc: datetime,
        now_mono: float,
    ) -> None:
        if has_reset_time_changed(self.tracked_reset, reset_at_utc):
            self.cancel()
        self.tracked_reset = reset_at_utc
        if reset_at_utc is None:
            return
        if self.pending_times:
            return
        remaining = (reset_at_utc - now_utc).total_seconds()
        if remaining > 0:
            self.pending_times = [now_mono + remaining + offset for offset in RESET_VERIFY_OFFSETS]

    def pop_due(self, now_mono: float) -> bool:
        due = [t for t in self.pending_times if now_mono >= t]
        if not due:
            return False
        self.pending_times = [t for t in self.pending_times if now_mono < t]
        return True

    def cancel(self) -> None:
        self.pending_times.clear()

    def clear(self) -> None:
        self.tracked_reset = None
        self.pending_times.clear()


def compute_backoff_delay(
    consecutive_failures: int,
    error: str,
    retry_after: float | None = None,
    jitter_fraction: float = 0.0,
    *, timeout_cap: float = MAX_NETWORK_BACKOFF_DELAY,
) -> float:
    """Compute exponential backoff delay with per-error-type cap and proportional jitter."""
    if consecutive_failures <= 0:
        return 0.0
    cap = MAX_NETWORK_BACKOFF_DELAY if error == "OFFLINE" else MAX_BACKOFF_DELAY
    if error == "TIMEOUT":
        cap = timeout_cap
    exponent = min(consecutive_failures - 1, 16)
    delay = min(BASE_BACKOFF_DELAY * (2 ** exponent), cap)
    if error == "RATE_LIMITED" and retry_after is not None and retry_after > 0:
        delay = max(delay, min(retry_after, MAX_RETRY_AFTER))
    clamped_jitter = min(max(jitter_fraction, 0.0), MAX_JITTER_FRACTION)
    return delay * (1.0 + clamped_jitter)


class RefreshPolicy:
    """Pure per-provider scheduling & failure-backoff policy.

    Automatic refreshes respect failure backoff; user-initiated refreshes bypass
    backoff while still enforcing the 10-second manual cooldown and auth halt.
    """

    def __init__(self, *, timeout_cap: float = MAX_NETWORK_BACKOFF_DELAY) -> None:
        self.timeout_cap = timeout_cap
        self.generation = 0
        self.inflight = False
        self.failures = 0
        self.last_start = float("-inf")
        self.retry_at = 0.0
        self.next_auto = 0.0
        self.halted = True

    def begin(
        self,
        now: float,
        manual: bool = False,
        *,
        bypass_backoff: bool | None = None,
        min_interval: float = MANUAL_COOLDOWN_SECONDS,
    ) -> int | None:
        if self.halted or self.inflight:
            return None
        if now - self.last_start < min_interval:
            return None
        should_bypass = manual if bypass_backoff is None else bypass_backoff
        if not should_bypass and now < self.retry_at:
            return None
        if not manual and now < self.next_auto:
            return None
        self.generation += 1
        self.inflight = True
        self.last_start = now
        return self.generation

    def defer_auto(self, now: float, interval: float) -> None:
        """Push the next automatic tick forward by a full interval without fetching."""
        if not self.halted:
            self.next_auto = max(self.next_auto, now + max(1.0, interval))

    def reschedule(self, now: float, interval: float) -> None:
        """Apply a new refresh interval without triggering an immediate burst."""
        if not self.halted:
            self.next_auto = max(self.retry_at, now + max(1.0, interval))

    def finish(
        self,
        generation: int,
        now: float,
        error: str | None = None,
        retry_after: float | None = None,
        jitter: float = 0.0,
        *,
        jitter_fraction: float = 0.0,
        interval: float = 180.0,
    ) -> bool:
        if generation != self.generation or not self.inflight:
            return False
        if not math.isfinite(jitter) or not 0 <= jitter <= 5:
            raise ValueError(tr("지터는 0~5초입니다."))
        if not math.isfinite(jitter_fraction) or not 0 <= jitter_fraction <= MAX_JITTER_FRACTION:
            raise ValueError(tr("비례 지터는 0~0.2 범위여야 합니다."))
        if retry_after is not None and (not math.isfinite(retry_after) or retry_after < 0):
            raise ValueError(tr("재시도 대기는 유한한 0 이상 값이어야 합니다."))
        self.inflight = False
        if error == "CANCELLED":
            # Cancelled by a newer request: never counts as a network failure.
            return True
        if error is None:
            self.failures = 0
            self.retry_at = 0.0
            self.next_auto = now + interval
        elif error in {"AUTH_REQUIRED", "BLOCKED", "USAGE_DASHBOARD_UNAVAILABLE"}:
            self.halted = True
        elif error == "USAGE_UNAVAILABLE":
            self.retry_at = 0.0
            self.next_auto = now + interval + jitter
        else:
            self.failures += 1
            effective_retry = retry_after if retry_after and retry_after > 0 else None
            delay = compute_backoff_delay(
                self.failures, error, effective_retry, jitter_fraction=jitter_fraction,
                timeout_cap=self.timeout_cap,
            )
            self.retry_at = self.next_auto = now + delay + jitter
        return True

    def clear_backoff(self) -> None:
        self.failures = 0
        self.retry_at = 0.0

    def disconnect(self) -> None:
        self.generation += 1
        self.inflight = False
        self.halted = True

    def reconnect(self) -> None:
        self.disconnect()
        self.halted = False
        self.failures = 0
        self.last_start = float("-inf")
        self.retry_at = self.next_auto = 0.0


def retain_previous(previous: list[QuotaLimit], incoming: list[QuotaLimit]) -> bool:
    """An incomplete reading may only borrow values from the same reset windows."""
    return any(q.used_percent is not None for q in previous) and [
        (q.key, q.reset_at_utc) for q in previous
    ] == [(q.key, q.reset_at_utc) for q in incoming]
