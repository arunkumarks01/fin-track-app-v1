"""Unit tests for the pipeline scoring modules (dimensions, gates, pipeline)."""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

from app.scoring.dimensions import _detect_setup, score_dimensions
from app.scoring.pipeline import (
    PipelineScore,
    PipelineStage,
    _news_stage_points,
    _regime_multiplier_bps,
    _regime_to_stage_pts,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _cfg(**overrides: Any) -> Any:
    """Return a mock ScoringParameters-like object with pipeline defaults."""
    defaults = {
        "regime_vix_low": 15.0,
        "regime_vix_high": 20.0,
        "regime_vix_extreme": 25.0,
        "regime_breadth_bull": 60,
        "regime_breadth_bear": 40,
        "regime_fii_bull_bps": 5500,
        "regime_fii_bear_bps": 4500,
        "gate_min_market_cap_cr": 500,
        "gate_earnings_blackout_days": 7,
        "gate_min_rr_bps": 15000,
        "gate_stop_min_atr": 0.8,
        "gate_stop_max_atr": 3.5,
        "setup_breakout_proximity_atr": 0.5,
        "setup_pullback_proximity_atr": 1.0,
        "setup_extension_max_atr": 2.5,
        "dim_adx_min": 20.0,
        "dim_adx_strong": 25.0,
        "dim_di_diff_min": 5.0,
        "dim_delivery_good_pct": 50.0,
        "dim_rs_strong": 5.0,
        "dim_bb_squeeze_pct": 5.0,
    }
    defaults.update(overrides)
    obj = MagicMock()
    for k, v in defaults.items():
        setattr(obj, k, v)
    return obj


def _current(**kwargs: Any) -> dict[str, Any]:
    defaults: dict[str, Any] = {
        "close_paisa": 100_000,
        "high_paisa": 102_000,
        "low_paisa": 98_000,
        "atr_paisa": 2_000,
        "ema_50_paisa": 95_000,
        "ema_200_paisa": 90_000,
        "adx": 28.0,
        "di_plus": 25.0,
        "di_minus": 15.0,
        "relative_strength_pct": 7.0,
        "volume_sma": 500_000,
        "relative_volume": 1.5,
        "prior_20_high_paisa": 105_000,
        "prior_20_low_paisa": 90_000,
        "prior_252_high_paisa": 110_000,
        "prior_252_low_paisa": 70_000,
        "bollinger_upper_paisa": 102_000,
        "bollinger_middle_paisa": 98_000,
        "bollinger_lower_paisa": 94_000,
        "rsi_pct": 58.0,
    }
    defaults.update(kwargs)
    return defaults


# ---------------------------------------------------------------------------
# _detect_setup
# ---------------------------------------------------------------------------


def test_detect_setup_breakout_at_20d_high() -> None:
    cfg = _cfg()
    current = _current(
        close_paisa=104_900,  # within 0.5 ATR (1000) of prior_20_high (105_000)
        atr_paisa=2_000,
        prior_20_high_paisa=105_000,
    )
    setup = _detect_setup(current, cfg)
    assert setup.kind == "BREAKOUT"


def test_detect_setup_pullback_to_ema50() -> None:
    cfg = _cfg()
    current = _current(
        close_paisa=96_000,
        ema_50_paisa=95_500,
        atr_paisa=2_000,
        prior_20_high_paisa=110_000,  # far away
    )
    setup = _detect_setup(current, cfg)
    assert setup.kind == "PULLBACK"


def test_detect_setup_none_when_no_data() -> None:
    cfg = _cfg()
    setup = _detect_setup({"close_paisa": 100_000}, cfg)
    assert setup.kind == "NONE"


def test_detect_setup_none_when_no_clear_zone() -> None:
    cfg = _cfg()
    current = _current(
        close_paisa=100_000,
        atr_paisa=2_000,
        prior_20_high_paisa=120_000,  # far above
        ema_50_paisa=70_000,  # far below
    )
    setup = _detect_setup(current, cfg)
    assert setup.kind == "NONE"


# ---------------------------------------------------------------------------
# score_dimensions
# ---------------------------------------------------------------------------


def test_dimensions_full_setup() -> None:
    cfg = _cfg()
    current = _current()
    previous = _current(ema_50_paisa=94_000, adx=25.0)  # EMA50 lower → rising
    _setup, dims = score_dimensions(current, previous, delivery_pct=60.0, cfg=cfg)
    # D1: price above EMA50, slope rising → 10
    assert dims.d1_ema_slope == 10
    # D3: ADX 28 (strong) + DI diff 10 → 15 (adx rising: 28 > 25)
    assert dims.d3_momentum == 15
    # D4: delivery 60% >= 50% → 10
    assert dims.d4_delivery == 10
    # D5: RS 7% >= 5% → 10
    assert dims.d5_rs == 10
    assert dims.total > 0


def test_dimensions_d1_flat_slope() -> None:
    cfg = _cfg()
    current = _current(ema_50_paisa=95_000, close_paisa=100_000)
    previous = _current(ema_50_paisa=95_100)  # slightly higher → not rising
    _, dims = score_dimensions(current, previous, delivery_pct=None, cfg=cfg)
    # EMA50 not rising (prev 95100 > current 95000)
    assert dims.d1_ema_slope == 6


def test_dimensions_d1_zero_when_price_below_ema() -> None:
    cfg = _cfg()
    current = _current(close_paisa=80_000, ema_50_paisa=95_000)
    _, dims = score_dimensions(current, None, delivery_pct=None, cfg=cfg)
    assert dims.d1_ema_slope == 0


def test_dimensions_extension_penalty() -> None:
    cfg = _cfg(setup_extension_max_atr=2.5)
    # close is 6 ATR above EMA50
    current = _current(
        close_paisa=100_000,
        ema_50_paisa=88_000,  # 12_000 paisa gap; ATR=2_000 → 6x
        atr_paisa=2_000,
    )
    _, dims = score_dimensions(current, None, delivery_pct=None, cfg=cfg)
    assert dims.extension_penalty < 0


def test_dimensions_no_extension_within_limit() -> None:
    cfg = _cfg(setup_extension_max_atr=2.5)
    current = _current(
        close_paisa=100_000,
        ema_50_paisa=96_000,  # 2x ATR above
        atr_paisa=2_000,
    )
    _, dims = score_dimensions(current, None, delivery_pct=None, cfg=cfg)
    assert dims.extension_penalty == 0


def test_dimensions_total_non_negative() -> None:
    cfg = _cfg()
    current: dict[str, Any] = {}  # no data
    _, dims = score_dimensions(current, None, delivery_pct=None, cfg=cfg)
    assert dims.total >= 0


# ---------------------------------------------------------------------------
# _news_stage_points
# ---------------------------------------------------------------------------


def test_news_points_positive_material() -> None:
    pts, _ = _news_stage_points(
        {"status": "classified", "sentiment": "positive", "material_event": True}
    )
    assert pts == 10


def test_news_points_positive_no_material() -> None:
    pts, _ = _news_stage_points(
        {"status": "classified", "sentiment": "positive", "material_event": False}
    )
    assert pts == 5


def test_news_points_negative() -> None:
    pts, _ = _news_stage_points(
        {"status": "classified", "sentiment": "negative", "material_event": False}
    )
    assert pts == -5


def test_news_points_neutral() -> None:
    pts, _ = _news_stage_points(
        {"status": "classified", "sentiment": "neutral", "material_event": False}
    )
    assert pts == 0


def test_news_points_none() -> None:
    pts, _ = _news_stage_points(None)
    assert pts == 0


def test_news_points_unknown_status() -> None:
    pts, _ = _news_stage_points({"status": "unknown", "reason": "not classified"})
    assert pts == 0


# ---------------------------------------------------------------------------
# _regime_to_stage_pts and _regime_multiplier_bps
# ---------------------------------------------------------------------------


def test_regime_pts_max_at_positive_60() -> None:
    assert _regime_to_stage_pts(60) == 15


def test_regime_pts_mid_at_zero() -> None:
    # score=0: (0+60)/120 = 0.5 → 7.5 → 8
    assert _regime_to_stage_pts(0) in (7, 8)


def test_regime_pts_zero_at_negative_60() -> None:
    assert _regime_to_stage_pts(-60) == 0


def test_regime_multiplier_bull() -> None:
    assert _regime_multiplier_bps("bull") > 10_000


def test_regime_multiplier_bear() -> None:
    assert _regime_multiplier_bps("bear") < 10_000


def test_regime_multiplier_neutral() -> None:
    assert _regime_multiplier_bps("neutral") == 10_000


# ---------------------------------------------------------------------------
# PipelineScore.with_news
# ---------------------------------------------------------------------------


def _make_score(news_pts: int = 0) -> PipelineScore:
    stages = (
        PipelineStage("market_setup", "Market Setup", 10, 15, False, None, "neutral"),
        PipelineStage("TA", "Technical", 18, 25, False, None, "ok"),
        PipelineStage("FA", "Fundamental", 10, 15, False, None, "ok"),
        PipelineStage("news", "News", news_pts, 10, False, None, "neutral"),
        PipelineStage("strategy", "Strategy", 15, 20, False, None, "2 matches"),
        PipelineStage("risk", "Risk", 8, 10, False, None, "R:R 2.1:1"),
        PipelineStage("QC", "Quality Check", 5, 5, False, None, "passed"),
    )
    total = max(0, min(100, sum(s.points for s in stages)))
    return PipelineScore(
        total=total,
        max_total=100,
        blocked=False,
        block_reasons=(),
        regime_label="neutral",
        setup_type="BREAKOUT",
        stages=stages,
    )


def test_with_news_updates_total() -> None:
    score = _make_score(news_pts=0)
    updated = score.with_news(
        {"status": "classified", "sentiment": "positive", "material_event": True}
    )
    news_stage = next(s for s in updated.stages if s.name == "news")
    assert news_stage.points == 10
    assert updated.total == score.total + 10


def test_with_news_negative_reduces_total() -> None:
    score = _make_score(news_pts=0)
    updated = score.with_news(
        {"status": "classified", "sentiment": "negative", "material_event": False}
    )
    news_stage = next(s for s in updated.stages if s.name == "news")
    assert news_stage.points == -5
    assert updated.total == score.total - 5


def test_with_news_blocked_stays_zero() -> None:
    stages = (PipelineStage("QC", "Quality Check", 0, 5, True, "Earnings in 3 days", "blocked"),)
    blocked_score = PipelineScore(
        total=0,
        max_total=100,
        blocked=True,
        block_reasons=("Earnings in 3 days",),
        regime_label="neutral",
        setup_type="NONE",
        stages=stages,
    )
    updated = blocked_score.with_news(
        {"status": "classified", "sentiment": "positive", "material_event": True}
    )
    assert updated.total == 0
    assert updated.blocked is True


def test_with_news_to_dict_round_trips() -> None:
    score = _make_score()
    updated = score.with_news(None)
    d = updated.to_dict()
    assert d["total"] == updated.total
    assert d["blocked"] is False
    assert isinstance(d["block_reasons"], list)
    assert d["regime_label"] == "neutral"
    assert d["setup_type"] == "BREAKOUT"
    assert len(d["stages"]) == len(updated.stages)
