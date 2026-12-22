"""Read and persist validated display preferences through QSettings."""

from __future__ import annotations

import shutil

from PySide6.QtCore import QPoint, QSettings

from .display_options import BAR_MODES, DisplayOptions
from .formatting import (
    DEFAULT_ELEMENT_COLORS,
    RING_COLOR_MODES,
    RING_STYLES,
)
from .i18n import tr
from .quota_view import SERVICES


def _valid_hex(value, default: str) -> str:
    if (
        isinstance(value, str)
        and len(value) == 7
        and value.startswith("#")
        and all(c in "0123456789abcdefABCDEF" for c in value[1:])
    ):
        return value.lower()
    return default


class DisplayStore:
    def __init__(self, directory):
        self.path = directory / "display.ini"
        self.backup = directory / "display.previous.ini"
        self.settings = QSettings(str(self.path), QSettings.IniFormat)

    def restore_backup(self):
        if not self.backup.is_file():
            return False
        source = QSettings(str(self.backup), QSettings.IniFormat)
        keys = source.allKeys()
        if not keys or source.status() != QSettings.NoError:
            return False
        if self.path.exists():
            shutil.copyfile(self.path, self.path.with_suffix('.recovery.ini'))
        self.settings.clear()
        for key in keys:
            self.settings.setValue(key, source.value(key))
        self.sync()
        return True

    def load(self):
        def choice(key, allowed, default):
            value = self.settings.value(key, default)
            return value if value in allowed else default

        def boolean(key, default="true"):
            return str(self.settings.value(key, default)).lower() == "true"

        def pixels(key, allowed, default):
            raw = str(self.settings.value(key, default))
            return int(raw) if raw in {str(v) for v in allowed} else default

        icons, percentages = boolean("icons"), boolean("percentages")
        def selection(key):
            values = self.settings.value(key, [])
            if isinstance(values, str):
                values = [values]
            return tuple(v for v in values if isinstance(v, str)) if isinstance(values, list) else ()
        legacy_tray = self.settings.value("placement") == "tray"
        monitor = self.settings.value('monitor_id', '')
        if not isinstance(monitor, str) or len(monitor) != 64 or any(c not in '0123456789abcdef' for c in monitor):
            monitor = ''
        focus = self.settings.value('focus_key', '')
        if not isinstance(focus, str) or len(focus) > 200:
            focus = ''
        # Grok stopped being a display service in beta.12; forget what older settings say about it.
        order = tuple(k for k in selection('orbit_order') if k in SERVICES)
        if focus.split(':')[0] not in SERVICES:
            focus = ''
        chosen = selection('selected')
        selected = tuple(k for k in chosen if not k.startswith(('grok/', 'grokbot/')))
        def services(key, default):
            values = saved(key, default)
            kept = tuple(k for k in values if k in SERVICES or k == 'auto')
            return kept if kept or not values else default
        def saved(key, default):
            return selection(key) if self.settings.contains(key) else default
        def modes(key):
            if not self.settings.contains(key):
                return None
            values = selection(key)
            active = tuple(k for k in BAR_MODES if k in values)
            return ('capsule',) if not active and 'mini' in values else active

        def ribbon_placement(key):
            legacy = not self.settings.contains('enabled_modes') and self.settings.value('surface_mode') == key
            default = choice('placement', ('top', 'bottom'), 'floating') if legacy else 'floating'
            return choice(key+'_placement', ('floating', 'top', 'bottom'), default)

        # Keep retired mini dock coordinates in the INI for older builds.
        enabled = modes('enabled_modes')
        surface = choice('surface_mode', BAR_MODES, 'classic')
        if self.settings.value('surface_mode') == 'mini':
            if enabled is None:
                enabled = ('taskbar',) if boolean('taskbar_enabled', 'false') else ('capsule',)
            surface = next(iter(enabled), 'capsule')
        return DisplayOptions(
            choice("size", ("compact", "standard", "prominent"), "standard"),
            choice("theme", ("translucent", "background", "mono"), "translucent"),
            choice("appearance", ("system", "light", "dark"), "system"),
            icons,
            percentages or not icons,
            choice("mode", ("smart", "custom"), "smart") if selected or not chosen else "smart",
            selected,
            selection("programs"),
            choice("length", ("auto", "wide", "full"), "auto"),
            choice("placement", ("floating", "top", "bottom"), "floating"),
            choice("quota_display", ("used", "remaining"), "used"),
            choice("reset_display", ("off", "inline"), "off"),
            legacy_tray or boolean("tray_mode", "false"),
            boolean("hide_unselected", "false"),
            boolean("cpu_ai", "false"),
            boolean("cpu_programs", "false"),
            choice('monitor_mode', ('last', 'primary', 'selected'), 'last'),
            monitor,
            boolean('return_to_monitor'),
            boolean('provider_names'),
            choice("ring_style", RING_STYLES, "split_plus"),
            choice("ring_color_mode", RING_COLOR_MODES, "severity"),
            _valid_hex(self.settings.value("color_5h"), DEFAULT_ELEMENT_COLORS["5h"]),
            _valid_hex(self.settings.value("color_7d"), DEFAULT_ELEMENT_COLORS["7d"]),
            _valid_hex(self.settings.value("color_model"), DEFAULT_ELEMENT_COLORS["model"]),
            _valid_hex(self.settings.value("color_extra"), DEFAULT_ELEMENT_COLORS["extra"]),
            surface,
            choice('resume_surface', ('classic', 'capsule', 'orbit'),
                   'capsule' if self.settings.value('resume_surface') == 'mini' else 'classic'),
            focus,
            order if sorted(order) == sorted(SERVICES) else tuple(SERVICES),
            services('orbit_services', tuple(SERVICES)),
            services('taskbar_services', ('auto',)),
            boolean('taskbar_enabled', 'false'),
            boolean('resume_taskbar', 'false'),
            boolean('orbit_hover'),
            choice('orbit_layout', ('auto', 'horizontal', 'vertical', 'fan'), 'auto'),
            saved('orbit_numbers', ('horizontal', 'vertical')),
            choice('taskbar_style', ('native', 'dock'), 'native'),
            pixels('dock_size', (24, 28, 30, 34), 30),
            pixels('dock_gap', (2, 4, 6, 10), 6),
            pixels('dock_margin', (0, 4, 8, 16, 24), 8),
            boolean('dock_shrink', 'false'), boolean('dock_hide'), boolean('dock_fullscreen'),
            enabled, modes('resume_modes'),
            ribbon_placement('capsule'),
            tuple(k for k in selection('periods') if len(k.split('/')) == 3
                  and k.split('/')[0] in BAR_MODES and k.split('/')[1] in SERVICES
                  and k.split('/')[2] in ('0', '1', '2', '3')),
        )

    def save(self, options):
        if self.path.is_file() and self.settings.status() == QSettings.NoError and self.settings.contains('mode'):
            old = self.load()
            if not self.backup.exists() or options.periods != old.periods or options.selected != old.selected:
                shutil.copyfile(self.path, self.backup)
        self.migrate_position()
        self.settings.setValue("periods", list(options.periods))
        for key in ('enabled_modes', 'resume_modes'):
            modes = getattr(options, key)
            if modes is None:
                self.settings.remove(key)
            else:
                self.settings.setValue(key, list(modes))
        for key in (
            'capsule_placement',
            "size", "theme", "appearance", "icons", "percentages", "mode", "length",
            "placement", "quota_display", "reset_display", "tray_mode", "hide_unselected",
            "cpu_ai", "cpu_programs", "monitor_mode", "monitor_id", "return_to_monitor",
            "provider_names", "ring_style", "ring_color_mode",
            "color_5h", "color_7d", "color_model", "color_extra",
            'surface_mode', 'resume_surface', 'focus_key',
            'taskbar_enabled', 'resume_taskbar', 'orbit_hover', 'orbit_layout',
            'taskbar_style', 'dock_size', 'dock_gap', 'dock_margin', 'dock_shrink', 'dock_hide', 'dock_fullscreen',
        ):
            self.settings.setValue(key, getattr(options, key))
        for key in ('orbit_order', 'orbit_services', 'taskbar_services', 'orbit_numbers'):
            self.settings.setValue(key, list(getattr(options, key)))
        self.settings.setValue("selected", list(options.selected))
        self.settings.setValue("programs", list(options.programs))
        self.sync()

    def migrate_position(self):
        # Older builds shared one coordinate between the full bar and both ribbons.
        if self.settings.contains('enabled_modes'):
            return
        key = self.settings.value('surface_mode')
        if key in ('mini', 'capsule') and not self.settings.contains(key+'_position'):
            if self.position() is not None:
                self.settings.setValue(key+'_position', self.position())
            self.settings.setValue(key+'_screen', self.settings.value('monitor_id', ''))

    def ribbon_position(self, key):
        point = self.settings.value(key+'_position')
        if isinstance(point, QPoint):
            return point
        if not self.settings.contains('enabled_modes') and self.settings.value('surface_mode') == key:
            return self.position()
        return None

    def save_ribbon(self, key, screen, offset, point):
        self.settings.setValue(key+'_position', point)
        self.settings.setValue(key+'_screen', screen)
        self.settings.setValue(key+'_offset', offset)
        self.settings.setValue(key+'_placement', 'floating')
        self.sync()

    def position(self):
        point = self.settings.value("position")
        return point if isinstance(point, QPoint) else None

    def save_position(self, point):
        self.settings.setValue("position", point)
        self.sync()

    def sync(self):
        self.settings.sync()
        if self.settings.status() != QSettings.NoError:
            raise OSError(tr('표시 설정을 저장할 수 없습니다.'))
