"""Build, sign and publish one UsageDesk release from the Windows signing account."""

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

from usagedesk.adapters.channels import read_index, verify_index
from usagedesk.rules.versioning import parse_version_key, select_release

ROOT = Path(__file__).resolve().parents[1]
REPO = "Alexandros509/UsageDesk"
API = f"repos/{REPO}/releases"


def output(*cmd):
    return subprocess.check_output(cmd, cwd=ROOT, encoding="utf-8").strip()


def run(*cmd):
    subprocess.run(cmd, cwd=ROOT, check=True)


def channel_payload(version, notes, releases):
    # Even a GitHub Latest beta must not replace the stable channel.
    rows = [*releases, {"tag_name": "v" + version, "body": notes}]
    result = {"product": "UsageDesk-windows-x64", "schema": 1}
    for channel in ("stable", "beta"):
        info = select_release(parse_version_key("0.0.0"), rows, include_prereleases=channel == "beta")
        result[channel] = {"version": info.version, "notes": info.notes} if info else None
    if result["beta"]["version"] != version:
        raise ValueError("Refusing to publish an older version as Latest")
    return json.dumps(result, ensure_ascii=False, separators=(",", ":"))


def assets(version, folder):
    prefix = f"UsageDesk-{version}"
    setup = f"{prefix}-Setup.exe"
    portable = f"{prefix}-windows-x64.zip"
    sources = f"{prefix}-sources.zip"
    names = [setup, setup + ".sha256", portable, sources, "SHA256SUMS.txt", "update.json", "update.json.sig", "channels.json"]
    hashes = {}
    for name in names:
        path = folder / name
        if not path.stat().st_size:
            raise ValueError(f"Empty asset: {name}")
        with path.open("rb") as stream:
            hashes[name] = hashlib.file_digest(stream, "sha256").hexdigest()
    for manifest, files in [("SHA256SUMS.txt", [portable, sources]), (setup + ".sha256", [setup])]:
        if (folder / manifest).read_text().splitlines() != [f"{hashes[f]}  {f}" for f in files]:
            raise ValueError(f"Checksum mismatch: {manifest}")
    if json.loads((folder / "update.json").read_bytes()) != {
        "product": "UsageDesk-windows-x64", "version": version,
        "size": (folder / portable).stat().st_size, "sha256": hashes[portable],
    }:
        raise ValueError("Update metadata does not match portable ZIP")
    envelope = json.loads((folder / "channels.json").read_bytes())
    if (not envelope["signature"] or envelope["payload"].encode() != (folder / "channels.payload").read_bytes()
            or json.loads(envelope["payload"])["beta"]["version"] != version):
        raise ValueError("Channel metadata mismatch")
    return hashes


def verify(release, tag, hashes, *, draft):
    uploaded = {a["name"]: a["digest"] for a in release["assets"] if a["state"] == "uploaded"}
    if (release["tag_name"] != tag or release["draft"] != draft or release["prerelease"]
            or uploaded != {name: "sha256:" + sha for name, sha in hashes.items()}):
        raise RuntimeError(f"Unexpected release state or assets for {tag}")


def publish(tag, commit, folder, notes, hashes):
    base = f"https://github.com/{REPO}/releases/download/{tag}/UsageDesk-{tag[1:]}"
    links = (f"**[Windows 설치형 / Installer]({base}-Setup.exe)** · "
             f"[SHA-256]({base}-Setup.exe.sha256) · [포터블 / Portable ZIP]({base}-windows-x64.zip)")
    release_notes = folder / "release-notes.md"
    if release_notes.resolve() == notes.resolve():
        raise ValueError("Use a notes file outside the generated release-notes.md path")
    release_notes.write_text(links + "\n\n" + notes.read_text("utf-8-sig"), encoding="utf-8")
    run("gh", "release", "create", tag, "--repo", REPO, "--target", commit,
        "--draft", "--prerelease=false", "--title", f"UsageDesk {tag[1:]}",
        "--notes-file", release_notes, *(folder / name for name in hashes))
    draft = json.loads(output("gh", "release", "view", tag, "--repo", REPO,
                              "--json", "databaseId,targetCommitish,isDraft"))
    if not draft["isDraft"] or draft["targetCommitish"] != commit:
        raise RuntimeError("Unexpected draft target")
    endpoint = f"{API}/{draft['databaseId']}"
    verify(json.loads(output("gh", "api", endpoint)), tag, hashes, draft=True)
    # GitHub Latest is independent of the app's SemVer channel filter.
    run("gh", "api", endpoint, "--method", "PATCH", "-F", "draft=false",
        "-F", "prerelease=false", "-f", "make_latest=true", "--silent")
    latest = json.loads(output("gh", "api", API + "/latest"))
    verify(latest, tag, hashes, draft=False)
    print(latest["html_url"])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--publish", action="store_true", help="Build and publish. Otherwise verify existing assets only.")
    parser.add_argument("--notes-file", type=Path)
    cached = ROOT / ".release-cache/tools/nsis-3.13/makensis.exe"
    parser.add_argument("--makensis", default=str(cached) if cached.exists() else "makensis")
    args = parser.parse_args()
    version = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"]["version"]
    if not re.fullmatch(r"\d+\.\d+\.\d+(?:-(?:alpha|beta|rc)\.\d+)?", version):
        parser.error("Invalid version")
    tag = "v" + version
    folder = ROOT / "dist" / version
    if not args.publish:
        print(tag, "verified", *assets(version, folder), sep="\n")
        return
    if not args.notes_file or not args.notes_file.read_text("utf-8-sig").strip():
        parser.error("--publish requires a nonempty --notes-file")
    commit = output("git", "rev-parse", "HEAD")
    if output("git", "status", "--porcelain") or output("gh", "api", f"repos/{REPO}/commits/main", "--jq", ".sha") != commit:
        raise RuntimeError("Publish a clean checkout of the pushed main commit")
    if output("git", "ls-remote", f"https://github.com/{REPO}.git", f"refs/tags/{tag}") or tag in output(
        "gh", "release", "list", "--repo", REPO, "--limit", "100", "--json", "tagName", "--jq", ".[].tagName"
    ).splitlines():
        raise RuntimeError(f"Release or tag already exists: {tag}")
    run(args.makensis, "/VERSION")
    for script in ("scripts/test.ps1", "build.ps1", "scripts/test_updater.ps1"):
        run("pwsh", "-NoProfile", "-File", script)
    run(sys.executable, "scripts/package_release.py")
    run(sys.executable, "scripts/build_installer.py", "--makensis", args.makensis)
    if output("git", "status", "--porcelain") or output("git", "rev-parse", "HEAD") != commit:
        raise RuntimeError("Checkout changed during build")
    pages = json.loads(output("gh", "api", API + "?per_page=100", "--paginate", "--slurp"))
    releases = [row for page in pages for row in page if not row["draft"]]
    payload = channel_payload(version, args.notes_file.read_text("utf-8-sig"), releases)
    (folder / "channels.payload").write_bytes(payload.encode())
    run("pwsh", "-NoProfile", "-File", "scripts/sign_update.ps1")
    with tempfile.TemporaryDirectory() as tmp:
        helper = folder / "UsageDesk" / "UsageDeskUpdater.exe"
        read_index(folder / "channels.json", Path(tmp), lambda stage: verify_index(stage, helper))
    publish(tag, commit, folder, args.notes_file.resolve(), assets(version, folder))


if __name__ == "__main__":
    main()
