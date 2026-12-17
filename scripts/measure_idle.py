"""Measure a packaged Windows build with a fresh, disconnected profile."""

import argparse
import json
import statistics
import subprocess
import tempfile
import time
from pathlib import Path

import win32api
import win32gui
import win32process


def measure(exe, seconds, modes):
    with tempfile.TemporaryDirectory() as temp:
        Path(temp, "display.ini").write_text(
            "[General]\nsurface_mode=classic\nenabled_modes=" + modes +
            "\ntaskbar_style=dock\ntaskbar_services=claude, codex\n"
        )
        start = time.monotonic()
        with subprocess.Popen([str(exe), "--data-dir", temp, "--smoke-ms", str((seconds+4)*1000)]) as proc:
            handle = win32api.OpenProcess(0x410, False, proc.pid)
            try:
                def cpu():
                    t = win32process.GetProcessTimes(handle)
                    return (int(t["KernelTime"]) + int(t["UserTime"])) / 1e7

                windows = []

                def visit(hwnd, _):
                    if win32process.GetWindowThreadProcessId(hwnd)[1] == proc.pid and win32gui.IsWindowVisible(hwnd):
                        windows.append(hwnd)

                while not windows and time.monotonic()-start < 3:
                    win32gui.EnumWindows(visit, None)
                    if not windows:
                        time.sleep(.02)
                if not windows:
                    raise RuntimeError("No visible surface")
                first = time.monotonic()-start
                time.sleep(0.5)
                samples = []
                t0, c0 = time.monotonic(), cpu()
                for _ in range(seconds):
                    time.sleep(1)
                    samples.append(win32process.GetProcessMemoryInfo(handle)["WorkingSetSize"])
                data = dict(first_window_ms=round(first*1000), median_working_MiB=round(statistics.median(samples)/2**20, 2),
                            cpu_one_core_percent=round(100*(cpu()-c0)/(time.monotonic()-t0), 3))
                if proc.wait(timeout=10):
                    raise RuntimeError("Abnormal shutdown")
                return data
            finally:
                handle.Close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("exe", type=Path)
    parser.add_argument("--seconds", type=int, default=20)
    parser.add_argument("--modes", default="classic, mini, capsule, orbit, tray, taskbar")
    args = parser.parse_args()
    print(json.dumps(measure(args.exe.resolve(strict=True), args.seconds, args.modes)))
