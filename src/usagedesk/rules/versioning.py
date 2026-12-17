import re
from dataclasses import dataclass

RELEASES_WEB_URL = "https://github.com/Alexandros509/UsageDesk/releases"
_VERSION_RE = re.compile(
    r"[vV]?(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)"
    r"(?:(?i:(a|alpha|b|beta|rc))([0-9]+)|"
    r"(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?)?"
)


def parse_version_key(version: str) -> tuple | None:
    """Map legacy tags and SemVer to the same precedence, excluding build metadata."""
    if not isinstance(version, str) or len(version) > 256:
        return None
    match = _VERSION_RE.fullmatch(version.strip())
    if not match:
        return None
    major, minor, patch, legacy, serial, prerelease = match.groups()
    if legacy:
        stage = legacy.lower()
        stage = {"a": "alpha", "b": "beta"}.get(stage, stage)
        prerelease = f"{stage}.{int(serial)}"
    identifiers = []
    if prerelease:
        for part in prerelease.split("."):
            if part.isdigit():
                if len(part) > 1 and part.startswith("0"):
                    return None
                identifiers.append((0, int(part)))
            else:
                identifiers.append((1, part))
    return int(major), int(minor), int(patch), not identifiers, tuple(identifiers)


def is_newer_version(latest: str, current: str) -> bool:
    lk, ck = parse_version_key(latest), parse_version_key(current)
    if lk is None or ck is None:
        return False
    return lk > ck


@dataclass(frozen=True)
class UpdateInfo:
    version: str
    url: str
    notes: str = ""


def select_release(current_key: tuple, data: object, *, include_prereleases=None) -> UpdateInfo | None:
    if not isinstance(data, list):
        return None
    if include_prereleases is None:
        include_prereleases = not current_key[3]
    newest_key, newest = current_key, None
    for release in data:
        if not isinstance(release, dict) or release.get("draft"):
            continue
        tag = str(release.get("tag_name") or "")
        key = parse_version_key(tag)
        if key is None or key <= newest_key:
            continue
        if not include_prereleases and (release.get("prerelease") or not key[3]):
            continue
        html_url = str(release.get("html_url") or RELEASES_WEB_URL)
        if not html_url.startswith("https://github.com/"):
            html_url = RELEASES_WEB_URL
        newest_key, newest = key, UpdateInfo(
            version=tag[1:] if tag.startswith(("v", "V")) else tag, url=html_url,
            notes=str(release.get("body") or "")[:1000],
        )
    return newest
