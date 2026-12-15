"""Bounded package smoke test; never opens a console or touches user settings."""

import os
import subprocess
import sys
import tomllib
from pathlib import Path
from uuid import uuid4

sys.stdout.reconfigure(encoding="utf-8")
os.environ["QT_QPA_PLATFORM"] = "offscreen"
name = sys.argv[1] if len(sys.argv) > 1 else "UsageDesk"
version = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
executable = Path("dist") / version / name / f"{name}.exe"
for mode in ("classic", "mini", "capsule", "tray", "taskbar", "orbit", "together"):
    data = Path(".test-data") / f"package-{mode}-{uuid4().hex}"
    data.mkdir(parents=True)
    (data / "display.ini").write_text(
        "[General]\nsurface_mode=classic\nenabled_modes=classic, mini, capsule, orbit, tray, taskbar\n"
        "taskbar_style=dock\ntaskbar_services=claude, codex\n" if mode == "together" else
        f"[General]\nsurface_mode={mode}\ntray_mode={'true' if mode == 'tray' else 'false'}\n"
        + ("taskbar_enabled=true\ntaskbar_style=dock\ntaskbar_services=claude, codex\n" if mode == "orbit" else "taskbar_services=claude, codex\n" if mode == "taskbar" else ""),
        encoding="utf-8",
    )
    process = subprocess.Popen(
        [str(executable.resolve()), "--data-dir", str(data.resolve()), "--smoke-ms", "800"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    try:
        output, _ = process.communicate(timeout=20)
        print(output.decode(errors="replace"))
        print(f"{name} / {mode}: exit {process.returncode}")
        if process.returncode != 0 or (data / "instance.lock").exists():
            print("Application startup or lock cleanup was not confirmed.")
            raise SystemExit(process.returncode or 1)
    except subprocess.TimeoutExpired:
        process.kill()  # Only the test process created above, never a registered program.
        output, _ = process.communicate()
        print(output.decode(errors="replace"))
        print(f"{name} / {mode}: timeout")
        raise SystemExit(1) from None
