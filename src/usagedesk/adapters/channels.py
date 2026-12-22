"""Public, signed channel discovery for packaged builds."""
import json
import math
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from datetime import datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from threading import Event

import httpx

from ..i18n import tr
from ..rules.versioning import RELEASES_WEB_URL, parse_version_key, select_release
from . import portable

CHANNELS_URL = RELEASES_WEB_URL + "/latest/download/channels.json"


def verify_index(stage, executable=None):
    helper = stage / portable.HELPER
    shutil.copyfile(executable or Path(sys.executable).with_name(portable.HELPER), helper)
    subprocess.run([str(helper), "channels"], check=True, cwd=stage,
                   creationflags=subprocess.CREATE_NO_WINDOW, timeout=15)


def channel_rows(*, client_factory=httpx.Client, verify=verify_index):
    with tempfile.TemporaryDirectory(prefix="usagedesk-check-") as tmp:
        stage = Path(tmp)
        path = stage / "channels.json"
        with client_factory(timeout=httpx.Timeout(12, connect=5), follow_redirects=True,
                            max_redirects=4, trust_env=False, headers={"Accept-Encoding": "identity"},
                            event_hooks={"request": [portable.validate_request]}) as client:
            portable.fetch(client, CHANNELS_URL, path, 32768, Event())
        return read_index(path, stage, verify)


def read_index(path, stage, verify):
    envelope = json.loads(path.read_bytes())
    if not isinstance(envelope, dict) or not all(isinstance(envelope.get(k), str)
                                                for k in ("payload", "signature")):
        raise ValueError("Invalid channel envelope")
    payload = envelope["payload"].encode("utf-8")
    (stage / "channels.payload").write_bytes(payload)
    (stage / "channels.payload.sig").write_bytes(envelope["signature"].encode("ascii"))
    verify(stage)
    data = json.loads(payload)
    if (not isinstance(data, dict) or data.get("product") != "UsageDesk-windows-x64"
            or data.get("schema") != 1 or "stable" not in data):
        raise ValueError("Wrong channel index")
    rows = []
    for channel in ("stable", "beta"):
        item = data.get(channel)
        if channel == "stable" and item is None:
            continue
        if not isinstance(item, dict) or not isinstance(item.get("notes"), str):
            raise ValueError("Invalid release")
        version = item.get("version")
        key = parse_version_key(version)
        if not key or (channel == "stable" and not key[3]):
            raise ValueError("Invalid channel version")
        portable.validate_version(version)
        rows.append({"tag_name": "v" + version, "body": item["notes"],
                     "html_url": RELEASES_WEB_URL + "/tag/v" + version})
    return rows


@dataclass(frozen=True)
class CheckFailure:
    message: str


def retry_time(headers, now):
    try:
        reset = int(headers.get("x-ratelimit-reset", "0"))
        if now < reset <= now + 86400:
            return reset
    except ValueError:
        pass
    delay = headers.get("retry-after", "")
    try:
        seconds = int(delay) if delay.isdigit() else parsedate_to_datetime(delay).timestamp() - now
        return now + max(1, min(86400, math.ceil(seconds)))
    except (ValueError, TypeError, OverflowError, OSError):
        return now + 60


class ReleaseChecker:
    """One instance per window, serialized by the update worker pool."""

    def __init__(self, load=channel_rows):
        self.load = load
        self.rows = []
        self.expires = 0
        self.retry_at = 0
        self.cached = False

    def throttled(self):
        when = datetime.fromtimestamp(self.retry_at).strftime("%Y-%m-%d %H:%M:%S")
        return CheckFailure(tr("GitHub 요청 한도에 도달했습니다. {p0} 이후 다시 확인하세요.", p0=when))

    def check(self, version, channel):
        self.cached = time.monotonic() < self.expires
        if time.time() < self.retry_at:
            return self.throttled()
        try:
            if not self.cached:
                self.rows = self.load()
                self.expires = time.monotonic() + 300
            return select_release(parse_version_key(version), self.rows,
                                  include_prereleases=channel == "beta")
        except httpx.HTTPStatusError as exc:
            code, headers = exc.response.status_code, exc.response.headers
            if code == 429 or (code == 403 and (
                    headers.get("x-ratelimit-remaining") == "0" or "retry-after" in headers)):
                self.retry_at = retry_time(headers, time.time())
                return self.throttled()
            return CheckFailure(tr("GitHub 업데이트 서버 응답 오류 (HTTP {p0})", p0=code))
        except OSError:
            return CheckFailure(tr("업데이트 확인 파일을 읽을 수 없습니다."))
        except httpx.HTTPError:
            return CheckFailure(tr("업데이트 확인 실패 · 네트워크 연결을 확인하세요."))
        except (ValueError, subprocess.SubprocessError):
            return CheckFailure(tr("업데이트 정보 또는 서명을 확인할 수 없습니다."))
