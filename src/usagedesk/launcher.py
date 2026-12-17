from __future__ import annotations

import ctypes
import os
import shutil
import stat
import subprocess
from pathlib import Path

from .i18n import tr
from .rules.launch import (
    ASSOCIATED,
    BATCH,
    DOCUMENT_EXTENSIONS,
    EXECUTABLE_EXTENSIONS,
    FILE_FILTER,
    FORBIDDEN,
    MODES,
    SCRIPT_HOST,
    SUPPORTED_EXTENSIONS,
    LauncherEntry,
    is_web_link,
    local_path,
    safe_text,
    uses_file_association,
    validate_web_link,
)

__all__ = [
    "ASSOCIATED",
    "BATCH",
    "DOCUMENT_EXTENSIONS",
    "EXECUTABLE_EXTENSIONS",
    "FILE_FILTER",
    "FORBIDDEN",
    "Launcher",
    "LauncherEntry",
    "MODES",
    "SCRIPT_HOST",
    "SUPPORTED_EXTENSIONS",
    "ShellProcess",
    "command_line",
    "is_web_link",
    "local_path",
    "open_associated",
    "runtime_command",
    "safe_text",
    "system_cmd",
    "uses_file_association",
    "validate_files",
    "validate_web_link",
]


def validate_files(entry: LauncherEntry) -> None:
    entry.validate()
    if os.name != "nt":
        raise OSError(tr('Windows에서만 실행할 수 있습니다.'))
    if is_web_link(entry.script_path):
        return
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetDriveTypeW.argtypes = [ctypes.c_wchar_p]
    kernel.GetDriveTypeW.restype = ctypes.c_uint
    for text in (entry.script_path, entry.working_directory):
        path = Path(text)
        if kernel.GetDriveTypeW(path.anchor) not in {2, 3, 6}:
            raise ValueError(
                tr('로컬 드라이브만 실행할 수 있습니다. 네트워크 경로는 지원하지 않습니다.')
            )
        for component in (path, *path.parents):
            info = component.lstat()
            if info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                raise ValueError(tr('연결·재분석 경로는 지원하지 않습니다. 실제 경로를 지정하세요.'))
    if entry.is_folder:
        if not Path(entry.script_path).is_dir():
            raise ValueError(tr('폴더를 찾을 수 없습니다. 경로를 다시 지정하세요.'))
        return
    if not Path(entry.script_path).is_file():
        raise ValueError(tr('실행 파일을 찾을 수 없습니다. 경로를 다시 지정하세요.'))
    if not Path(entry.working_directory).is_dir():
        raise ValueError(tr('작업 폴더를 찾을 수 없습니다. 경로를 다시 지정하세요.'))


def system_cmd() -> str:
    if os.name != "nt":
        raise OSError(tr('Windows 전용 기능입니다.'))
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetSystemDirectoryW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint]
    kernel.GetSystemDirectoryW.restype = ctypes.c_uint
    buffer = ctypes.create_unicode_buffer(32768)
    size = kernel.GetSystemDirectoryW(buffer, len(buffer))
    if not 0 < size < len(buffer):
        raise ctypes.WinError(ctypes.get_last_error())
    return str(Path(buffer.value) / "cmd.exe")


def command_line(entry: LauncherEntry, executable: str) -> str:
    entry.validate()
    if Path(entry.script_path).suffix.lower() not in BATCH:
        raise ValueError(tr('CMD 명령 문자열은 CMD·BAT에서만 사용합니다.'))
    switch = "/k" if entry.console_mode == "keep_open" else "/c"
    payload = " ".join(f'"{value}"' for value in (entry.script_path, *entry.arguments))
    command = f'"{executable}" /d /v:off /s {switch} "{payload}"'
    if len(command.encode("utf-16-le")) // 2 > 8000:
        raise ValueError(tr('전체 실행 명령이 너무 깁니다 (최대 8000자).'))
    return command


def runtime_command(entry: LauncherEntry) -> list[str]:
    """Native argument lists, never shell interpolation, for non-batch programs."""
    suffix = Path(entry.script_path).suffix.lower()
    system = Path(system_cmd()).parent

    def find_runtime(*names):
        for name in names:
            if found := shutil.which(name):
                return found
        raise ValueError(tr('실행기를 찾을 수 없습니다: ') + " / ".join(names))

    if suffix in {".exe", ".com"}:
        prefix = []
    elif suffix in {".py", ".pyw"}:
        binary = "pythonw.exe" if suffix == ".pyw" else "python.exe"
        candidates = [Path(entry.working_directory) / ".venv" / "Scripts" / binary,
                      Path(entry.script_path).parent / ".venv" / "Scripts" / binary]
        interpreter = next((str(p) for p in candidates if p.is_file()), None)
        prefix = [interpreter or find_runtime(
            "pyw.exe" if suffix == ".pyw" else "py.exe", binary)]
    elif suffix == ".ps1":
        prefix = [str(system / "WindowsPowerShell" / "v1.0" / "powershell.exe"), "-NoProfile"]
        if entry.console_mode == "keep_open":
            prefix.append("-NoExit")
        prefix.append("-File")
    elif suffix in SCRIPT_HOST:
        prefix = [str(system / "cscript.exe"), "//Nologo"]
    elif suffix == ".jar":
        prefix = [find_runtime("java.exe"), "-jar"]
    elif suffix in {".msc", ".hta"}:
        prefix = [str(system / ("mmc.exe" if suffix == ".msc" else "mshta.exe"))]
    else:
        raise ValueError(tr('직접 실행 형식이 아닙니다.'))
    return [*prefix, entry.script_path, *entry.arguments]


