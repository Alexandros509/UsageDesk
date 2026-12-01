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
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from uuid import uuid4

import httpx

from .accounts import (
    AccountRecord,
    parse_vault_payload,
    resolve_token_rotation_index,
    serialize_vault_payload,
)
from .applog import AppLog
from .domain import QuotaLimit, retry_after_seconds
from .i18n import tr
from .oauth import CONFIGS, ProviderConfig, ProviderError, Transaction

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
_FIVE_HOUR_SECONDS = 18_000
_SEVEN_DAY_SECONDS = 604_800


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


def format_currency_amount(used: float | None, limit: float | None, currency: str = "USD") -> str:
    symbols = {"USD": "$", "EUR": "€", "GBP": "£", "JPY": "¥", "KRW": "₩"}
    symbol = symbols.get(currency.upper(), f"{currency.upper()} ")
    if used is None and limit is None:
        return ""
    if used is not None and limit is not None:
        return f"{symbol}{used:.2f} / {symbol}{limit:.2f}"
    if used is not None:
        return f"{symbol}{used:.2f}"
    return f"{symbol}{limit:.2f}"


def format_codex_balance(balance: Decimal | float | None, unlimited: bool = False) -> str | None:
    """Compact credit balance text suitable for badges without fabricating fake percentages."""
    if unlimited:
        return "∞"
    if balance is None:
        return None
    val = float(balance)
    if not math.isfinite(val):
        return None
    if val <= 0:
        return "0"
    if val < 1:
        return "<1"
    if val < 1000:
        return str(int(val))
    if val < 10_000:
        tenths = math.floor(val / 100.0) / 10.0
        return f"{tenths:.1f}k"
    return f"{int(math.floor(val / 1000.0))}k"


@dataclass(frozen=True)
class ExtraUsageInfo:
    enabled: bool
    used: float | None = None
    limit: float | None = None
    currency: str = "USD"
    out_of_credits: bool = False
    utilization: float | None = None

    @property
    def percentage(self) -> float | None:
        if self.utilization is not None:
            return self.utilization
        if self.used is not None and self.limit is not None and self.limit > 0:
            return max(0.0, (self.used / self.limit) * 100.0)
        return None

    @property
    def formatted_amount(self) -> str:
        return format_currency_amount(self.used, self.limit, self.currency)


@dataclass(frozen=True)
class CodexCreditsInfo:
    has_credits: bool = False
    unlimited: bool = False
    overage_limit_reached: bool = False
    spend_control_reached: bool = False
    balance: Decimal | None = None
    approx_local_messages: tuple[int, ...] = ()
    approx_cloud_messages: tuple[int, ...] = ()

    @property
    def enabled(self) -> bool:
        if (
            self.has_credits
            or self.unlimited
            or self.overage_limit_reached
            or self.spend_control_reached
        ):
            return True
        return self.balance is not None and self.balance > 0

    @property
    def is_exhausted(self) -> bool:
        if self.unlimited:
            return False
        if self.overage_limit_reached or self.spend_control_reached:
            return True
        if self.balance is None:
            return False
        return self.balance <= 0

    @property
    def notification_percentage(self) -> float | None:
        """Binary 0/100 signal for NotificationDecisionEngine (never displayed as a percentage)."""
        if self.is_exhausted:
            return 100.0
        return 0.0 if self.enabled else None

    @property
    def badge_text(self) -> str | None:
        return format_codex_balance(self.balance, unlimited=self.unlimited)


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


@dataclass
class Snapshot:
    fetched_at: datetime
    limits: list[QuotaLimit] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    aliases: dict[str, str] = field(default_factory=dict)
    extra_usage_enabled: bool = False
    quota_groups: dict[str, str] = field(default_factory=dict)
    extra_usage: ExtraUsageInfo | None = None
    codex_credits: CodexCreditsInfo | None = None


