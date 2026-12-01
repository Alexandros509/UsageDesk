"""Connection diagnostics, response classifier, redacted Markdown report, and UI tab.

Adapted from Usage4Claude DiagnosticResponseClassifier, DiagnosticRunner,
DiagnosticReport, and DiagnosticsView (MIT); see licenses/Usage4Claude-MIT.txt.
"""

from __future__ import annotations

import json
import platform
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime

from PySide6.QtCore import QObject, QRunnable, QThreadPool, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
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

from . import __version__
from .applog import MAX_TOTAL_BYTES, AppLog
from .formatting import PROVIDER_NAMES
from .i18n import language, tr
from .oauth import ProviderError
from .providers import looks_like_cloudflare_challenge
from .redactor import redact_body_preview, redact_log_message, redact_secret_token


def classify_http_response(
    provider: str,
    status_code: int,
    body_text: str,
    headers: dict[str, str] | None = None,
) -> tuple[str, str]:
    """Classify an HTTP response before decoding so auth errors are never mislabeled as parse errors.

    Returns (outcome_code, detail).
    """
    if looks_like_cloudflare_challenge(body_text, status_code, headers):
        return "cloudflare_challenge", f"Cloudflare challenge detected (HTTP {status_code})"
    if status_code == 429:
        return "rate_limited", "Server returned HTTP 429 Too Many Requests"
    if status_code >= 500:
        return "server_error", f"Server error (HTTP {status_code})"

    parsed = None
    try:
        parsed = json.loads(body_text) if body_text else None
    except ValueError:
        parsed = None

    if isinstance(parsed, dict):
        err = parsed.get("error")
        if isinstance(err, dict):
            err_type = str(err.get("type") or err.get("code") or "")
            err_msg = str(err.get("message") or "")
            if err_type in {"permission_error", "authentication_error"} or status_code in (401, 403):
                return (
                    "credentials_rejected",
                    f"HTTP {status_code}: {err_msg or err_type or 'Rejected'}",
                )

    if status_code in (401, 403):
        return "credentials_rejected", f"Server rejected credentials (HTTP {status_code})"

    if isinstance(parsed, dict):
        if provider == "claude":
            windows = (
                parsed.get("five_hour"),
                parsed.get("seven_day"),
                parsed.get("seven_day_opus"),
                parsed.get("seven_day_sonnet"),
                parsed.get("seven_day_oauth_apps"),
            )
            limits = parsed.get("limits") or []
            if all(w is None for w in windows) and not limits:
                return (
                    "usage_dashboard_unavailable",
                    "Credentials accepted (HTTP 200), but no usage windows were returned",
                )
            return "usage_data_available", "Valid Claude usage response"
        if provider == "codex":
            if parsed.get("rate_limit") is not None or parsed.get("credits") is not None:
                return "usage_data_available", "Valid Codex usage response"
            if "accessToken" in parsed and not parsed.get("accessToken"):
                return (
                    "credentials_rejected",
                    f"Session endpoint returned HTTP {status_code} with no access token",
                )

    return "unparsable", f"Unexpected response structure (HTTP {status_code})"


@dataclass(frozen=True)
class DiagnosticStep:
    name: str
    success: bool
    response_time_ms: float | None = None
    error_type: str | None = None
    error_description: str | None = None
    cloudflare_challenge: bool = False
    notes: str = ""
    body_preview: str = ""


@dataclass(frozen=True)
class ProviderDiagnosticResult:
    provider: str
    connected: bool
    credentials: dict[str, str] = field(default_factory=dict)
    steps: list[DiagnosticStep] = field(default_factory=list)
    success: bool = False
    error_type: str | None = None
    diagnosis: str = ""
    suggestions: list[str] = field(default_factory=list)
    confidence: str = "High"


