from __future__ import annotations

from dataclasses import dataclass

from ..domain import FIXED_REFRESH_INTERVALS


@dataclass(frozen=True)
class AppPreferences:
    refresh_mode: str = "smart"  # "smart" | "fixed"
    fixed_interval: int = 180  # 60 | 180 | 300 | 600
    graph_style: str = "ring"  # "ring" | "pace"
    pace_weekdays_only: bool = False
    time_format: str = "system"  # "system" | "12h" | "24h"
    codex_announcement_enabled: bool = False  # Opt-in third-party feed
    onboarding_completed: bool = False
    update_startup: bool = True
    update_daily: bool = True
    update_download: bool = False
    update_beta: bool = True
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
            update_startup=self.update_startup is not False,
            update_daily=self.update_daily is not False,
            update_download=self.update_download is True,
            update_beta=self.update_beta is True,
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
            "update_startup": clean.update_startup,
            "update_daily": clean.update_daily,
            "update_download": clean.update_download,
            "update_beta": clean.update_beta,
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
            update_startup=data.get("update_startup", True),
            update_daily=data.get("update_daily", True),
            update_download=data.get("update_download", False),
            update_beta=data.get("update_beta", True),
            acknowledged_version=str(data.get("acknowledged_version", "")),
        ).sanitized()
