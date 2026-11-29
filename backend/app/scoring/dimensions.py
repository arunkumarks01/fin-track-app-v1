"""D1-D6 setup dimension scoring and BREAKOUT / PULLBACK detection.

Dimensions:
  D1 — EMA50 slope and price position  (0-10)
  D2 — Setup-zone confirmation         (0-10)
  D3 — ADX quality and DI alignment    (0-15)
  D4 — Delivery % vs history           (0-10)
  D5 — Relative strength vs benchmark  (0-10)
  D6 — Volatility contraction (BB)     (0-10)

An extension penalty reduces the total when price is too far above EMA50.

Scores are integer points; the max raw total is 65 (D1-D6 without penalty).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

SetupKind = Literal["BREAKOUT", "PULLBACK", "NONE"]


@dataclass(frozen=True)
class SetupType:
    kind: SetupKind
    detail: str


@dataclass(frozen=True)
class DimensionScore:
    d1_ema_slope: int  # 0-10
    d2_setup: int  # 0-10
    d3_momentum: int  # 0-15
    d4_delivery: int  # 0-10
    d5_rs: int  # 0-10
    d6_volatility: int  # 0-10
    extension_penalty: int  # <= 0
    total: int  # max(0, sum of above)
    details: dict[str, str]


def _detect_setup(current: dict[str, Any], cfg: Any) -> SetupType:
    close = current.get("close_paisa")
    atr = current.get("atr_paisa")
    prior_20_high = current.get("prior_20_high_paisa")
    prior_252_high = current.get("prior_252_high_paisa")
    ema20 = current.get("ema_20_paisa") or current.get("ema_21_paisa")
    ema50 = current.get("ema_50_paisa")

    if not close or not atr or atr <= 0:
        return SetupType("NONE", "Insufficient data")

    breakout_band = atr * cfg.setup_breakout_proximity_atr

    # BREAKOUT: price is at or just above a key resistance level
    if prior_20_high:
        gap = close - prior_20_high
        if abs(gap) <= breakout_band:
            return SetupType("BREAKOUT", f"At 20d high ({prior_20_high // 100})")
        if 0 < gap <= breakout_band * 2:
            return SetupType("BREAKOUT", f"Recent 20d breakout above {prior_20_high // 100}")
    if prior_252_high:
        gap = close - prior_252_high
        if abs(gap) <= breakout_band:
            return SetupType("BREAKOUT", f"At 52w high ({prior_252_high // 100})")
        if 0 < gap <= breakout_band * 2:
            return SetupType("BREAKOUT", f"Recent 52w breakout above {prior_252_high // 100}")

    # PULLBACK: price near EMA20/50 from above
    pullback_band = atr * cfg.setup_pullback_proximity_atr
    ema_support = ema20 or ema50
    if ema_support and close > ema_support and abs(close - ema_support) <= pullback_band:
        level = "EMA20" if ema20 else "EMA50"
        return SetupType("PULLBACK", f"Pulling back to {level} ({ema_support // 100})")

    return SetupType("NONE", "No clear setup zone")


def score_dimensions(
    current: dict[str, Any],
    previous: dict[str, Any] | None,
    delivery_pct: float | None,
    cfg: Any,
) -> tuple[SetupType, DimensionScore]:
    """Return (setup_type, DimensionScore) from indicator values."""
    setup = _detect_setup(current, cfg)
    details: dict[str, str] = {}

    close = current.get("close_paisa", 0) or 0
    atr = current.get("atr_paisa", 0) or 0
    ema50 = current.get("ema_50_paisa")
    prev_ema50 = (previous or {}).get("ema_50_paisa")

    # D1: EMA50 slope and price position
    if ema50 is None:
        d1 = 0
        details["D1"] = "EMA50 unavailable"
    elif close > ema50:
        if prev_ema50 is not None and ema50 > prev_ema50:
            d1 = 10
            details["D1"] = "EMA50 rising; price above"
        else:
            d1 = 6
            details["D1"] = "Price above EMA50 (slope flat or unknown)"
    else:
        d1 = 0
        details["D1"] = "Price below EMA50"

    # D2: Setup-zone confirmation
    d2_map: dict[SetupKind, int] = {"BREAKOUT": 10, "PULLBACK": 10, "NONE": 3}
    d2 = d2_map[setup.kind]
    details["D2"] = setup.detail

    # D3: ADX quality and DI alignment
    adx = current.get("adx")
    di_plus = current.get("di_plus")
    di_minus = current.get("di_minus")
    prev_adx = (previous or {}).get("adx")

    d3 = 0
    if adx is not None and di_plus is not None and di_minus is not None:
        di_diff = float(di_plus) - float(di_minus)
        adx_rising = prev_adx is not None and float(adx) > float(prev_adx)
        adx_f = float(adx)
        if adx_f >= cfg.dim_adx_strong and di_diff >= cfg.dim_di_diff_min:
            d3 = 15 if adx_rising else 12
            details["D3"] = (
                f"ADX {adx_f:.0f} (strong{'+ rising' if adx_rising else ''}); "
                f"+DI ahead by {di_diff:.0f}"
            )
        elif adx_f >= cfg.dim_adx_min and di_diff >= 0:
            d3 = 8
            details["D3"] = f"ADX {adx_f:.0f}; +DI > -DI"
        elif adx_f >= cfg.dim_adx_min:
            d3 = 4
            details["D3"] = f"ADX {adx_f:.0f}; -DI leading"
        else:
            d3 = 0
            details["D3"] = f"ADX {adx_f:.0f} — weak trend"
    else:
        details["D3"] = "ADX data unavailable"

    # D4: Delivery quality
    d4 = 0
    if delivery_pct is None:
        details["D4"] = "Delivery % unavailable"
    elif delivery_pct >= cfg.dim_delivery_good_pct:
        d4 = 10
        details["D4"] = f"Delivery {delivery_pct:.0f}% — high conviction"
    elif delivery_pct >= cfg.dim_delivery_good_pct * 0.7:
        d4 = 5
        details["D4"] = f"Delivery {delivery_pct:.0f}% — moderate"
    else:
        d4 = 0
        details["D4"] = f"Delivery {delivery_pct:.0f}% — low conviction"

    # D5: Relative strength vs benchmark
    rs = current.get("relative_strength_pct")
    d5 = 0
    if rs is None:
        details["D5"] = "RS unavailable"
    elif float(rs) >= cfg.dim_rs_strong:
        d5 = 10
        details["D5"] = f"RS +{rs:.1f}% — outperforming benchmark"
    elif float(rs) >= 0:
        d5 = 5
        details["D5"] = f"RS +{rs:.1f}% vs benchmark"
    else:
        d5 = 0
        details["D5"] = f"RS {rs:.1f}% — underperforming benchmark"

    # D6: Volatility contraction via Bollinger width + RSI overlay
    bb_low = current.get("bollinger_lower_paisa")
    bb_mid = current.get("bollinger_middle_paisa")
    bb_hi = current.get("bollinger_upper_paisa")
    rsi_val = current.get("rsi_pct")

    d6 = 0
    if bb_low is not None and bb_hi is not None and bb_mid and float(bb_mid) > 0:
        bb_width_pct = 100.0 * (float(bb_hi) - float(bb_low)) / float(bb_mid)
        if bb_width_pct < cfg.dim_bb_squeeze_pct:
            d6 = 10 if setup.kind == "BREAKOUT" else 6
            details["D6"] = f"BB squeeze ({bb_width_pct:.1f}%) — volatility contracted"
        elif bb_width_pct < cfg.dim_bb_squeeze_pct * 2:
            d6 = 5
            details["D6"] = f"BB width {bb_width_pct:.1f}% — moderate"
        else:
            d6 = 0
            details["D6"] = f"BB width {bb_width_pct:.1f}% — expanded"
        # RSI overlay: healthy momentum (50-70) adds small bonus
        if rsi_val is not None and 50 <= float(rsi_val) <= 70:
            d6 = min(d6 + 3, 10)
            details["D6"] += f"; RSI {rsi_val:.0f}"
    else:
        details["D6"] = "Bollinger data unavailable"

    # Extension penalty: price too far above EMA50 reduces score
    extension_penalty = 0
    if close and ema50 and atr > 0:
        extension_atr = (float(close) - float(ema50)) / float(atr)
        if extension_atr > cfg.setup_extension_max_atr:
            overshoot = extension_atr - cfg.setup_extension_max_atr
            extension_penalty = -min(10, round(overshoot * 5))
            details["extension"] = (
                f"Extended {extension_atr:.1f}x ATR above EMA50 — penalty {extension_penalty}"
            )

    raw = d1 + d2 + d3 + d4 + d5 + d6 + extension_penalty
    total = max(0, raw)
    return setup, DimensionScore(d1, d2, d3, d4, d5, d6, extension_penalty, total, details)