@dataclass(frozen=True)
class DiagnosticReport:
    timestamp: datetime
    app_version: str
    os_version: str
    python_version: str
    architecture: str
    locale: str
    refresh_mode: str
    refresh_interval: int
    display_mode: str
    previous_session_outcome: str
    log_disk_usage_bytes: int
    recent_log_lines: str | None
    providers: list[ProviderDiagnosticResult]

    @property
    def overall_success(self) -> bool:
        connected = [p for p in self.providers if p.connected]
        return bool(connected) and all(p.success for p in connected)

    def to_markdown(self) -> str:
        """Export an English, redacted Markdown report safe to paste into GitHub Issues."""
        status_text = "All Passed" if self.overall_success else "Issues Detected"
        lines = [
            "# UsageDesk Diagnostic Report",
            "",
            "**PRIVACY NOTICE**: All tokens, cookies, UUIDs, and Windows user paths are automatically redacted.",
            "**Safe to share**: This report contains no complete credentials or personal paths.",
            "",
            "---",
            "",
            "## Summary",
            f"- **Status**: {status_text}",
            f"- **Timestamp (UTC)**: {self.timestamp.astimezone(UTC):%Y-%m-%d %H:%M:%S UTC}",
            "",
            "## System Information",
            f"- **App Version**: {self.app_version}",
            f"- **OS**: {self.os_version}",
            f"- **Python**: {self.python_version}",
            f"- **Architecture**: {self.architecture}",
            f"- **Locale**: {self.locale}",
            "",
            "## Configuration",
            f"- **Refresh Mode**: {self.refresh_mode}",
            f"- **Refresh Interval**: {self.refresh_interval}s",
            f"- **Display Mode**: {self.display_mode}",
            "",
            "---",
        ]

        for result in self.providers:
            name = PROVIDER_NAMES.get(result.provider, result.provider.title())
            state = "Not Connected" if not result.connected else ("Pass" if result.success else "Fail")
            lines.extend(["", f"## {name} Diagnostic", f"- **Status**: {state}"])
            if result.credentials:
                lines.append("")
                lines.append("### Credentials (Redacted)")
                for k, v in sorted(result.credentials.items()):
                    lines.append(f"- **{k}**: `{v}`")
            for step in result.steps:
                lines.append("")
                lines.append(f"### {step.name}")
                lines.append(f"- **Result**: {'Pass' if step.success else 'Fail'}")
                if step.response_time_ms is not None:
                    lines.append(f"- **Response Time**: {step.response_time_ms:.0f} ms")
                if step.cloudflare_challenge:
                    lines.append("- **Cloudflare Challenge**: Detected")
                if step.error_type:
                    lines.append(f"- **Error Type**: {step.error_type}")
                if step.error_description:
                    lines.append(f"- **Error**: {redact_log_message(step.error_description)}")
                if step.notes:
                    lines.append(f"- **Notes**: {redact_log_message(step.notes)}")
                if step.body_preview:
                    lines.append("- **Response Preview (redacted, <=500 chars)**:")
                    lines.append("```")
                    lines.append(redact_body_preview(step.body_preview))
                    lines.append("```")
            lines.extend([
                "",
                "### Analysis",
                f"- **Diagnosis**: {result.diagnosis}",
                f"- **Confidence**: {result.confidence}",
            ])
            if result.suggestions:
                lines.append("- **Suggested Actions**:")
                for i, suggestion in enumerate(result.suggestions, 1):
                    lines.append(f"  {i}. {suggestion}")
            lines.extend(["", "---"])

        outcome_map = {
            "clean": "Clean exit",
            "terminated_unexpectedly": (
                "Terminated externally — no clean-exit marker was written "
                "(crash, force quit, or power loss)."
            ),
            "unknown": "No previous session on record (first launch or log rotated).",
        }
        lines.extend([
            "",
            "## Runtime",
            f"- **Previous Session**: {outcome_map.get(self.previous_session_outcome, self.previous_session_outcome)}",
            f"- **Log Disk Usage**: {self.log_disk_usage_bytes // 1024} KB of {MAX_TOTAL_BYTES // 1024} KB cap",
        ])
        if self.recent_log_lines:
            lines.extend([
                "",
                "### Recent Log (Redacted)",
                "```",
                redact_log_message(self.recent_log_lines),
                "```",
            ])
        lines.extend([
            "",
            "---",
            f"- Generated by UsageDesk v{self.app_version}",
            "- Report issues: https://github.com/Alexandros509/UsageDesk/issues",
        ])
        return "\n".join(lines) + "\n"


