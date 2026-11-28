"""Versioned, executable assumptions for the first historical strategy studies.

These are research baselines, not recommendations.  A signal from ``scoring.rules`` becomes
eligible at a final daily close; the order is modelled at the next session open.  Every
assumption is surfaced in the spec so results cannot hide a discretionary exit rule.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class DailyLongSpec:
    id: str
    strategy_id: str
    revision: int
    entry: Literal["next_session_market"]
    stop_loss_bps: int  # v1 only; ignored when stop_lookback_bars > 0
    target_bps: int  # v1 only; ignored when resistance_lookback_sessions > 0
    max_holding_sessions: int
    one_position_per_symbol: bool = True
    # v1 trail; ignored when stop_lookback_bars > 0 (v2 uses 1R-activated ATR trail)
    trailing_stop_bps: int = 0
    # v2 sizing: qty = max(1, capital_per_trade_paisa // slipped_price); 0 = use quantity param
    capital_per_trade_paisa: int = 0
    # v2 stop: lowest-low of N bars minus 0.25*ATR14; 0 = bps-based stop
    stop_lookback_bars: int = 0
    # v2 target: nearest confirmed pivot resistance ≥ 2R above entry; 0 = bps-based target
    resistance_lookback_sessions: int = 0


# A common, deliberately conservative baseline lets the first comparison isolate each
# signal. These inputs are research parameters and must be recorded with every run.
DAILY_LONG_BASELINES: tuple[DailyLongSpec, ...] = (
    DailyLongSpec(
        "year_breakout_long_v1", "year_breakout_long", 1, "next_session_market", 500, 1000, 20
    ),
    DailyLongSpec(
        "ema_golden_cross_long_v1", "ema_golden_cross_long", 1, "next_session_market", 500, 1000, 20
    ),
    DailyLongSpec("rsi_bounce_long_v1", "rsi_bounce_long", 1, "next_session_market", 400, 800, 15),
    DailyLongSpec(
        "bollinger_squeeze_long_v1",
        "bollinger_squeeze_long",
        1,
        "next_session_market",
        500,
        1000,
        15,
    ),
    DailyLongSpec(
        "relative_strength_long_v1",
        "relative_strength_long",
        1,
        "next_session_market",
        500,
        1000,
        20,
    ),
    # v2 baselines: ₹1 lakh floor sizing, ATR(14) stop, pivot resistance target, 1R-activated trail.
    # Stop lookback per BUILD_PLAN ~183-193: year/ema=20 bars, rsi/bollinger=5 bars, rs=10 bars.
    DailyLongSpec(
        "year_breakout_long_v2",
        "year_breakout_long",
        2,
        "next_session_market",
        0,
        0,
        20,
        capital_per_trade_paisa=10_000_000,
        stop_lookback_bars=20,
        resistance_lookback_sessions=252,
    ),
    DailyLongSpec(
        "ema_golden_cross_long_v2",
        "ema_golden_cross_long",
        2,
        "next_session_market",
        0,
        0,
        20,
        capital_per_trade_paisa=10_000_000,
        stop_lookback_bars=20,
        resistance_lookback_sessions=252,
    ),
    DailyLongSpec(
        "rsi_bounce_long_v2",
        "rsi_bounce_long",
        2,
        "next_session_market",
        0,
        0,
        15,
        capital_per_trade_paisa=10_000_000,
        stop_lookback_bars=5,
        resistance_lookback_sessions=252,
    ),
    DailyLongSpec(
        "bollinger_squeeze_long_v2",
        "bollinger_squeeze_long",
        2,
        "next_session_market",
        0,
        0,
        15,
        capital_per_trade_paisa=10_000_000,
        stop_lookback_bars=5,
        resistance_lookback_sessions=252,
    ),
    DailyLongSpec(
        "relative_strength_long_v2",
        "relative_strength_long",
        2,
        "next_session_market",
        0,
        0,
        20,
        capital_per_trade_paisa=10_000_000,
        stop_lookback_bars=10,
        resistance_lookback_sessions=252,
    ),
)


def daily_long_spec(identifier: str) -> DailyLongSpec:
    """Return one enabled baseline or fail closed for an unknown strategy revision."""
    for spec in DAILY_LONG_BASELINES:
        if spec.id == identifier:
            return spec
    raise ValueError(f"Unknown daily-long backtest strategy: {identifier}")
