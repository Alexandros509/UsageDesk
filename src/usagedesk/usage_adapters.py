"""Wire desktop adapters to the usage application at startup."""

import json

from .antigravity import AntigravitySession
from .applog import AppLog
from .claude_cli import ClaudeSession
from .codex_cli import CodexSession
from .credentials import CredentialVault
from .formatting import PROVIDER_NAMES
from .grok_cli import GrokSession
from .notifications import NotificationCoordinator
from .ports import ProviderError
from .usage_service import UsageService

NOTICE_FILE = 'removed-logins.json'


def is_link(saved):
    # The Grok link of beta.11 has no path, because that version read the CLI's token file.
    return (saved.get('cli_link') is True and 'cli_path' in saved) or saved.get('statusline_link') is True


def remove_old_logins(directory, vault):
    """Up to beta.11 the app stored sign-ins of its own. Delete them and remember to say so."""
    notice = directory / NOTICE_FILE
    try:
        removed = json.loads(notice.read_text('utf-8'))
    except (OSError, ValueError):
        removed = []
    for key in ('claude', 'codex', 'grok', 'grokbot'):
        try:
            if not vault.exists(key):
                continue
            # Grok Bot has no use any more, so even an unreadable file goes.
            if key != 'grokbot' and is_link(vault.load(key)):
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
        'grok': GrokSession(vault, directory),
    }
    service = UsageService(
        sessions,
        NotificationCoordinator(directory),
        PROVIDER_NAMES,
        AppLog,
    )
    service.removed_logins = removed
    return service
