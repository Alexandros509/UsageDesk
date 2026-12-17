from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from .domain import QuotaLimit
from .rules.reading import CodexCreditsInfo, ExtraUsageInfo, Snapshot

# --- Debug Simulator (active only when --debug-ui is passed) ---


@dataclass
class DebugSimulationConfig:
    enabled: bool = False
    claude_5h: float = 42.0
    claude_7d: float = 68.0
    claude_opus: float = 35.0
    claude_sonnet: float = 55.0
    claude_extra_enabled: bool = True
    claude_extra_used: float = 12.50
    claude_extra_limit: float = 50.00
    codex_5h: float = 30.0
    codex_7d: float = 52.0
    codex_credits: float = 2500.0
    grok_7d: float = 44.0
    grokbot_7d: float = 38.0
    antigravity_5h: float = 25.0
    antigravity_7d: float = 60.0
    simulate_update: bool = False
    simulate_codex_announcement: bool = False


def build_debug_snapshots(config: DebugSimulationConfig, now: datetime | None = None) -> dict[str, Snapshot]:
    from decimal import Decimal

    ts = now or datetime.now(UTC)
    claude_limits = [
        QuotaLimit("five_hour", "5시간", config.claude_5h, ts + timedelta(hours=2, minutes=15), 18000),
        QuotaLimit("seven_day", "7일", config.claude_7d, ts + timedelta(days=3, hours=4), 604800),
        QuotaLimit("seven_day_opus", "Opus · 7일", config.claude_opus, ts + timedelta(days=3, hours=4), 604800),
        QuotaLimit("seven_day_sonnet", "Sonnet · 7일", config.claude_sonnet, ts + timedelta(days=3, hours=4), 604800),
    ]
    claude_extra = None
    claude_notes: list[str] = []
    if config.claude_extra_enabled and config.claude_extra_limit > 0:
        pct = min(100.0, (config.claude_extra_used / config.claude_extra_limit) * 100.0)
        claude_extra = ExtraUsageInfo(
            enabled=True,
            used=config.claude_extra_used,
            limit=config.claude_extra_limit,
            currency="USD",
            utilization=pct,
        )
        claude_limits.append(QuotaLimit("extra", "추가 사용량", pct, detail=claude_extra.formatted_amount))
        claude_notes.append(f"추가 사용량: {claude_extra.formatted_amount}")
    claude_snap = Snapshot(
        fetched_at=ts,
        limits=claude_limits,
        notes=claude_notes,
        extra_usage_enabled=bool(claude_extra and claude_extra.enabled),
        extra_usage=claude_extra,
    )

    credits = CodexCreditsInfo(
        has_credits=True,
        balance=Decimal(str(round(config.codex_credits, 1))),
    )
    codex_snap = Snapshot(
        fetched_at=ts,
        limits=[
            QuotaLimit("five_hour", "5시간", config.codex_5h, ts + timedelta(hours=3, minutes=10), 18000),
            QuotaLimit("seven_day", "7일", config.codex_7d, ts + timedelta(days=4, hours=6), 604800),
        ],
        notes=[f"남은 크레딧: {credits.balance}"],
        codex_credits=credits,
    )
    grok_snap = Snapshot(
        fetched_at=ts,
        limits=[
            QuotaLimit("account", "통합 주간 한도", config.grok_7d, ts + timedelta(days=2, hours=5), 604800),
        ],
    )
    grokbot_snap = Snapshot(
        fetched_at=ts,
        limits=[
            QuotaLimit("weekly", "주간 한도", config.grokbot_7d, ts + timedelta(days=5, hours=2), 604800),
        ],
    )
    agy_snap = Snapshot(
        fetched_at=ts,
        limits=[
            QuotaLimit("agy/gemini-5h", "Gemini · 5h", config.antigravity_5h, ts + timedelta(hours=4), 18000),
            QuotaLimit("agy/gemini-7d", "Gemini · 7d", config.antigravity_7d, ts + timedelta(days=4), 604800),
        ],
        quota_groups={"agy/gemini-5h": "gemini", "agy/gemini-7d": "gemini"},
    )
    return {
        "claude": claude_snap,
        "codex": codex_snap,
        "grok": grok_snap,
        "grokbot": grokbot_snap,
        "antigravity": agy_snap,
    }
