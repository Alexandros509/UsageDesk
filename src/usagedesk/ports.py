"""Contracts used by the application, independent of provider and desktop SDKs."""

from typing import Protocol

from .accounts import AccountRecord
from .domain import QuotaLimit


class ProviderError(Exception):
    """Only fixed, non-sensitive error codes may cross the worker/UI boundary."""

    def __init__(self, code: str, retry_after: float | None = None):
        super().__init__(code)
        self.code = code
        self.retry_after = retry_after


class Reading(Protocol):
    limits: list[QuotaLimit]


class UsageSource(Protocol):
    epoch: int
    tokens: object | None

    def restore(self, epoch: int) -> bool: ...
    def fetch(self, epoch: int) -> Reading: ...
    def reset(self, delete: bool = False) -> int: ...


class LinkedSource(UsageSource, Protocol):
    def connect(self, epoch: int, *args) -> Reading: ...


class AccountSource(UsageSource, Protocol):
    def login(self, epoch: int, tx, code: str, *, add_mode: bool = False) -> Reading: ...
    def active_account(self) -> AccountRecord | None: ...
    def list_accounts(self) -> list[AccountRecord]: ...
    def switch_account(self, account_id: str) -> bool: ...
    def remove_account(self, account_id: str) -> bool: ...
    def rename_account(self, account_id: str, alias: str) -> bool: ...


class CredentialStore(Protocol):
    def load(self, provider: str) -> dict | None: ...
    def save(self, provider: str, data: dict) -> None: ...
    def delete(self, provider: str) -> None: ...


class UsageNotifications(Protocol):
    def check_snapshot(
        self, provider: str, name: str, account: str, current: Reading, previous: Reading | None, /
    ) -> list[tuple[str, str]]: ...
    def reset_account_states(self, provider: str, account_id: str, /) -> None: ...


class EventLog(Protocol):
    def event(self, category: str, message: str) -> None: ...
    def warning(self, category: str, message: str) -> None: ...
    def error(self, category: str, message: str) -> None: ...


class Cadence(Protocol):
    refresh_mode: str
    fixed_interval: int
