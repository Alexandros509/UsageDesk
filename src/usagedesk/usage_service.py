"""Usage application. Workers run the returned operations, the owner serializes results."""

import random
from collections.abc import Callable, Mapping
from datetime import datetime
from functools import partial

from .domain import (
    MAX_JITTER_FRACTION,
    RefreshPolicy,
    ResetVerificationSchedule,
    SmartRefreshPolicy,
    retain_previous,
)
from .ports import (
    Cadence,
    EventLog,
    LinkedSource,
    ProviderError,
    Reading,
    UsageNotifications,
)


class UsageService:
    def __init__(
        self,
        sessions: Mapping[str, LinkedSource],
        notifications: UsageNotifications,
        names: Mapping[str, str],
        log: EventLog,
        *,
        revision: Callable[[str], object | None],
        uniform: Callable[[float, float], float] = random.uniform,
    ):
        self.sessions = sessions
        self.notifications = notifications
        self.names = names
        self.log = log
        self.revision = revision
        self.uniform = uniform
        self.snapshots: dict[str, Reading] = {}
        self.errors: dict[str, str] = {}
        self.last_fetch = float("-inf")
        self.revisions = {}
        self.policies = {key: RefreshPolicy() for key in self.sessions}
        self.smart_policy = SmartRefreshPolicy()
        self.reset_schedules = {key: ResetVerificationSchedule() for key in self.sessions}

    def interval(self, prefs: Cadence) -> int:
        return self.smart_policy.effective_interval(prefs.refresh_mode, prefs.fixed_interval)

    def reschedule(self, prefs: Cadence, now: float) -> int:
        if prefs.refresh_mode == "fixed":
            self.smart_policy.reset()
        interval = self.interval(prefs)
        for policy in self.policies.values():
            policy.reschedule(now, interval)
        return interval

    def window_opened(self, prefs: Cadence, now: float) -> bool:
        if prefs.refresh_mode == "smart" and self.smart_policy.promote_active():
            self.reschedule(prefs, now)
        return now - self.last_fetch >= 10.0

    def restore(self, key: str):
        source = self.sessions[key]
        return partial(source.restore, source.epoch)

    def begin(
        self, key: str, prefs: Cadence, now: float, manual=False, *, bypass_backoff=None
    ) -> Callable[[], Reading] | None:
        session = self.sessions[key]
        if session.tokens is None:
            return None
        if manual and prefs.refresh_mode == "smart":
            if self.smart_policy.promote_active():
                self.log.event("Refresh", f"Manual refresh ({key}) promoted smart mode to active")
        policy = self.policies[key]
        if policy.begin(now, manual, bypass_backoff=bypass_backoff) is None:
            return None
        # Push next automatic tick forward by a full interval so out-of-band fetches never double-fire.
        policy.defer_auto(now, self.interval(prefs))
        self.last_fetch = now
        return partial(session.fetch, session.epoch)

    def clear_reading(self, key):
        self.snapshots.pop(key, None)
        self.errors.pop(key, None)
        self.reset_schedules[key].clear()

    def start_login(self, key, now):
        self.clear_reading(key)
        self.policies[key].reconnect()
        self.policies[key].begin(now, True)

    def connect(self, key, now, *arguments):
        epoch = self.sessions[key].reset()
        self.start_login(key, now)
        return partial(self.sessions[key].connect, epoch, *arguments)

    def disconnect(self, key):
        self.policies[key].disconnect()
        self.snapshots.pop(key, None)
        self.reset_schedules[key].clear()
        self.notifications.reset_account_states(key, "default")
        try:
            self.sessions[key].reset(delete=True)
            self.errors.pop(key, None)
        except ProviderError as exc:
            self.errors[key] = exc.code

    def login_blocked(self, key, now):
        return self.errors.get(key) == "RATE_LIMITED" and now < self.policies[key].retry_at

    def wake_targets(self):
        return (
            key
            for key, source in self.sessions.items()
            if source.tokens is not None and not self.policies[key].halted
        )

    def tick(self, busy, now):
        self.check_updates(busy, now)
        for key in self.sessions:
            verify = self.reset_schedules[key].pop_due(now)
            if verify:
                self.log.event("Refresh", f"{key} precision reset verification triggered")
            yield key, verify

    def check_updates(self, busy, now):
        """Read again as soon as a source says that its data changed on disk."""
        for key, source in self.sessions.items():
            revision = self.revision(key)
            if (
                revision is None
                or key in busy
                or source.tokens is None
                or now - self.policies[key].last_start < 10
            ):
                continue
            if revision != self.revisions.get(key):
                self.revisions[key] = revision
                self.policies[key].reconnect()

    @staticmethod
    def _primary_utilization(snapshot) -> float | None:
        values = [q.used_percent for q in snapshot.limits if q.used_percent is not None]
        return max(values) if values else None

    @staticmethod
    def _nearest_reset(snapshot) -> datetime | None:
        resets = [q.reset_at_utc for q in snapshot.limits if q.reset_at_utc is not None]
        return min(resets) if resets else None

    def restored(self, key, epoch, value, error):
        if epoch != self.sessions[key].epoch:
            return False
        if error:
            self.errors[key] = error.code
            self.log.error("Auth", f"{key} credential restore failed: {error.code}")
        elif value:
            self.policies[key].reconnect()
            return True
        return False

    def finish(
        self,
        key: str,
        epoch: int,
        value: Reading | None,
        error: ProviderError | None,
        prefs: Cadence,
        now_mono: float,
        now_utc: datetime,
    ) -> bool:
        """Return true only for a new complete reading from the current account."""
        if epoch != self.sessions[key].epoch:
            return False
        if error is None and value is None:
            error = ProviderError("USAGE_UNAVAILABLE")
        policy = self.policies[key]
        partial = (
            key == "antigravity"
            and not error
            and value.limits
            and all(q.used_percent is None for q in value.limits)
        )

        if not error and not partial:
            util = self._primary_utilization(value)
            if util is not None and prefs.refresh_mode == "smart":
                if self.smart_policy.update({key: util}):
                    self.log.event(
                        "Refresh",
                        f"Smart mode transitioned to {self.smart_policy.current_mode} "
                        f"({self.interval(prefs)}s)",
                    )
        interval = self.interval(prefs)
        policy.finish(
            policy.generation,
            now_mono,
            error.code if error else "USAGE_UNAVAILABLE" if partial else None,
            error.retry_after if error else None,
            self.uniform(0, 5) if partial else 0.0,
            jitter_fraction=self.uniform(0.0, MAX_JITTER_FRACTION) if error else 0.0,
            interval=interval,
        )
        if error:
            self.errors[key] = error.code
            if key == "claude" and error.code == "USAGE_UNAVAILABLE":
                self.snapshots.pop(key, None)  # Every window it described has ended.
            self.log.warning("Refresh", f"{key} refresh failed: {error.code}")
            if error.code in {
                "STORAGE_ERROR",
                "AGY_NOT_FOUND",
                "CODEX_NOT_FOUND",
                "CLAUDE_LINK_REPLACED",
                "CLAUDE_BACKUP_INVALID",
                "CLAUDE_SETTINGS_INVALID",
            }:
                policy.halted = True
        elif partial:
            self.errors[key] = "USAGE_UNAVAILABLE"
            previous = self.snapshots.get(key)
            if previous is None or not retain_previous(previous.limits, value.limits):
                self.snapshots[key] = value
        else:
            previous = self.snapshots.get(key)
            self.errors.pop(key, None)
            self.snapshots[key] = value
            self.notifications.check_snapshot(
                key,
                self.names.get(key, key.title()),
                "default",
                value,
                previous,
            )
            self.reset_schedules[key].update(self._nearest_reset(value), now_utc, now_mono)
            return True
        return False