class ShellProcess:
    """Close only the tracking handle, never the user's launched process."""
    def __init__(self, handle):
        import win32process
        self.handle = handle
        self.pid = win32process.GetProcessId(handle)
        self.code = None

    def poll(self):
        import win32event
        import win32process
        if self.handle is not None and win32event.WaitForSingleObject(self.handle, 0) == 0:
            self.code = win32process.GetExitCodeProcess(self.handle)
            self.handle.Close()
            self.handle = None
        return self.code

    def __del__(self):
        if self.handle is not None:
            self.handle.Close()


def open_associated(entry):
    import pythoncom
    import pywintypes
    from win32com.shell import shell, shellcon

    pythoncom.CoInitialize()
    try:
        result = shell.ShellExecuteEx(
            fMask=(shellcon.SEE_MASK_NOCLOSEPROCESS | shellcon.SEE_MASK_FLAG_NO_UI
                       | 0x00000100),  # SEE_MASK_NOASYNC (not exported by pywin32)
            lpVerb="open", lpFile=entry.script_path,
            lpParameters=subprocess.list2cmdline(entry.arguments),
            lpDirectory=entry.working_directory, nShow=1,
        )
        handle = result.get("hProcess")
        return ShellProcess(handle) if handle else None
    except pywintypes.error as exc:
        if exc.winerror in (31, 1155):
            raise ValueError(tr('이 파일을 열 기본 앱이 없습니다. Windows에서 기본 앱을 지정하세요.')) from None
        raise
    finally:
        pythoncom.CoUninitialize()


class Launcher:
    """Called by one serialized worker; never owns or terminates external children."""

    def __init__(self) -> None:
        self.processes: dict[str, list[subprocess.Popen | ShellProcess]] = {}
        self.untracked = set()
        self.needs_poll = False

    def start(self, entry: LauncherEntry) -> int | None:
        validate_files(entry)
        if entry.is_folder or is_web_link(entry.script_path):
            # Explicit folder targets stay folders even when their name ends in .exe or .cmd.
            os.startfile(entry.script_path, 'open')
            self.untracked.add(entry.id)
            return None
        active = [p for p in self.processes.get(entry.id, []) if p.poll() is None]
        if active and not entry.allow_multiple:
            raise ValueError(tr('이 항목의 실행 프로세스를 이미 추적 중입니다.'))
        suffix = Path(entry.script_path).suffix.lower()
        if uses_file_association(entry.script_path):
            proc = open_associated(entry)
            if proc is None:
                self.untracked.add(entry.id)
                return None
            self.untracked.discard(entry.id)
            self.processes[entry.id] = [*active, proc]
            self.needs_poll = True
            return proc.pid
        executable = system_cmd() if suffix in BATCH else None
        command = command_line(entry, executable) if executable else runtime_command(entry)
        flags = (
            subprocess.CREATE_NO_WINDOW
            if entry.console_mode == "hidden"
            else subprocess.CREATE_NEW_CONSOLE
        )
        proc = subprocess.Popen(
            command,
            executable=executable,
            cwd=entry.working_directory,
            shell=False,
            creationflags=flags,
            close_fds=True,
            stdin=subprocess.DEVNULL if entry.console_mode == "hidden" else None,
            stdout=subprocess.DEVNULL if entry.console_mode == "hidden" else None,
            stderr=subprocess.DEVNULL if entry.console_mode == "hidden" else None,
        )
        self.processes[entry.id] = [*active, proc]
        self.untracked.discard(entry.id)
        self.needs_poll = True
        return proc.pid

    def poll(self) -> dict[str, str]:
        statuses = dict.fromkeys(self.untracked, tr('파일 연결로 실행 요청 완료 · 프로세스 추적 불가'))
        still_running = False
        for entry_id, processes in self.processes.items():
            if entry_id in self.untracked:
                continue
            codes = [proc.poll() for proc in processes]
            running = sum(code is None for code in codes)
            if running:
                still_running = True
                statuses[entry_id] = tr('실행 프로세스 추적 중 ({p0}개)', p0=running)
            elif codes and entry_id not in self.untracked:
                statuses[entry_id] = tr('종료 코드 {p0} · 하위 프로그램 상태 미확인', p0=codes[-1])
        self.needs_poll = still_running
        return statuses
