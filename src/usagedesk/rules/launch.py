from __future__ import annotations

import ntpath
import re
from dataclasses import asdict, dataclass, field
from pathlib import PureWindowsPath
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from ..messages import tr

MODES = {
    "close_on_exit": tr('완료 후 콘솔 닫기'),
    "keep_open": tr('실행 후 콘솔 유지'),
    "hidden": tr('콘솔 숨김'),
}
FORBIDDEN = set('"&|<>^%!()')


BATCH = {".cmd", ".bat"}
ASSOCIATED = {".lnk", ".url", ".appref-ms", ".ahk", ".wsh"}
SCRIPT_HOST = {".vbs", ".vbe", ".js", ".jse", ".wsf"}
EXECUTABLE_EXTENSIONS = BATCH | SCRIPT_HOST | {
    ".exe", ".com", ".py", ".pyw", ".ps1", ".jar", ".msc", ".hta",
}
DOCUMENT_EXTENSIONS = {".html", ".htm", ".pdf", ".txt", ".md", ".docx", ".xlsx", ".pptx",
                       ".csv", ".json", ".png", ".jpg", ".jpeg", ".svg", ".mp3", ".mp4", ".zip"}
SUPPORTED_EXTENSIONS = EXECUTABLE_EXTENSIONS | ASSOCIATED | DOCUMENT_EXTENSIONS
FILE_FILTER = (tr('프로그램·문서·미디어 (')
               + " ".join("*" + ext for ext in sorted(SUPPORTED_EXTENSIONS)) + tr(');;모든 파일 (*)'))


def uses_file_association(path):
    return is_web_link(path) or PureWindowsPath(path).suffix.lower() not in EXECUTABLE_EXTENSIONS


def is_web_link(value):
    return isinstance(value, str) and bool(re.match(r"^https?:", value, re.IGNORECASE))


def validate_web_link(value):
    message = tr('웹 링크는 호스트가 있는 http:// 또는 https:// 주소로 입력하세요. 공백·제어 문자·사용자 인증정보는 지원하지 않습니다.')
    if (not isinstance(value, str) or len(value) > 8192
            or any(c.isspace() or ord(c) < 32 or ord(c) == 127 or c in '\\"<>' for c in value)):
        raise ValueError(message)
    try:
        parts = urlsplit(value)
        if (parts.scheme.lower() not in {'http', 'https'} or not parts.hostname
                or parts.username is not None or parts.password is not None):
            raise ValueError(message)
        _ = parts.port  # Reject malformed or out-of-range ports.
    except ValueError:
        raise ValueError(message) from None


def safe_text(value: str, label: str, maximum: int = 1024, *, shell=True) -> str:
    if not isinstance(value, str) or len(value) > maximum:
        raise ValueError(tr('{p0}: 문자열 길이를 확인하세요 (최대 {p1}자).', p0=label, p1=maximum))
    if any(ord(c) < 32 or ord(c) == 127 or (shell and c in FORBIDDEN) for c in value):
        raise ValueError(tr('{p0}: 제어 문자 및 " & | < > ^ % ! ( ) 문자는 지원하지 않습니다.', p0=label))
    return value


def local_path(value: str, label: str, *, shell=True) -> PureWindowsPath:
    safe_text(value, label, shell=shell)
    if '"' in value:
        raise ValueError(tr('{p0}: 경로에 큰따옴표를 사용할 수 없습니다.', p0=label))
    value = value.replace("/", "\\")
    if not re.match(r"^[A-Za-z]:\\", value) or ":" in value[2:]:
        raise ValueError(tr('{p0}: 로컬 드라이브의 절대 경로만 허용합니다.', p0=label))
    parts = value[3:].split("\\")
    if parts == [""]:
        parts = []  # Drive root is a valid working directory.
    if any(not p or p in {".", ".."} or p.endswith((" ", ".")) for p in parts):
        raise ValueError(tr('{p0}: 빈 경로 요소, 상대 요소, 끝 공백·마침표는 허용하지 않습니다.', p0=label))
    if any(c in value for c in "*?") or any(ntpath.isreserved(p) for p in parts):
        raise ValueError(tr('{p0}: 장치 이름이나 와일드카드는 허용하지 않습니다.', p0=label))
    return PureWindowsPath(value)


