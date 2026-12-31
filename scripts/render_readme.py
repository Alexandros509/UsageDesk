"""Render real widgets with synthetic data, without reading the user's app data."""

import argparse
import os
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtCore import QRect  # noqa: E402
from PySide6.QtGui import QFont, QFontDatabase  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

root = Path(__file__).resolve().parents[1]
output = root / "docs" / "images"
output.mkdir(parents=True, exist_ok=True)
data = (root / ".test-data" / ("readme-" + uuid4().hex)).resolve()
assert data.is_relative_to((root / ".test-data").resolve())
data.mkdir(parents=True)
parser = argparse.ArgumentParser()
parser.add_argument('--language', choices=('ko', 'en'), default='ko')
args = parser.parse_args()
from usagedesk import __version__  # noqa: E402
from usagedesk.i18n import initialize, save_language  # noqa: E402

save_language(data, args.language, "light")
app = QApplication([])
initialize(data, app)
from usagedesk.antigravity import normalize_antigravity  # noqa: E402
from usagedesk.domain import QuotaLimit  # noqa: E402
from usagedesk.launcher import LauncherEntry  # noqa: E402
from usagedesk.rules.reading import Snapshot  # noqa: E402
from usagedesk.storage import ConfigStore  # noqa: E402
from usagedesk.ui import EntryDialog, MainWindow  # noqa: E402

font = Path(os.environ["WINDIR"]) / "Fonts" / "malgun.ttf"
if font.is_file():
    QFontDatabase.addApplicationFont(str(font))
    app.setFont(QFont("Malgun Gothic", 10))
from unittest.mock import patch  # noqa: E402

with patch("usagedesk.hotkeys.WindowsKeys") as backend:
    backend.return_value.register.return_value = True
    window = MainWindow(ConfigStore(data), tray_enabled=False)
window.timer.stop()
window.usage.timer.stop()
window.usage.pool.waitForDone()
app.processEvents()
suffix = "-en" if args.language == "en" else ""
window.resize(1040, 840)
window.show()
window.navigate(0)
for _ in range(4):
    app.processEvents()
window.grab().save(str(output / f"connect-start{suffix}.png"))
window.hide()
window.entries = [
    LauncherEntry("Projects" if args.language == "en" else "프로젝트", r"C:\UsageDeskDemo\Projects",
                  r"C:\UsageDeskDemo\Projects", is_folder=True),
    LauncherEntry("Project Dashboard", r"C:\UsageDeskDemo\dashboard.html", r"C:\UsageDeskDemo"),
    LauncherEntry(("Python tools" if args.language == "en" else "Python 작업 도구"), r"C:\UsageDeskDemo\tool.py", r"C:\UsageDeskDemo"),
    LauncherEntry(("Documents and resources" if args.language == "en" else "문서와 자료 모음"), r"C:\UsageDeskDemo\guide.pdf", r"C:\UsageDeskDemo"),
]
window.render()
now = datetime.now(UTC)
window.usage.snapshots["claude"] = Snapshot(now, [
    QuotaLimit("five_hour", ("5 hours" if args.language == "en" else "5시간"), 42, now + timedelta(hours=3, minutes=21), 18000),
    QuotaLimit("seven_day", ("7 days" if args.language == "en" else "7일"), 68, now + timedelta(days=2, hours=4), 604800),
])
window.usage.snapshots["codex"] = Snapshot(now, [
    QuotaLimit("five_hour", ("5 hours" if args.language == "en" else "5시간"), 18, now + timedelta(hours=3, minutes=21), 18000),
    QuotaLimit("seven_day", ("7 days" if args.language == "en" else "7일"), 54, now + timedelta(days=2, hours=4), 604800),
    QuotaLimit("credits", ("Credits" if args.language == "en" else "크레딧"), 0, None, None, badge_text="250", detail="250 credits"),
])
window.usage.snapshots['antigravity'] = normalize_antigravity({
    'status': 'SUCCESS', 'command': {'name': 'usage', 'data': {'groups': [
        {'name': 'Gemini Models', 'buckets': [
            {'id': 'gemini-5h', 'window': '5h', 'remaining_fraction': .65,
             'reset_time': (now + timedelta(hours=2, minutes=30)).isoformat()},
            {'id': 'gemini-weekly', 'window': 'weekly', 'remaining_fraction': .8,
             'reset_time': (now + timedelta(days=4)).isoformat()}]},
        {'name': 'Gemini 4 Argon', 'buckets': [
            {'id': 'argon-weekly', 'window': 'weekly', 'remaining_fraction': .45,
             'reset_time': (now + timedelta(days=3)).isoformat()}]},
        {'name': 'Claude and GPT models', 'buckets': [
            {'id': 'partner-5h', 'window': '5h', 'remaining_fraction': .75,
             'reset_time': (now + timedelta(hours=3)).isoformat()}]},
    ]}},
}, now)
window.usage.snapshots["grok"] = Snapshot(now, [
    QuotaLimit("account", ("Combined Weekly limit" if args.language == "en" else "통합 주간 한도"), 19, now + timedelta(days=5, hours=2), 604800),
])
window.usage.render()
for card in window.usage.cards.values():
    card[0].setText("Example data · No real account" if args.language == "en" else "예시 데이터 · 실제 계정과 무관")
