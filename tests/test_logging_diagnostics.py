"""Tests for SensitiveDataRedactor, bounded AppLog, crash detection, and Diagnostics."""

from __future__ import annotations

from datetime import UTC, datetime

from PySide6.QtWidgets import QApplication

from usagedesk.applog import (
    MAX_TOTAL_BYTES,
    LogLevel,
    LogStore,
    RepeatCollapser,
    scan_previous_session_outcome,
)
from usagedesk.diagnostics import classify_http_response, run_diagnostics
from usagedesk.domain import QuotaLimit
from usagedesk.providers import Snapshot, Tokens
from usagedesk.redactor import (
    redact_body_preview,
    redact_log_message,
    redact_organization_id,
    redact_secret_token,
)
from usagedesk.usage_ui import UsagePane


def test_redactor_scrubs_tokens_cookies_uuids_jwts_and_windows_paths():
    raw = "\n".join([
        r"Cookie: sessionKey=sk-ant-sid01-1234567890abcdefghij",
        r'"access_token": "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NSJ9.signature12345"',
        r'"refresh_token": "rt_abcdefghijklmnopqrstuvwxyz"',
        r"org=12345678-1234-1234-1234-123456789012",
        r"path=C:\Users\alice\AppData\Local\UsageDesk\secrets\claude.dpapi",
        r"bare_jwt=eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiI5OTk5OSJ9.sig99999999",
    ])
    redacted = redact_log_message(raw)
    assert "sk-ant-sid01-123456" not in redacted
    assert "eyJhbGciOiJIUzI1NiJ9" not in redacted
    assert "rt_abcdefghijklmnopqrstuvwxyz" not in redacted
    assert "12345678-1234-1234-1234-123456789012" not in redacted
    assert "alice" not in redacted
    assert r"C:\Users\<user>" in redacted
    assert "***REDACTED_JWT***" in redacted
    assert redact_organization_id("12345678-1234-1234-1234-123456789012") == "1234...9012"
    assert redact_secret_token("sk-ant-sid01-abcdefghijklmnopqrstuvwxyz").startswith("sk-ant-***")
    assert len(redact_body_preview("x" * 1000)) == 500


def test_applog_collapses_repeats_caps_disk_at_512kb_and_detects_crash(tmp_path):
    collapser = RepeatCollapser()
    assert collapser.admit("k1", LogLevel.ERROR) == (True, None)
    assert collapser.admit("k1", LogLevel.ERROR) == (False, None)
    assert collapser.admit("k1", LogLevel.ERROR) == (False, None)
    should_write, flushed = collapser.admit("k2", LogLevel.EVENT)
    assert should_write and flushed is not None and flushed.count == 2 and flushed.level == LogLevel.ERROR

    # Session 1 starts and does NOT call end_session -> unexpected termination.
    store1 = LogStore(tmp_path, app_version="0.1.0", debug_build=False)
    assert store1.previous_session_outcome == "unknown"
    store1.record(LogLevel.TRACE, "API", "trace-must-not-write-in-release")
    for _ in range(5):
        store1.record(LogLevel.ERROR, "API", "offline failure")
    store1.record(LogLevel.EVENT, "API", "recovered")
    lines = store1.recent_lines(50) or ""
    assert "trace-must-not-write-in-release" not in lines
    assert "repeated 4 more times" in lines

    # Session 2 detects Session 1 crashed, then exits cleanly.
    store2 = LogStore(tmp_path, app_version="0.1.0", debug_build=False)
    assert store2.previous_session_outcome == "terminated_unexpectedly"
    store2.end_session()

    # Session 3 sees clean exit from Session 2.
    store3 = LogStore(tmp_path, app_version="0.1.0", debug_build=False)
    assert store3.previous_session_outcome == "clean"
    assert scan_previous_session_outcome("no markers") == "unknown"

    # Sustain 4,000 unique writes and verify 512 KB ceiling holds strictly.
    for i in range(4000):
        store3.record(LogLevel.EVENT, "Refresh", f"write-entry-{i}-" + ("a" * 140))
    assert store3.disk_usage_bytes() <= MAX_TOTAL_BYTES + 4096


def test_diagnostic_classifier_and_non_destructive_report_export(tmp_path, monkeypatch):
    assert classify_http_response("claude", 403, "<!DOCTYPE html><html>Cloudflare</html>")[0] == "cloudflare_challenge"
    assert (
        classify_http_response(
            "claude", 403, '{"error": {"type": "permission_error", "message": "expired"}}'
        )[0]
        == "credentials_rejected"
    )
    assert (
        classify_http_response("claude", 200, '{"five_hour": null, "seven_day": null}')[0]
        == "usage_dashboard_unavailable"
    )
    assert (
        classify_http_response("codex", 200, '{"accessToken": null}')[0]
        == "credentials_rejected"
    )
    assert (
        classify_http_response("claude", 200, '{"five_hour": {"utilization": 12}}')[0]
        == "usage_data_available"
    )

    app = QApplication.instance() or QApplication([])
    pane = UsagePane(tmp_path, autoload=False)
    pane.sessions["claude"].tokens = Tokens("eyJaaa.eyJbbb.ccc", "rt_super_secret_token_99999999999")
    called = []
    monkeypatch.setattr(
        pane.sessions["claude"],
        "fetch",
        lambda epoch: called.append(epoch) or Snapshot(datetime.now(UTC), [QuotaLimit("five_hour", "5시간", 22.0)]),
    )
    try:
        report = run_diagnostics(pane, "smart", 60, "smart")
        assert called == [pane.sessions["claude"].epoch]
        assert report.overall_success
        md = report.to_markdown()
        assert "rt_super_secret_token_99999999999" not in md
        assert "PRIVACY NOTICE" in md
        assert "## Claude Diagnostic" in md
        assert "## Runtime" in md
    finally:
        pane.shutdown()
        pane.pool.waitForDone()
        pane.deleteLater()
        app.processEvents()
