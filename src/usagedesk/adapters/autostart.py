import sys
from pathlib import Path

from ..applog import AppLog

RUN_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_REG_NAME = "UsageDesk"


class WindowsRunBackend:
    """Thin wrapper over HKCU Run registry key; injectable for unit tests."""

    def get(self) -> str | None:
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_REG_PATH, 0, winreg.KEY_READ) as key:
                value, _ = winreg.QueryValueEx(key, RUN_REG_NAME)
                return str(value) if value else None
        except FileNotFoundError:
            # Missing entry is normal 'disabled' state — never treat as an error.
            return None

    def set(self, command: str) -> None:
        import winreg

        with winreg.CreateKeyEx(
            winreg.HKEY_CURRENT_USER, RUN_REG_PATH, 0, winreg.KEY_SET_VALUE
        ) as key:
            winreg.SetValueEx(key, RUN_REG_NAME, 0, winreg.REG_SZ, command)

    def delete(self) -> None:
        import winreg

        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, RUN_REG_PATH, 0, winreg.KEY_SET_VALUE
            ) as key:
                winreg.DeleteValue(key, RUN_REG_NAME)
        except FileNotFoundError:
            pass


class LaunchAtLoginManager:
    def __init__(self, backend=None) -> None:
        self.backend = backend or WindowsRunBackend()

    @staticmethod
    def build_command(directory: Path | None = None) -> str:
        if getattr(sys, "frozen", False):
            base = f'"{sys.executable}"'
        else:
            pythonw = Path(sys.executable).with_name("pythonw.exe")
            exe = str(pythonw) if pythonw.exists() else sys.executable
            base = f'"{exe}" -m usagedesk.app'
        if directory is not None:
            return f'{base} --data-dir "{directory}"'
        return base

    def is_enabled(self) -> bool:
        try:
            return bool(self.backend.get())
        except OSError:
            return False

    def set_enabled(self, enabled: bool, directory: Path | None = None) -> None:
        if enabled:
            self.backend.set(self.build_command(directory))
            AppLog.event("Settings", "Enabled launch at login")
        else:
            self.backend.delete()
            AppLog.event("Settings", "Disabled launch at login")
