"""Display preferences and quota selection without Qt or Windows dependencies."""

from __future__ import annotations

from dataclasses import dataclass

from .domain import QuotaLimit
from .formatting import (
    DEFAULT_ELEMENT_COLORS,
    limit_shape,
)
from .i18n import tr
from .quota_view import SERVICES

BAR_MODES = ('orbit', 'classic', 'capsule', 'tray', 'taskbar')


@dataclass(frozen=True)
class DisplayOptions:
    size: str = "standard"
    theme: str = "translucent"
    appearance: str = "system"
    icons: bool = True
    percentages: bool = True
    mode: str = "smart"
    selected: tuple[str, ...] = ()
    programs: tuple[str, ...] = ()
    length: str = "auto"
    placement: str = "floating"
    quota_display: str = "used"
    reset_display: str = "off"
    tray_mode: bool = False
    hide_unselected: bool = False
    cpu_ai: bool = False
    cpu_programs: bool = False
    monitor_mode: str = 'last'
    monitor_id: str = ''
    return_to_monitor: bool = True
    provider_names: bool = True
    ring_style: str = "split_plus"
    ring_color_mode: str = "severity"
    color_5h: str = DEFAULT_ELEMENT_COLORS["5h"]
    color_7d: str = DEFAULT_ELEMENT_COLORS["7d"]
    color_model: str = DEFAULT_ELEMENT_COLORS["model"]
    color_extra: str = DEFAULT_ELEMENT_COLORS["extra"]
    surface_mode: str = 'classic'
    resume_surface: str = 'classic'
    focus_key: str = ''
    orbit_order: tuple = tuple(SERVICES)
    orbit_services: tuple = tuple(SERVICES)
    taskbar_services: tuple = ('auto',)
    taskbar_enabled: bool = False
    resume_taskbar: bool = False
    orbit_hover: bool = True
    orbit_layout: str = 'auto'
    orbit_numbers: tuple = ('horizontal', 'vertical')
    taskbar_style: str = 'native'
    dock_size: int = 30
    dock_gap: int = 6
    dock_margin: int = 8
    dock_shrink: bool = False
    dock_hide: bool = True
    dock_fullscreen: bool = True
    enabled_modes: tuple[str, ...] | None = None
    resume_modes: tuple[str, ...] | None = None
    capsule_placement: str = 'floating'

    # Missing entries inherit the legacy selection. Zero is an explicit hide.
    periods: tuple[str, ...] = ()

    def mask(self, mode, provider):
        prefix = f"{mode}/{provider}/"
        return next((int(item[-1]) for item in self.periods if item.startswith(prefix)
                     and item[len(prefix):] in ('0', '1', '2', '3')), None)

    @property
    def active_modes(self):
        if self.enabled_modes is not None:
            return self.enabled_modes
        modes = ['tray' if self.tray_mode else self.surface_mode]
        if self.taskbar_enabled and 'taskbar' not in modes:
            modes.append('taskbar')
        return tuple(modes)


def visible_limits(snapshot, provider, options, mode='classic'):
    if not snapshot:
        return []
    mask = options.mask(mode, provider)
    if mask == 0:
        return []

    def selected(quota):
        if (mask is not None and quota.window_seconds in (18000, 604800)
                and limit_shape(quota, provider) in ('circle', 'dashed_circle')):
            if provider != 'antigravity' or quota.label.split(' · ')[0].casefold() == 'gemini':
                return mask & (1 if quota.window_seconds == 18000 else 2)
        return options.mode == 'smart' or quota_selected(snapshot, provider, quota.key, options.selected)

    result = [
        quota
        for quota in snapshot.limits
        if (
            quota.used_percent is not None
            or provider == "antigravity"
            or provider in {"grok", "grokbot"}
            and quota.reset_at_utc is not None
        )
        and selected(quota)
    ]
    credits = getattr(snapshot, "codex_credits", None)
    if (
        provider == "codex"
        and credits is not None
        and credits.enabled
        and credits.badge_text is not None
        and (
            options.mode == "smart"
            or quota_selected(snapshot, provider, "codex_credits", options.selected)
        )
    ):
        result.append(
            QuotaLimit(
                "codex_credits",
                tr("크레딧"),
                None,
                badge_text=credits.badge_text,
            )
        )
    return result


def quota_selected(snapshot, provider, key, selected):
    return f"{provider}/{key}" in selected or any(
        f"{provider}/{old}" in selected for old, new in snapshot.aliases.items() if new == key
    )
