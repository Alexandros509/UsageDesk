"""Network and response adapters derived from the pinned reference protocol.

Cloudflare classification, dead-grant checks, Extra Usage / Codex credits models,
multi-account rotation, and cached-token fallback adapted from Usage4Claude (MIT);
see licenses/Usage4Claude-MIT.txt.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation

from ..domain import QuotaLimit
from ..messages import tr
from ..ports import ProviderError
from ..rules.reading import CodexCreditsInfo, ExtraUsageInfo, Snapshot

_FIVE_HOUR_SECONDS = 18_000
_SEVEN_DAY_SECONDS = 604_800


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
            model_id = model.get("id") or model.get("display_name")
            key = f"{kind}:{model_id}" if isinstance(model_id, str) and model_id else f"limit:{i}"
            canonical = {"session": "five_hour", "weekly_all": "seven_day"}.get(kind)
            # Only unscoped account-wide windows are aliases of the legacy fields.
            # Model/surface-specific quotas remain independent even if percentages match.
            if canonical and isinstance(scope, dict) and not any(scope.values()):
                snapshot.aliases[key] = canonical
                key = canonical
            surface = scope.get("surface") if isinstance(scope, dict) else None
            surface = surface.get("display_name") if isinstance(surface, dict) else surface
            if surface:
                key += f":surface:{surface}"
            label = model.get("display_name") or surface or {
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
