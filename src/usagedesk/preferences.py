"""JSON preference adapter and backwards-compatible imports."""

import json
from pathlib import Path

from .adapters.announcements import (
    CODEX_FORECAST_URL,
    CodexAnnouncementFetchPolicy,
    CodexAnnouncementFetchState,
    CodexAnnouncementService,
    CodexResetAnnouncement,
    parse_codex_forecast,
)
from .adapters.autostart import RUN_REG_NAME, RUN_REG_PATH, LaunchAtLoginManager, WindowsRunBackend
from .adapters.github import RELEASES_API_URL, check_latest_release
from .rules.settings import AppPreferences
from .rules.versioning import (
    RELEASES_WEB_URL,
    UpdateInfo,
    is_newer_version,
    parse_version_key,
    select_release,
)
from .simulation import DebugSimulationConfig, build_debug_snapshots
from .storage import atomic_write

__all__ = [
    "AppPreferences",
    "CODEX_FORECAST_URL",
    "CodexAnnouncementFetchPolicy",
    "CodexAnnouncementFetchState",
    "CodexAnnouncementService",
    "CodexResetAnnouncement",
    "DebugSimulationConfig",
    "LaunchAtLoginManager",
    "PreferenceStore",
    "RELEASES_API_URL",
    "RELEASES_WEB_URL",
    "RUN_REG_NAME",
    "RUN_REG_PATH",
    "UpdateInfo",
    "WindowsRunBackend",
    "build_debug_snapshots",
    "check_latest_release",
    "is_newer_version",
    "parse_codex_forecast",
    "parse_version_key",
    "select_release",
]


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
