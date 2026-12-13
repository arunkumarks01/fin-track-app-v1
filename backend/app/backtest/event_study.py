"""Descriptive event studies using verified daily observations.

Every study is a plain-English research question translated into a reviewable rule: its
``definition`` (or, for the catalog, its ``parameters``) is inspectable before running it, and
every result reports its own sample size and distribution rather than a single point estimate.
These are descriptive statistics on verified prices, never trading or option returns, and never
a validated probability.
"""

from __future__ import annotations

from datetime import datetime
from itertools import pairwise
from statistics import mean, median, pstdev
from typing import Any, Literal

from app.analytics.indicators import Bar, ema, rsi
from app.core.tradingdate import MARKET_TZ

_SMALL_SAMPLE_THRESHOLD = 30


def _small_sample_or_past_note(n: int) -> str:
    if n < _SMALL_SAMPLE_THRESHOLD:
        return "Small samples are unreliable."
    return "Past gaps do not predict future outcomes."


def _distribution(values: list[float]) -> dict[str, float | None]:
    """Sample size and shape, never a single point estimate alone."""
    if not values:
        return {
            "sample_size": 0,
            "mean": None,
            "median": None,
            "stdev": None,
            "minimum": None,
            "maximum": None,
        }
    return {
        "sample_size": len(values),
        "mean": round(mean(values), 4),
        "median": round(median(values), 4),
        "stdev": round(pstdev(values), 4) if len(values) > 1 else 0.0,
        "minimum": round(min(values), 4),
        "maximum": round(max(values), 4),
    }


def overnight_gap_study(
    bars: tuple[Bar, ...],
    benchmark: dict[int, int],
    *,
    friday_only: bool = False,
    min_close_location: float = 0.0,
) -> dict[str, Any]:
    """Compare consecutive verified exchange sessions; never bridge a missing stock session."""
    sessions = sorted(benchmark)
    stock = {b.t: b for b in bars}
    observations: list[dict[str, Any]] = []
    skipped_missing = 0
    for current_ts, next_ts in pairwise(sessions):
        current, following = stock.get(current_ts), stock.get(next_ts)
        if current is None or following is None:
            skipped_missing += 1
            continue
        if current.close <= 0 or current.high < current.low:
            continue
        day = datetime.fromtimestamp(current_ts, MARKET_TZ).date()
        if friday_only and day.weekday() != 4:
            continue
        # A zero range has no meaningful closing location.
        if current.high == current.low:
            continue
        location = (current.close - current.low) / (current.high - current.low)
        if location < min_close_location:
            continue
        observations.append(
            {
                "signal_date": day.isoformat(),
                "next_session": datetime.fromtimestamp(next_ts, MARKET_TZ).date().isoformat(),
                "close_paisa": current.close,
                "next_open_paisa": following.open,
                "gap_pct": round(100 * (following.open / current.close - 1), 4),
                "close_location_pct": round(100 * location, 2),
            }
        )
    gaps = [row["gap_pct"] for row in observations]
    up = sum(gap > 0 for gap in gaps)
    down = sum(gap < 0 for gap in gaps)
    dist = _distribution(gaps)
    return {
        "definition": {
            "event": "stock close to next verified session open",
            "friday_only": friday_only,
            "minimum_close_location_pct": round(min_close_location * 100, 2),
        },
        "sample_size": len(gaps),
        "gap_up_count": up,
        "gap_down_count": down,
        "unchanged_count": len(gaps) - up - down,
        "gap_up_pct": round(100 * up / len(gaps), 2) if gaps else None,
        "gap_down_pct": round(100 * down / len(gaps), 2) if gaps else None,
        "average_gap_pct": round(mean(gaps), 4) if gaps else None,
        "average_gap_up_pct": round(mean([g for g in gaps if g > 0]), 4) if up else None,
        "average_gap_down_pct": round(mean([g for g in gaps if g < 0]), 4) if down else None,
        "minimum_gap_pct": min(gaps) if gaps else None,
        "maximum_gap_pct": max(gaps) if gaps else None,
        "median_gap_pct": dist["median"],
        "stdev_gap_pct": dist["stdev"],
        "skipped_missing_session_pairs": skipped_missing,
        "observations": observations,
        "limitations": [
            "Descriptive stock price gaps, not trading or option returns; costs are not included.",
            "Only dates with verified NSE stock data and a benchmark session are included.",
            "Benchmark dates are not checked against an exchange calendar; "
            "consecutive available dates may span a missing session.",
            "Unadjusted prices can reflect corporate actions; inspect individual observations.",
            _small_sample_or_past_note(len(gaps)),
        ],
    }


