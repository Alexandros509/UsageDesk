from datetime import UTC, datetime

import pytest

from usagedesk.adapters.usage_payload import normalize_usage
from usagedesk.ports import ProviderError


def test_claude_schema_variants_missing_and_partial_errors():
    snap = normalize_usage(
        "claude",
        {
            "five_hour": {"utilization": 0, "resets_at": None},
            "seven_day": None,
            "seven_day_opus": {"utilization": -2},
            "limits": [
                {
                    "kind": "weekly_scoped",
                    "percent": 125.5,
                    "scope": {"model": {"id": "example", "display_name": "Model"}},
                }
            ],
        },
    )
    assert [q.used_percent for q in snap.limits] == [0, 125.5]
    assert "seven_day" not in [q.key for q in snap.limits]
    assert snap.warnings


def test_codex_weekly_primary_relative_reset_and_credits():
    now = datetime(2026, 10, 6, tzinfo=UTC)
    snap = normalize_usage(
        "codex",
        {
            "rate_limit": {
                "primary_window": {
                    "used_percent": 0,
                    "limit_window_seconds": 604800,
                    "reset_after_seconds": 60,
                }
            },
            "credits": {"balance": 12.5},
        },
        now,
    )
    quota = snap.limits[0]
    assert quota.label.startswith("7일")
    assert quota.window_seconds == 604800
    assert (quota.reset_at_utc - now).total_seconds() == 60
    assert snap.notes == ["남은 크레딧: 12.5"]


def test_claude_legacy_and_modern_account_windows_are_not_double_counted():
    snapshot = normalize_usage("claude", {
        "five_hour": {"utilization": 0}, "seven_day": {"utilization": 100},
        "limits": [
            {"kind": "session", "percent": 0},
            {"kind": "weekly_all", "percent": 100, "scope": {"model": None, "surface": None}},
            {"kind": "session", "percent": 0},
        ],
    })
    assert [(q.key, q.used_percent) for q in snapshot.limits] == [("five_hour", 0), ("seven_day", 100)]
    assert snapshot.aliases == {"limit:0": "five_hour", "limit:1": "seven_day", "limit:2": "five_hour"}


def test_claude_identical_values_with_distinct_model_or_surface_are_preserved():
    snapshot = normalize_usage("claude", {
        "seven_day": {"utilization": 50},
        "limits": [
            {"kind": "weekly_scoped", "percent": 50,
             "scope": {"model": {"id": "sonnet", "display_name": "Sonnet"}}},
            {"kind": "weekly_all", "percent": 50, "scope": {"surface": "oauth_apps"}},
        ],
    })
    assert len(snapshot.limits) == 3
    assert len({q.key for q in snapshot.limits}) == 3


def test_claude_invalid_legacy_falls_back_to_valid_modern_window():
    snapshot = normalize_usage("claude", {
        "five_hour": {"utilization": -1},
        "limits": [{"kind": "session", "percent": 23}],
    })
    assert [(q.key, q.used_percent) for q in snapshot.limits] == [("five_hour", 23)]
    assert snapshot.warnings


def test_claude_conflicting_aliases_warn_instead_of_silently_overwriting():
    snapshot = normalize_usage("claude", {
        "five_hour": {"utilization": 10},
        "limits": [{"kind": "session", "percent": 12}],
    })
    assert len(snapshot.limits) == 1
    assert snapshot.limits[0].used_percent == 10
    assert any("동일 한도" in warning for warning in snapshot.warnings)


@pytest.mark.parametrize("provider", ["claude", "codex"])
def test_empty_response_does_not_fabricate_zero(provider):
    with pytest.raises(ProviderError, match="UNSUPPORTED"):
        normalize_usage(provider, {})


def test_unknown_window_not_labeled_five_hours():
    snap = normalize_usage("codex", {"rate_limit": {"primary_window": {"used_percent": 25}}})
    assert snap.limits[0].label == "주 제한"
    assert snap.limits[0].reset_at_utc is None
