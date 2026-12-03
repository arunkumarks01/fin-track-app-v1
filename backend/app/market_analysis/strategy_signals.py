"""Evaluate the historical daily signal definitions on finalized daily candles."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from app.analytics.indicators import Bar, calculate
from app.backtest.signals import FIRST_COHORT, SIGNAL_THRESHOLDS
from app.core.config import Settings
from app.market_analysis.report import state
from app.scoring.rules import BUILT_INS, assess


def daily_signals(
    rows: list[dict[str, Any]], as_of: datetime, settings: Settings
) -> dict[str, Any]:
    usable = [r for r in rows if state(r, "D", as_of, settings) == "finalized"]
    bars = [
        Bar(int(r["t"].timestamp()), r["open"], r["high"], r["low"], r["close"], r["volume"])
        for r in usable
    ]
    strategies = [s for s in BUILT_INS if s.id in FIRST_COHORT]
    if len(bars) < 2:
        return {
            "as_of": None,
            "signals": [assess(s, {}, {}, False) for s in strategies],
            "reason": "Insufficient finalized daily history.",
        }
    curves = calculate(bars, settings.analytics_periods)

    def ctx(index: int) -> dict[str, Any]:
        values = {name: series[index] for name, series in curves.items()}
        values.update(close_paisa=bars[index].close, **SIGNAL_THRESHOLDS)
        low, mid, high = (
            values.get("bollinger_lower_paisa"),
            values.get("bollinger_middle_paisa"),
            values.get("bollinger_upper_paisa"),
        )
        values["bollinger_width_pct"] = (
            100 * (high - low) / mid if low is not None and high is not None and mid else None
        )
        # Benchmark alignment is not yet independently verified here.
        values["relative_strength_pct"] = None
        return values

    return {
        "as_of": bars[-1].t,
        "signals": [assess(s, ctx(-1), ctx(-2), False) for s in strategies],
        "reason": (
            "Finalized daily candles. Relative strength requires a verified benchmark "
            "and is unavailable here; no orders are placed."
        ),
    }
