"""Network and response adapters derived from the pinned reference protocol.

Cloudflare classification, dead-grant checks, Extra Usage / Codex credits models,
multi-account rotation, and cached-token fallback adapted from Usage4Claude (MIT);
see licenses/Usage4Claude-MIT.txt.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal

from ..domain import QuotaLimit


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
    identity: str | None = field(default=None, repr=False)
