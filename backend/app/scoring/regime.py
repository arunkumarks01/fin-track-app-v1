"""Market regime computation from India VIX, FII index-futures OI, and breadth.

Regime inputs:
  R5/R6 — India VIX level and 5-session trend  (already in app.ohlcv_candles)
  R7    — breadth: % of universe equities above SMA50
  R9    — FII index-futures net long share  (app.participant_positions)

The resulting multiplier is applied to the TA + FA portion of the pipeline score.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from app.core.tradingdate import MARKET_TZ, canonical_daily_ts


@dataclass(frozen=True)
class RegimeContext:
    label: str  # 'bull' | 'neutral' | 'caution' | 'bear'
    score: int  # -60 to +60 (summed component scores)
    vix_close_bps: int | None  # VIX * 100 (e.g. 1550 = 15.50)
    vix_regime: str  # 'low' | 'normal' | 'elevated' | 'high'
    breadth_pct: int | None  # % of universe equities whose close > SMA50
    fii_long_bps: int | None  # FII fut_idx_long / (long + short) * 10000
    detail: str


async def compute_regime(conn: Any, as_of: datetime, settings: Any) -> RegimeContext:
    """Compute the market regime from available data as of *as_of*.

    Uses a single readonly connection — safe to call inside a repeatable_read
    transaction alongside other reads.
    """
    cfg = settings.scoring
    score = 0

    trade_date = as_of.astimezone(MARKET_TZ).date()
    # ts < next-day canonical midnight gives us all bars on or before trade_date
    max_ts = canonical_daily_ts(trade_date + timedelta(days=1), MARKET_TZ)

    # --- R5/R6: India VIX level and trend ---
    vix_bps: int | None = None
    vix_regime = "normal"

    vix_latest = await conn.fetchrow(
        """SELECT close_paisa FROM app.ohlcv_candles
           WHERE symbol = 'NSE:INDIA VIX' AND timeframe = '1d' AND ts < $1
           ORDER BY ts DESC LIMIT 1""",
        max_ts,
    )
    # 5 sessions ago for trend direction
    vix_prior = await conn.fetchrow(
        """SELECT close_paisa FROM app.ohlcv_candles
           WHERE symbol = 'NSE:INDIA VIX' AND timeframe = '1d' AND ts < $1
           ORDER BY ts DESC LIMIT 1 OFFSET 4""",
        max_ts,
    )

    if vix_latest and vix_latest["close_paisa"]:
        vix_val = vix_latest["close_paisa"] / 100.0  # paisa -> VIX points
        vix_bps = round(vix_val * 100)

        if vix_val < cfg.regime_vix_low:
            score += 20
            vix_regime = "low"
        elif vix_val < cfg.regime_vix_high:
            score += 5
            vix_regime = "normal"
        elif vix_val < cfg.regime_vix_extreme:
            score -= 10
            vix_regime = "elevated"
        else:
            score -= 20
            vix_regime = "high"

        # R6: VIX trend — falling is bullish
        if vix_prior and vix_prior["close_paisa"]:
            prev_val = vix_prior["close_paisa"] / 100.0
            if prev_val > 0:
                if vix_val < prev_val * 0.95:
                    score += 10
                elif vix_val > prev_val * 1.05:
                    score -= 10

    # --- R9: FII index-futures net long share ---
    fii_long_bps: int | None = None

    fii_row = await conn.fetchrow(
        """SELECT fut_idx_long, fut_idx_short
           FROM app.participant_positions
           WHERE trade_date <= $1 AND kind = 'oi' AND client_type = 'FII'
           ORDER BY trade_date DESC LIMIT 1""",
        trade_date,
    )
    if fii_row:
        long_oi = fii_row["fut_idx_long"] or 0
        short_oi = fii_row["fut_idx_short"] or 0
        total_oi = long_oi + short_oi
        if total_oi > 0:
            long_share = long_oi / total_oi
            fii_long_bps = round(long_share * 10000)
            if fii_long_bps >= cfg.regime_fii_bull_bps:
                score += 15
            elif fii_long_bps <= cfg.regime_fii_bear_bps:
                score -= 15

    # --- R7: Breadth — % of universe equities above SMA50 ---
    breadth_pct: int | None = None

    breadth_row = await conn.fetchrow(
        """
        WITH windowed AS (
          SELECT
            symbol,
            close_paisa,
            AVG(close_paisa::float) OVER (
              PARTITION BY symbol ORDER BY ts
              ROWS BETWEEN 49 PRECEDING AND CURRENT ROW
            ) AS sma50,
            ROW_NUMBER() OVER (PARTITION BY symbol ORDER BY ts DESC) AS rn,
            COUNT(*) OVER (
              PARTITION BY symbol ORDER BY ts
              ROWS BETWEEN 49 PRECEDING AND CURRENT ROW
            ) AS window_count
          FROM app.ohlcv_candles
          WHERE timeframe = '1d'
            AND ts < $1
            AND symbol IN (
              SELECT symbol FROM app.universe WHERE active AND kind = 'equity'
            )
        ),
        latest AS (
          SELECT symbol, close_paisa, sma50, window_count
          FROM windowed
          WHERE rn = 1
        )
        SELECT
          COUNT(*) FILTER (WHERE close_paisa > sma50 AND window_count >= 50)::int AS above,
          COUNT(*) FILTER (WHERE window_count >= 50)::int AS total
        FROM latest
        """,
        max_ts,
    )
    if breadth_row and (breadth_row["total"] or 0) > 0:
        breadth_pct = round(100 * breadth_row["above"] / breadth_row["total"])
        if breadth_pct >= cfg.regime_breadth_bull:
            score += 15
        elif breadth_pct <= cfg.regime_breadth_bear:
            score -= 15

    # --- Classify regime ---
    if score >= 30:
        label = "bull"
    elif score >= 10:
        label = "neutral"
    elif score >= -10:
        label = "caution"
    else:
        label = "bear"

    # Detail string for display
    parts: list[str] = []
    if vix_bps is not None:
        parts.append(f"VIX {vix_bps / 100:.1f} ({vix_regime})")
    if breadth_pct is not None:
        parts.append(f"breadth {breadth_pct}% above SMA50")
    if fii_long_bps is not None:
        parts.append(f"FII long {fii_long_bps / 100:.1f}%")
    detail = "; ".join(parts) if parts else "Regime data unavailable"

    return RegimeContext(
        label=label,
        score=score,
        vix_close_bps=vix_bps,
        vix_regime=vix_regime,
        breadth_pct=breadth_pct,
        fii_long_bps=fii_long_bps,
        detail=detail,
    )
