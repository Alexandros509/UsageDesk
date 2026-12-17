"""Network and response adapters derived from the pinned reference protocol.

Cloudflare classification, dead-grant checks, Extra Usage / Codex credits models,
multi-account rotation, and cached-token fallback adapted from Usage4Claude (MIT);
see licenses/Usage4Claude-MIT.txt.
"""

from __future__ import annotations

import base64
import json
import math
import threading
import time
from dataclasses import asdict, dataclass
from datetime import UTC, datetime

import httpx

from .account_repository import AccountRepository
from .accounts import (
    AccountRecord,
    resolve_token_rotation_index,
    upsert_account,
)
from .adapters.usage_payload import normalize_usage
from .applog import AppLog
from .domain import retry_after_seconds
from .oauth import CONFIGS, ProviderConfig, ProviderError, Transaction
from .rules.reading import (
    CodexCreditsInfo,
    ExtraUsageInfo,
    Snapshot,
    format_codex_balance,
    format_currency_amount,
)

__all__ = [
    "AccountSession",
    "CodexCreditsInfo",
    "ExtraUsageInfo",
    "Provider",
    "Snapshot",
    "Tokens",
    "Transport",
    "format_codex_balance",
    "format_currency_amount",
    "is_dead_oauth_grant",
    "looks_like_cloudflare_challenge",
    "normalize_usage",
]

_DEAD_GRANT_CODES = frozenset({
    "invalid_grant",
    "refresh_token_invalidated",
    "refresh_token_expired",
    "refresh_token_reused",
})
_TRANSIENT_REFRESH_ERRORS = frozenset({
    "OFFLINE",
    "TIMEOUT",
    "SERVER_ERROR",
    "RATE_LIMITED",
    "CLOUDFLARE_BLOCKED",
})
def is_dead_oauth_grant(
    status_code: int,
    body_text: str,
    body_dict: dict | None = None,
) -> bool:
    """Determine whether an OAuth token failure means the refresh grant is permanently dead."""
    if status_code == 401:
        return True
    if body_dict is not None:
        code = body_dict.get("error")
        if isinstance(code, dict):
            code = code.get("code") or code.get("type")
        if isinstance(code, str) and code in _DEAD_GRANT_CODES:
            return True
    if status_code == 400 and "invalid_grant" in body_text:
        return True
    if "refresh token has already been used" in body_text.lower():
        return True
    return False


def looks_like_cloudflare_challenge(
    body_text: str,
    status_code: int | None = None,
    headers: dict[str, str] | None = None,
) -> bool:
    """Detect Cloudflare interstitial / challenge HTML pages (transient, not auth failure)."""
    if headers:
        lowered = {k.lower(): v for k, v in headers.items()}
        if "cf-mitigated" in lowered:
            return True
    if not body_text:
        return False
    is_html = "<!doctype html>" in body_text.lower() or "<html" in body_text.lower()
    if not is_html:
        return False
    lower = body_text.lower()
    has_marker = (
        "cloudflare" in lower
        or "cf-mitigated" in lower
        or "just a moment" in lower
        or "attention required" in lower
    )
    if status_code is not None:
        return status_code == 403 or has_marker
    return has_marker


@dataclass(repr=False)
class Tokens:
    access_token: str
    refresh_token: str = ""
    expires_at: float | None = None
    account_id: str = ""
    email: str = ""

    @classmethod
    def parse(cls, body: dict, previous: Tokens | None = None) -> Tokens:
        def secret(value):
            if (
                not isinstance(value, str)
                or len(value) > 16384
                or any(ord(c) < 33 or ord(c) > 126 for c in value)
            ):
                raise ProviderError("PARSE_ERROR")
            return value

        access = secret(body.get("access_token", ""))
        if not access:
            raise ProviderError("PARSE_ERROR")
        refresh = secret(body.get("refresh_token") or (previous.refresh_token if previous else ""))
        expiry = body.get("expires_at")
        if expiry is None and type(body.get("expires_in")) in (int, float):
            expiry = time.time() + body["expires_in"]
        claims = {}
        try:
            part = access.split(".")[1]
            decoded = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
            if isinstance(decoded, dict):
                claims = decoded
        except (ValueError, IndexError, UnicodeError):
            pass
        # JWT claims are hints from the received token, never an authentication proof.
        expiry = expiry if expiry is not None else claims.get("exp")
        if type(expiry) not in (int, float) or not math.isfinite(expiry):
            expiry = None
        auth = claims.get("https://api.openai.com/auth", {})
        profile = claims.get("https://api.openai.com/profile", {})
        account = auth.get("chatgpt_account_id", "") if isinstance(auth, dict) else ""
        account = body.get("account_id") or account or (previous.account_id if previous else "")
        if (
            not isinstance(account, str)
            or len(account) > 256
            or any(ord(c) < 33 or ord(c) > 126 for c in account)
        ):
            account = ""
        email = (
            body.get("email")
            or (profile.get("email") if isinstance(profile, dict) else "")
            or claims.get("email")
            or (previous.email if previous else "")
        )
        if not isinstance(email, str) or len(email) > 256 or any(ord(c) < 32 for c in email):
            email = ""
        return cls(access, refresh, expiry, account, email)


