"""Bounded, redacted, repeat-collapsing application log with crash-exit detection.

Adapted from Usage4Claude AppLog and LogFormatting (MIT); see licenses/Usage4Claude-MIT.txt.
"""

from __future__ import annotations

import os
import platform
import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import IntEnum
from pathlib import Path

from .redactor import redact_log_message


class LogLevel(IntEnum):
    TRACE = 0
    EVENT = 1
    WARN = 2
    ERROR = 3

    @property
    def label(self) -> str:
        return {
            LogLevel.TRACE: "TRACE",
            LogLevel.EVENT: "EVENT",
            LogLevel.WARN: "WARN ",
            LogLevel.ERROR: "ERROR",
        }[self]


LOG_CATEGORIES = (
    "Lifecycle",
    "API",
    "Refresh",
    "Auth",
    "Settings",
    "Notifications",
    "Diagnostics",
    "UI",
)

MAX_MESSAGE_LENGTH = 512
MAX_FILE_BYTES = 256 * 1024
RETAINED_FILE_COUNT = 2
MAX_TOTAL_BYTES = MAX_FILE_BYTES * RETAINED_FILE_COUNT
MAX_ARCHIVE_AGE_DAYS = 14
SESSION_START_MARKER = "===== SESSION START"
SESSION_END_MARKER = "===== SESSION END"
_CATEGORY_WIDTH = 13


def iso8601_utc(dt: datetime) -> str:
    utc = dt.astimezone(UTC)
    return utc.strftime("%Y-%m-%dT%H:%M:%S.") + f"{utc.microsecond // 1000:03d}Z"


def truncate_message(message: str, limit: int = MAX_MESSAGE_LENGTH) -> str:
    clean = message.replace("\r", " ").replace("\n", " ")
    if len(clean) <= limit:
        return clean
    dropped = len(clean) - limit
    return f"{clean[:limit]}… (+{dropped} chars truncated)"


def format_log_line(timestamp: datetime, level: LogLevel, category: str, message: str) -> str:
    padded = category[:_CATEGORY_WIDTH].ljust(_CATEGORY_WIDTH)
    return f"{iso8601_utc(timestamp)} {level.label} {padded} {truncate_message(message)}"


def format_session_start(
    timestamp: datetime,
    app_version: str,
    os_version: str,
    arch: str,
    pid: int,
) -> str:
    return (
        f"{iso8601_utc(timestamp)} {SESSION_START_MARKER} "
        f"app={app_version} os={os_version} arch={arch} pid={pid}"
    )


def format_session_end(timestamp: datetime, uptime_seconds: float) -> str:
    return (
        f"{iso8601_utc(timestamp)} {SESSION_END_MARKER} "
        f"reason=clean uptime={max(0, int(uptime_seconds))}s"
    )


def format_repeat_summary(timestamp: datetime, count: int, level: LogLevel) -> str:
    padded = "—".ljust(_CATEGORY_WIDTH)
    plural = "" if count == 1 else "s"
    return (
        f"{iso8601_utc(timestamp)} {level.label} {padded} "
        f"⤷ previous message repeated {count} more time{plural}"
    )


@dataclass(frozen=True)
class FlushedRepeat:
    count: int
    level: LogLevel


class RepeatCollapser:
    """Pure state machine collapsing consecutive identical log messages."""

    def __init__(self) -> None:
        self._last_key: str | None = None
        self._last_level: LogLevel = LogLevel.EVENT
        self._suppressed: int = 0

    def admit(self, key: str, level: LogLevel) -> tuple[bool, FlushedRepeat | None]:
        """Returns (should_write, flushed_previous_summary)."""
        if key == self._last_key:
            self._suppressed += 1
            return False, None
        flushed = (
            FlushedRepeat(self._suppressed, self._last_level)
            if self._suppressed > 0
            else None
        )
        self._suppressed = 0
        self._last_key = key
        self._last_level = level
        return True, flushed

    def flush(self) -> FlushedRepeat | None:
        if self._suppressed <= 0:
            return None
        flushed = FlushedRepeat(self._suppressed, self._last_level)
        self._suppressed = 0
        self._last_key = None
        return flushed


