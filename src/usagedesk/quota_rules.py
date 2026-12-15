"""Subscription quota decisions. No UI, API client or persistence imports."""
from typing import NamedTuple


class EffectiveUsage(NamedTuple):
    used: float | None
    remaining: float | None
    weekly_blocked: bool


def exhausted_weekly(quota, provider: str | None, snapshot):
    """Account-wide weekly exhaustion limits the five-hour subscription pool."""
    if snapshot is None or quota.used_percent is None:
        return None
    if provider == "antigravity":
        if quota.window_seconds != 18000:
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
        if quota.window_seconds != 18000:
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


def effective_usage(quota, provider, snapshot):
    """Keep reported values intact when a shared weekly limit blocks a shorter window."""
    if exhausted_weekly(quota, provider, snapshot) is not None:
        return EffectiveUsage(100.0, 0.0, True)
    return EffectiveUsage(quota.used_percent, quota.remaining_percent, False)
