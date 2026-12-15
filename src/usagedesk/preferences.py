"""App preferences, Windows Launch-at-Login, update checker, Codex reset announcement, debug sim.

Policies and UX patterns adapted from Usage4Claude (MIT); see licenses/Usage4Claude-MIT.txt.
"""

from __future__ import annotations

import json
import re
import sys
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx

from .applog import AppLog
from .domain import FIXED_REFRESH_INTERVALS, QuotaLimit
from .providers import CodexCreditsInfo, ExtraUsageInfo, Snapshot
from .storage import atomic_write

RELEASES_API_URL = "https://api.github.com/repos/Alexandros509/UsageDesk/releases"
RELEASES_WEB_URL = "https://github.com/Alexandros509/UsageDesk/releases"
CODEX_FORECAST_URL = "https://codex-reset.com/api/forecast"
RUN_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_REG_NAME = "UsageDesk"


@dataclass(frozen=True)
class AppPreferences:
    refresh_mode: str = "smart"  # "smart" | "fixed"
    fixed_interval: int = 180  # 60 | 180 | 300 | 600
    graph_style: str = "ring"  # "ring" | "pace"
    pace_weekdays_only: bool = False
    time_format: str = "system"  # "system" | "12h" | "24h"
    codex_announcement_enabled: bool = False  # Opt-in third-party feed
    onboarding_completed: bool = False
    acknowledged_version: str = ""

    def sanitized(self) -> AppPreferences:
        return AppPreferences(
            refresh_mode=self.refresh_mode if self.refresh_mode in ("smart", "fixed") else "smart",
            fixed_interval=(
                self.fixed_interval if self.fixed_interval in FIXED_REFRESH_INTERVALS else 180
            ),
            graph_style=self.graph_style if self.graph_style in ("ring", "pace") else "ring",
            pace_weekdays_only=bool(self.pace_weekdays_only),
            time_format=self.time_format if self.time_format in ("system", "12h", "24h") else "system",
            codex_announcement_enabled=bool(self.codex_announcement_enabled),
            onboarding_completed=bool(self.onboarding_completed),
            acknowledged_version=str(self.acknowledged_version or "")[:40],
        )

    def to_dict(self) -> dict:
        clean = self.sanitized()
        return {
            "version": 1,
            "refresh_mode": clean.refresh_mode,
            "fixed_interval": clean.fixed_interval,
            "graph_style": clean.graph_style,
            "pace_weekdays_only": clean.pace_weekdays_only,
            "time_format": clean.time_format,
            "codex_announcement_enabled": clean.codex_announcement_enabled,
            "onboarding_completed": clean.onboarding_completed,
            "acknowledged_version": clean.acknowledged_version,
        }

    @classmethod
    def from_dict(cls, data: dict | None) -> AppPreferences:
        if not isinstance(data, dict):
            return cls()
        interval = data.get("fixed_interval", 180)
        return cls(
            refresh_mode=str(data.get("refresh_mode", "smart")),
            fixed_interval=int(interval) if isinstance(interval, int) else 180,
            graph_style=str(data.get("graph_style", "ring")),
            pace_weekdays_only=bool(data.get("pace_weekdays_only", False)),
            time_format=str(data.get("time_format", "system")),
            codex_announcement_enabled=bool(data.get("codex_announcement_enabled", False)),
            onboarding_completed=bool(data.get("onboarding_completed", False)),
            acknowledged_version=str(data.get("acknowledged_version", "")),
        ).sanitized()


class PreferenceStore:
    def __init__(self, directory: Path) -> None:
        self.path = Path(directory) / "preferences.json"

    def load(self) -> AppPreferences:
        if not self.path.exists():
            return AppPreferences()
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            return AppPreferences.from_dict(raw)
        except (OSError, ValueError, TypeError):
            return AppPreferences()

    def save(self, prefs: AppPreferences) -> None:
        data = (json.dumps(prefs.to_dict(), ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        atomic_write(self.path, data)


# --- Windows Launch at Login ---


class WindowsRunBackend:
    """Thin wrapper over HKCU Run registry key; injectable for unit tests."""

    def get(self) -> str | None:
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_REG_PATH, 0, winreg.KEY_READ) as key:
                value, _ = winreg.QueryValueEx(key, RUN_REG_NAME)
                return str(value) if value else None
        except FileNotFoundError:
            # Missing entry is normal 'disabled' state — never treat as an error.
            return None

    def set(self, command: str) -> None:
        import winreg

        with winreg.CreateKeyEx(
            winreg.HKEY_CURRENT_USER, RUN_REG_PATH, 0, winreg.KEY_SET_VALUE
        ) as key:
            winreg.SetValueEx(key, RUN_REG_NAME, 0, winreg.REG_SZ, command)

    def delete(self) -> None:
        import winreg

        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, RUN_REG_PATH, 0, winreg.KEY_SET_VALUE
            ) as key:
                winreg.DeleteValue(key, RUN_REG_NAME)
        except FileNotFoundError:
            pass


