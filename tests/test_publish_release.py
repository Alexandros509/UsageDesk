"""Exercise release publication without a network, signing key or GitHub writes."""

import hashlib
import json
from pathlib import Path

import pytest

from usagedesk.rules.versioning import parse_version_key, select_release


@pytest.fixture
def publisher(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import publish_release

    return publish_release


@pytest.fixture
def bundle(tmp_path):
    prefix = "UsageDesk-0.2.0-beta.7"
    for suffix, data in (("-Setup.exe", b"setup"), ("-windows-x64.zip", b"portable"), ("-sources.zip", b"src")):
        (tmp_path / (prefix + suffix)).write_bytes(data)

    def line(suffix):
        name = prefix + suffix
        return f"{hashlib.sha256((tmp_path / name).read_bytes()).hexdigest()}  {name}\n"

    (tmp_path / (prefix + "-Setup.exe.sha256")).write_text(line("-Setup.exe"))
    (tmp_path / "SHA256SUMS.txt").write_text(line("-windows-x64.zip") + line("-sources.zip"))
    (tmp_path / "update.json").write_text(json.dumps({
        "product": "UsageDesk-windows-x64", "version": "0.2.0-beta.7",
        "size": 8, "sha256": hashlib.sha256(b"portable").hexdigest(),
    }))
    (tmp_path / "update.json.sig").write_bytes(b"test-signature")
    payload = json.dumps({"beta": {"version": "0.2.0-beta.7"}})
    (tmp_path / "channels.payload").write_bytes(payload.encode())
    (tmp_path / "channels.json").write_text(json.dumps({"payload": payload, "signature": "test"}))
    return tmp_path


@pytest.mark.parametrize("name", ["UsageDesk-0.2.0-beta.7-Setup.exe", "UsageDesk-0.2.0-beta.7-windows-x64.zip"])
def test_corrupt_package_blocks_publication(publisher, bundle, name):
    (bundle / name).write_bytes(b"changed")
    with pytest.raises(ValueError, match="Checksum"):
        publisher.assets("0.2.0-beta.7", bundle)


@pytest.mark.parametrize("damaged", [True, False])
def test_latest_beta_requires_complete_draft(publisher, bundle, monkeypatch, damaged):
    tag = "v0.2.0-beta.7"
    hashes = publisher.assets(tag[1:], bundle)
    assert len(hashes) == 8
    assets = [{"name": k, "state": "uploaded", "digest": "sha256:" + v} for k, v in hashes.items()]
    if damaged:
        assets.pop(0)
    calls = []
    monkeypatch.setattr(publisher, "run", lambda *args: calls.append(args))

    def output(*cmd):
        if "view" in cmd:
            return json.dumps({"isDraft": True, "targetCommitish": "commit", "databaseId": 1})
        return json.dumps({"assets": assets, "tag_name": tag, "prerelease": False,
                           "draft": not cmd[-1].endswith("/latest"), "html_url": "test"})

    monkeypatch.setattr(publisher, "output", output)
    notes = bundle / "notes.md"
    notes.write_text("Changes", encoding="utf-8")
    args = tag, "commit", bundle, notes, hashes
    if damaged:
        with pytest.raises(RuntimeError, match="assets"):
            publisher.publish(*args)
        assert len(calls) == 1
        return
    publisher.publish(*args)
    create, publish = calls
    assert "--draft" in create and "--prerelease=false" in create
    assert all(bundle / name in create for name in hashes)
    body = (bundle / "release-notes.md").read_text("utf-8")
    assert body.endswith("Changes")
    assert all(f"/download/{tag}/{name}" in body for name in list(hashes)[:3])
    assert {"draft=false", "prerelease=false", "make_latest=true"} <= set(publish)
    data = [{"tag_name": tag, "prerelease": False}]
    current = parse_version_key("0.2.0-beta.6")
    assert select_release(current, data, include_prereleases=False) is None
    assert select_release(current, data, include_prereleases=True).version == tag[1:]


def test_channels_keep_previous_stable_and_exclude_drafts(publisher):
    releases = [{"tag_name": "v0.1.1"}, {"tag_name": "v0.1.2", "prerelease": True},
                {"tag_name": "v9.0.0", "draft": True}]
    index = json.loads(publisher.channel_payload("0.2.0-beta.11", "preview", releases))
    assert index["stable"]["version"] == "0.1.1"
    assert index["beta"] == {"version": "0.2.0-beta.11", "notes": "preview"}
    first = json.loads(publisher.channel_payload("0.2.0-beta.11", "preview", []))
    assert first["stable"] is None
    final = json.loads(publisher.channel_payload("0.2.0", "final", releases))
    assert final["stable"] == final["beta"]
    with pytest.raises(ValueError):
        publisher.channel_payload("0.1.0", "older", releases)