def _diagnosis_for_error(provider: str, code: str | None) -> tuple[str, list[str], str]:
    if code is None:
        return (
            "Connection is working properly. Valid usage data was returned.",
            ["No action needed."],
            "High",
        )
    if code == "CLOUDFLARE_BLOCKED":
        return (
            "Request was blocked by Cloudflare security protection.",
            [
                "Open the service web page in your browser and complete any security check.",
                "Wait 5-10 minutes and retry; avoid repeated manual refreshes.",
                "Check if a VPN or proxy is triggering IP reputation blocks.",
                "Use Smart Refresh mode to reduce request frequency.",
            ],
            "High",
        )
    if code == "AUTH_REQUIRED":
        return (
            "Authentication was rejected or the refresh grant expired/revoked.",
            [
                "Sign in again from the Usage tab.",
                "If this repeats frequently on Codex, verify ChatGPT account session settings.",
            ],
            "High",
        )
    if code == "USAGE_DASHBOARD_UNAVAILABLE":
        return (
            "Credentials are valid, but this account plan exposes no usage windows.",
            [
                "Free plans do not provide a usage dashboard.",
                "On Team/Enterprise plans, ask an organization admin to enable member usage visibility.",
            ],
            "High",
        )
    if code == "RATE_LIMITED":
        return (
            "The usage endpoint rate-limited requests (HTTP 429).",
            [
                "Wait for the automatic exponential backoff period to finish.",
                "Switch to Smart Refresh mode to reduce polling while idle.",
            ],
            "High",
        )
    if code in {"OFFLINE", "TIMEOUT"}:
        return (
            "Network connection failed or timed out.",
            [
                "Check your internet connection and DNS.",
                "Check Windows Firewall, antivirus, or corporate proxy restrictions.",
            ],
            "High",
        )
    if code in {"AGY_NOT_FOUND", "AGY_COMMAND_FAILED"}:
        return (
            "Antigravity CLI executable was not found or returned an error.",
            [
                "Verify agy.exe installation path in Usage -> Antigravity.",
                "Run 'agy -p /usage --output-format json' in a terminal to confirm CLI login.",
            ],
            "High",
        )
    if code in {"LOCAL_AUTH_MISSING", "INVALID_SESSION"}:
        return (
            "Local Cursor login or web session cookie is missing/invalid.",
            [
                "Sign in to Cursor with the matching account or reconnect with a fresh web session cookie.",
            ],
            "High",
        )
    return (
        f"Provider returned error code: {code}.",
        [
            "Export this diagnostic report and attach it to a GitHub issue.",
            "Try reconnecting the account if the error persists.",
        ],
        "Medium",
    )


