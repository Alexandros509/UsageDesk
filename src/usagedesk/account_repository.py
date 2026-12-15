"""Translate account collections to the existing single- and multi-account vault formats."""

from .accounts import AccountRecord, parse_vault_payload, serialize_vault_payload
from .ports import CredentialStore


class AccountRepository:
    def __init__(self, key: str, store: CredentialStore):
        self.key = key
        self.store = store

    def load(self) -> tuple[list[AccountRecord], str | None]:
        return parse_vault_payload(self.key, self.store.load(self.key))

    def save(self, records: list[AccountRecord], active: str | None):
        if len(records) == 1 and records[0].id == "default" and not records[0].alias:
            payload = dict(records[0].tokens)
        else:
            payload = serialize_vault_payload(records, active)
        if payload is None:
            self.store.delete(self.key)
        else:
            self.store.save(self.key, payload)
