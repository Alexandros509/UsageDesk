"""Render compact Qt surfaces using synthetic quotas and isolated settings."""

import argparse
import os
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

os.environ['QT_QPA_PLATFORM'] = 'offscreen'

from PySide6.QtGui import QFont, QFontDatabase  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from usagedesk.domain import QuotaLimit  # noqa: E402
from usagedesk.providers import Snapshot  # noqa: E402
from usagedesk.storage import ConfigStore  # noqa: E402
from usagedesk.ui import MainWindow  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    output = parser.parse_args().output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    app = QApplication([])
    font = Path(os.environ['WINDIR']) / 'Fonts' / 'malgun.ttf'
    if font.is_file():
        QFontDatabase.addApplicationFont(str(font))
        app.setFont(QFont('Malgun Gothic', 10))
    window = MainWindow(ConfigStore(output / 'sample-settings'), tray_enabled=False)
    window.timer.stop()
    window.usage.timer.stop()
    window.usage.pool.waitForDone()
    window.tray_available = True
    now = datetime.now(UTC)
    for provider, values in (('claude', (28, 54)), ('codex', (62, 82)),
                             ('grok', (None, 39)), ('grokbot', (None, 2.9086))):
        limits = [QuotaLimit('seven_day', '7d', values[1], now + timedelta(days=2), 604800)]
        if values[0] is not None:
            limits.insert(0, QuotaLimit('five_hour', '5h', values[0], now + timedelta(hours=2), 18000))
        window.usage.snapshots[provider] = Snapshot(now, limits)
        window.usage.cards[provider][0].setText('Example data')
    limits = []
    pools = {}
    for group, used in (('Gemini', (11, 73)), ('Claude/GPT', (46, 37))):
        for period, seconds, value in (('5h', 18000, used[0]), ('7d', 604800, used[1])):
            key = f'agy/{len(limits)}'
            limits.append(QuotaLimit(key, f'{group} · {period}', value,
                                     now + timedelta(seconds=seconds // 2), seconds))
            pools[key] = group
    window.usage.snapshots['antigravity'] = Snapshot(now, limits, quota_groups=pools)
    window.usage.cards['antigravity'][0].setText('Example data')
    try:
        for mode in ('mini', 'capsule', 'tray', 'taskbar', 'orbit'):
            for card in window.usage.cards.values():
                card[0].setText('Example data')
            window.bar.apply_options(replace(window.bar.options, surface_mode=mode,
                tray_mode=mode == 'tray', appearance='dark', quota_display='remaining', placement='bottom'))
            app.processEvents()
            if mode in ('mini', 'capsule'):
                window.bar.compact.ribbon.grab().save(str(output / f'{mode}.png'))
            elif mode == 'orbit':
                from PySide6.QtCore import Qt
                from PySide6.QtTest import QTest

                from usagedesk.thumbnail import preview
                orbit = window.bar.compact.orbit
                orbit.move(300, 300)
                orbit.grab().save(str(output / 'orbit.png'))
                orbit.zone = 'all'
                orbit.show_preview()
                orbit.preview.grab().save(str(output / 'hover.png'))
                QTest.mouseClick(orbit, Qt.LeftButton)
                app.processEvents()
                orbit.expansion.grab().save(str(output / 'fan.png'))
                preview(orbit.controller.services['claude'], orbit.controller).save(str(output / 'thumbnail.png'))
                orbit.collapse()
            elif mode == 'tray':
                window.bar.compact.show_popup()
                app.processEvents()
                window.bar.compact.popup.grab().save(str(output / 'tray-popup.png'))
                window.bar.compact.show_popup('claude:account')
                app.processEvents()
                window.bar.compact.popup.grab().save(str(output / 'detail.png'))
                window.bar.compact.popup.hide()
            else:
                service = window.bar.compact.windows['claude']
                service.showNormal()
                app.processEvents()
                service.grab().save(str(output / 'taskbar-service-window.png'))
        print('Rendered compact surfaces with synthetic data:', output)
    finally:
        window.quitting = True
        window.bar.compact.shutdown()
        window.hotkeys.close()
        window.usage.shutdown()
        window.usage.pool.waitForDone()
        window.pool.waitForDone()
        window.bar.dock.remove()
        window.deleteLater()
        app.processEvents()


if __name__ == '__main__':
    main()
