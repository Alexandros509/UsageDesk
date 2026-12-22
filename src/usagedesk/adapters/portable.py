"""Download to per-user staging. Never extract or execute remote code in the GUI."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import httpx

from .. import __version__
from ..rules.versioning import RELEASES_WEB_URL, is_newer_version

MAX_ZIP = 192 * 1024 * 1024
HOSTS = {"github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"}
HELPER = "UsageDeskUpdater.exe"


def supported():
    return bool(getattr(sys, "frozen", False) and Path(sys.executable).with_name(HELPER).is_file())


def validate_version(version):
    if not re.fullmatch(r"\d+\.\d+\.\d+(?:-(?:alpha|beta|rc)\.\d+)?", version, re.ASCII):
        raise ValueError("Invalid version")


def validate_target(version):
    validate_version(version)
    if not is_newer_version(version, __version__):
        raise ValueError("Invalid update target")


def validate_request(request):
    url = request.url
    if url.scheme != "https" or url.host not in HOSTS or url.port not in (None, 443) or url.userinfo:
        raise ValueError("Invalid release redirect")


def fetch(client, url, target, limit, cancelled, progress=None):
    count = 0
    digest = hashlib.sha256()
    with client.stream("GET", url) as response:
        response.raise_for_status()
        with target.open("xb") as output:
            for chunk in response.iter_bytes(65536):
                if cancelled.is_set():
                    raise InterruptedError
                count += len(chunk)
                if count > limit:
                    raise ValueError("Release asset exceeds size limit")
                output.write(chunk)
                digest.update(chunk)
                if progress:
                    progress(count, limit)
    if count == 0:
        raise ValueError("Empty release asset")
    return count, digest.hexdigest()


def discard(stage):
    if stage.is_symlink() or stage.is_junction():
        raise ValueError("Invalid update cache")
    for name in ("prepared", "approved", "error.txt", "update.json", "update.json.sig",
                 HELPER, "package.zip"):
        (stage / name).unlink(missing_ok=True)
    stage.rmdir()


def cached(directory, version):
    validate_target(version)
    path = directory / "updates" / version
    return (path / "package.zip").is_file() and not path.is_junction() and not path.is_symlink()


def prepare(directory, version, cancelled, progress, *, client_factory=httpx.Client):
    validate_target(version)
    base = f"{RELEASES_WEB_URL}/download/v{version}/"
    cache = directory / "updates"
    cache.mkdir(parents=True, exist_ok=True)
    saved = cache / version
    stage = Path(tempfile.mkdtemp(prefix="download-", dir=cache))
    try:
        with client_factory(timeout=httpx.Timeout(30, connect=8), follow_redirects=True,
                            max_redirects=4, trust_env=False, headers={"Accept-Encoding": "identity"},
                            event_hooks={"request": [validate_request]}) as client:
            for name in ("update.json", "update.json.sig"):
                fetch(client, base + name, stage / name, 2048, cancelled)
            shutil.copyfile(Path(sys.executable).with_name(HELPER), stage / HELPER)
            subprocess.run([str(stage / HELPER), "manifest", version], cwd=stage, check=True,
                           creationflags=subprocess.CREATE_NO_WINDOW, timeout=30)
            # Never use a URL, path or executable supplied by the manifest.
            info = json.loads((stage / "update.json").read_bytes())
            size = info["size"]
            if (info["version"] != version or info["product"] != "UsageDesk-windows-x64"
                    or type(size) is not int or not 0 < size <= MAX_ZIP):
                raise ValueError("Wrong update metadata")
            archive = stage / "package.zip"
            local = saved / "package.zip"
            if cached(directory, version) and not local.is_symlink() and local.stat().st_size == size:
                shutil.copyfile(local, archive)
                with archive.open("rb") as f:
                    actual = (size, hashlib.file_digest(f, "sha256").hexdigest())
                local.unlink()
            else:
                actual = fetch(client, base + f"UsageDesk-{version}-windows-x64.zip",
                               archive, size, cancelled, progress)
            if actual != (size, info["sha256"]):
                raise ValueError("Invalid archive")
        if cancelled.is_set():
            raise InterruptedError
        subprocess.run([str(stage / HELPER), "verify", version], cwd=stage, check=True,
                       creationflags=subprocess.CREATE_NO_WINDOW, timeout=30)
        # Only retire files produced by the updater. Never delete an unknown directory.
        if saved.exists():
            discard(saved)
        stage.rename(saved)
        return saved
    except Exception:
        shutil.rmtree(stage, ignore_errors=True)
        raise


def launch(stage, version, directory):
    validate_target(version)
    root = Path(sys.executable).resolve().parent
    if directory.resolve().is_relative_to(root):
        raise ValueError("Settings inside installation")
    # A portable application must have a dedicated directory, never move a shared folder.
    allowed = {"_internal", "UsageDesk.exe", HELPER, "packaging", "licenses", "LICENSE",
               "THIRD_PARTY_NOTICES.md", "BUNDLE-INVENTORY.json", "DISTRIBUTION.md", ".usagedesk-build"}
    if any(p.name not in allowed or p.is_junction() or p.is_symlink() for p in root.iterdir()):
        raise ValueError("Shared installation directory")
    for name in ("prepared", "approved", "error.txt"):
        (stage / name).unlink(missing_ok=True)
    if (stage / HELPER).read_bytes() != (root / HELPER).read_bytes():
        raise ValueError("Updater changed after verification")
    env = os.environ.copy()
    env.pop("PYTHONHOME", None)
    return subprocess.Popen([str(stage / HELPER), "apply", version, str(os.getpid()), str(directory)],
                            env=env, cwd=stage, creationflags=subprocess.CREATE_NO_WINDOW)
