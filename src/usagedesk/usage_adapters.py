"""Wire desktop adapters to the usage application at startup."""

import json

from .antigravity import AntigravitySession
from .applog import AppLog
from .claude_statusline import ClaudeSession
from .codex_cli import CodexSession
from .credentials import CredentialVault
from .formatting import PROVIDER_NAMES
from .notifications import NotificationCoordinator
from .ports import ProviderError
from .usage_service import UsageService

NOTICE_FILE = 'removed-logins.json'


def remove_old_logins(directory, vault):
    """Up to beta.11 the app stored sign-ins of its own. Delete them and remember to say so."""
    notice = directory / NOTICE_FILE
    try:
        removed = json.loads(notice.read_text('utf-8'))
    except (OSError, ValueError):
        removed = []
    links = {'claude': 'statusline_link', 'codex': 'cli_link'}
    for key in ('claude', 'codex', 'grok', 'grokbot'):
        try:
            if not vault.exists(key):
                continue
            # The Grok files have no use any more, so even an unreadable one goes.
            if key in links and vault.load(key).get(links[key]) is True:
                continue
            vault.delete(key)
        except ProviderError:
            AppLog.error('Auth', f'Could not remove the old {key} sign-in')
            continue
        AppLog.event('Auth', f'Removed the old {key} sign-in')
        if key not in removed:
            removed.append(key)
            try:
                notice.write_text(json.dumps(removed), 'utf-8')
            except OSError:
                AppLog.error('Auth', 'Could not save the sign-in removal notice')
    return removed


def dismiss_notice(directory):
    (directory / NOTICE_FILE).unlink(missing_ok=True)


def create_usage_service(directory):
    vault = CredentialVault(directory)
    removed = remove_old_logins(directory, vault)
    sessions = {
        'claude': ClaudeSession(vault, directory),
        'codex': CodexSession(vault, directory),
        'antigravity': AntigravitySession(vault, directory),
    }
    service = UsageService(
        sessions,
        NotificationCoordinator(directory),
        PROVIDER_NAMES,
        AppLog,
        revision=lambda key: sessions['claude'].revision() if key == 'claude' else None,
    )
    service.removed_logins = removed
    return service
