"""Multi-account store and race-safe token-rotation resolver.

Adapted from Usage4Claude AccountStore and AccountTokenRotation (MIT);
see licenses/Usage4Claude-MIT.txt.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import uuid4


@dataclass
class AccountRecord:
    id: str
    provider: str
    label: str
    tokens: dict
    alias: str = ""
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    @property
    def display_name(self) -> str:
        return self.alias.strip() or self.label or self.id[:8]

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "provider": self.provider,
            "label": self.label,
            "alias": self.alias,
            "created_at": self.created_at,
            "tokens": dict(self.tokens),
        }

    @classmethod
    def from_dict(cls, data: dict, fallback_provider: str = "") -> AccountRecord:
        return cls(
            id=str(data.get("id") or uuid4().hex),
            provider=str(data.get("provider") or fallback_provider),
            label=str(data.get("label") or ""),
            alias=str(data.get("alias") or ""),
            created_at=str(data.get("created_at") or datetime.now(UTC).isoformat()),
            tokens=dict(data.get("tokens") or {}),
        )


def resolve_token_rotation_index(
    accounts: list[AccountRecord],
    *,
    account_id: str | None = None,
    replacing_refresh_token: str = "",
    new_refresh_token: str = "",
) -> int | None:
    """Locate the exact account owning a rotated token without touching other accounts.

    Never falls back to 'currently active account': if the user switched accounts
    while an async refresh was in flight, writing to the active account would corrupt
    both accounts' single-use refresh tokens.
    """
    if account_id:
        for index, record in enumerate(accounts):
            if record.id == account_id:
                return index
        return None
    if not replacing_refresh_token:
        return None
    for index, record in enumerate(accounts):
        if record.tokens.get("refresh_token") == replacing_refresh_token:
            return index
    if new_refresh_token:
        for index, record in enumerate(accounts):
            if record.tokens.get("refresh_token") == new_refresh_token:
                return index
    return None


def parse_vault_payload(provider: str, raw: dict | None) -> tuple[list[AccountRecord], str | None]:
    """Decode either a v2 multi-account payload or a legacy v1 single-token dict."""
    if not raw or not isinstance(raw, dict):
        return [], None
    if raw.get("version") == 2 and isinstance(raw.get("accounts"), list):
        accounts = [
            AccountRecord.from_dict(item, fallback_provider=provider)
            for item in raw["accounts"]
            if isinstance(item, dict) and isinstance(item.get("tokens"), dict)
        ]
        active_id = raw.get("active_id")
        if not any(acc.id == active_id for acc in accounts):
            active_id = accounts[0].id if accounts else None
        return accounts, active_id
    # Legacy single-account dict: wrap without losing credentials.
    if raw.get("access_token"):
        label = str(raw.get("account_id") or "")
        record = AccountRecord(
            id="default",
            provider=provider,
            label=label or f"{provider.title()} #1",
            tokens=dict(raw),
        )
        return [record], record.id
    return [], None


def serialize_vault_payload(
    accounts: list[AccountRecord],
    active_id: str | None,
) -> dict | None:
    """Serialize multi-account state cleanly for DPAPI storage."""
    if not accounts:
        return None
    resolved_active = active_id if any(a.id == active_id for a in accounts) else accounts[0].id
    return {
        "version": 2,
        "active_id": resolved_active,
        "accounts": [acc.to_dict() for acc in accounts],
    }
