"""Sensitive data redaction for logs and exported diagnostic reports.

Adapted from Usage4Claude SensitiveDataRedactor (MIT); see licenses/Usage4Claude-MIT.txt.
"""

from __future__ import annotations

import re

_SESSION_KEY_RE = re.compile(
    r"(sessionKey|WorkosCursorSessionToken)[=:]\s*[\"']?([A-Za-z0-9_.%:-]{16,})[\"']?",
    re.IGNORECASE,
)
_COOKIE_RE = re.compile(
    r"(Cookie\s*:\s*)([^\r\n]+)",
    re.IGNORECASE,
)
_AUTH_HEADER_RE = re.compile(
    r"(Authorization\s*:\s*Bearer\s+)([A-Za-z0-9._~+/=-]{12,})",
    re.IGNORECASE,
)
_BEARER_RE = re.compile(r"\bBearer\s+([A-Za-z0-9._~+/=-]{16,})")
_UUID_RE = re.compile(
    r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b",
    re.IGNORECASE,
)
_JSON_TOKEN_FIELD_RE = re.compile(
    r'"(access_?token|refresh_?token|id_?token|session_?token|session_?key|token|authorization|cookie|secret|password)"'
    r'\s*:\s*"[^"]*"',
    re.IGNORECASE,
)
_JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]+\b")
_ANTHROPIC_KEY_RE = re.compile(r"\bsk-ant-[A-Za-z0-9_-]{12,}\b")
_OPENAI_RT_RE = re.compile(r"\brt[._][A-Za-z0-9_-]{16,}\b")
_WIN_USER_PATH_RE = re.compile(r"([A-Za-z]:\\Users\\)([^\\/\s\"']+)", re.IGNORECASE)


def redact_organization_id(org_id: str) -> str:
    if not org_id:
        return ""
    if len(org_id) <= 8:
        return "*" * len(org_id)
    return f"{org_id[:4]}...{org_id[-4:]}"


def redact_secret_token(token: str) -> str:
    if not token:
        return ""
    if token.startswith("sk-ant-") and len(token) > 20:
        return f"sk-ant-***...*** ({len(token)} chars)"
    parts = token.split(".")
    if len(parts) == 3 and all(parts):
        return f"{parts[0][:6]}...{parts[1][:6]}...{parts[2][:6]}... ({len(token)} chars)"
    if len(token) <= 12:
        return "***"
    return f"{token[:6]}...{token[-4:]} ({len(token)} chars)"


def redact_text(text: str) -> str:
    if not text:
        return ""
    sanitized = _COOKIE_RE.sub(r"\1***REDACTED***", text)
    sanitized = _AUTH_HEADER_RE.sub(r"\1***REDACTED***", sanitized)
    sanitized = _BEARER_RE.sub("Bearer ***REDACTED***", sanitized)
    sanitized = _SESSION_KEY_RE.sub(r"\1=***REDACTED***", sanitized)
    sanitized = _UUID_RE.sub("********-****-****-****-************", sanitized)
    sanitized = _WIN_USER_PATH_RE.sub(r"\1<user>", sanitized)
    return sanitized


def redact_tokens(text: str) -> str:
    if not text:
        return ""
    sanitized = _JSON_TOKEN_FIELD_RE.sub(r'"\1": "***REDACTED***"', text)
    sanitized = _JWT_RE.sub("***REDACTED_JWT***", sanitized)
    sanitized = _ANTHROPIC_KEY_RE.sub("sk-ant-***REDACTED***", sanitized)
    sanitized = _OPENAI_RT_RE.sub("rt_***REDACTED***", sanitized)
    return sanitized


def redact_log_message(message: str) -> str:
    """Mandatory entry-point redaction for every log line and diagnostic preview."""
    return redact_tokens(redact_text(message))


def redact_body_preview(text: str, max_length: int = 500) -> str:
    if not text:
        return ""
    return redact_log_message(text)[:max_length]
