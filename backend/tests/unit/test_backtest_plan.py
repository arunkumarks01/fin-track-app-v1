"""Unit tests for ATR, pivot resistance, and EntryPlan computation."""

from datetime import date, timedelta

from app.analytics.indicators import Bar
from app.backtest.engine import run_daily_long
from app.backtest.plan import (
    EntryPlan,
    compute_entry_plan,
    compute_entry_plans,
    pivot_resistance_candidates,
    wilder_atr_series,
)
from app.backtest.signals import Signal
from app.backtest.strategies import DailyLongSpec
from app.core.tradingdate import MARKET_TZ, canonical_daily_ts
from app.sandbox.parameters import PaperParameters

START = date(2026, 1, 1)
MODEL = PaperParameters(slippage_bps=0, volume_bps=10000)
_SPEC_V2 = DailyLongSpec(
    "year_breakout_long_v2",
    "year_breakout_long",
    2,
    "next_session_market",
    0,
    0,
    20,
    capital_per_trade_paisa=10_000_000,
    stop_lookback_bars=5,
    resistance_lookback_sessions=252,
)


def ts(i: int) -> int:
    return int(canonical_daily_ts(START + timedelta(days=i), MARKET_TZ).timestamp())


def bar(i: int, o: int = 10000, h: int = 10000, low: int = 10000, c: int = 10000) -> Bar:
    return Bar(ts(i), o, h, low, c, 10000)


# ---------------------------------------------------------------------------
# Wilder ATR
# ---------------------------------------------------------------------------


def test_wilder_atr_requires_period_plus_one_bars() -> None:
    # 14 bars: not enough (need 15)
    bars = [bar(i, 10000, 10200, 9800, 10000) for i in range(14)]
    assert wilder_atr_series(bars) == {}


def test_wilder_atr_first_value_is_avg_of_14_trs() -> None:
    # Uniform bars: H=10100, L=9900 → TR = max(200, 100, 100) = 200; ATR(14) = 200
    bars = [bar(i, 10000, 10100, 9900, 10000) for i in range(16)]
    series = wilder_atr_series(bars)
    # First ATR available at bars[14]
    assert series[bars[14].t] == 200


def test_wilder_atr_smoothing_one_step() -> None:
    # 15 uniform TR=200 bars (H=10100, L=9900), then spike: H=10600, L=9900 → TR=700
    bars = [bar(i, 10000, 10100, 9900, 10000) for i in range(15)]
    bars.append(bar(15, 10000, 10600, 9900, 10200))
    series = wilder_atr_series(bars)
    # At bars[14]: ATR = 200
    # At bars[15]: TR = max(700, |10600-10000|, |9900-10000|) = max(700, 600, 100) = 700
    # ATR = (200*13 + 700) / 14 = (2600+700)/14 = 3300/14 = 235.71... → 235
    assert series[bars[15].t] == 235


def test_wilder_atr_keyed_by_bar_timestamp() -> None:
    bars = [bar(i, 10000, 10200, 9800, 10000) for i in range(20)]
    series = wilder_atr_series(bars)
    # Must have entries for bars[14] through bars[19]
    for b in bars[14:]:
        assert b.t in series


# ---------------------------------------------------------------------------
# Pivot resistance
# ---------------------------------------------------------------------------


def test_no_pivots_when_too_few_bars() -> None:
    # signal_idx=3 → end=1; end < 2, return empty
    bars = [bar(i, h=10000 + i * 100) for i in range(5)]
    assert pivot_resistance_candidates(bars, 3) == ()


def test_strict_pivot_high_detected() -> None:
    # pivot at index 5: h=10500, neighbours all < 10500
    bars = [
        bar(0, h=10000),
        bar(1, h=10100),
        bar(2, h=10200),
        bar(3, h=10300),
        bar(4, h=10400),
        bar(5, h=10500),  # pivot candidate
        bar(6, h=10400),
        bar(7, h=10300),
        bar(8, h=10200),
        bar(9, h=10100),
    ]
    # signal_idx=9: end=7; pivot at 5 needs bars[3,4] left and [6,7] right → confirmed
    result = pivot_resistance_candidates(bars, 9)
    assert 10500 in result