def _forward_return_study(
    bars: tuple[Bar, ...],
    benchmark: dict[int, int],
    horizon_sessions: int,
    signal_at: Any,
    *,
    event: str,
    definition: dict[str, Any],
    limitation: str,
) -> dict[str, Any]:
    """Shared engine: find signal sessions, measure the forward return to the Nth verified
    session after, never bridging a missing stock session on either end. ``signal_at(i, bars)``
    decides whether ``bars[i]`` is a signal day using only bars up to and including ``i``
    (causal — no look-ahead into the outcome it is being measured against)."""
    if horizon_sessions < 1:
        raise ValueError("horizon_sessions must be at least 1")
    sessions = sorted(benchmark)
    stock = {b.t: b for b in bars}
    position = {b.t: i for i, b in enumerate(bars)}
    observations: list[dict[str, Any]] = []
    skipped_missing = 0
    for idx in range(len(sessions) - horizon_sessions):
        current_ts, future_ts = sessions[idx], sessions[idx + horizon_sessions]
        current, following = stock.get(current_ts), stock.get(future_ts)
        bar_idx = position.get(current_ts)
        if current is None or following is None or bar_idx is None:
            skipped_missing += 1
            continue
        if current.close <= 0 or following.close <= 0:
            continue
        if not signal_at(bar_idx, bars):
            continue
        day = datetime.fromtimestamp(current_ts, MARKET_TZ).date()
        observations.append(
            {
                "signal_date": day.isoformat(),
                "outcome_session": datetime.fromtimestamp(future_ts, MARKET_TZ).date().isoformat(),
                "signal_close_paisa": current.close,
                "outcome_close_paisa": following.close,
                "forward_return_pct": round(100 * (following.close / current.close - 1), 4),
            }
        )
    returns = [row["forward_return_pct"] for row in observations]
    dist = _distribution(returns)
    up = sum(r > 0 for r in returns)
    down = sum(r < 0 for r in returns)
    return {
        "definition": {"event": event, "horizon_sessions": horizon_sessions, **definition},
        **dist,
        "up_count": up,
        "down_count": down,
        "unchanged_count": len(returns) - up - down,
        "skipped_missing_session_pairs": skipped_missing,
        "observations": observations,
        "limitations": [
            "Descriptive stock price returns, not trading or option returns; "
            "costs are not included.",
            "Only dates with verified NSE stock data and a benchmark session are included; "
            "a missing stock or benchmark session is skipped, never bridged.",
            "Unadjusted prices can reflect corporate actions; inspect individual observations.",
            limitation,
            _small_sample_or_past_note(len(returns)),
        ],
    }


