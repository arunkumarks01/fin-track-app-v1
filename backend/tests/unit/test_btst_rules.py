"""BTST direction rules: pure assessment, no DB — mutually exclusive, fail-closed on gaps."""

from __future__ import annotations

from datetime import date
from typing import Any, cast

from app.core.config import Settings
from app.scoring.btst import (
    _DIRECTIONS,
    _comparison,
    _conviction_score,
    _gap_scenarios,
    _rank_change,
    assess_btst_direction,
)


def bullish_values() -> dict[str, int]:
    # The real indicator engine always reports both opening-range bounds together.
    return {
        "close_paisa": 10100,
        "vwap_paisa": 10000,
        "opening_range_high_paisa": 10050,
        "opening_range_low_paisa": 9900,
        "ema_20_paisa": 10080,
        "ema_50_paisa": 10000,
    }


def bearish_values() -> dict[str, int]:
    return {
        "close_paisa": 9900,
        "vwap_paisa": 10000,
        "opening_range_high_paisa": 10050,
        "opening_range_low_paisa": 9950,
        "ema_20_paisa": 9920,
        "ema_50_paisa": 10000,
    }


def test_bullish_values_match_only_bullish() -> None:
    values = bullish_values()
    assert assess_btst_direction("bullish", values)["status"] == "matched"
    assert assess_btst_direction("bearish", values)["status"] == "no_match"


def test_bearish_values_match_only_bearish() -> None:
    values = bearish_values()
    assert assess_btst_direction("bearish", values)["status"] == "matched"
    assert assess_btst_direction("bullish", values)["status"] == "no_match"


def test_missing_field_is_unavailable_not_a_guess() -> None:
    result = assess_btst_direction("bullish", {"close_paisa": 10100})
    assert result["status"] == "unavailable"


def test_mixed_signals_fail_closed_to_no_match() -> None:
    # Above VWAP but trend disagrees — a real conflict, not a clean match.
    values = {
        "close_paisa": 10100,
        "vwap_paisa": 10000,
        "opening_range_high_paisa": 10050,
        "ema_20_paisa": 9900,
        "ema_50_paisa": 10000,
    }
    assert assess_btst_direction("bullish", values)["status"] == "no_match"


def test_both_directions_never_match_the_same_values() -> None:
    for values in (bullish_values(), bearish_values()):
        matched = [
            d for d in _DIRECTIONS if assess_btst_direction(d, values)["status"] == "matched"
        ]
        assert len(matched) <= 1


def test_conviction_score_is_the_weakest_margin() -> None:
    evidence = assess_btst_direction("bullish", bullish_values())["evidence"]
    score = _conviction_score(evidence)
    assert score > 0
    # A close that barely clears VWAP (tiny margin) should score lower than a comfortable one.
    tight = dict(bullish_values())
    tight["close_paisa"] = tight["vwap_paisa"] + 1
    tight_score = _conviction_score(assess_btst_direction("bullish", tight)["evidence"])
    assert tight_score < score


def test_conviction_score_is_zero_with_no_usable_margins() -> None:
    assert _conviction_score([{"observed": None, "threshold": None}]) == 0.0


def test_rank_change_labels_new_reappeared_unchanged_and_moved() -> None:
    new: Any = _rank_change(0.05, 1, None)
    assert new["status"] == "new"
    reappeared: Any = _rank_change(0.05, 1, {"rank": None, "rank_score": 0.0})
    assert reappeared["status"] == "reappeared"
    unchanged: Any = _rank_change(0.05, 2, {"rank": 2, "rank_score": 0.05})
    assert unchanged["status"] == "unchanged"
    moved: Any = _rank_change(0.08, 1, {"rank": 3, "rank_score": 0.03})
    assert moved["status"] == "moved"
    assert moved["previous_rank"] == 3
    assert moved["new_rank"] == 1
    assert "widened" in moved["note"]


def test_comparison_flags_weekend_risk_only_when_the_gap_spans_a_weekend() -> None:
    chain: dict[str, Any] = {"rate_bps": None, "dividend": {}, "spot_paisa": None}
    friday = date(2026, 12, 11)
    monday = date(2026, 12, 14)
    next_day = date(2026, 12, 12)
    weekend: Any = _comparison("bullish", None, chain, friday, monday)
    assert weekend["options"]["available"] is False  # no contract at all here
    with_contract: Any = _comparison(
        "bullish",
        {"type": "CE", "strike_paisa": 250000, "bid_paisa": 100, "ask_paisa": 120, "oi": 500},
        chain,
        friday,
        monday,
    )
    assert with_contract["options"]["weekend_risk"] is True
    no_weekend: Any = _comparison(
        "bullish",
        {"type": "CE", "strike_paisa": 250000, "bid_paisa": 100, "ask_paisa": 120, "oi": 500},
        chain,
        friday,
        next_day,
    )
    assert no_weekend["options"]["weekend_risk"] is False


def test_comparison_marks_bearish_cash_side_as_not_actionable() -> None:
    chain: dict[str, Any] = {"rate_bps": None, "dividend": {}, "spot_paisa": None}
    result: Any = _comparison("bearish", None, chain, date(2026, 12, 11), date(2026, 12, 14))
    assert result["cash"]["actionable"] is False


_FAKE_SETTINGS = cast(Settings, type("_FakeSettings", (), {"btst_gap_scenario_default_pct": 1.0})())


def test_gap_scenarios_cover_up_flat_and_down() -> None:
    historical = {"overall": {"average_gap_up_pct": 1.5, "average_gap_down_pct": -0.8}}
    scenarios = _gap_scenarios(100000, None, {}, historical, date(2026, 12, 14), _FAKE_SETTINGS)
    names = [s["scenario"] for s in scenarios]
    assert names == ["gap_up", "flat", "gap_down"]
    assert scenarios[0]["projected_open_paisa"] > 100000
    assert scenarios[1]["projected_open_paisa"] == 100000
    assert scenarios[2]["projected_open_paisa"] < 100000


def test_gap_scenarios_fall_back_to_configured_default_without_a_sample() -> None:
    scenarios = _gap_scenarios(100000, None, {}, {"overall": {}}, None, _FAKE_SETTINGS)
    assert scenarios[0]["gap_pct"] == 1.0
    assert scenarios[2]["gap_pct"] == -1.0