def _parse_extra_usage(extra: dict) -> ExtraUsageInfo:
    currency = str(extra.get("currency") or extra.get("spend_limit_currency") or "USD").upper()
    limit_cents = (
        extra.get("monthly_limit")
        if extra.get("monthly_limit") is not None
        else extra.get("monthly_credit_limit")
        if extra.get("monthly_credit_limit") is not None
        else extra.get("spend_limit_amount_cents")
    )
    used_cents = (
        extra.get("used_credits")
        if extra.get("used_credits") is not None
        else extra.get("balance_cents")
    )
    limit_val = (
        float(limit_cents) / 100.0
        if type(limit_cents) in (int, float) and math.isfinite(limit_cents) and limit_cents > 0
        else None
    )
    used_val = (
        float(used_cents) / 100.0
        if type(used_cents) in (int, float) and math.isfinite(used_cents) and used_cents >= 0
        else None
    )
    util = extra.get("utilization")
    util_val = (
        float(util)
        if type(util) in (int, float) and math.isfinite(util) and util >= 0
        else None
    )
    enabled = bool(extra.get("is_enabled")) or (limit_val is not None and limit_val > 0)
    return ExtraUsageInfo(
        enabled=enabled,
        used=used_val,
        limit=limit_val,
        currency=currency,
        out_of_credits=bool(extra.get("out_of_credits")),
        utilization=util_val,
    )


def _is_five_hour_codex_window(window_seconds: int | None) -> bool | None:
    if type(window_seconds) is not int or window_seconds <= 0:
        return None
    return abs(window_seconds - _FIVE_HOUR_SECONDS) < abs(window_seconds - _SEVEN_DAY_SECONDS)


