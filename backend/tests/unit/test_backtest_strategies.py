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


def test_unknown_baseline_is_rejected() -> None:
    with pytest.raises(ValueError, match="Unknown daily-long"):
        daily_long_spec("invented_v1")