def rsi_extension_study(
    bars: tuple[Bar, ...],
    benchmark: dict[int, int],
    *,
    period: int = 14,
    direction: Literal["oversold", "overbought"] = "oversold",
    threshold: float = 30.0,
    horizon_sessions: int = 1,
) -> dict[str, Any]:
    """Research question: after RSI(period) first crosses into oversold/overbought territory,
    what is the distribution of forward returns over the next N verified sessions?"""
    closes = [b.close for b in bars]
    series = rsi(closes, period)

    def signal(i: int, _bars: tuple[Bar, ...]) -> bool:
        if i == 0:
            return False
        current, prior = series[i], series[i - 1]
        if current is None or prior is None:
            return False
        if direction == "oversold":
            return current < threshold <= prior
        return current > threshold >= prior

    return _forward_return_study(
        bars,
        benchmark,
        horizon_sessions,
        signal,
        event=f"RSI({period}) first crosses {direction} of {threshold}",
        definition={"rsi_period": period, "direction": direction, "threshold": threshold},
        limitation="RSI is computed on the stock's own close series; any gap in that series shifts "
        "the smoothing and is a known approximation, not a recomputed live indicator.",
    )


def ema_extension_study(
    bars: tuple[Bar, ...],
    benchmark: dict[int, int],
    *,
    period: int = 20,
    extension_pct: float = 5.0,
    direction: Literal["above", "below"] = "above",
    horizon_sessions: int = 1,
) -> dict[str, Any]:
    """Research question: after the close first extends more than extension_pct% above/below its
    EMA(period), what is the distribution of forward returns over the next N verified sessions
    (does the extension revert or continue)?"""
    closes = [b.close for b in bars]
    series = ema(closes, period)

    def signal(i: int, _bars: tuple[Bar, ...]) -> bool:
        base = series[i]
        prior = series[i - 1] if i > 0 else None
        if i == 0 or base is None or prior is None or base <= 0 or prior <= 0:
            return False
        extension = 100 * (closes[i] - base) / base
        prior_extension = 100 * (closes[i - 1] - prior) / prior
        if direction == "above":
            return extension >= extension_pct > prior_extension
        return extension <= -extension_pct < prior_extension

    return _forward_return_study(
        bars,
        benchmark,
        horizon_sessions,
        signal,
        event=f"Close first extends {direction} EMA({period}) by {extension_pct}%",
        definition={"ema_period": period, "extension_pct": extension_pct, "direction": direction},
        limitation="EMA is computed on the stock's own close series; a gap in that series shifts "
        "the average and is a known approximation.",
    )


def retest_study(
    bars: tuple[Bar, ...],
    benchmark: dict[int, int],
    *,
    lookback_sessions: int = 20,
    tolerance_pct: float = 1.0,
    level: Literal["high", "low"] = "high",
    horizon_sessions: int = 1,
) -> dict[str, Any]:
    """Research question: when the close first returns to within tolerance_pct% of its own
    lookback_sessions high/low (without having closed beyond it in between), what is the
    distribution of forward returns over the next N verified sessions?"""

    def signal(i: int, b: tuple[Bar, ...]) -> bool:
        if i < lookback_sessions:
            return False
        window = b[i - lookback_sessions : i]
        extreme = max(x.close for x in window) if level == "high" else min(x.close for x in window)
        if extreme <= 0:
            return False
        distance = 100 * (b[i].close - extreme) / extreme
        beyond = b[i].close > extreme if level == "high" else b[i].close < extreme
        within_tolerance = abs(distance) <= tolerance_pct
        return within_tolerance and not beyond

    return _forward_return_study(
        bars,
        benchmark,
        horizon_sessions,
        signal,
        event=f"Close retests its {lookback_sessions}-session {level} within {tolerance_pct}%",
        definition={
            "lookback_sessions": lookback_sessions,
            "tolerance_pct": tolerance_pct,
            "level": level,
        },
        limitation="The lookback extreme is the stock's own close series, not intraday high/low, "
        "and does not check whether the level was itself reliably traded.",
    )