def scan_previous_session_outcome(log_text: str) -> str:
    """Returns 'clean', 'terminated_unexpectedly', or 'unknown'."""
    saw_start = False
    ended_after_last = False
    for line in log_text.splitlines():
        if SESSION_START_MARKER in line:
            saw_start = True
            ended_after_last = False
        elif SESSION_END_MARKER in line:
            ended_after_last = True
    if not saw_start:
        return "unknown"
    return "clean" if ended_after_last else "terminated_unexpectedly"


def should_rotate(current_size: int, pending_bytes: int) -> bool:
    return current_size + pending_bytes > MAX_FILE_BYTES


def is_archive_expired(modified_epoch: float, now_epoch: float | None = None) -> bool:
    now = time.time() if now_epoch is None else now_epoch
    return (now - modified_epoch) > MAX_ARCHIVE_AGE_DAYS * 86400


def should_write_to_file(level: LogLevel, debug_build: bool) -> bool:
    return True if debug_build else level >= LogLevel.EVENT


class LogStore:
    """Thread-safe 2-file rotating log store with a hard 512 KB cap."""

    def __init__(
        self,
        directory: Path | None = None,
        *,
        app_version: str = "0.1.0",
        debug_build: bool = False,
    ) -> None:
        self._lock = threading.RLock()
        self._collapser = RepeatCollapser()
        self.debug_build = debug_build
        self.app_version = app_version
        self._started_mono: float | None = None
        self.previous_session_outcome: str = "unknown"
        self.log_directory: Path | None = None
        self.current_log: Path | None = None
        self.archive_log: Path | None = None
        if directory is not None:
            self.configure(directory, app_version=app_version, debug_build=debug_build)

    def configure(
        self,
        directory: Path,
        *,
        app_version: str | None = None,
        debug_build: bool | None = None,
    ) -> None:
        with self._lock:
            if app_version is not None:
                self.app_version = app_version
            if debug_build is not None:
                self.debug_build = debug_build
            logs_dir = Path(directory) / "logs"
            try:
                logs_dir.mkdir(parents=True, exist_ok=True)
            except OSError:
                self.log_directory = None
                self.current_log = None
                self.archive_log = None
                return
            prefix = "debug-" if self.debug_build else ""
            self.log_directory = logs_dir
            self.current_log = logs_dir / f"{prefix}current.log"
            self.archive_log = logs_dir / f"{prefix}previous.log"
            self._collapser = RepeatCollapser()
            self._begin_session()

    def _begin_session(self) -> None:
        self._prune_expired_archive()
        existing = ""
        if self.current_log and self.current_log.exists():
            try:
                existing = self.current_log.read_text(encoding="utf-8", errors="replace")
            except OSError:
                existing = ""
        self.previous_session_outcome = scan_previous_session_outcome(existing)
        self._started_mono = time.monotonic()
        now = datetime.now(UTC)
        os_ver = f"{platform.system()}-{platform.release()} ({platform.version()})"
        start_line = format_session_start(
            now,
            app_version=self.app_version,
            os_version=os_ver,
            arch=platform.machine() or "unknown",
            pid=os.getpid(),
        )
        self._append_raw(start_line)
        if self.previous_session_outcome == "terminated_unexpectedly":
            warning = (
                "Previous session ended without a clean-exit marker — the process was "
                "terminated externally (crash, force quit, or power loss)"
            )
            self._append_raw(format_log_line(now, LogLevel.WARN, "Lifecycle", warning))

    def end_session(self) -> None:
        with self._lock:
            if self.current_log is None or self._started_mono is None:
                return
            now = datetime.now(UTC)
            flushed = self._collapser.flush()
            if flushed is not None:
                self._append_raw(format_repeat_summary(now, flushed.count, flushed.level))
            uptime = time.monotonic() - self._started_mono
            self._append_raw(format_session_end(now, uptime))
            self._started_mono = None

    def record(self, level: LogLevel, category: str, raw_message: str) -> None:
        message = redact_log_message(raw_message)
        if not should_write_to_file(level, self.debug_build):
            return
        with self._lock:
            if self.current_log is None:
                return
            now = datetime.now(UTC)
            key = f"{level.value}|{category}|{message}"
            should_write, flushed = self._collapser.admit(key, level)
            if not should_write:
                return
            if flushed is not None:
                self._append_raw(format_repeat_summary(now, flushed.count, flushed.level))
            self._append_raw(format_log_line(now, level, category, message))

    def _append_raw(self, line: str) -> None:
        if self.current_log is None:
            return
        payload = (line + "\n").encode("utf-8", errors="replace")
        self._rotate_if_needed(len(payload))
        try:
            with self.current_log.open("ab") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
        except OSError:
            pass

    def _rotate_if_needed(self, pending_bytes: int) -> None:
        if self.current_log is None or self.archive_log is None:
            return
        size = self._file_size(self.current_log)
        if not should_rotate(size, pending_bytes):
            return
        try:
            if self.archive_log.exists():
                self.archive_log.unlink()
            if self.current_log.exists():
                os.replace(self.current_log, self.archive_log)
        except OSError:
            pass

    def _prune_expired_archive(self) -> None:
        if self.archive_log is None or not self.archive_log.exists():
            return
        try:
            mtime = self.archive_log.stat().st_mtime
            if is_archive_expired(mtime):
                self.archive_log.unlink()
        except OSError:
            pass

    def recent_lines(self, max_lines: int = 200) -> str | None:
        with self._lock:
            if self.current_log is None:
                return None
            # Flush pending repeat summary into view without mutating file if possible,
            # or read directly from files.
            text = ""
            if self.current_log.exists():
                try:
                    text = self.current_log.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    text = ""
            lines = [ln for ln in text.splitlines() if ln]
            if len(lines) < max_lines and self.archive_log and self.archive_log.exists():
                try:
                    archived = self.archive_log.read_text(encoding="utf-8", errors="replace")
                    lines = [ln for ln in archived.splitlines() if ln] + lines
                except OSError:
                    pass
            if not lines:
                return None
            return "\n".join(lines[-max_lines:])

    def disk_usage_bytes(self) -> int:
        with self._lock:
            total = 0
            for path in (self.current_log, self.archive_log):
                if path is not None:
                    total += self._file_size(path)
            return total

    @staticmethod
    def _file_size(path: Path) -> int:
        try:
            return path.stat().st_size if path.exists() else 0
        except OSError:
            return 0


