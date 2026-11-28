import pytest

from app.backtest.strategies import DAILY_LONG_BASELINES, daily_long_spec

_STRATEGY_IDS = [
    "year_breakout_long",
    "ema_golden_cross_long",
    "rsi_bounce_long",
    "bollinger_squeeze_long",
    "relative_strength_long",
]


def test_first_backtest_cohort_is_versioned_daily_long_only() -> None:
    ids = [spec.strategy_id for spec in DAILY_LONG_BASELINES]
    # v1 and v2 baselines; each strategy appears exactly twice
    assert ids == _STRATEGY_IDS + _STRATEGY_IDS
    assert all(spec.entry == "next_session_market" for spec in DAILY_LONG_BASELINES)
    # v1: bps-based stop/target; v2: ATR-based (stop_loss_bps=0 allowed)
    for spec in DAILY_LONG_BASELINES:
        if spec.stop_lookback_bars == 0:
            assert spec.stop_loss_bps > 0
            assert spec.target_bps > spec.stop_loss_bps
        else:
            assert spec.capital_per_trade_paisa > 0
    assert all(spec.one_position_per_symbol for spec in DAILY_LONG_BASELINES)


def test_v2_per_signal_lookbacks_match_build_plan() -> None:
    """
    Per BUILD_PLAN ~183-193 (approved proposal):
      year_breakout / ema_golden_cross → 20-bar swing-low lookback, 20 holding sessions
      rsi_bounce / bollinger_squeeze   →  5-bar swing-low lookback, 15 holding sessions
      relative_strength                → 10-bar swing-low lookback, 20 holding sessions
    """
    v2 = {spec.strategy_id: spec for spec in DAILY_LONG_BASELINES if spec.stop_lookback_bars > 0}
    assert v2["year_breakout_long"].stop_lookback_bars == 20
    assert v2["year_breakout_long"].max_holding_sessions == 20
    assert v2["ema_golden_cross_long"].stop_lookback_bars == 20
    assert v2["ema_golden_cross_long"].max_holding_sessions == 20
    assert v2["rsi_bounce_long"].stop_lookback_bars == 5
    assert v2["rsi_bounce_long"].max_holding_sessions == 15
    assert v2["bollinger_squeeze_long"].stop_lookback_bars == 5
    assert v2["bollinger_squeeze_long"].max_holding_sessions == 15
    assert v2["relative_strength_long"].stop_lookback_bars == 10
    assert v2["relative_strength_long"].max_holding_sessions == 20
    # All v2 specs use capital-based sizing and 252-session resistance lookback
    for spec in v2.values():
        assert spec.capital_per_trade_paisa == 10_000_000
        assert spec.resistance_lookback_sessions == 252


def test_unknown_baseline_is_rejected() -> None:
    with pytest.raises(ValueError, match="Unknown daily-long"):
        daily_long_spec("invented_v1")
