"""Codex quotas through the official CLI's app-server (account/rateLimits/read).

Protocol reference: learn.chatgpt.com/docs/app-server. The CLI signs in and renews
its own login; no token or auth.json is read and no OpenAI address is called here.
"""

import json
import os
import queue
import shutil
import subprocess
import threading
import time
from pathlib import Path

from . import __version__
from .adapters.usage_payload import normalize_usage
from .cli_link import CliSession
from .ports import ProviderError

INSTALL_URL = 'https://learn.chatgpt.com/docs/codex/cli'
OUTPUT_LIMIT = 1024 * 1024


def find_cli():
    # npm installs a .cmd launcher instead of an .exe.
    candidates = [os.environ.get('CODEX_BIN', ''), shutil.which('codex.exe') or '',
                  shutil.which('codex.cmd') or '']
    for value in candidates:
        try:
            return validate_cli(value)
        except ProviderError:
            continue
    return None


def validate_cli(value):
    if not isinstance(value, (str, Path)) or not str(value):
        raise ProviderError('CODEX_NOT_FOUND')
    path = Path(value)
    if not path.is_absolute() or path.suffix.casefold() not in ('.exe', '.cmd') or not path.is_file():
        raise ProviderError('CODEX_NOT_FOUND')
    return path


def stop(process):
    """End only the app-server started here, including the child of a .cmd launcher."""
    try:
        process.stdin.close()  # The server exits by itself when its input closes.
    except OSError:
        pass
    try:
        process.wait(timeout=2)
    except subprocess.TimeoutExpired:
        subprocess.run(['taskkill', '/T', '/F', '/PID', str(process.pid)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0), check=False)
        process.kill()
        process.wait(timeout=3)


def read_limits(executable, cancel, workspace, *, timeout=30, popen=subprocess.Popen):
    """Ask one short-lived app-server. Replies stay in memory and are never logged."""
    executable = validate_cli(executable)
    if cancel.is_set():
        raise ProviderError('CANCELLED')
    workspace.mkdir(parents=True, exist_ok=True)
    try:
        process = popen([str(executable), 'app-server'], cwd=str(workspace),
                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except OSError:
        raise ProviderError('CODEX_COMMAND_FAILED') from None
    lines = queue.Queue()

    def read():
        total = 0
        try:
            while line := process.stdout.readline(OUTPUT_LIMIT):
                total += len(line)
                if total > OUTPUT_LIMIT:
                    break
                lines.put(line)
        except (OSError, ValueError):
            pass
        lines.put(None)

    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    deadline = time.monotonic() + timeout

    def send(message):
        try:
            process.stdin.write(json.dumps(message).encode() + b'\n')
            process.stdin.flush()
        except OSError:
            raise ProviderError('CODEX_COMMAND_FAILED') from None

    def ask(number, method, params=None):
        send({'id': number, 'method': method, 'params': params})
        while True:
            if cancel.is_set():
                raise ProviderError('CANCELLED')
            if time.monotonic() >= deadline:
                raise ProviderError('TIMEOUT')
            try:
                line = lines.get(timeout=.05)
            except queue.Empty:
                continue
            if line is None:
                raise ProviderError('CODEX_COMMAND_FAILED')
            try:
                reply = json.loads(line)
            except ValueError:
                raise ProviderError('PARSE_ERROR') from None
            if not isinstance(reply, dict) or reply.get('id') != number or 'method' in reply:
                continue  # Notifications and server requests are not answers.
            if 'error' in reply:
                raise ProviderError('CODEX_COMMAND_FAILED')
            result = reply.get('result')
            if not isinstance(result, dict):
                raise ProviderError('PARSE_ERROR')
            return result

    try:
        ask(0, 'initialize', {'clientInfo': {
            'name': 'usagedesk', 'title': 'UsageDesk', 'version': __version__}})
        send({'method': 'initialized'})
        if ask(1, 'account/read', {'refreshToken': False}).get('account') is None:
            raise ProviderError('AUTH_REQUIRED')
        return ask(2, 'account/rateLimits/read')
    finally:
        stop(process)
        reader.join(1)
        if not reader.is_alive():
            process.stdout.close()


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
    return normalize_usage('codex', {
        'rate_limit': {'primary_window': window('primary'), 'secondary_window': window('secondary')},
        'credits': {'has_credits': credits.get('hasCredits'), 'unlimited': credits.get('unlimited'),
                    'balance': credits.get('balance')} if isinstance(credits, dict) else None,
        'spend_control': {'reached': limits.get('spendControlReached')},
    }, now)


class CodexSession(CliSession):
    key = 'codex'

    def __init__(self, vault, directory, runner=read_limits):
        super().__init__(vault, directory, runner)

    def validate(self, path):
        return validate_cli(path)

    def normalize(self, body):
        return normalize_codex(body)