window.bar.options = replace(window.bar.options, appearance="dark", reset_display="inline",
                             quota_display="remaining", size="standard",
                             programs=tuple(entry.id for entry in window.entries))
window.bar.available_geometry = lambda: QRect(0, 0, 1920, 1080)
window.bar.refresh()
window.bar.show()
app.processEvents()
window.bar.grab().save(str(output / ("toolbar-dark" + ("-en" if args.language == "en" else "") + ".png")))
from usagedesk.compact import QuotaPopup  # noqa: E402
from usagedesk.taskstrip import UsageTip, usage_width  # noqa: E402
from usagedesk.thumbnail import preview  # noqa: E402

suffix = "-en" if args.language == "en" else ""
controller = window.bar.compact
controller.refresh()
pair = controller.services["claude"]
tip_parent = QWidget()
tip_parent.controller = controller
tip = UsageTip(tip_parent)
tip.pair = pair
tip.setFixedWidth(usage_width(pair))
tip.grab().save(str(output / f"strip-hover{suffix}.png"))
preview(pair, controller).save(str(output / f"button-preview{suffix}.png"))
popup = QuotaPopup(controller)
popup.refresh()
popup.show()
app.processEvents()
popup.grab().save(str(output / f"quota-popup{suffix}.png"))
popup.hide()
popup.deleteLater()
tip.deleteLater()
named_options = window.bar.options
window.bar.options = replace(named_options, provider_names=False)
window.bar.refresh()
app.processEvents()
window.bar.grab().save(str(output / ('toolbar-icons' + ('-en' if args.language == 'en' else '') + '.png')))
window.bar.options = named_options
window.bar.options = replace(window.bar.options, appearance="light")
window.bar.refresh()
app.processEvents()
window.bar.grab().save(str(output / ("toolbar-light" + ("-en" if args.language == "en" else "") + ".png")))
window.bar.options = replace(window.bar.options, appearance="system")
window.bar.refresh()
window.resize(1040, 880)
window.open_settings(4)
window.display_editor.preview.bar.available_geometry = lambda: window.bar.available_geometry()
window.display_editor.preview.refresh()
app.processEvents()
window.grab().save(str(output / ("display-settings" + ("-en" if args.language == "en" else "") + ".png")))
editor = window.display_editor
editor.surface_mode.setCurrentIndex(editor.surface_mode.findData("orbit"))
window.navigate(12)
for check in editor.mode_checks.values():
    check.setChecked(True)
editor.task_auto.setChecked(False)
for check in editor.task_checks.values():
    check.setChecked(True)
window.resize(1480, 980)
for _ in range(4):
    app.processEvents()
suffix = "-en" if args.language == "en" else ""
editor.preview.select_mode('all')
editor.preview.refresh()
app.processEvents()
window.grab().save(str(output / f"service-layout{suffix}.png"))
window.theme_buttons["dark"].click()
for _ in range(4):
    app.processEvents()
window.grab().save(str(output / f"service-layout-dark{suffix}.png"))
window.theme_buttons["light"].click()
window.navigate(9)
window.resize(1440, 960)
for _ in range(4):
    app.processEvents()
window.grab().save(str(output / f"tray-settings{suffix}.png"))
window.navigate(10)
for _ in range(4):
    app.processEvents()
window.grab().save(str(output / f"orbit-settings{suffix}.png"))
window.navigate(11)
editor.taskbar_enabled.setChecked(True)
editor.task_auto.setChecked(False)
for check in editor.task_checks.values():
    check.setChecked(True)
