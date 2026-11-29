from typing import Self

from pydantic import BaseModel, Field, model_validator


class ScoringParameters(BaseModel, frozen=True):
    rsi_low: float = Field(default=30, gt=0, lt=50)
    rsi_high: float = Field(default=70, gt=50, lt=100)
    squeeze_width_pct: float = Field(default=5, gt=0, le=100)
    gap_min_pct: float = Field(default=1, gt=0, le=100)
    momentum_min_relative_volume: float = Field(default=1.5, gt=0)
    futures_min_volume: int = Field(default=100, ge=1)
    futures_min_oi: int = Field(default=1000, ge=1)
    option_min_oi: int = Field(default=1000, ge=1)
    option_max_spread_bps: int = Field(default=500, ge=1, le=10000)
    option_min_expiry_days: int = Field(default=1, ge=0, le=30)
    option_max_expiry_days: int = Field(default=35, ge=1, le=90)
    min_calibration_observations: int = Field(default=30, ge=2, le=10000)
    news_timeout_seconds: float = Field(default=15, gt=0, le=60)
    news_max_age_hours: int = Field(default=48, ge=1, le=168)
    news_max_items: int = Field(default=8, ge=1, le=25)
    news_failure_cooldown_seconds: int = Field(default=120, ge=1, le=3600)
    groq_model: str = Field(default="openai/gpt-oss-120b", min_length=1, max_length=80)

    # --- Pipeline: regime thresholds (R5/R6 VIX, R7 breadth, R9 FII OI) ---
    regime_vix_low: float = Field(default=15.0, gt=0, le=100)
    regime_vix_high: float = Field(default=20.0, gt=0, le=100)
    regime_vix_extreme: float = Field(default=25.0, gt=0, le=100)
    regime_breadth_bull: int = Field(default=60, ge=0, le=100)
    regime_breadth_bear: int = Field(default=40, ge=0, le=100)
    regime_fii_bull_bps: int = Field(default=5500, ge=0, le=10000)
    regime_fii_bear_bps: int = Field(default=4500, ge=0, le=10000)

    # --- Pipeline: gate thresholds (G1 cap, G4 earnings, G6 R:R + stop) ---
    gate_min_market_cap_cr: int = Field(default=500, ge=1)
    gate_earnings_blackout_days: int = Field(default=7, ge=1, le=30)
    gate_min_rr_bps: int = Field(default=15000, ge=5000, le=50000)
    gate_stop_min_atr: float = Field(default=0.8, gt=0, le=5.0)
    gate_stop_max_atr: float = Field(default=3.5, gt=0, le=10.0)

    # --- Pipeline: setup detection thresholds ---
    setup_breakout_proximity_atr: float = Field(default=0.5, gt=0, le=5.0)
    setup_pullback_proximity_atr: float = Field(default=1.0, gt=0, le=5.0)
    setup_extension_max_atr: float = Field(default=2.5, gt=0, le=10.0)

    # --- Pipeline: dimension thresholds (D1-D6) ---
    dim_adx_min: float = Field(default=20.0, gt=0, le=100.0)
    dim_adx_strong: float = Field(default=25.0, gt=0, le=100.0)
    dim_di_diff_min: float = Field(default=5.0, ge=0, le=50.0)
    dim_delivery_good_pct: float = Field(default=50.0, gt=0, le=100.0)
    dim_rs_strong: float = Field(default=5.0, ge=0, le=50.0)
    dim_bb_squeeze_pct: float = Field(default=5.0, gt=0, le=50.0)

    @model_validator(mode="after")
    def expiry_bounds(self) -> Self:
        if self.option_max_expiry_days < self.option_min_expiry_days:
            raise ValueError("maximum option expiry must be at or above minimum")
        return self