class LaunchAtLoginManager:
    def __init__(self, backend=None) -> None:
        self.backend = backend or WindowsRunBackend()

    @staticmethod
    def build_command(directory: Path | None = None) -> str:
        if getattr(sys, "frozen", False):
            base = f'"{sys.executable}"'
        else:
            pythonw = Path(sys.executable).with_name("pythonw.exe")
            exe = str(pythonw) if pythonw.exists() else sys.executable
            base = f'"{exe}" -m usagedesk.app'
        if directory is not None:
            return f'{base} --data-dir "{directory}"'
        return base

    def is_enabled(self) -> bool:
        try:
            return bool(self.backend.get())
        except OSError:
            return False

    def set_enabled(self, enabled: bool, directory: Path | None = None) -> None:
        if enabled:
            self.backend.set(self.build_command(directory))
            AppLog.event("Settings", "Enabled launch at login")
        else:
            self.backend.delete()
            AppLog.event("Settings", "Disabled launch at login")


# --- Semantic / PEP 440 Version Comparison & Update Checker ---

_VERSION_RE = re.compile(
    r"[vV]?(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)"
    r"(?:(?i:(a|alpha|b|beta|rc))([0-9]+)|"
    r"(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?)?"
)


def parse_version_key(version: str) -> tuple | None:
    """Map legacy tags and SemVer to the same precedence, excluding build metadata."""
    if not isinstance(version, str) or len(version) > 256:
        return None
    match = _VERSION_RE.fullmatch(version.strip())
    if not match:
        return None
    major, minor, patch, legacy, serial, prerelease = match.groups()
    if legacy:
        stage = legacy.lower()
        stage = {"a": "alpha", "b": "beta"}.get(stage, stage)
        prerelease = f"{stage}.{int(serial)}"
    identifiers = []
    if prerelease:
        for part in prerelease.split("."):
            if part.isdigit():
                if len(part) > 1 and part.startswith("0"):
                    return None
                identifiers.append((0, int(part)))
            else:
                identifiers.append((1, part))
    return int(major), int(minor), int(patch), not identifiers, tuple(identifiers)


def is_newer_version(latest: str, current: str) -> bool:
    lk, ck = parse_version_key(latest), parse_version_key(current)
    if lk is None or ck is None:
        return False
    return lk > ck


@dataclass(frozen=True)
class UpdateInfo:
    version: str
    url: str
    notes: str = ""


def check_latest_release(
    current_version: str,
    *,
    client_factory=httpx.Client,
) -> UpdateInfo | None:
    """Find a newer published release; prerelease builds also follow prereleases."""
    current_key = parse_version_key(current_version)
    if current_key is None:
        return None
    try:
        with client_factory(
            timeout=httpx.Timeout(10, connect=5),
            follow_redirects=False,
            trust_env=False,
            headers={
                "User-Agent": f"UsageDesk/{current_version}",
                "Accept": "application/vnd.github+json",
            },
        ) as client:
            # /latest excludes prereleases, including all current alpha builds.
            resp = client.get(RELEASES_API_URL, params={"per_page": 100})
            if resp.status_code != 200:
                return None
            data = resp.json()
            if not isinstance(data, list):
                return None
            newest_key, newest = current_key, None
            for release in data:
                if not isinstance(release, dict) or release.get("draft"):
                    continue
                tag = str(release.get("tag_name") or "")
                key = parse_version_key(tag)
                if key is None or key <= newest_key:
                    continue
                if current_key[3] and (release.get("prerelease") or not key[3]):
                    continue
                html_url = str(release.get("html_url") or RELEASES_WEB_URL)
                if not html_url.startswith("https://github.com/"):
                    html_url = RELEASES_WEB_URL
                newest_key, newest = key, UpdateInfo(
                    version=tag[1:] if tag.startswith(("v", "V")) else tag, url=html_url,
                    notes=str(release.get("body") or "")[:1000],
                )
            return newest
    except Exception:
        return None
    return None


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


