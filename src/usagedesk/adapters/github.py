import httpx

from ..rules.versioning import UpdateInfo, parse_version_key, select_release

RELEASES_API_URL = "https://api.github.com/repos/Alexandros509/UsageDesk/releases"


def check_latest_release(
    current_version: str,
    *,
    client_factory=httpx.Client,
) -> UpdateInfo | None:
    """Find a newer published release; prerelease builds also follow prereleases."""
    current_key = parse_version_key(current_version)
    if current_key is None:
        return None
    try:
        with client_factory(
            timeout=httpx.Timeout(10, connect=5),
            follow_redirects=False,
            trust_env=False,
            headers={
                "User-Agent": f"UsageDesk/{current_version}",
                "Accept": "application/vnd.github+json",
            },
        ) as client:
            # /latest excludes prereleases.
            resp = client.get(RELEASES_API_URL, params={"per_page": 100})
            if resp.status_code != 200:
                return None
            data = resp.json()
            return select_release(current_key, data)
    except (httpx.HTTPError, OSError, ValueError):
        return None