def test_non_strict_pivot_not_detected() -> None:
    # bar[5].high == bar[4].high: not strictly greater on left
    bars = [
        bar(0, h=10000),
        bar(1, h=10100),
        bar(2, h=10200),
        bar(3, h=10300),
        bar(4, h=10500),  # equal to bar[5]
        bar(5, h=10500),
        bar(6, h=10400),
        bar(7, h=10300),
        bar(8, h=10200),
        bar(9, h=10100),
    ]
    result = pivot_resistance_candidates(bars, 9)
    assert 10500 not in result


def test_pivot_at_end_minus_2_is_confirmed() -> None:
    # pivot at signal_idx - 2 = end: exactly confirmable
    bars2 = [
        bar(0, h=10100),
        bar(1, h=10200),
        bar(2, h=10300),
        bar(3, h=10500),  # pivot
        bar(4, h=10300),
        bar(5, h=10200),
    ]
    result = pivot_resistance_candidates(bars2, 5)
    assert 10500 in result


def test_pivot_unconfirmed_at_signal_minus_1() -> None:
    # pivot at signal_idx - 1 cannot be confirmed (only 1 right bar visible)
    bars = [
        bar(0, h=10100),
        bar(1, h=10200),
        bar(2, h=10300),
        bar(3, h=10500),  # would be pivot but only 1 right bar at signal_idx=4
        bar(4, h=10300),
    ]
    result = pivot_resistance_candidates(bars, 4)
    assert 10500 not in result


def test_multiple_pivots_returned_sorted() -> None:
    # Two pivots: at index 3 (h=10500) and index 7 (h=11000)
    bars = [
        bar(0, h=10000),
        bar(1, h=10200),
        bar(2, h=10400),
        bar(3, h=10500),
        bar(4, h=10400),
        bar(5, h=10200),
        bar(6, h=10800),
        bar(7, h=11000),
        bar(8, h=10800),
        bar(9, h=10200),
        bar(10, h=10100),
    ]
    # signal_idx=10: end=8
    # pivot at 3: bars[1,2] left, [4,5] right ✓
    # pivot at 7: bars[5,6] left, [8,9] right ✓
    result = pivot_resistance_candidates(bars, 10)
    assert 10500 in result
    assert 11000 in result
    assert result == tuple(sorted(result))


# ---------------------------------------------------------------------------
# compute_entry_plan
# ---------------------------------------------------------------------------


def test_entry_plan_stop_uses_lowest_low_minus_quarter_atr() -> None:
    # 20 uniform bars, low=9900, high=10100; TR=200; ATR(14)=200
    bars = [bar(i, low=9900, h=10100, c=10000) for i in range(20)]
    atr = wilder_atr_series(bars)
    # signal at index 19; lookback_bars=5 → all lows = 9900
    plan = compute_entry_plan(bars, 19, 5, atr)
    assert plan is not None
    # stop = lowest_low - floor(ATR * 0.25) = 9900 - floor(200/4) = 9900 - 50 = 9850
    assert plan.stop_paisa == 9850


def test_entry_plan_returns_none_when_atr_missing() -> None:
    # Only 10 bars: ATR(14) not computable
    bars = [bar(i, low=9800, h=10200, c=10000) for i in range(10)]
    atr = wilder_atr_series(bars)
    plan = compute_entry_plan(bars, 9, 5, atr)
    assert plan is None


def test_entry_plan_stop_cannot_be_zero_or_negative() -> None:
    # Very tiny prices where ATR buffer would push stop ≤ 0
    bars = [bar(i, o=10, h=12, low=1, c=10) for i in range(20)]
    atr = wilder_atr_series(bars)
    # ATR ~ 11; lowest_low=1; stop = 1 - 2 = -1 → None
    plan = compute_entry_plan(bars, 19, 5, atr)
    assert plan is None


# ---------------------------------------------------------------------------
# 2R target selection
# ---------------------------------------------------------------------------


def test_2r_fallback_when_no_resistance_candidates() -> None:
    """When resistance_candidates is empty the engine must use 2R target, not reject."""
    # entry=10000, stop=9500 → 1R=500, 2R target=11000
    plan = EntryPlan(stop_paisa=9500, resistance_candidates=())
    bars_data = [bar(i, o=10000, h=10100, low=9900, c=10000) for i in range(20)]
    result = run_daily_long(
        bars_data,
        [Signal("year_breakout_long", 1, bars_data[18].t)],
        _SPEC_V2,
        "NSE:AAA",
        START,
        50_000_000,
        0,
        MODEL,
        entry_plans={bars_data[18].t: plan},
        atr_series={bars_data[18].t: 400},
    )
    # Should enter (not expire) because no blocking resistance exists
    assert any(f.side == "buy" for f in result.fills)
    # target on the fill's Instruction is not directly observable from Replay,
    # but entry must have happened (not expired)
    assert result.expired == 0


