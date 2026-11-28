"""Blessed regression snapshot for Phase 3 scoring outputs.

Covers: assess() evidence shape, conviction arithmetic, and the full output
structure for two built-in strategies. Run with --snapshot-update to regenerate.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from app.scoring.calibration import conviction
from app.scoring.rules import BUILT_INS, assess

_SNAPSHOT = Path(__file__).parents[1] / "fixtures" / "scoring_regression.json"

NOW = datetime(2026, 11, 21, 10, 0, tzinfo=UTC)

_CTX: dict[str, Any] = {
    "close_paisa": 220_000,
    "prior_252_high_paisa": 218_000,
    "ema_50_paisa": 215_000,
    "ema_200_paisa": 210_000,
    "rsi_pct": 55,
    "rsi_low": 30,
    "rsi_high": 70,
    "bollinger_lower_paisa": 216_000,
    "bollinger_upper_paisa": 224_000,
    "bollinger_middle_paisa": 220_000,
    "bollinger_width_pct": 3.6,
    "squeeze_width_pct": 5.0,
    "gap_pct": 0.5,
    "gap_min_pct": 1.0,
    "negative_gap_min_pct": -1.0,
    "relative_strength_pct": 1.2,
    "momentum_min_relative_volume": 1.5,
    "volume_sma": 80_000,
    "close_change_paisa": 400,
    "opening_range_high_paisa": 221_000,
    "opening_range_low_paisa": 219_000,
}

_CAL_ROW: dict[str, Any] = {
    "observations": 50,
    "wins": 28,
    "evaluated_through": NOW,
    "available_at": NOW,
}


def _snapshot() -> dict[str, Any]:
    breakout = next(s for s in BUILT_INS if s.id == "year_breakout_long")
    rsi = next(s for s in BUILT_INS if s.id == "rsi_bounce_long")
    return {
        "year_breakout_long": assess(breakout, _CTX, _CTX, shorts_enabled=False),
        "rsi_bounce_long": assess(rsi, _CTX, _CTX, shorts_enabled=False),
        "conviction_calibrated": conviction(_CAL_ROW, minimum=30),
        "conviction_uncalibrated": conviction(_CAL_ROW, minimum=60),
        "conviction_none": conviction(None, minimum=30),
    }


def _serialisable(obj: Any) -> Any:
    if isinstance(obj, datetime):
        return obj.isoformat()
    if isinstance(obj, dict):
        return {k: _serialisable(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_serialisable(v) for v in obj]
    return obj


def test_phase3_regression_snapshot(pytestconfig: pytest.Config) -> None:
    actual = _serialisable(_snapshot())
    if pytestconfig.getoption("--snapshot-update"):
        payload = json.dumps(actual, indent=2, sort_keys=True, allow_nan=False) + "\n"
        _SNAPSHOT.write_text(payload, encoding="utf-8")
    expected = json.loads(_SNAPSHOT.read_text(encoding="utf-8"))
    assert actual == expected
