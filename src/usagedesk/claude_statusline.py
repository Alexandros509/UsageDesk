"""Claude quotas from the data Claude Code itself passes to a status line command.

Reference: code.claude.com/docs/en/statusline (rate_limits). Nothing signs in to
Claude, reads its credentials or calls an Anthropic address. Numbers change only
while Claude Code is in use, on Pro, Max and Ultra plans.
"""

import json
import os
import re
import tempfile
import threading
from datetime import UTC, datetime
from pathlib import Path

from .adapters.usage_payload import normalize_usage
from .ports import ProviderError

GUIDE_URL = 'https://code.claude.com/docs/en/statusline'
WINDOWS = ('five_hour', 'seven_day')
BRIDGE = re.compile(r'"([^"]*/claude-statusline)/bridge\.ps1"')


def settings_path():
    folder = os.environ.get('CLAUDE_CONFIG_DIR')
    return (Path(folder) if folder else Path.home() / '.claude') / 'settings.json'


def write_text(path, text):
    temp = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, temp = tempfile.mkstemp(dir=path.parent, suffix='.tmp')
        with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as output:
            output.write(text)
        os.replace(temp, path)
    finally:
        if temp and os.path.exists(temp):
            os.unlink(temp)


def normalize_claude(body, now=None):
    now = now or datetime.now(UTC)
    try:
        received = datetime.fromtimestamp(body['received_at'], UTC)
        windows = {}
        for key in WINDOWS:
            item = body.get(key)
            if item is None:
                continue
            reset = item['resets_at']
            # After the reset the last number no longer describes the current window.
            if reset > now.timestamp():
                windows[key] = {'utilization': item['used_percentage'], 'resets_at': reset}
    except (KeyError, TypeError, ValueError, OverflowError, OSError):
        raise ProviderError('PARSE_ERROR') from None
    if not windows:
        raise ProviderError('USAGE_UNAVAILABLE')
    return normalize_usage('claude', windows, received)


class ClaudeSession:
    def __init__(self, vault, directory, settings=None):
        self.vault = vault
        self.folder = directory / 'claude-statusline'
        self.settings = settings or settings_path()
        self.script = self.folder / 'bridge.ps1'
        self.usage = self.folder / 'usage.json'
        self.previous = self.folder / 'previous.json'
        # Forward slashes work in both shells Claude Code uses on Windows.
        self.command = ('powershell -NoProfile -ExecutionPolicy Bypass -File '
                        f'"{self.script.absolute().as_posix()}"')
        self.tokens = None  # Link preference only, never a credential.
        self.epoch = 0
        self.lock = threading.RLock()

    def check(self, epoch):
        if epoch != self.epoch:
            raise ProviderError('CANCELLED')

    def read_settings(self):
        try:
            text = self.settings.read_text('utf-8-sig')
        except FileNotFoundError:
            return {}
        except (OSError, ValueError):
            raise ProviderError('CLAUDE_SETTINGS_INVALID') from None
        try:
            value = json.loads(text) if text.strip() else {}
        except ValueError:
            value = None
        if not isinstance(value, dict):
            raise ProviderError('CLAUDE_SETTINGS_INVALID')
        return value

    def write_settings(self, value):
        try:
            write_text(self.settings.resolve(), json.dumps(value, ensure_ascii=False, indent=2) + '\n')
        except OSError:
            raise ProviderError('CLAUDE_SETTINGS_WRITE') from None

    def linked(self, settings):
        """Also true for another tool's command that runs our script."""
        line = settings.get('statusLine')
        return isinstance(line, dict) and self.script.absolute().as_posix() in str(line.get('command'))

    def install_script(self):
        source = Path(__file__).parent / 'assets' / 'claude-statusline.ps1'
        write_text(self.script, source.read_text('ascii'))

    def saved_line(self, folder):
        """The status line to run and restore. {} means that there was none."""
        try:
            value = json.loads((folder / 'previous.json').read_text('utf-8'))
        except (OSError, ValueError):
            value = None
        if not isinstance(value, dict):
            raise ProviderError('CLAUDE_BACKUP_INVALID')
        return value

    def original(self, line):
        """Never return a UsageDesk script, or two data folders would call each other forever."""
        found = BRIDGE.search(line['command']) if (
            isinstance(line, dict) and isinstance(line.get('command'), str)) else None
        if not found:
            return line or {}
        try:
            return self.saved_line(Path(found[1]))
        except ProviderError:
            return self.saved_line(self.folder)  # This data folder was moved.

    def install(self):
        settings = self.read_settings()
        before = (self.saved_line(self.folder) if self.linked(settings)
                  else self.original(settings.get('statusLine')))
        try:
            self.install_script()
            write_text(self.previous, json.dumps(before, ensure_ascii=False))
        except OSError:
            raise ProviderError('CLAUDE_SETTINGS_WRITE') from None
        if not self.linked(settings):
            settings['statusLine'] = {**(before if isinstance(before, dict) else {}),
                                      'type': 'command', 'command': self.command}
            self.write_settings(settings)

    def uninstall(self):
        settings = self.read_settings()
        done = [self.usage]
        # A status line somebody set after connecting stays. It may call our script,
        # so the script and the original line stay with it.
        if self.linked(settings) and settings['statusLine']['command'] == self.command:
            before = self.saved_line(self.folder)
            if before:
                settings['statusLine'] = before
            else:
                del settings['statusLine']
            self.write_settings(settings)
            done += [self.previous, self.script]
        try:
            for path in done:
                path.unlink(missing_ok=True)
        except OSError:
            raise ProviderError('CLAUDE_SETTINGS_WRITE') from None

    def revision(self):
        def stamp(path):
            try:
                return path.stat().st_mtime_ns
            except OSError:
                return None
        return stamp(self.usage), stamp(self.settings)

    def reset(self, delete=False):
        with self.lock:
            self.epoch += 1
            self.tokens = None
            if delete:
                self.uninstall()
                self.vault.delete('claude')
            return self.epoch

    def restore(self, epoch):
        with self.lock:
            self.check(epoch)
            saved = self.vault.load('claude')
            if not saved or saved.get('statusline_link') is not True:
                return False
            # Undo the change where it was made, even if CLAUDE_CONFIG_DIR differs today.
            self.settings = Path(saved.get('settings') or self.settings)
            try:
                self.install_script()  # An update may ship a newer script.
            except OSError:
                raise ProviderError('CLAUDE_SETTINGS_WRITE') from None
            self.tokens = True
            return True

    def connect(self, epoch):
        with self.lock:
            self.check(epoch)
            self.install()
            self.vault.save('claude', {'statusline_link': True, 'settings': str(self.settings)})
            self.tokens = True
        return self.fetch(epoch)

    def fetch(self, epoch):
        with self.lock:
            self.check(epoch)
            if self.tokens is None:
                raise ProviderError('AUTH_REQUIRED')
            if not self.linked(self.read_settings()):
                raise ProviderError('CLAUDE_LINK_REPLACED')
            try:
                body = json.loads(self.usage.read_text('utf-8'))
            except FileNotFoundError:
                raise ProviderError('USAGE_UNAVAILABLE') from None
            except (OSError, ValueError):
                raise ProviderError('PARSE_ERROR') from None
            return normalize_claude(body)
