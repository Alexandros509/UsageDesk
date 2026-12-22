import httpx

from ..rules.versioning import UpdateInfo, parse_version_key, select_release

RELEASES_API_URL = "https://api.github.com/repos/Alexandros509/UsageDesk/releases"


def api_rows(current_version, client_factory=httpx.Client):
    """Source checkouts lack the Windows signature helper and cannot install updates."""
    with client_factory(timeout=httpx.Timeout(10, connect=5), follow_redirects=False,
                        trust_env=False, headers={"User-Agent": f"UsageDesk/{current_version}",
                                                  "Accept": "application/vnd.github+json"}) as client:
        resp = client.get(RELEASES_API_URL, params={"per_page": 100})
        resp.raise_for_status()
        data = resp.json()
        if not isinstance(data, list):
            raise ValueError("Unexpected release list")
        return data


def check_latest_release(
    current_version: str,
    *,
    client_factory=httpx.Client,
    channel=None,
    strict=False,
) -> UpdateInfo | None:
    """Find a newer published release; prerelease builds also follow prereleases."""
    current_key = parse_version_key(current_version)
    if current_key is None:
        return None
    try:
        data = api_rows(current_version, client_factory)
        include = None if channel is None else channel == "beta"
        return select_release(current_key, data, include_prereleases=include)
    except (httpx.HTTPError, OSError, ValueError):
        if strict:
            raise
        return None