class AppLog:
    """Process-wide unified redacted logging facade."""

    _store = LogStore()

    @classmethod
    def configure(
        cls,
        directory: Path,
        *,
        app_version: str = "0.1.0",
        debug_build: bool = False,
    ) -> None:
        cls._store.configure(directory, app_version=app_version, debug_build=debug_build)

    @classmethod
    def end_session(cls) -> None:
        cls._store.end_session()

    @classmethod
    def trace(cls, category: str, message: str) -> None:
        cls._store.record(LogLevel.TRACE, category, message)

    @classmethod
    def event(cls, category: str, message: str) -> None:
        cls._store.record(LogLevel.EVENT, category, message)

    @classmethod
    def warning(cls, category: str, message: str) -> None:
        cls._store.record(LogLevel.WARN, category, message)

    @classmethod
    def error(cls, category: str, message: str) -> None:
        cls._store.record(LogLevel.ERROR, category, message)

    @classmethod
    def previous_session_outcome(cls) -> str:
        return cls._store.previous_session_outcome

    @classmethod
    def log_directory(cls) -> Path | None:
        return cls._store.log_directory

    @classmethod
    def recent_lines(cls, max_lines: int = 200) -> str | None:
        return cls._store.recent_lines(max_lines)

    @classmethod
    def disk_usage_bytes(cls) -> int:
        return cls._store.disk_usage_bytes()