editor.taskbar_style.setCurrentIndex(editor.taskbar_style.findData("dock"))
window.theme_buttons["dark"].click()
window.resize(1080, 1340)
window.navigate(11)
editor.preview.set_scene(1)
editor.preview.peek = 'claude'
editor.preview.refresh()
app.processEvents()
window.grab().save(str(output / f"taskbar-settings{suffix}.png"))
editor.reject()

window.resize(940, 960)
window.tabs.setCurrentIndex(3)
app.processEvents()
window.grab().save(str(output / ("settings-dark" + ("-en" if args.language == "en" else "") + ".png")))
# Show the real panel with a synthetic pending update without checking the network.
from usagedesk.rules.versioning import UpdateInfo  # noqa: E402

panel = window.language_page.updates
window.resize(940, 1080)
with patch("usagedesk.update_ui.portable.supported", return_value=True):
    panel.manual = True
    panel.checked(UpdateInfo("0.2.0-beta.99", "", (
        "Example only · No update is being downloaded.\n• Improved readability in compact views."
        if args.language == "en" else "예시 화면 · 실제 배포 또는 다운로드가 아닙니다.\n• 작은 화면에서 사용량을 읽기 쉽게 개선했습니다."
    )), None)
    panel.meter.show()
    panel.show_progress(18 * 1048576, 32 * 1048576)
    panel.action.setText("Cancel" if args.language == "en" else "취소")
    panel.status("Downloading · Example" if args.language == "en" else "다운로드 중 · 예시")
    app.processEvents()
    window.grab().save(str(output / f"update-settings{suffix}.png"))
    panel.clear()
    panel.manual = False
    from usagedesk.adapters.channels import CheckFailure
    panel.checker.retry_at = datetime(2027, 1, 1, 13, 30).timestamp()
    sample = "Example" if args.language == "en" else "예시"
    panel.checked(CheckFailure(sample + " · " + panel.checker.throttled().message), None)
    app.processEvents()
    window.grab().save(str(output / f"update-limit{suffix}.png"))
    panel.checker.retry_at = 0
    panel.clear()
    window.language_page.set_update_status("")
window.theme_buttons["light"].click()
window.resize(850, 600)
window.tabs.setCurrentIndex(1)
window.show()
app.processEvents()
window.grab().save(str(output / ("file-launcher" + ("-en" if args.language == "en" else "") + ".png")))
window.tabs.setCurrentIndex(2)
app.processEvents()
window.grab().save(str(output / ("hotkey-settings" + ("-en" if args.language == "en" else "") + ".png")))
window.resize(1340, 1060)
window.navigate(0)
app.processEvents()
window.grab().save(str(output / f"accounts{suffix}.png"))
from usagedesk.profile_ui import AccountDialog  # noqa: E402

book = window.usage.profiles
sample = book.new('codex', 'Work' if args.language == 'en' else '업무', '#ba85fa')
book.rows.append(sample)
book.values[sample.uid] = Snapshot(now, [QuotaLimit('five_hour', '5h', 12, now + timedelta(hours=4), 18000),
                                         QuotaLimit('seven_day', '7d', 33, now + timedelta(days=5), 604800)])
profiles = AccountDialog(window.usage)
profiles.show()
app.processEvents()
profiles.grab().save(str(output / f"profiles{suffix}.png"))
profiles.close()
profiles.deleteLater()
from usagedesk.analytics import Analysis  # noqa: E402

for i in range(97):
    stamp = now - timedelta(minutes=(96-i)*15)
    book.history.record(sample, Snapshot(stamp, [
        QuotaLimit('seven_day', '7d', 15+i*.18+max(0,i-92)*.9, now+timedelta(days=3), 604800)]))
book.values[sample.uid].limits[-1] = QuotaLimit('seven_day','7d',35.88,now+timedelta(days=3),604800)
for a in book.rows:
    if a.original and a.provider in window.usage.snapshots:
        book.history.record(a,window.usage.snapshots[a.provider])