@dataclass(frozen=True)
class LauncherEntry:
    name: str
    script_path: str
    working_directory: str
    arguments: tuple[str, ...] = ()
    console_mode: str = "close_on_exit"
    favorite: bool = False
    allow_multiple: bool = False
    id: str = field(default_factory=lambda: str(uuid4()))
    is_folder: bool = False

    def validate(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip() or len(self.name) > 100:
            raise ValueError(tr('프로그램 이름은 1~100자로 입력하세요.'))
        if any(ord(c) < 32 for c in self.name):
            raise ValueError(tr('이름에는 제어 문자를 사용할 수 없습니다.'))
        if not isinstance(self.id, str) or str(UUID(self.id)) != self.id:
            raise ValueError(tr('프로그램 ID가 올바르지 않습니다.'))
        if not isinstance(self.script_path, str):
            raise ValueError(tr('실행 파일 경로를 확인하세요.'))
        suffix = PureWindowsPath(self.script_path).suffix.lower()
        web = is_web_link(self.script_path)
        if type(self.is_folder) is not bool:
            raise ValueError(tr('폴더 설정이 올바르지 않습니다.'))
        if self.is_folder:
            local_path(self.script_path, tr('폴더'), shell=False)
            if (self.working_directory != self.script_path or self.arguments
                    or self.console_mode != 'close_on_exit' or self.allow_multiple):
                raise ValueError(tr('폴더에는 실행 옵션을 지정할 수 없습니다.'))
        elif web:
            validate_web_link(self.script_path)
            if self.working_directory != '' or self.arguments or self.console_mode != 'close_on_exit':
                raise ValueError(tr('웹 링크에는 작업 폴더·추가 인수·콘솔 모드를 지정할 수 없습니다.'))
        else:
            local_path(self.script_path, tr('파일'), shell=suffix in BATCH)
            local_path(self.working_directory, tr('작업 폴더'), shell=suffix in BATCH)
        if not isinstance(self.console_mode, str) or self.console_mode not in MODES:
            raise ValueError(tr('콘솔 모드가 올바르지 않습니다.'))
        if self.console_mode == "keep_open" and suffix not in BATCH | {".ps1"}:
            raise ValueError(tr('콘솔 유지는 CMD·BAT·PowerShell에서 지원합니다.'))
        if uses_file_association(self.script_path) and self.console_mode != "close_on_exit":
            raise ValueError(tr('바로가기·파일 연결 실행은 기본 콘솔 모드를 사용하세요.'))
        if uses_file_association(self.script_path) and suffix not in {".lnk", ".ahk"} and self.arguments:
            raise ValueError(tr('이 파일 형식은 추가 인수를 지원하지 않습니다.'))
        if type(self.favorite) is not bool or type(self.allow_multiple) is not bool:
            raise ValueError(tr('즐겨찾기·중복 실행 값이 올바르지 않습니다.'))
        if not isinstance(self.arguments, (tuple, list)) or len(self.arguments) > 64:
            raise ValueError(tr('인수는 최대 64개입니다.'))
        for value in self.arguments:
            safe_text(value, tr('인수'), shell=suffix in BATCH)

    def to_dict(self) -> dict:
        data = asdict(self)
        if not self.is_folder:
            del data['is_folder']
        return data

    @classmethod
    def from_dict(cls, value: dict) -> LauncherEntry:
        if not isinstance(value, dict):
            raise ValueError(tr('프로그램 설정은 객체여야 합니다.'))
        allowed = set(cls.__dataclass_fields__)
        if set(value) not in (allowed, allowed - {'is_folder'}):
            raise ValueError(tr('프로그램 설정의 필드가 올바르지 않습니다.'))
        if not isinstance(value["arguments"], list):
            raise ValueError(tr('인수 목록이 올바르지 않습니다.'))
        entry = cls(**{**value, "arguments": tuple(value["arguments"])})
        entry.validate()
        return entry