def test_resistance_above_2r_is_used_as_target() -> None:
    """When a qualifying pivot resistance ≥ 2R exists the trade must enter and use it."""
    # entry=10000, stop=9500 → 1R=500, 2R=11000; resistance at 12000 (above 2R)
    plan = EntryPlan(stop_paisa=9500, resistance_candidates=(12_000,))
    bars_data = [bar(i, o=10000, h=10100, low=9900, c=10000) for i in range(20)]
    result = run_daily_long(
        bars_data,
        [Signal("year_breakout_long", 1, bars_data[18].t)],
        _SPEC_V2,
        "NSE:AAA",
        START,
        50_000_000,
        0,
        MODEL,
        entry_plans={bars_data[18].t: plan},
        atr_series={bars_data[18].t: 400},
    )
    assert any(f.side == "buy" for f in result.fills)
    assert result.expired == 0


def test_resistance_below_2r_rejects_entry() -> None:
    """When the nearest overhead pivot is < 2R the engine must expire the signal (not fill)."""
    # entry=10000, stop=9500 → 1R=500, 2R target=11000; pivot at 10600 (above entry, below 2R)
    plan = EntryPlan(stop_paisa=9500, resistance_candidates=(10_600,))
    bars_data = [bar(i, o=10000, h=10100, low=9900, c=10000) for i in range(20)]
    result = run_daily_long(
        bars_data,
        [Signal("year_breakout_long", 1, bars_data[18].t)],
        _SPEC_V2,
        "NSE:AAA",
        START,
        50_000_000,
        0,
        MODEL,
        entry_plans={bars_data[18].t: plan},
        atr_series={bars_data[18].t: 400},
    )
    assert result.fills == ()
    assert result.expired == 1


def test_resistance_below_entry_does_not_reject() -> None:
    """A pivot strictly below entry price is not overhead resistance and must not block entry."""
    # pivot at 9800 < 10000 (below entry) — should be ignored
    plan = EntryPlan(stop_paisa=9500, resistance_candidates=(9_800,))
    bars_data = [bar(i, o=10000, h=10100, low=9900, c=10000) for i in range(20)]
    result = run_daily_long(
        bars_data,
        [Signal("year_breakout_long", 1, bars_data[18].t)],
        _SPEC_V2,
        "NSE:AAA",
        START,
        50_000_000,
        0,
        MODEL,
        entry_plans={bars_data[18].t: plan},
        atr_series={bars_data[18].t: 400},
    )
    assert any(f.side == "buy" for f in result.fills)
    assert result.expired == 0


# ---------------------------------------------------------------------------
# v2 engine: ₹1 lakh floor sizing
# ---------------------------------------------------------------------------


def test_v2_sizing_floor_divides_capital_by_price() -> None:
    # price = 50000 paisa (₹500); capital_per_trade = 10_000_000 (₹1 lakh)
    # qty = 10_000_000 // 50000 = 200 shares
    bars_data = [bar(i, o=50000, h=50100, low=49900, c=50000) for i in range(20)]
    atr = wilder_atr_series(bars_data)
    plans = compute_entry_plans(
        bars_data,
        [Signal("year_breakout_long", 1, bars_data[18].t)],
        "year_breakout_long",
        5,
        atr,
        252,
    )
    result = run_daily_long(
        bars_data,
        [Signal("year_breakout_long", 1, bars_data[18].t)],
        _SPEC_V2,
        "NSE:AAA",
        START,
        50_000_000,
        0,  # quantity ignored for v2
        MODEL,
        entry_plans=plans,
        atr_series=atr,
    )
    bought = [f for f in result.fills if f.side == "buy"]
    assert len(bought) == 1
    assert bought[0].quantity == 200