def normalize_usage(provider: str, body: dict, now: datetime | None = None) -> Snapshot:
    snapshot = Snapshot(now or datetime.now(UTC))
    if not isinstance(body, dict):
        raise ProviderError("PARSE_ERROR")

    def append(key, label, value, reset=None, seconds=None, relative=None, detail=""):
        if value is None:
            return
        try:
            moment = None
            if reset is not None:
                if isinstance(reset, str):
                    moment = datetime.fromisoformat(reset.replace("Z", "+00:00"))
                elif type(reset) in (int, float) and math.isfinite(reset):
                    moment = datetime.fromtimestamp(reset, UTC)
                else:
                    raise ValueError
            elif relative is not None:
                if (
                    type(relative) not in (int, float)
                    or not math.isfinite(relative)
                    or relative < 0
                ):
                    raise ValueError
                moment = snapshot.fetched_at + timedelta(seconds=relative)
                label += tr(" · 초기화 시각 계산값")
            quota = QuotaLimit(key, str(label)[:100], value, moment, seconds, detail=detail)
            existing = next((q for q in snapshot.limits if q.key == key), None)
            if existing is None:
                snapshot.limits.append(quota)
            elif (existing.used_percent, existing.reset_at_utc) != (value, moment):
                snapshot.warnings.append(
                    tr("동일 한도의 응답 값이 달라 먼저 받은 유효한 요약 값을 표시합니다.")
                )
        except (ValueError, TypeError, OverflowError, OSError):
            snapshot.warnings.append(tr("일부 제한 항목의 형식이 올바르지 않습니다."))

    if provider == "claude":
        names = {
            "five_hour": tr("5시간"),
            "seven_day": tr("7일"),
            "seven_day_opus": tr("Opus · 7일"),
            "seven_day_sonnet": tr("Sonnet · 7일"),
            "seven_day_oauth_apps": tr("OAuth 앱 · 7일"),
        }
        for key, label in names.items():
            item = body.get(key)
            if item is not None and not isinstance(item, dict):
                snapshot.warnings.append(tr("일부 제한 항목의 형식이 올바르지 않습니다."))
            elif item:
                append(
                    key,
                    label,
                    item.get("utilization"),
                    item.get("resets_at"),
                    18000 if key == "five_hour" else 604800,
                )
        items = body.get("limits") or []
        if not isinstance(items, list):
            snapshot.warnings.append(tr("제한 목록 형식이 올바르지 않습니다."))
            items = []
        for i, item in enumerate(items[:100]):
            if not isinstance(item, dict):
                snapshot.warnings.append(tr("일부 제한 항목의 형식이 올바르지 않습니다."))
                continue
            scope = item.get("scope") or {}
            model = scope.get("model") if isinstance(scope, dict) else None
            model = model if isinstance(model, dict) else {}
            kind = str(item.get("kind") or "unknown")
            model_id = model.get("id")
            key = f"{kind}:{model_id}" if isinstance(model_id, str) and model_id else f"limit:{i}"
            canonical = {"session": "five_hour", "weekly_all": "seven_day"}.get(kind)
            # Only unscoped account-wide windows are aliases of the legacy fields.
            # Model/surface-specific quotas remain independent even if percentages match.
            if canonical and isinstance(scope, dict) and not any(scope.values()):
                snapshot.aliases[key] = canonical
                key = canonical
            elif isinstance(scope, dict) and scope.get("surface"):
                key += f":surface:{scope['surface']}"
            label = model.get("display_name") or {
                "session": tr("세션 제한"),
                "weekly_all": tr("전체 주간 제한"),
                "weekly_scoped": tr("모델별 주간 제한"),
            }.get(kind, tr("추가 제한"))
            if key in ("five_hour", "seven_day"):
                label = names[key]
            size = 18000 if kind == "session" else 604800 if kind.startswith("weekly_") else None
            append(key, label, item.get("percent"), item.get("resets_at"), size)
        extra = body.get("extra_usage")
        if isinstance(extra, dict):
            extra_info = _parse_extra_usage(extra)
            snapshot.extra_usage = extra_info
            if extra_info.enabled:
                snapshot.extra_usage_enabled = True
                amount_text = extra_info.formatted_amount
                append(
                    "extra",
                    tr("추가 사용량"),
                    extra_info.percentage,
                    detail=amount_text,
                )
                if amount_text:
                    snapshot.notes.append(tr("추가 사용량: {p0}", p0=amount_text))
                else:
                    snapshot.notes.append(tr("추가 사용량 활성 · 금액 정보 미제공"))
        if not snapshot.limits and not snapshot.notes and not snapshot.warnings:
            if body.get("member_dashboard_available") is False or (
                any(k in body for k in ("five_hour", "seven_day", "limits"))
                and all(body.get(k) in (None, []) for k in ("five_hour", "seven_day", "limits"))
            ):
                raise ProviderError("USAGE_DASHBOARD_UNAVAILABLE")
    else:
        rate = body.get("rate_limit") or {}
        if not isinstance(rate, dict):
            raise ProviderError("PARSE_ERROR")
        for raw_key, fallback in (
            ("primary_window", tr("주 제한")),
            ("secondary_window", tr("보조 제한")),
        ):
            item = rate.get(raw_key)
            if item is None:
                continue
            if not isinstance(item, dict):
                snapshot.warnings.append(tr("일부 제한 항목의 형식이 올바르지 않습니다."))
                continue
            size = item.get("limit_window_seconds")
            is_five = _is_five_hour_codex_window(size)
            if is_five is True:
                key = "five_hour"
                snapshot.aliases[raw_key] = key
            elif is_five is False:
                key = "seven_day"
                snapshot.aliases[raw_key] = key
            else:
                key = raw_key
            label = (
                {18000: tr("5시간"), 604800: tr("7일")}.get(
                    size, tr("{p0}초 제한", p0=size) if type(size) is int else fallback
                )
                if type(size) in (int, type(None))
                else fallback
            )
            append(
                key,
                label,
                item.get("used_percent"),
                item.get("reset_at"),
                size,
                item.get("reset_after_seconds"),
            )
        credits = body.get("credits")
        spend_control = body.get("spend_control")
        spend_reached = (
            bool(spend_control.get("reached")) if isinstance(spend_control, dict) else False
        )
        if isinstance(credits, dict):
            parsed_balance: Decimal | None = None
            if credits.get("balance") is not None:
                try:
                    balance = Decimal(str(credits["balance"]))
                    if not balance.is_finite() or balance < 0:
                        raise ValueError
                    parsed_balance = balance
                except (ValueError, InvalidOperation):
                    snapshot.warnings.append(tr("크레딧 형식이 올바르지 않습니다."))
            local_msgs = tuple(
                int(x) for x in (credits.get("approx_local_messages") or []) if type(x) is int
            )
            cloud_msgs = tuple(
                int(x) for x in (credits.get("approx_cloud_messages") or []) if type(x) is int
            )
            snapshot.codex_credits = CodexCreditsInfo(
                has_credits=bool(credits.get("has_credits")),
                unlimited=bool(credits.get("unlimited")),
                overage_limit_reached=bool(credits.get("overage_limit_reached")),
                spend_control_reached=spend_reached,
                balance=parsed_balance,
                approx_local_messages=local_msgs,
                approx_cloud_messages=cloud_msgs,
            )
            if credits.get("unlimited") is True:
                snapshot.notes.append(tr("크레딧: 무제한"))
            elif parsed_balance is not None:
                snapshot.notes.append(tr("남은 크레딧: {p0}", p0=parsed_balance))
    if not snapshot.limits and not snapshot.notes:
        raise ProviderError("PARSE_ERROR" if snapshot.warnings else "UNSUPPORTED")
    return snapshot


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
        self.key, self.vault = key, vault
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
        if not self.accounts:
            self.vault.delete(self.key)
            return
        # Keep flat v1 schema when there is a single default account without alias
        # so existing tools/tests inspecting vault.data[key] stay 100% compatible.
        if (
            len(self.accounts) == 1
            and self.accounts[0].id == "default"
            and not self.accounts[0].alias
        ):
            self.vault.save(self.key, dict(self.accounts[0].tokens))
            return
        payload = serialize_vault_payload(self.accounts, self.active_account_id)
        if payload is None:
            self.vault.delete(self.key)
        else:
            self.vault.save(self.key, payload)

    def reset(self, delete=False):
        with self.lock:
            self.cancel.set()
            self.cancel = threading.Event()
            self.epoch += 1
            self.tokens = None
            if delete:
                self.accounts = []
                self.active_account_id = None
                self.vault.delete(self.key)
            return self.epoch

    def commit(self, epoch, tokens: Tokens, *, account_id: str | None = None, alias: str = ""):
        with self.lock:
            if epoch != self.epoch or self.cancel.is_set():
                raise ProviderError("CANCELLED")
            token_dict = asdict(tokens)
            label = tokens.email or tokens.account_id or f"{self.key.title()} #{len(self.accounts) + 1}"
            target_id = account_id or self.active_account_id
            idx = (
                resolve_token_rotation_index(self.accounts, account_id=target_id)
                if target_id
                else None
            )
            if idx is not None:
                self.accounts[idx].tokens = token_dict
                if label and not self.accounts[idx].label:
                    self.accounts[idx].label = label
                if alias:
                    self.accounts[idx].alias = alias
            elif not self.accounts:
                rec_id = account_id or "default"
                self.accounts.append(
                    AccountRecord(
                        id=rec_id,
                        provider=self.key,
                        label=label,
                        alias=alias,
                        tokens=token_dict,
                    )
                )
                self.active_account_id = rec_id
            else:
                rec_id = account_id or uuid4().hex
                self.accounts.append(
                    AccountRecord(
                        id=rec_id,
                        provider=self.key,
                        label=label,
                        alias=alias,
                        tokens=token_dict,
                    )
                )
                self.active_account_id = rec_id
            self._persist_locked()
            self.tokens = tokens

    def add_account_tokens(self, epoch: int, tokens: Tokens, alias: str = "") -> AccountRecord:
        """Add a new distinct account (or replace matching email/account_id) and activate it."""
        with self.lock:
            if epoch != self.epoch or self.cancel.is_set():
                raise ProviderError("CANCELLED")
            token_dict = asdict(tokens)
            label = (
                tokens.email
                or tokens.account_id
                or f"{self.key.title()} #{len(self.accounts) + 1}"
            )
            existing = next(
                (
                    a
                    for a in self.accounts
                    if (tokens.account_id and a.tokens.get("account_id") == tokens.account_id)
                    or (tokens.email and a.tokens.get("email") == tokens.email)
                ),
                None,
            )
            if existing is not None:
                existing.tokens = token_dict
                existing.label = label
                if alias:
                    existing.alias = alias
                record = existing
            else:
                rec_id = "default" if not self.accounts and not alias else uuid4().hex
                record = AccountRecord(
                    id=rec_id,
                    provider=self.key,
                    label=label,
                    alias=alias,
                    tokens=token_dict,
                )
                self.accounts.append(record)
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
            data = self.vault.load(self.key)
            accounts, active_id = parse_vault_payload(self.key, data)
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