def closing_momentum_study(
    bars: tuple[Bar, ...],
    benchmark: dict[int, int],
    *,
    min_close_location: float = 0.8,
    horizon_sessions: int = 1,
) -> dict[str, Any]:
    """Research question: after a session closes in the top (or, with min_close_location
    negative-flagged via direction, bottom) of its own range, what is the distribution of
    forward returns over the next N verified sessions — does a strong close predict
    continuation rather than just a bigger overnight gap?"""

    def signal(i: int, b: tuple[Bar, ...]) -> bool:
        bar = b[i]
        if bar.high <= bar.low:
            return False
        location = (bar.close - bar.low) / (bar.high - bar.low)
        return location >= min_close_location

    return _forward_return_study(
        bars,
        benchmark,
        horizon_sessions,
        signal,
        event=f"Session closes in top {round(100 * (1 - min_close_location))}% of its range",
        definition={"minimum_close_location_pct": round(min_close_location * 100, 2)},
        limitation="Closing location uses the stock's own daily high/low, not volume-weighted "
        "strength, and is distinct from the overnight-gap study's gap magnitude.",
    )


def day_of_week_effect_study(
    bars: tuple[Bar, ...],
    benchmark: dict[int, int],
    *,
    signal_weekday: Literal["monday", "friday"] = "friday",
    horizon_sessions: int = 1,
) -> dict[str, Any]:
    """Research question: restricted to sessions falling on the given weekday, what is the
    distribution of forward returns over the next N verified sessions (the classic
    Friday/Monday-effect question)?"""
    weekday_num = 0 if signal_weekday == "monday" else 4

    def signal(i: int, b: tuple[Bar, ...]) -> bool:
        return datetime.fromtimestamp(b[i].t, MARKET_TZ).weekday() == weekday_num

    return _forward_return_study(
        bars,
        benchmark,
        horizon_sessions,
        signal,
        event=f"Session falls on a {signal_weekday}",
        definition={"signal_weekday": signal_weekday},
        limitation="Calendar weekday is read from the verified session timestamp; "
        "holiday-shifted weeks are not treated specially.",
    )


EVENT_STUDY_CATALOG: tuple[dict[str, Any], ...] = (
    {
        "id": "overnight-gap",
        "question": "How big is the overnight gap from close to next open, and does it differ "
        "on Fridays or after a strong close?",
        "parameters": {
            "friday_only": "bool, default false",
            "min_close_location": "0.0-1.0, default 0.0 (filters to sessions closing in the "
            "top (1 - value) of their own range)",
        },
    },
    {
        "id": "rsi-extension",
        "question": "After RSI first crosses into oversold/overbought territory, what happens "
        "to price over the next N sessions?",
        "parameters": {
            "period": "RSI lookback, default 14",
            "direction": "oversold | overbought, default oversold",
            "threshold": "RSI level, default 30",
            "horizon_sessions": "forward sessions measured, default 1",
        },
    },
    {
        "id": "ema-extension",
        "question": "After price first extends a given percentage away from its own EMA, does "
        "it revert or continue over the next N sessions?",
        "parameters": {
            "period": "EMA lookback, default 20",
            "extension_pct": "percent extension that defines the signal, default 5.0",
            "direction": "above | below, default above",
            "horizon_sessions": "forward sessions measured, default 1",
        },
    },
    {
        "id": "retest",
        "question": "When price first returns to within a tolerance of its own recent high/low "
        "without breaking it, what happens next?",
        "parameters": {
            "lookback_sessions": "window defining the high/low, default 20",
            "tolerance_pct": "how close counts as a retest, default 1.0",
            "level": "high | low, default high",
            "horizon_sessions": "forward sessions measured, default 1",
        },
    },
    {
        "id": "closing-momentum",
        "question": "Does a session that closes strongly in the top of its own range predict "
        "continuation over the next N sessions?",
        "parameters": {
            "min_close_location": "0.0-1.0, default 0.8",
            "horizon_sessions": "forward sessions measured, default 1",
        },
    },
    {
        "id": "day-of-week",
        "question": "Do sessions falling on a given weekday (classically Friday or Monday) show "
        "a different forward-return distribution?",
        "parameters": {
            "signal_weekday": "monday | friday, default friday",
            "horizon_sessions": "forward sessions measured, default 1",
        },
    },
)
