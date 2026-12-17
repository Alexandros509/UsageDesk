"""Wire desktop adapters to the usage application at startup."""

from .antigravity import AntigravitySession
from .applog import AppLog
from .credentials import CredentialVault
from .formatting import PROVIDER_NAMES
from .grok import GrokSession
from .grokbot import GrokBotSession
from .notifications import NotificationCoordinator
from .oauth import CONFIGS
from .providers import AccountSession
from .usage_service import UsageService


def create_usage_service(directory):
    sessions = {key: AccountSession(key, CredentialVault(directory)) for key in CONFIGS}
    sessions["grok"] = GrokSession(CredentialVault(directory))
    sessions["grokbot"] = GrokBotSession(CredentialVault(directory))
    sessions["antigravity"] = AntigravitySession(CredentialVault(directory), directory)

    def revision(key):
        if key == "grok":
            return sessions[key].auth_store.revision()
        if key == "grokbot":
            return sessions[key].revision()
        return None

    return UsageService(
        sessions,
        {key: sessions[key] for key in CONFIGS},
        NotificationCoordinator(directory),
        PROVIDER_NAMES,
        AppLog,
        connections={key: source for key, source in sessions.items() if key not in CONFIGS},
        revision=revision,
        uses_cursor=lambda: sessions["grokbot"].source == "cursor",
    )
