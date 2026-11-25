"""Pre-computed entry plans for the v2 daily-long engine.

Each signal bar gets a plan computed from data available *at that close* (causal):
- ATR(14) via Wilder's smoothing (requires 14 prior TRs)
- Absolute stop level: lowest low of N bars (incl. signal bar) minus 0.25*ATR, floor paisa
- Confirmed strict pivot resistance candidates: 2-bar on each side, confirmed by signal date

Nothing here looks forward of the signal bar.  The engine selects the final target from
the candidates at actual entry time (needs the slipped entry price for the 2R check).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction

from app.analytics.indicators import Bar as DailyBar
from app.backtest.signals import Signal

_ATR_PERIOD = 14
# Stop buffer = anchor - ATR * (1/4)
_STOP_ATR_BUFFER = Fraction(1, 4)


@dataclass(frozen=True)
class EntryPlan:
    """Pre-computed at signal close; consumed at next-session entry."""

    stop_paisa: int
    """Absolute stop level in integer paisa.  Always < signal-close price."""

    resistance_candidates: tuple[int, ...]
    """Confirmed strict pivot highs, deduplicated and sorted ascending.
    May be empty; the engine falls back to 2R target when no qualifying resistance exists."""


# ---------------------------------------------------------------------------
# Wilder ATR
# ---------------------------------------------------------------------------


def wilder_atr_series(bars: Sequence[DailyBar], period: int = _ATR_PERIOD) -> dict[int, int]:
    """Wilder ATR in integer paisa keyed by bar timestamp.

    The first value is available at bars[period] (requires period bars of TR history).
    Returns an empty dict when insufficient bars are provided.
    """
    if len(bars) < period + 1:
        return {}
    trs: list[Fraction] = []
    for i in range(1, len(bars)):
        h = bars[i].high
        low = bars[i].low
        pc = bars[i - 1].close
        tr = Fraction(max(h - low, abs(h - pc), abs(low - pc)))
        trs.append(tr)
    if len(trs) < period:
        return {}
    atr: Fraction = sum(trs[:period], Fraction(0)) / period
    result: dict[int, int] = {}
    # atr covers bars[1..period], first readable at bars[period]
    result[bars[period].t] = int(atr)
    for i in range(period, len(trs)):
        atr = (atr * (period - 1) + trs[i]) / period
        result[bars[i + 1].t] = int(atr)
    return result


# ---------------------------------------------------------------------------
# Pivot resistance
# ---------------------------------------------------------------------------


def pivot_resistance_candidates(
    bars: Sequence[DailyBar], signal_idx: int, lookback: int = 252
) -> tuple[int, ...]:
    """Confirmed strict pivot highs visible from bars[signal_idx].

    A pivot high at index i requires:
      bars[i].high > bars[i-1].high AND bars[i-2].high  (2 left neighbours)
      bars[i].high > bars[i+1].high AND bars[i+2].high  (2 right neighbours, confirmed)

    Causality: confirmed only once bars[i+2] has closed, so we search through
    signal_idx - 2.  The lookback window covers at most `lookback` bars before that.
    Returns deduplicated pivot-high prices in ascending order (empty if none found).
    """
    # Last confirmable pivot: signal_idx - 2
    end = signal_idx - 2
    if end < 2:
        return ()
    # Leftmost candidate: need bars[i-2] so i >= 2; cap lookback
    start = max(2, end - lookback + 1)
    pivots: set[int] = set()
    for i in range(start, end + 1):
        h = bars[i].high
        if (
            h > bars[i - 1].high
            and h > bars[i - 2].high
            and h > bars[i + 1].high
            and h > bars[i + 2].high
        ):
            pivots.add(h)
    return tuple(sorted(pivots))


# ---------------------------------------------------------------------------
# Per-signal entry plan
# ---------------------------------------------------------------------------


def compute_entry_plan(
    bars: Sequence[DailyBar],
    signal_idx: int,
    lookback_bars: int,
    atr_series: dict[int, int],
    resistance_lookback: int = 252,
) -> EntryPlan | None:
    """Return plan for a signal at bars[signal_idx], or None if data is insufficient.

    stop = floor(lowest_low_N_bars - ATR14 * 0.25)
    resistance_candidates = confirmed pivot highs from resistance_lookback sessions back.
    Returns None when ATR is unavailable or the computed stop would be <= 0.
    """
    atr = atr_series.get(bars[signal_idx].t)
    if atr is None or atr <= 0:
        return None
    # Lowest low over the N bars ending at (and including) signal_idx
    lb_start = max(0, signal_idx - lookback_bars + 1)
    lowest_low = min(bars[i].low for i in range(lb_start, signal_idx + 1))
    # Stop: floor of (lowest_low - 0.25 * ATR)
    stop = int(Fraction(lowest_low) - _STOP_ATR_BUFFER * Fraction(atr))
    if stop <= 0:
        return None
    candidates = pivot_resistance_candidates(bars, signal_idx, resistance_lookback)
    return EntryPlan(stop_paisa=stop, resistance_candidates=candidates)


def compute_entry_plans(
    bars: Sequence[DailyBar],
    signals: Sequence[Signal],
    spec_strategy_id: str,
    lookback_bars: int,
    atr_series: dict[int, int],
    resistance_lookback: int = 252,
) -> dict[int, EntryPlan]:
    """Pre-compute entry plans for all matching signals; skip those with missing data.

    Returns a dict keyed by signal bar timestamp.
    """
    signal_ts = {s.timestamp for s in signals if s.strategy_id == spec_strategy_id}
    if not signal_ts:
        return {}
    ts_to_idx = {bar.t: idx for idx, bar in enumerate(bars)}
    plans: dict[int, EntryPlan] = {}
    for ts in signal_ts:
        idx = ts_to_idx.get(ts)
        if idx is None:
            continue
        plan = compute_entry_plan(bars, idx, lookback_bars, atr_series, resistance_lookback)
        if plan is not None:
            plans[ts] = plan
    return plans