# --- Debug Simulator (active only when --debug-ui is passed) ---


@dataclass
class DebugSimulationConfig:
    enabled: bool = False
    claude_5h: float = 42.0
    claude_7d: float = 68.0
    claude_opus: float = 35.0
    claude_sonnet: float = 55.0
    claude_extra_enabled: bool = True
    claude_extra_used: float = 12.50
    claude_extra_limit: float = 50.00
    codex_5h: float = 30.0
    codex_7d: float = 52.0
    codex_credits: float = 2500.0
    grok_7d: float = 44.0
    grokbot_7d: float = 38.0
    antigravity_5h: float = 25.0
    antigravity_7d: float = 60.0
    simulate_update: bool = False
    simulate_codex_announcement: bool = False


def build_debug_snapshots(config: DebugSimulationConfig, now: datetime | None = None) -> dict[str, Snapshot]:
    from decimal import Decimal

    ts = now or datetime.now(UTC)
    claude_limits = [
        QuotaLimit("five_hour", "5시간", config.claude_5h, ts + timedelta(hours=2, minutes=15), 18000),
        QuotaLimit("seven_day", "7일", config.claude_7d, ts + timedelta(days=3, hours=4), 604800),
        QuotaLimit("seven_day_opus", "Opus · 7일", config.claude_opus, ts + timedelta(days=3, hours=4), 604800),
        QuotaLimit("seven_day_sonnet", "Sonnet · 7일", config.claude_sonnet, ts + timedelta(days=3, hours=4), 604800),
    ]
    claude_extra = None
    claude_notes: list[str] = []
    if config.claude_extra_enabled and config.claude_extra_limit > 0:
        pct = min(100.0, (config.claude_extra_used / config.claude_extra_limit) * 100.0)
        claude_extra = ExtraUsageInfo(
            enabled=True,
            used=config.claude_extra_used,
            limit=config.claude_extra_limit,
            currency="USD",
            utilization=pct,
        )
        claude_limits.append(QuotaLimit("extra", "추가 사용량", pct, detail=claude_extra.formatted_amount))
        claude_notes.append(f"추가 사용량: {claude_extra.formatted_amount}")
    claude_snap = Snapshot(
        fetched_at=ts,
        limits=claude_limits,
        notes=claude_notes,
        extra_usage_enabled=bool(claude_extra and claude_extra.enabled),
        extra_usage=claude_extra,
    )

    credits = CodexCreditsInfo(
        has_credits=True,
        balance=Decimal(str(round(config.codex_credits, 1))),
    )
    codex_snap = Snapshot(
        fetched_at=ts,
        limits=[
            QuotaLimit("five_hour", "5시간", config.codex_5h, ts + timedelta(hours=3, minutes=10), 18000),
            QuotaLimit("seven_day", "7일", config.codex_7d, ts + timedelta(days=4, hours=6), 604800),
        ],
        notes=[f"남은 크레딧: {credits.balance}"],
        codex_credits=credits,
    )
    grok_snap = Snapshot(
        fetched_at=ts,
        limits=[
            QuotaLimit("account", "통합 주간 한도", config.grok_7d, ts + timedelta(days=2, hours=5), 604800),
        ],
    )
    grokbot_snap = Snapshot(
        fetched_at=ts,
        limits=[
            QuotaLimit("weekly", "주간 한도", config.grokbot_7d, ts + timedelta(days=5, hours=2), 604800),
        ],
    )
    agy_snap = Snapshot(
        fetched_at=ts,
        limits=[
            QuotaLimit("agy/gemini-5h", "Gemini · 5h", config.antigravity_5h, ts + timedelta(hours=4), 18000),
            QuotaLimit("agy/gemini-7d", "Gemini · 7d", config.antigravity_7d, ts + timedelta(days=4), 604800),
        ],
        quota_groups={"agy/gemini-5h": "gemini", "agy/gemini-7d": "gemini"},
    )
    return {
        "claude": claude_snap,
        "codex": codex_snap,
        "grok": grok_snap,
        "grokbot": grokbot_snap,
        "antigravity": agy_snap,
    }
