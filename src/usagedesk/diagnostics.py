"""Connection diagnostics, response classifier, redacted Markdown report, and UI tab.

Adapted from Usage4Claude DiagnosticResponseClassifier, DiagnosticRunner,
DiagnosticReport, and DiagnosticsView (MIT); see licenses/Usage4Claude-MIT.txt.
"""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QObject, QRunnable, QThreadPool, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .adapters.diagnostics import (
    DiagnosticReport,
    DiagnosticStep,
    ProviderDiagnosticResult,
    classify_http_response,
    run_diagnostics,
)
from .applog import MAX_TOTAL_BYTES, AppLog
from .formatting import PROVIDER_NAMES
from .i18n import tr

__all__ = [
    "DiagnosticReport",
    "DiagnosticStep",
    "DiagnosticsPage",
    "ProviderDiagnosticResult",
    "classify_http_response",
    "run_diagnostics",
]


class _DiagSignals(QObject):
    done = Signal(object)


class _DiagTask(QRunnable):
    def __init__(self, operation):
        super().__init__()
        self.operation = operation
        self.signals = _DiagSignals()

    def run(self):
        report = self.operation()
        self.signals.done.emit(report)


class DiagnosticsPage(QWidget):
    """Diagnostics tab: run live connectivity test, inspect report, export Markdown, open logs."""

    def __init__(self, owner, parent=None) -> None:
        super().__init__(parent)
        self.owner = owner
        self.latest_report: DiagnosticReport | None = None
        self._running = False
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 18, 24, 24)
        layout.setSpacing(12)
        intro = QLabel(
            tr(
                "연결된 서비스의 응답·인증 상태와 최근 앱 로그를 점검합니다.\n"
                "내보내는 리포트는 토큰·쿠키·식별자·Windows 사용자 경로를 자동 마스킹합니다."
            )
        )
        intro.setProperty("muted", True)
        intro.setWordWrap(True)
        layout.addWidget(intro)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self.run_btn = QPushButton(tr("연결 진단 실행"))
        self.run_btn.setProperty("variant", "primary")
        self.run_btn.clicked.connect(self.run_test)
        self.view_btn = QPushButton(tr("상세 리포트 보기"))
        self.view_btn.setEnabled(False)
        self.view_btn.clicked.connect(self.view_report)
        self.export_btn = QPushButton(tr("리포트 내보내기 (.md)"))
        self.export_btn.setEnabled(False)
        self.export_btn.clicked.connect(self.export_report)
        self.logs_btn = QPushButton(tr("로그 폴더 열기"))
        self.logs_btn.clicked.connect(self.open_log_folder)
        for btn in (self.run_btn, self.view_btn, self.export_btn, self.logs_btn):
            btn_row.addWidget(btn)
        btn_row.addStretch()
        layout.addLayout(btn_row)
        display_row = QHBoxLayout()
        for title, action in ((tr('표시 진단 복사'), self.copy_display),
                              (tr('서비스 배치'), lambda: owner.navigate(12)),
                              (tr('표시 설정 백업 복원'), self.restore_display)):
            button = QPushButton(title)
            button.clicked.connect(action)
            display_row.addWidget(button)
        display_row.addStretch()
        layout.addLayout(display_row)

        self.status_label = QLabel(tr("진단을 실행하면 각 서비스의 연결 상태를 점검합니다."))
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        self.runtime_label = QLabel("")
        self.runtime_label.setProperty("muted", True)
        self.runtime_label.setWordWrap(True)
        layout.addWidget(self.runtime_label)
        self._refresh_runtime_summary()

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self.cards_container = QWidget()
        self.cards_container.setObjectName("pageScrollContent")
        self.cards_layout = QVBoxLayout(self.cards_container)
        self.cards_layout.setContentsMargins(0, 4, 8, 4)
        self.cards_layout.setSpacing(12)
        self.cards_layout.addStretch()
        body = QWidget()
        stack = QVBoxLayout(body)
        stack.setContentsMargins(0, 0, 0, 0)
        self.display_box = QGroupBox(tr('표시 진단'))
        self.display_grid = QGridLayout(self.display_box)
        stack.addWidget(self.display_box)
        stack.addWidget(self.cards_container, 1)
        scroll.setWidget(body)
        layout.addWidget(scroll, 1)
        self._last_display = None
        owner.usage.changed.connect(self.refresh_display)
        self.refresh_display()

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh_display()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, '_last_display'):
            self.refresh_display()

    def open_badge(self, page):
        self.owner.navigate(page)
        if page == 0:
            self.owner.usage.overview.choose('grok')

    def refresh_display(self):
        if not self.isVisible() and self._last_display is not None:
            return
        from .account_overview import display_rows
        rows = tuple(display_rows(self.owner))
        columns = 2 if self.width() < 860 else 3
        if (rows, columns) == self._last_display:
            return
        self._last_display = rows, columns
        grid = self.display_grid
        colors = {'connected': '#086853', 'warning': '#a34420', 'inactive': '#576579',
                  0: '#6746a4', 4: '#2c61a5', 8: '#087465', 9: '#7144a9',
                  10: '#975015', 11: '#0c667c', 12: '#566578'}
        while grid.count():
            widget = grid.takeAt(0).widget()
            widget.hide()
            widget.deleteLater()
        row = 0
        for _, name, status, tone, badges in rows:
            grid.addWidget(QLabel(name), row, 0)
            state = QLabel(status)
            state.setStyleSheet(f'background:{colors[tone]};color:white;padding:4px 8px;border-radius:10px')
            grid.addWidget(state, row, 1)
            for i, (text, page) in enumerate(badges):
                pill = QPushButton(text)
                pill.setStyleSheet(f'background:{colors[page]};color:white;border-radius:11px;padding:5px 9px')
                pill.clicked.connect(lambda _, n=page: self.open_badge(n))
                grid.addWidget(pill, row + i // columns, 2 + i % columns)
            row += (len(badges) + columns - 1) // columns
        grid.setColumnStretch(5, 1)

    def display_report(self):
        from .display_options import visible_limits
        from .quota_view import SERVICES

        pane, options = self.owner.usage, self.owner.bar.options
        lines = ['UsageDesk / ' + tr('표시 진단')]
        for key, name in SERVICES.items():
            snapshot = pane.snapshots.get(key)
            connected = pane.sessions[key].tokens is not None or snapshot is not None
            status = tr('연결됨') if connected else tr('미연결')
            if pane.errors.get(key):
                status = tr('조회 실패')
            summary = []
            for mode in ('classic', 'capsule', 'tray'):
                count = len(visible_limits(snapshot, key, options, mode))
                value = tr('숨김') if options.mask(mode, key) == 0 else str(count)
                summary.append(f'{mode}={value}')
            for mode, keys in (('orbit', options.orbit_services), ('taskbar', options.taskbar_services)):
                summary.append(f"{mode}={int(key in keys or ('auto' in keys and connected))}")
            lines.append(' · '.join([name, status, *summary]))
        return '\n'.join(lines)

    def copy_display(self):
        from PySide6.QtWidgets import QApplication
        QApplication.clipboard().setText(self.display_report())
        self.status_label.setText(tr('표시 진단을 복사했습니다. 계정 정보와 사용량 수치는 제외됩니다.'))

    def restore_display(self):
        bar = self.owner.bar
        if not bar.store.backup.is_file():
            QMessageBox.information(self, tr('표시 항목'), tr('복원할 백업이 없습니다.'))
            return
        if QMessageBox.question(self, tr('표시 항목'), tr('현재 표시 설정을 이전 백업으로 바꿀까요?'),
                                QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes:
            return
        try:
            if not bar.store.restore_backup() or not bar.apply_options(bar.store.load(), self):
                raise OSError
        except OSError:
            QMessageBox.warning(self, tr('표시 항목'), tr('표시 설정을 저장할 수 없습니다.'))
            return
        self.owner.reset_display_editor()
        self.owner.navigate(12)

    def _refresh_runtime_summary(self) -> None:
        outcome = AppLog.previous_session_outcome()
        outcome_text = {
            "clean": tr("이전 세션: 정상 종료"),
            "terminated_unexpectedly": tr("이전 세션: 비정상 종료 감지 (크래시 또는 강제 종료)"),
            "unknown": tr("이전 세션: 기록 없음 (첫 실행 또는 로그 순환됨)"),
        }.get(outcome, tr("이전 세션: 기록 없음 (첫 실행 또는 로그 순환됨)"))
        used_kb = AppLog.disk_usage_bytes() // 1024
        cap_kb = MAX_TOTAL_BYTES // 1024
        self.runtime_label.setText(
            tr("{p0} · 로그 사용량 {p1} KB / {p2} KB", p0=outcome_text, p1=used_kb, p2=cap_kb)
        )

    def run_test(self) -> None:
        if self._running:
            return
        self._running = True
        self.run_btn.setEnabled(False)
        self.status_label.setText(tr("연결 진단 중…"))
        prefs = self.owner.prefs
        interval = self.owner.usage.smart_policy.effective_interval(
            prefs.refresh_mode, prefs.fixed_interval
        )
        display_mode = self.owner.bar.options.mode
        usage = self.owner.usage.usage
        task = _DiagTask(
            lambda: run_diagnostics(usage, prefs.refresh_mode, interval, display_mode)
        )
        task.signals.done.connect(self._on_done)
        self._pool.start(task)

    @Slot(object)
    def _on_done(self, report: DiagnosticReport) -> None:
        self._running = False
        self.run_btn.setEnabled(True)
        self.latest_report = report
        self.view_btn.setEnabled(True)
        self.export_btn.setEnabled(True)
        self._refresh_runtime_summary()
        connected = [p for p in report.providers if p.connected]
        if not connected:
            self.status_label.setText(tr("연결된 계정이 없습니다. 사용량 탭에서 먼저 연결하세요."))
        elif report.overall_success:
            self.status_label.setText(tr("진단 완료 · 연결된 모든 서비스가 정상입니다."))
        else:
            self.status_label.setText(tr("진단 완료 · 일부 서비스에서 문제가 감지되었습니다."))
        self._render_cards(report)
        self.refresh_display()

    def _render_cards(self, report: DiagnosticReport) -> None:
        while self.cards_layout.count():
            item = self.cards_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        for res in report.providers:
            name = PROVIDER_NAMES.get(res.provider, res.provider.title())
            state_badge = (
                tr("미연결")
                if not res.connected
                else tr("정상")
                if res.success
                else tr("문제 감지")
            )
            box = QGroupBox(f"{name} · {state_badge}")
            vbox = QVBoxLayout(box)
            for step in res.steps:
                ms = f" · {step.response_time_ms:.0f}ms" if step.response_time_ms is not None else ""
                tag = tr("통과") if step.success else tr("실패")
                err = f" ({step.error_type})" if step.error_type else ""
                lbl = QLabel(f"{step.name}: {tag}{err}{ms}")
                lbl.setWordWrap(True)
                vbox.addWidget(lbl)
            if res.connected and not res.success:
                diag_lbl = QLabel(res.diagnosis)
                diag_lbl.setWordWrap(True)
                vbox.addWidget(diag_lbl)
                for tip in res.suggestions[:3]:
                    tip_lbl = QLabel(f"• {tip}")
                    tip_lbl.setWordWrap(True)
                    vbox.addWidget(tip_lbl)
            self.cards_layout.addWidget(box)
        self.cards_layout.addStretch()

    def view_report(self) -> None:
        if self.latest_report is None:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(tr("UsageDesk · 상세 진단 리포트"))
        dialog.resize(720, 560)
        layout = QVBoxLayout(dialog)
        editor = QPlainTextEdit()
        editor.setReadOnly(True)
        editor.setPlainText(self.latest_report.to_markdown())
        layout.addWidget(editor)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.exec()
        dialog.deleteLater()

    def export_report(self) -> None:
        if self.latest_report is None:
            return
        default_name = f"usagedesk-diagnostic-{datetime.now().strftime('%Y%m%d-%H%M%S')}.md"
        path, _ = QFileDialog.getSaveFileName(
            self,
            tr("진단 리포트 저장"),
            default_name,
            "Markdown (*.md);;Text (*.txt)",
        )
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(self.latest_report.to_markdown())
            self.status_label.setText(tr("진단 리포트를 저장했습니다."))
        except OSError as exc:
            QMessageBox.warning(self, tr("저장 실패"), str(exc))

    def open_log_folder(self) -> None:
        folder = AppLog.log_directory()
        if folder is not None and folder.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))
        else:
            QMessageBox.information(self, tr("로그 폴더"), tr("아직 생성된 로그 폴더가 없습니다."))

    def shutdown(self) -> None:
        self._pool.clear()
        self._pool.waitForDone()
