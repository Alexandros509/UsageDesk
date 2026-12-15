"""GitHub release selection across the alpha and stable update channels."""

import re
import tomllib
from pathlib import Path

import httpx
import pytest

from usagedesk import __version__
from usagedesk.preferences import RELEASES_API_URL, check_latest_release, parse_version_key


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


def test_bridge_and_legacy_clients_see_their_next_release():
    data = [release("0.1.0a34", prerelease=True), release("0.2.0-alpha.1", prerelease=True)]
    assert check("0.1.0a31", data[:1]).version == "0.1.0a34"
    assert check("0.1.0a34", data).version == "0.2.0-alpha.1"
    assert check("0.2.0a1", data) is None


def test_semver_numeric_and_ascii_precedence():
    suffixes = ["-alpha", "-alpha.1", "-alpha.2", "-alpha.10", "-alpha.beta",
                "-beta", "-beta.2", "-beta.11", "-rc.1", ""]
    keys = [parse_version_key("1.0.0" + suffix) for suffix in suffixes]
    assert keys == sorted(set(keys))
    assert parse_version_key("0.2.0-ALPHA") < parse_version_key("0.2.0-alpha")


def test_legacy_aliases_and_metadata_never_cause_repeat_updates():
    for old, new in [("a34", "alpha.34"), ("b2", "beta.2"), ("rc3", "rc.3")]:
        assert parse_version_key("v0.1.0" + old) == parse_version_key("0.1.0-" + new + "+build.12")
    assert check("0.2.0+build.1", [release("0.2.0+build.2")]) is None


def test_stable_skips_semver_prerelease_even_if_github_flag_is_missing():
    assert check("0.2.0", [release("1.0.0-rc.1"), release("0.2.1")]).version == "0.2.1"


def test_bad_semver_tags_are_skipped_without_losing_good_releases():
    bad = ["01.2.3", "1.2.3-01", "1.2.3-alpha..2", "1.2.3+", "1.2.3-α",
           "1.2.3-alpha.02", "v1.2.3", "1.2.3+build..1", "2" * 5000 + ".0.0"]
    data = [release(tag) for tag in bad] + [release("0.2.0-beta.2")]
    assert check("0.1.0a34", data).version == "0.2.0-beta.2"


def test_public_version_is_semver_and_matches_the_package():
    root = Path(__file__).resolve().parents[1]
    project = tomllib.loads((root / "pyproject.toml").read_text("utf-8"))["project"]
    lock = tomllib.loads((root / "uv.lock").read_text("utf-8"))
    package = next(row for row in lock["package"] if row["name"] == project["name"])
    number = r"(?:0|[1-9][0-9]*)"
    pattern = rf"{number}[.]{number}[.]{number}(?:-(?:alpha|beta|rc)[.]{number})?"
    assert re.fullmatch(pattern, __version__)
    assert project["version"] == __version__
    key = parse_version_key(__version__)
    assert key is not None and parse_version_key(package["version"]) == key
    assert parse_version_key("v" + __version__) == key