class Transport:
    def __init__(self, client_factory=httpx.Client):
        self.client_factory = client_factory

    def request(self, method, url, *, cancel=None, **kwargs):
        started = time.monotonic()
        cancel = cancel or threading.Event()
        try:
            with self.client_factory(
                timeout=httpx.Timeout(15, connect=5),
                follow_redirects=False,
                trust_env=False,
                headers={"User-Agent": "UsageDesk/0.1", "Accept": "application/json"},
            ) as client:
                if cancel.is_set():
                    raise ProviderError("CANCELLED")
                with client.stream(method, url, **kwargs) as response:
                    received_at = datetime.now(UTC)
                    status = response.status_code
                    headers = dict(response.headers)
                    retry = retry_after_seconds(response.headers.get("Retry-After"), received_at)
                    if status == 429:
                        AppLog.warning("API", f"HTTP 429 from {url}; Retry-After={retry}")
                        raise ProviderError("RATE_LIMITED", retry)
                    if status == 401:
                        raise ProviderError("AUTH_REQUIRED")
                    if status == 403:
                        sample = bytearray()
                        for chunk in response.iter_bytes():
                            if cancel.is_set():
                                raise ProviderError("CANCELLED")
                            sample.extend(chunk)
                            if len(sample) >= 65536:
                                break
                        sample_text = sample.decode("utf-8", errors="replace")
                        if looks_like_cloudflare_challenge(sample_text, 403, headers):
                            AppLog.warning("API", f"Cloudflare challenge (HTTP 403) from {url}")
                            raise ProviderError("CLOUDFLARE_BLOCKED")
                        try:
                            err_body = json.loads(sample_text)
                            err_obj = err_body.get("error") if isinstance(err_body, dict) else None
                            if isinstance(err_obj, dict) and err_obj.get("type") in {
                                "permission_error",
                                "authentication_error",
                            }:
                                raise ProviderError("AUTH_REQUIRED")
                        except ValueError:
                            pass
                        raise ProviderError("BLOCKED")
                    if status >= 500:
                        raise ProviderError("SERVER_ERROR")
                    if 300 <= status < 400:
                        raise ProviderError("BLOCKED")  # Never forward credentials to redirects.
                    data = bytearray()
                    for chunk in response.iter_bytes():
                        if cancel.is_set():
                            raise ProviderError("CANCELLED")
                        if time.monotonic() - started > 25:
                            raise ProviderError("TIMEOUT")
                        data.extend(chunk)
                        if len(data) > 1024 * 1024:
                            raise ProviderError("PARSE_ERROR")
                    if cancel.is_set():
                        raise ProviderError("CANCELLED")
                    if time.monotonic() - started > 25:
                        raise ProviderError("TIMEOUT")
                    raw_text = data.decode("utf-8", errors="replace")
                    if looks_like_cloudflare_challenge(raw_text, status, headers):
                        raise ProviderError("CLOUDFLARE_BLOCKED")
                    try:
                        body = json.loads(data)
                    except (ValueError, UnicodeError):
                        raise ProviderError(
                            "PARSE_ERROR" if status < 400 else "AUTH_REQUIRED"
                        ) from None
                    if not isinstance(body, dict):
                        raise ProviderError("PARSE_ERROR")
                    if status >= 400:
                        raise ProviderError(
                            "AUTH_REQUIRED"
                            if is_dead_oauth_grant(status, raw_text, body)
                            else "REQUEST_REJECTED"
                        )
                    return body
        except httpx.TimeoutException:
            raise ProviderError("TIMEOUT") from None
        except httpx.HTTPError:
            raise ProviderError("OFFLINE") from None


