"""GitHub release selection across the alpha and stable update channels."""

import httpx
import pytest

from usagedesk.preferences import RELEASES_API_URL, check_latest_release


def release(version, *, prerelease=False, draft=False):
    return {"tag_name": f"v{version}", "prerelease": prerelease, "draft": draft,
            "html_url": f"https://github.com/Alexandros509/UsageDesk/releases/tag/v{version}"}


def check(current, data, status=200):
    def respond(request):
        assert str(request.url.copy_with(query=None)) == RELEASES_API_URL
        assert request.url.path.endswith("/releases")
        assert request.url.params["per_page"] == "100"
        return httpx.Response(status, json=data)

    return check_latest_release(
        current,
        client_factory=lambda **kw: httpx.Client(transport=httpx.MockTransport(respond), **kw),
    )


def test_alpha_discovers_published_prerelease_and_compares_numeric_versions():
    info = check("0.1.0a27", [release("0.1.0a9", prerelease=True),
                             release("0.1.0a28", prerelease=True),
                             release("0.1.0a27", prerelease=True)])
    assert info is not None and info.version == "0.1.0a28"
    assert info.url.endswith("/v0.1.0a28")


def test_alpha_selects_highest_version_and_never_a_draft():
    info = check("0.1.0a28", [release("0.1.0a30", prerelease=True),
                             release("9.0.0", draft=True),
                             release("0.1.0"), release("0.1.0rc1", prerelease=True)])
    assert info is not None and info.version == "0.1.0"


def test_stable_channel_ignores_prereleases_even_when_metadata_is_inconsistent():
    info = check("0.1.0", [release("0.2.0a1"), release("0.2.0", prerelease=True),
                           release("0.1.1"), release("0.1.0")])
    assert info is not None and info.version == "0.1.1"


@pytest.mark.parametrize("data", [[], {}, [None, "bad", {}],
    [release("0.1.0a28", prerelease=True), release("0.1.0a27", prerelease=True)],
    [release("not-a-version")]])
def test_empty_invalid_and_non_newer_releases_do_not_report_an_update(data):
    assert check("0.1.0a28", data) is None


def test_unavailable_release_feed_does_not_report_an_update():
    assert check("0.1.0a28", [], status=503) is None
