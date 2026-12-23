"""Take back the Claude Code status line that UsageDesk beta.12 installed.

It received usage only while Claude Code ran in a terminal, so claude_cli.py replaced it.
"""

import json
import os
import re
import tempfile
from pathlib import Path

from .ports import ProviderError

COMMAND = re.compile(r'powershell -NoProfile -ExecutionPolicy Bypass -File "([^"]*/claude-statusline/bridge\.ps1)"')


def settings_path():
    folder = os.environ.get('CLAUDE_CONFIG_DIR')
    return (Path(folder) if folder else Path.home() / '.claude') / 'settings.json'


def write_text(path, text):
    temp = None
    try:
        fd, temp = tempfile.mkstemp(dir=path.parent, suffix='.tmp')
        with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as output:
            output.write(text)
        os.replace(temp, path)
    finally:
        if temp and os.path.exists(temp):
            os.unlink(temp)


def read_object(path, code, empty=True):
    try:
        text = path.read_text('utf-8-sig')
        value = json.loads(text) if text.strip() or not empty else {}
    except (OSError, ValueError):
        value = None
    if not isinstance(value, dict):
        raise ProviderError(code)
    return value


def undo_status_line(vault, directory):
    """Restore the original status line. Return whether beta.12 had connected Claude."""
    folder = directory / 'claude-statusline'
    try:
        saved = vault.load('claude') or {}
    except ProviderError:
        saved = {}  # Reconnecting must still work when the link record is unreadable.
    linked = saved.get('statusline_link') is True
    if saved.get('cli_link') is True or not (linked or folder.is_dir()):
        return False
    # Undo the change where it was made, even if CLAUDE_CONFIG_DIR differs today.
    settings = Path(saved.get('settings') or settings_path())
    value = read_object(settings, 'CLAUDE_SETTINGS_INVALID') if settings.exists() else {}
    line = value.get('statusLine')
    found = COMMAND.fullmatch(str(line.get('command'))) if isinstance(line, dict) else None
    script = folder / 'bridge.ps1'
    # A missing script means that this data folder was moved after connecting. Any other
    # status line stays, and so do the script and the original line it may still need.
    if not found or (Path(found[1]) != script.absolute() and Path(found[1]).exists()):
        return linked
    before = read_object(folder / 'previous.json', 'CLAUDE_BACKUP_INVALID', empty=False)
    if before:
        value['statusLine'] = before
    else:
        del value['statusLine']
    try:
        write_text(settings.resolve(), json.dumps(value, ensure_ascii=False, indent=2) + '\n')
        for name in ('usage.json', 'previous.json', 'bridge.ps1'):
            (folder / name).unlink(missing_ok=True)
        if not any(folder.iterdir()):
            folder.rmdir()
    except OSError:
        raise ProviderError('CLAUDE_SETTINGS_WRITE') from None
    return linked
