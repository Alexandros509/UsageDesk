"""Wrap the exact checksummed portable release in a per-user NSIS installer."""

import argparse
import hashlib
import re
import subprocess
import tempfile
import tomllib
import zipfile
from pathlib import Path, PureWindowsPath

ROOT = Path(__file__).resolve().parents[1]


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def prepare(archive, work):
    checksums = (archive.parent / "SHA256SUMS.txt").read_text().splitlines()
    if f"{digest(archive)}  {archive.name}" not in checksums:
        raise ValueError("Portable ZIP checksum mismatch")
    with zipfile.ZipFile(archive) as bundle:
        files = []
        for member in bundle.namelist():
            path = PureWindowsPath(member)
            if (path.parts[:1] != ("UsageDesk",) or ".." in path.parts
                    or any(c in member for c in '$":*\r\n?\\')):
                raise ValueError(member)
            if not member.endswith("/"):
                files.append(path.relative_to("UsageDesk"))
        if not {PureWindowsPath(n) for n in ("UsageDesk.exe", "UsageDeskUpdater.exe")} <= set(files):
            raise ValueError("Missing executable")
        bundle.extractall(work)
    # Leave unknown user files intact, including in the updater's rollback copy.
    dirs = sorted({p for f in files for p in f.parents}, key=lambda p: -len(p.parts))
    lines = [f'Delete "$R0\\{p}"' for p in files]
    lines.extend(f'RMDir "$R0\\{p}"' for p in dirs if p.parts)
    (work / "remove.nsh").write_text("\n".join(lines), encoding="utf-8-sig")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", default=tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"])
    parser.add_argument("--makensis", default="makensis")
    args = parser.parse_args()
    version = args.version
    match = re.fullmatch(r"(\d+\.\d+\.\d+)(?:-(?:alpha|beta|rc)\.(\d+))?", version)
    if not match:
        parser.error("Expected x.y.z or x.y.z-beta.N")
    folder = ROOT / "dist" / version
    setup = folder / f"UsageDesk-{version}-Setup.exe"
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        prepare(folder / f"UsageDesk-{version}-windows-x64.zip", Path(tmp))
        subprocess.run([
            args.makensis, "/V2", "/INPUTCHARSET", "UTF8", f"/DVERSION={version}",
            f"/DNUMERIC={match[1]}.{match[2] or 0}", f"/DWORK={tmp}", f"/DOUTPUT={setup}",
            str(ROOT / "packaging/UsageDesk.nsi"),
        ], check=True)
    checksum = f"{digest(setup)}  {setup.name}\n"
    setup.with_suffix(".exe.sha256").write_text(checksum, encoding="ascii")
    print(checksum)


if __name__ == "__main__":
    main()