analysis = Analysis(window.usage)
analysis.select.setCurrentIndex(next(i for i in range(analysis.select.count()) if analysis.select.itemData(i)[0]==sample.uid))
analysis.resize(910,720)
analysis.show()
app.processEvents()
analysis.grab().save(str(output / f"analytics{suffix}.png"))
analysis.close()
analysis.deleteLater()
book.rows.remove(sample)
book.values.pop(sample.uid)
window.navigate(14)
app.processEvents()
window.grab().save(str(output / f"graph-settings{suffix}.png"))
window.navigate(0)
window.usage.set_preferences(replace(window.prefs, graph_style="pace"))
window.usage.render()
for card in window.usage.cards.values():
    card[0].setText("Example data · No real account" if args.language == "en" else "예시 데이터 · 실제 계정과 무관")
window.tabs.setCurrentIndex(0)
app.processEvents()
window.grab().save(str(output / ("pace-graph" + ("-en" if args.language == "en" else "") + ".png")))
window.resize(860, 760)
window.tabs.setCurrentIndex(5)
app.processEvents()
window.grab().save(str(output / ("data-settings" + ("-en" if args.language == "en" else "") + ".png")))
from usagedesk.diagnostics import (  # noqa: E402
    DiagnosticReport,
    DiagnosticStep,
    ProviderDiagnosticResult,
)

synthetic_diag = DiagnosticReport(
    timestamp=now,
    app_version=__version__,
    os_version="Windows 11 x64 (synthetic)",
    python_version="3.13",
    architecture="AMD64",
    locale="en_US" if args.language == "en" else "ko_KR",
    refresh_mode="smart",
    refresh_interval=60,
    display_mode="remaining",
    previous_session_outcome="clean",
    log_disk_usage_bytes=12288,
    recent_log_lines="[INFO] Session started (synthetic example)",
    providers=[
        ProviderDiagnosticResult(
            provider="claude",
            connected=True,
            success=True,
            steps=[
                DiagnosticStep("Connection", True, notes="Claude Code status line"),
                DiagnosticStep("Usage", True, response_time_ms=2.0, notes="2 limits"),
            ],
        ),
        ProviderDiagnosticResult(
            provider="codex",
            connected=True,
            success=True,
            steps=[
                DiagnosticStep("Connection", True, notes="Official Codex CLI"),
                DiagnosticStep("Usage", True, response_time_ms=1020.0, notes="3 limits"),
            ],
        ),
    ],
)
window.diagnostics_page._on_done(synthetic_diag)
window.resize(860, 680)
window.tabs.setCurrentIndex(6)
app.processEvents()
window.grab().save(str(output / ("diagnostics" + ("-en" if args.language == "en" else "") + ".png")))
link_dialog = EntryDialog(window)
link_dialog.kind.setCurrentIndex(link_dialog.kind.findData('web'))
link_dialog.name.setText('Project website' if args.language == 'en' else '프로젝트 웹사이트')
link_dialog.url.setText('https://example.com/project')
link_dialog.show()
app.processEvents()
link_dialog.grab().save(str(output / ("web-link" + ("-en" if args.language == "en" else "") + ".png")))
link_dialog.reject()
from usagedesk.usage_ui import CliLoginDialog  # noqa: E402

with patch('usagedesk.codex_cli.find_cli', return_value=None):
    missing = CliLoginDialog('codex', window)
    missing.show()
    app.processEvents()
    missing.grab().save(str(output / f"codex-missing{suffix}.png"))
    missing.reject()
for name, exe in [('claude', 'claude.exe'), ('grok', 'grok.exe'),
                  ('codex', 'codex.exe'), ('antigravity', 'agy.exe')]:
    example = data / exe
    example.touch()
    dialog = CliLoginDialog(name, window, example)
    dialog.show()
    app.processEvents()
    dialog.grab().save(str(output / (name + '-connect' + ('-en' if args.language == 'en' else '') + '.png')))
    dialog.reject()
window.entries += [LauncherEntry(f"Project Workspace {i}", rf"C:\UsageDeskDemo\{i}.html",
                                r"C:\UsageDeskDemo") for i in range(8)]
window.bar.options = replace(window.bar.options, programs=tuple(e.id for e in window.entries))
window.bar.available_geometry = lambda: QRect(0, 0, 1100, 1080)
window.bar.relayout()
app.processEvents()
window.bar.grab().save(str(output / ("toolbar-overflow" + ("-en" if args.language == "en" else "") + ".png")))
window.quitting = True
window.usage.shutdown()
window.usage.pool.waitForDone()
window.bar.hide()
window.hide()
print("Rendered 29 README screenshots with isolated synthetic data.")