def run_diagnostics(usage_pane, refresh_mode: str, refresh_interval: int, display_mode: str) -> DiagnosticReport:
    """Run safe, non-destructive diagnostics through each provider's existing session path.

    Invariant: OAuth providers NEVER call refresh directly outside AccountSession, preventing
    single-use refresh_token consumption without persistence.
    """
    AppLog.event("Diagnostics", "Starting connection diagnostics")
    results: list[ProviderDiagnosticResult] = []
    for key, session in usage_pane.sessions.items():
        if session.tokens is None:
            results.append(
                ProviderDiagnosticResult(
                    provider=key,
                    connected=False,
                    credentials={"State": "Not configured"},
                    success=True,
                    diagnosis="Account is not connected.",
                    suggestions=["Connect this service in the Usage tab if you wish to monitor it."],
                    confidence="High",
                )
            )
            continue

        creds: dict[str, str] = {}
        notes = ""
        if key in {"claude", "codex"}:
            active = session.active_account()
            creds["Auth Path"] = "OAuth (PKCE)"
            if active is not None:
                creds["Account"] = redact_log_message(active.display_name)
            if session.tokens and session.tokens.refresh_token:
                creds["Refresh Token"] = redact_secret_token(session.tokens.refresh_token)
            notes = session.token_timing_description()
        elif key == "grok":
            creds["Auth Path"] = "Grok Build CLI (~/.grok/auth.json)"
        elif key == "grokbot":
            creds["Auth Path"] = (
                "Local Cursor SQLite" if getattr(session, "source", "") == "cursor" else "DPAPI Web Session"
            )
        elif key == "antigravity":
            creds["Auth Path"] = "Official Antigravity CLI (agy.exe)"

        started = time.monotonic()
        epoch = session.epoch
        try:
            snap = session.fetch(epoch)
            elapsed_ms = (time.monotonic() - started) * 1000.0
            summary = ", ".join(
                f"{q.key}={'n/a' if q.used_percent is None else f'{q.used_percent:g}%'}"
                for q in snap.limits[:5]
            )
            step = DiagnosticStep(
                name=f"{PROVIDER_NAMES.get(key, key)} Usage Query",
                success=True,
                response_time_ms=elapsed_ms,
                notes=(notes + ("\n" if notes else "") + f"Limits received: {summary or 'notes only'}"),
            )
            diag, suggestions, conf = _diagnosis_for_error(key, None)
            results.append(
                ProviderDiagnosticResult(
                    provider=key,
                    connected=True,
                    credentials=creds,
                    steps=[step],
                    success=True,
                    diagnosis=diag,
                    suggestions=suggestions,
                    confidence=conf,
                )
            )
        except ProviderError as exc:
            elapsed_ms = (time.monotonic() - started) * 1000.0
            step = DiagnosticStep(
                name=f"{PROVIDER_NAMES.get(key, key)} Usage Query",
                success=False,
                response_time_ms=elapsed_ms,
                error_type=exc.code,
                error_description=f"ProviderError({exc.code})",
                cloudflare_challenge=exc.code == "CLOUDFLARE_BLOCKED",
                notes=notes,
            )
            diag, suggestions, conf = _diagnosis_for_error(key, exc.code)
            results.append(
                ProviderDiagnosticResult(
                    provider=key,
                    connected=True,
                    credentials=creds,
                    steps=[step],
                    success=False,
                    error_type=exc.code,
                    diagnosis=diag,
                    suggestions=suggestions,
                    confidence=conf,
                )
            )
        except Exception:
            elapsed_ms = (time.monotonic() - started) * 1000.0
            step = DiagnosticStep(
                name=f"{PROVIDER_NAMES.get(key, key)} Usage Query",
                success=False,
                response_time_ms=elapsed_ms,
                error_type="INTERNAL_ERROR",
                error_description="Unexpected error during diagnostic probe",
                notes=notes,
            )
            diag, suggestions, conf = _diagnosis_for_error(key, "INTERNAL_ERROR")
            results.append(
                ProviderDiagnosticResult(
                    provider=key,
                    connected=True,
                    credentials=creds,
                    steps=[step],
                    success=False,
                    error_type="INTERNAL_ERROR",
                    diagnosis=diag,
                    suggestions=suggestions,
                    confidence=conf,
                )
            )

    report = DiagnosticReport(
        timestamp=datetime.now(UTC),
        app_version=__version__,
        os_version=f"{platform.system()} {platform.release()} ({platform.version()})",
        python_version=platform.python_version(),
        architecture=platform.machine() or "unknown",
        locale=language(),
        refresh_mode=refresh_mode,
        refresh_interval=refresh_interval,
        display_mode=display_mode,
        previous_session_outcome=AppLog.previous_session_outcome(),
        log_disk_usage_bytes=AppLog.disk_usage_bytes(),
        recent_log_lines=AppLog.recent_lines(200),
        providers=results,
    )
    AppLog.event(
        "Diagnostics",
        f"Diagnostics completed: overall_success={report.overall_success}",
    )
    return report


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
        scroll.setWidget(self.cards_container)
        layout.addWidget(scroll, 1)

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
        task = _DiagTask(
            lambda: run_diagnostics(self.owner.usage, prefs.refresh_mode, interval, display_mode)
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