def test_v2_sizing_min_qty_one_when_price_exceeds_capital() -> None:
    # price = 20_000_000 paisa (₹2 lakh); capital = 10_000_000 → qty = floor=0 → max=1
    p = 20_000_000
    bars_data = [bar(i, o=p, h=p + 100_000, low=p - 100_000, c=p) for i in range(20)]
    atr = wilder_atr_series(bars_data)
    plans = compute_entry_plans(
        bars_data,
        [Signal("year_breakout_long", 1, bars_data[18].t)],
        "year_breakout_long",
        5,
        atr,
        252,
    )
    result = run_daily_long(
        bars_data,
        [Signal("year_breakout_long", 1, bars_data[18].t)],
        _SPEC_V2,
        "NSE:AAA",
        START,
        50_000_000_000,
        0,
        MODEL,
        entry_plans=plans,
        atr_series=atr,
    )
    bought = [f for f in result.fills if f.side == "buy"]
    assert len(bought) == 1
    assert bought[0].quantity == 1


def test_v2_no_entry_when_plan_missing() -> None:
    # Only 10 bars → no ATR → no plan → signal skipped, expired=1
    bars_data = [bar(i, o=10000, h=10200, low=9800, c=10000) for i in range(10)]
    atr = wilder_atr_series(bars_data)  # empty: insufficient
    result = run_daily_long(
        bars_data,
        [Signal("year_breakout_long", 1, bars_data[8].t)],
        _SPEC_V2,
        "NSE:AAA",
        START,
        50_000_000,
        0,
        MODEL,
        entry_plans={},
        atr_series=atr,
    )
    assert result.fills == ()
    assert result.expired == 1


def test_v2_trail_activates_at_one_r_profit() -> None:
    # Verify trail stops a trade that retraces after breaching 1R
    # entry price = 10000, stop = 9500 (ATR-based via plan), 1R = 500
    # Trail activates when close >= 10500
    plan = EntryPlan(stop_paisa=9500, resistance_candidates=())
    # 20 warmup bars for ATR, then signal + entry + rally + retrace
    bars_data: list[Bar] = [bar(i, o=10000, h=10200, low=9800, c=10000) for i in range(18)]
    bars_data.append(bar(18, o=10000, h=10200, low=9800, c=10000))  # signal bar (idx 18)
    # Entry bar: bar 19 opens at 10000
    # close > 10500: trail activates
    bars_data.append(bar(19, o=10000, h=10800, low=9900, c=10600))
    bars_data.append(bar(20, o=10800, h=10800, low=9000, c=9200))  # large drop: should stop out
    atr = wilder_atr_series(bars_data)
    plans: dict[int, EntryPlan] = {bars_data[18].t: plan}
    result = run_daily_long(
        bars_data,
        [Signal("year_breakout_long", 2, bars_data[18].t)],
        _SPEC_V2,
        "NSE:AAA",
        START,
        50_000_000,
        0,
        MODEL,
        entry_plans=plans,
        atr_series=atr,
    )
    sells = [f for f in result.fills if f.side == "sell"]
    # Should exit on bar 20 due to trailing stop (not held all the way to max_holding)
    assert any(f.reason in ("stop_hit", "target_hit") for f in sells)


def test_v2_gap_through_stop_exit_price_is_bar_open_not_stop() -> None:
    """
    Gap-aware adverse execution (BUILD_PLAN approved rule):
    when bar.open < stop (gap-down through the stop level), the exit price must be
    the bar open, NOT the stop level.  With slippage_bps=0: price = min(open, stop) = open.
    """
    # entry at bar 19, open=10000, stop=9500 (1R=500); no resistance → 2R fallback
    plan = EntryPlan(stop_paisa=9500, resistance_candidates=())
    bars_data: list[Bar] = [bar(i, o=10000, h=10100, low=9900, c=10000) for i in range(19)]
    # signal bar idx 18; entry happens on bar 19
    bars_data.append(bar(19, o=10000, h=10100, low=9900, c=10000))
    # bar 20: gap-down open=9000 < stop=9500
    bars_data.append(bar(20, o=9000, h=9200, low=8800, c=9100))
    result = run_daily_long(
        bars_data,
        [Signal("year_breakout_long", 2, bars_data[18].t)],
        _SPEC_V2,
        "NSE:AAA",
        START,
        50_000_000,
        0,
        MODEL,
        entry_plans={bars_data[18].t: plan},
        atr_series={bars_data[18].t: 400},
    )
    sells = [f for f in result.fills if f.side == "sell"]
    assert len(sells) == 1
    assert sells[0].reason == "stop_hit"
    # slippage=0 → price = min(bar.open=9000, stop=9500) = 9000
    assert sells[0].price_paisa == 9000
