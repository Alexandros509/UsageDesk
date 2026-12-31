"""Codex quotas through the official CLI's app-server (account/rateLimits/read).

Protocol reference: learn.chatgpt.com/docs/app-server. The CLI signs in and renews
its own login; no token or auth.json is read and no OpenAI address is called here.
"""

import ctypes
import os
import shutil
import subprocess
from hashlib import sha256
from pathlib import Path

from . import __version__
from .adapters.usage_payload import normalize_usage
from .cli_link import CliSession
from .cli_process import CliServer, first_valid, validate
from .ports import ProviderError

INSTALL_URL = 'https://learn.chatgpt.com/docs/codex/cli'


def desktop_roots():
    """WindowsApps cannot be enumerated by a normal user. Ask Windows for the registered app."""
    if os.name != 'nt':
        return
    family = 'OpenAI.Codex_2p2nqsd0c76g0'
    api = ctypes.windll.kernel32
    count, size = ctypes.c_uint(), ctypes.c_uint()
    args = family, ctypes.byref(count)
    if api.GetPackagesByPackageFamily(*args, None, ctypes.byref(size), None) != 122:
        return
    names = (ctypes.c_wchar_p * count.value)()
    buffer = ctypes.create_unicode_buffer(size.value)
    if api.GetPackagesByPackageFamily(*args, names, ctypes.byref(size), buffer):
        return
    for name in names:
        if name:
            path = ctypes.create_unicode_buffer(32768)
            length = ctypes.c_uint(len(path))
            if not api.GetPackagePathByFullName(name, ctypes.byref(length), path):
                yield Path(path.value) / 'app'


def validate_cli(value):
    if isinstance(value, str):
        value = value.strip().strip('"')
    path = validate(value, 'CODEX_NOT_FOUND', ('.exe', '.cmd'))
    if path.name.lower() not in ('codex.exe', 'codex.cmd'):
        raise ProviderError('CODEX_NOT_FOUND')
    # The desktop application's GUI and its CLI share the same filename.
    if path.suffix.lower() == '.exe' and (path.parent / 'resources' / 'app.asar').is_file():
        return validate(path.parent / 'resources' / 'codex.exe', 'CODEX_NOT_FOUND')
    return path


def candidates():
    yield os.environ.get('CODEX_BIN')
    yield shutil.which('codex.exe')
    yield shutil.which('codex.cmd')
    yield Path.home() / '.local' / 'bin' / 'codex.exe'
    yield Path.home() / '.codex' / 'bin' / 'codex.exe'
    if os.environ.get('APPDATA'):
        yield Path(os.environ['APPDATA']) / 'npm' / 'codex.cmd'
    if os.environ.get('LOCALAPPDATA'):
        yield Path(os.environ['LOCALAPPDATA']) / 'Programs' / 'Codex' / 'resources' / 'codex.exe'
    for root in desktop_roots():
        yield root / 'resources' / 'codex.exe'


def find_cli():
    return first_valid(candidates(), validate_cli)


def read_limits(executable, cancel, workspace, *, timeout=30, popen=subprocess.Popen):
    with CliServer([validate_cli(executable), 'app-server'], cancel, workspace,
                   'CODEX_COMMAND_FAILED', timeout=timeout, popen=popen) as server:
        server.ask(0, 'initialize', {'clientInfo': {
            'name': 'usagedesk', 'title': 'UsageDesk', 'version': __version__}})
        server.send({'method': 'initialized'})
        account = server.ask(1, 'account/read', {'refreshToken': False}).get('account')
        if account is None:
            raise ProviderError('AUTH_REQUIRED')
        result = server.ask(2, 'account/rateLimits/read')
        identifier = account.get('accountId') or account.get('email')
        if isinstance(identifier, str) and identifier.strip():
            result['_identity'] = sha256(identifier.strip().casefold().encode()).hexdigest()
        return result


def normalize_codex(result, now=None):
    limits = result.get('rateLimits')
    if not isinstance(limits, dict):
        raise ProviderError('PARSE_ERROR')

    def window(name):
        item = limits.get(name)
        if not isinstance(item, dict):
            return item
        minutes = item.get('windowDurationMins')
        return {'used_percent': item.get('usedPercent'), 'reset_at': item.get('resetsAt'),
                'limit_window_seconds': minutes * 60 if type(minutes) is int else None}

    credits = limits.get('credits')
    snapshot = normalize_usage('codex', {
        'rate_limit': {'primary_window': window('primary'), 'secondary_window': window('secondary')},
        'credits': {'has_credits': credits.get('hasCredits'), 'unlimited': credits.get('unlimited'),
                    'balance': credits.get('balance')} if isinstance(credits, dict) else None,
        'spend_control': {'reached': limits.get('spendControlReached')},
    }, now)
    snapshot.identity = result.get('_identity')
    return snapshot


class CodexSession(CliSession):
    key = 'codex'

    def __init__(self, vault, directory, runner=read_limits):
        super().__init__(vault, directory, runner)

    def validate(self, path):
        return validate_cli(path)

    def fetch(self, epoch):
        # Store updates move bundled executables into a new versioned folder.
        with self.lock:
            self.check(epoch)
            old = self.cli_path
            if (old and not old.is_file() and len(old.parts) >= 4
                    and old.parts[-4].startswith('OpenAI.Codex_')
                    and old.parts[-4].endswith('_2p2nqsd0c76g0')
                    and old.parts[-3:] == ('app', 'resources', 'codex.exe')):
                current = first_valid((p / 'resources' / 'codex.exe' for p in desktop_roots()), validate_cli)
                if current:
                    self.vault.save(self.key, {'cli_link': True, 'cli_path': str(current)})
                    self.cli_path = current
        return super().fetch(epoch)

    def normalize(self, body):
        return normalize_codex(body)
