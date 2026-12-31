"""Connection diagnostics, response classifier, redacted Markdown report, and UI tab.

Adapted from Usage4Claude DiagnosticResponseClassifier, DiagnosticRunner,
DiagnosticReport, and DiagnosticsView (MIT); see licenses/Usage4Claude-MIT.txt.
"""

from __future__ import annotations

import platform
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime

from .. import __version__
from ..applog import MAX_TOTAL_BYTES, AppLog
from ..formatting import PROVIDER_NAMES
from ..messages import language
from ..ports import ProviderError
from ..redactor import redact_body_preview, redact_log_message


@dataclass(frozen=True)
class DiagnosticStep:
    name: str
    success: bool
    response_time_ms: float | None = None
    error_type: str | None = None
    error_description: str | None = None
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
    if code == "AUTH_REQUIRED":
        return (
            "The official CLI is not signed in.",
            ["Sign in with the official CLI, then connect again from the Usage tab."],
            "High",
        )
    if code == "TIMEOUT":
        return (
            "The official CLI did not answer in time.",
            ["Check your internet connection and run the CLI once in a terminal."],
            "High",
        )
    if code == "USAGE_UNAVAILABLE":
        return (
            "The connection works, but no current usage value is available yet.",
            ["Refresh later. For Claude, check that the account has a Pro, Max or Ultra plan."],
            "High",
        )
    if code in {"CODEX_NOT_FOUND", "CODEX_COMMAND_FAILED"}:
        return (
            "Codex CLI was not found or its app-server returned an error.",
            [
                "Verify the Codex CLI path in Usage -> Codex.",
                "Update Codex CLI and sign in with a ChatGPT account.",
            ],
            "High",
        )
    if code in {"CLAUDE_NOT_FOUND", "CLAUDE_COMMAND_FAILED"}:
        return (
            "Claude Code was not found or did not answer /usage.",
            ["Verify the Claude Code path in Usage -> Claude.", "Update Claude Code, then connect again."],
            "High",
        )
    if code == "CLAUDE_REPORT_MISSING":
        return (
            "Claude Code answered /usage without plan limits, so polling stopped.",
            [
                "Sign in to Claude Code with a Pro, Max or Ultra account (claude auth login).",
                "Update Claude Code, then connect again from the Usage tab.",
            ],
            "High",
        )
    if code in {"GROK_NOT_FOUND", "GROK_COMMAND_FAILED"}:
        return (
            "Grok CLI was not found or its agent mode returned an error.",
            ["Verify the Grok CLI path in Usage -> Grok.", "Update Grok CLI, then connect again."],
            "High",
        )
    if code == "CLAUDE_BACKUP_INVALID":
        return (
            "The saved original status line (previous.json) could not be read.",
            ["Edit or remove statusLine in the Claude Code settings.json, then connect again."],
            "High",
        )
    if code in {"CLAUDE_SETTINGS_INVALID", "CLAUDE_SETTINGS_WRITE"}:
        return (
            "Claude Code settings.json could not be read or saved.",
            ["Check that settings.json is valid JSON and writable, then connect again."],
            "High",
        )
    if code in {"AGY_NOT_FOUND", "AGY_COMMAND_FAILED", "AGY_UPDATE_REQUIRED"}:
        return (
            "Antigravity CLI executable was not found or returned an error.",
            [
                "Verify agy.exe installation path in Usage -> Antigravity.",
                "Update the CLI if needed and run 'agy usage --json' to confirm quota access.",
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

    The official programs own every sign-in, so a probe cannot use up or change one.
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
        if key == "claude":
            creds["Auth Path"] = "Official Claude Code (/usage)"
        elif key == "codex":
            creds["Auth Path"] = "Official Codex CLI (app-server)"
        elif key == "antigravity":
            creds["Auth Path"] = "Official Antigravity CLI (agy.exe)"
        elif key == "grok":
            creds["Auth Path"] = "Official Grok CLI (agent mode)"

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