class Provider:
    def __init__(self, config: ProviderConfig, transport=None):
        self.config = config
        self.transport = transport or Transport()

    def exchange(self, tx: Transaction, code: str, cancel=None) -> Tokens:
        payload = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": tx.redirect_uri,
            "client_id": self.config.client_id,
            "code_verifier": tx.verifier,
        }
        if self.config.key == "claude":
            payload["state"] = tx.state
        body = self.transport.request(
            "POST",
            self.config.token_url,
            cancel=cancel,
            **{("json" if self.config.key == "claude" else "data"): payload},
        )
        return Tokens.parse(body)

    def refresh(self, tokens: Tokens, cancel=None) -> Tokens:
        if not tokens.refresh_token:
            raise ProviderError("AUTH_REQUIRED")
        body = self.transport.request(
            "POST",
            self.config.token_url,
            cancel=cancel,
            json={
                "grant_type": "refresh_token",
                "client_id": self.config.client_id,
                "refresh_token": tokens.refresh_token,
            },
        )
        return Tokens.parse(body, tokens)

    def usage(self, tokens: Tokens, cancel=None) -> Snapshot:
        headers = {"Authorization": f"Bearer {tokens.access_token}"}
        if self.config.key == "claude":
            headers["anthropic-beta"] = "oauth-2025-04-20"
        elif tokens.account_id:
            headers["ChatGPT-Account-Id"] = tokens.account_id
        body = self.transport.request("GET", self.config.usage_url, headers=headers, cancel=cancel)
        return normalize_usage(self.config.key, body)


