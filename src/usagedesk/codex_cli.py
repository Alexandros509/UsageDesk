"""Codex quotas through the official CLI's app-server (account/rateLimits/read).

Protocol reference: learn.chatgpt.com/docs/app-server. The CLI signs in and renews
its own login; no token or auth.json is read and no OpenAI address is called here.
"""

import os
import shutil
import subprocess

from . import __version__
from .adapters.usage_payload import normalize_usage
from .cli_link import CliSession
from .cli_process import CliServer, first_valid, validate
from .ports import ProviderError

INSTALL_URL = 'https://learn.chatgpt.com/docs/codex/cli'


def validate_cli(value):
    # npm installs a .cmd launcher instead of an .exe.
    return validate(value, 'CODEX_NOT_FOUND', ('.exe', '.cmd'))


def find_cli():
    return first_valid([os.environ.get('CODEX_BIN'), shutil.which('codex.exe'),
                        shutil.which('codex.cmd')], validate_cli)


def read_limits(executable, cancel, workspace, *, timeout=30, popen=subprocess.Popen):
    with CliServer([validate_cli(executable), 'app-server'], cancel, workspace,
                   'CODEX_COMMAND_FAILED', timeout=timeout, popen=popen) as server:
        server.ask(0, 'initialize', {'clientInfo': {
            'name': 'usagedesk', 'title': 'UsageDesk', 'version': __version__}})
        server.send({'method': 'initialized'})
        if server.ask(1, 'account/read', {'refreshToken': False}).get('account') is None:
            raise ProviderError('AUTH_REQUIRED')
        return server.ask(2, 'account/rateLimits/read')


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
