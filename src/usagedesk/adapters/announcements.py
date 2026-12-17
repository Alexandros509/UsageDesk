from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import UTC, datetime

import httpx

CODEX_FORECAST_URL = "https://codex-reset.com/api/forecast"
# --- Codex Global Reset Announcement (Opt-in Beta, Silent-Failure Contract) ---


@dataclass(frozen=True)
class CodexResetAnnouncement:
    title: str
    expected_at_utc: datetime | None = None
    source: str = "codex-reset.com"
    quote: str = ""


@dataclass(frozen=True)
class CodexAnnouncementFetchState:
    last_attempt_at: float | None = None
    cached_at: float | None = None
    has_active_announcement: bool = False
    consecutive_failures: int = 0


class CodexAnnouncementFetchPolicy:
    MIN_INTERVAL = 60.0
    QUIET_TTL = 30 * 60.0
    ACTIVE_TTL = 10 * 60.0
    BACKOFF_LADDER = (5 * 60.0, 15 * 60.0, 30 * 60.0, 60 * 60.0)

    @classmethod
    def backoff_interval(cls, failures: int) -> float:
        if failures <= 0:
            return 0.0
        return cls.BACKOFF_LADDER[min(failures, len(cls.BACKOFF_LADDER)) - 1]

    @classmethod
    def should_fetch(cls, state: CodexAnnouncementFetchState, now_mono: float) -> bool:
        if state.last_attempt_at is not None and (now_mono - state.last_attempt_at) < cls.MIN_INTERVAL:
            return False
        if state.consecutive_failures > 0 and state.last_attempt_at is not None:
            if (now_mono - state.last_attempt_at) < cls.backoff_interval(state.consecutive_failures):
                return False
        if state.cached_at is None:
            return True
        ttl = cls.ACTIVE_TTL if state.has_active_announcement else cls.QUIET_TTL
        return (now_mono - state.cached_at) >= ttl


def parse_codex_forecast(body: dict) -> CodexResetAnnouncement | None:
    if not isinstance(body, dict):
        return None
    alert = body.get("latest_alert")
    if not isinstance(alert, dict):
        return None
    if alert.get("active") is False:
        return None
    title = str(alert.get("title") or alert.get("summary") or "").strip()
    quote = str(alert.get("quote") or alert.get("message") or "").strip()
    raw_time = alert.get("expected_at") or alert.get("reset_at")
    expected: datetime | None = None
    if isinstance(raw_time, str) and raw_time.strip():
        try:
            dt = datetime.fromisoformat(raw_time.replace("Z", "+00:00"))
            if dt.utcoffset() is not None:
                expected = dt.astimezone(UTC)
        except ValueError:
            expected = None
    if not title and not quote and expected is None:
        return None
    return CodexResetAnnouncement(
        title=title[:120] or "Codex Reset Watch",
        expected_at_utc=expected,
        quote=quote[:300],
    )


class CodexAnnouncementService:
    """Silent-failure sidecar fetcher for opt-in Codex reset announcements."""

    def __init__(self, client_factory=httpx.Client) -> None:
        self.client_factory = client_factory
        self.state = CodexAnnouncementFetchState()
        self.cached: CodexResetAnnouncement | None = None

    def fetch_if_needed(self, now_mono: float | None = None) -> CodexResetAnnouncement | None:
        now = time.monotonic() if now_mono is None else now_mono
        if not CodexAnnouncementFetchPolicy.should_fetch(self.state, now):
            return self.cached
        try:
            with self.client_factory(
                timeout=httpx.Timeout(8, connect=4),
                follow_redirects=False,
                trust_env=False,
                headers={"User-Agent": "UsageDesk/0.1", "Accept": "application/json"},
            ) as client:
                resp = client.get(CODEX_FORECAST_URL)
                if resp.status_code != 200:
                    raise RuntimeError(f"HTTP {resp.status_code}")
                parsed = parse_codex_forecast(resp.json())
                self.cached = parsed
                self.state = CodexAnnouncementFetchState(
                    last_attempt_at=now,
                    cached_at=now,
                    has_active_announcement=parsed is not None,
                    consecutive_failures=0,
                )
                return parsed
        except Exception:
            self.state = CodexAnnouncementFetchState(
                last_attempt_at=now,
                cached_at=self.state.cached_at,
                has_active_announcement=self.state.has_active_announcement,
                consecutive_failures=self.state.consecutive_failures + 1,
            )
            return self.cached