class AccountSession:
    """Multi-account aware worker per provider with single-flight refresh & rotation safety."""

    def __init__(self, key, vault, provider=None):
        self.key = key
        self.repository = AccountRepository(key, vault)
        self.provider = provider or Provider(CONFIGS[key])
        self.tokens: Tokens | None = None
        self.accounts: list[AccountRecord] = []
        self.active_account_id: str | None = None
        self.epoch = 0
        self.lock = threading.RLock()
        self._refresh_lock = threading.Lock()
        self.cancel = threading.Event()

    def active_account(self) -> AccountRecord | None:
        with self.lock:
            if not self.accounts:
                return None
            return next(
                (a for a in self.accounts if a.id == self.active_account_id),
                self.accounts[0],
            )

    def list_accounts(self) -> list[AccountRecord]:
        with self.lock:
            return list(self.accounts)

    def _persist_locked(self) -> None:
        self.repository.save(self.accounts, self.active_account_id)

    def reset(self, delete=False):
        with self.lock:
            self.cancel.set()
            self.cancel = threading.Event()
            self.epoch += 1
            self.tokens = None
            if delete:
                self.accounts = []
                self.active_account_id = None
                self._persist_locked()
            return self.epoch

    def commit(self, epoch, tokens: Tokens, *, account_id: str | None = None, alias: str = ""):
        with self.lock:
            if epoch != self.epoch or self.cancel.is_set():
                raise ProviderError("CANCELLED")
            record = upsert_account(
                self.accounts, self.key, asdict(tokens), alias, adding=False,
                target_id=account_id or self.active_account_id, account_id=account_id,
            )
            self.active_account_id = record.id
            self._persist_locked()
            self.tokens = tokens

    def add_account_tokens(self, epoch: int, tokens: Tokens, alias: str = "") -> AccountRecord:
        """Add a new distinct account (or replace matching email/account_id) and activate it."""
        with self.lock:
            if epoch != self.epoch or self.cancel.is_set():
                raise ProviderError("CANCELLED")
            record = upsert_account(
                self.accounts, self.key, asdict(tokens), alias, adding=True,
            )
            self.active_account_id = record.id
            self._persist_locked()
            self.tokens = tokens
            AppLog.event("Auth", f"Added/updated {self.key} account ({record.display_name})")
            return record

    def switch_account(self, account_id: str) -> bool:
        with self.lock:
            target = next((a for a in self.accounts if a.id == account_id), None)
            if target is None or target.id == self.active_account_id:
                return False
            self.cancel.set()
            self.cancel = threading.Event()
            self.epoch += 1
            self.active_account_id = target.id
            self.tokens = Tokens.parse(target.tokens)
            self._persist_locked()
            AppLog.event("Auth", f"Switched active {self.key} account to {target.display_name}")
            return True

    def rename_account(self, account_id: str, alias: str) -> bool:
        with self.lock:
            target = next((a for a in self.accounts if a.id == account_id), None)
            if target is None:
                return False
            target.alias = alias.strip()[:60]
            self._persist_locked()
            AppLog.event("Settings", f"Renamed {self.key} account to {target.display_name}")
            return True

    def remove_account(self, account_id: str) -> bool:
        with self.lock:
            idx = next((i for i, a in enumerate(self.accounts) if a.id == account_id), None)
            if idx is None:
                return False
            removed = self.accounts.pop(idx)
            was_active = removed.id == self.active_account_id
            if was_active:
                self.cancel.set()
                self.cancel = threading.Event()
                self.epoch += 1
                if self.accounts:
                    self.active_account_id = self.accounts[0].id
                    self.tokens = Tokens.parse(self.accounts[0].tokens)
                else:
                    self.active_account_id = None
                    self.tokens = None
            self._persist_locked()
            AppLog.event("Auth", f"Removed {self.key} account ({removed.display_name})")
            return True

    def _commit_rotated(
        self,
        epoch: int,
        old_refresh_token: str,
        account_id: str | None,
        new_tokens: Tokens,
    ) -> None:
        """Write rotated tokens back to the exact owning account (never a switched account)."""
        with self.lock:
            if epoch != self.epoch or self.cancel.is_set():
                raise ProviderError("CANCELLED")
            idx = resolve_token_rotation_index(
                self.accounts,
                account_id=account_id,
                replacing_refresh_token=old_refresh_token,
                new_refresh_token=new_tokens.refresh_token,
            )
            if idx is None:
                if not self.accounts:
                    raise ProviderError("CANCELLED")
                AppLog.warning(
                    "Auth",
                    f"Dropping rotated {self.key} token write-back: owning account no longer exists",
                )
                return
            self.accounts[idx].tokens = asdict(new_tokens)
            self._persist_locked()
            if self.accounts[idx].id == self.active_account_id:
                self.tokens = new_tokens

    def restore(self, epoch):
        with self.lock:
            if epoch != self.epoch:
                raise ProviderError("CANCELLED")
            accounts, active_id = self.repository.load()
            self.accounts = accounts
            self.active_account_id = active_id
            active = self.active_account()
            self.tokens = Tokens.parse(active.tokens) if active else None
            return self.tokens is not None

    def login(self, epoch, tx, code, *, add_mode: bool = False, alias: str = ""):
        cancel = self.cancel
        tokens = self.provider.exchange(tx, code, cancel)
        if add_mode:
            self.add_account_tokens(epoch, tokens, alias=alias)
        else:
            self.commit(epoch, tokens, alias=alias)
        return self.fetch(epoch)

    def fetch(self, epoch):
        with self.lock:
            if epoch != self.epoch or self.tokens is None:
                raise ProviderError("CANCELLED")
            tokens = self.tokens
            cancel = self.cancel
            account_id = self.active_account_id
        refreshed = False
        now = time.time()
        if tokens.expires_at is not None and tokens.expires_at <= now + 30:
            with self._refresh_lock:
                # Re-check in case another call already renewed this account's token.
                with self.lock:
                    if epoch != self.epoch or self.tokens is None:
                        raise ProviderError("CANCELLED")
                    tokens = self.tokens
                if tokens.expires_at is not None and tokens.expires_at <= time.time() + 30:
                    try:
                        fresh = self.provider.refresh(tokens, cancel)
                        self._commit_rotated(epoch, tokens.refresh_token, account_id, fresh)
                        tokens = fresh
                        refreshed = True
                    except ProviderError as exc:
                        # Transient refresh failure fallback: if the cached access_token has not
                        # actually expired yet, reuse it for this round instead of failing.
                        if (
                            exc.code in _TRANSIENT_REFRESH_ERRORS
                            and tokens.expires_at is not None
                            and tokens.expires_at > time.time()
                        ):
                            AppLog.warning(
                                "Auth",
                                f"{self.key} proactive refresh failed ({exc.code}); "
                                "falling back to unexpired cached access token",
                            )
                        else:
                            raise
        try:
            return self.provider.usage(tokens, cancel)
        except ProviderError as exc:
            if exc.code != "AUTH_REQUIRED" or refreshed:
                raise
            with self._refresh_lock:
                fresh = self.provider.refresh(tokens, cancel)
                self._commit_rotated(epoch, tokens.refresh_token, account_id, fresh)
            return self.provider.usage(fresh, cancel)

    def token_timing_description(self) -> str:
        """Credential-free token expiry metadata for diagnostics."""
        with self.lock:
            tokens = self.tokens
        if tokens is None:
            return "No token loaded for this account."
        if tokens.expires_at is None:
            return "Access token expiry unknown (no exp claim)."
        remaining = int(tokens.expires_at - time.time())
        iso = datetime.fromtimestamp(tokens.expires_at, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        if remaining > 0:
            return f"Access token expires at {iso} ({remaining}s remaining)."
        return f"Access token expired at {iso} ({abs(remaining)}s ago)."
