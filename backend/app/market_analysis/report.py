"""Deterministic Phase-1 report. No strategy, score or execution dependencies."""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
from itertools import groupby
from typing import Any

from app.analytics.indicators import Bar, calculate
from app.core.config import Settings
from app.core.tradingdate import MARKET_TZ
from app.market_analysis.models import AnalysisInput

VERSION = "market-analysis.phase1.v1"


def weekly(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    def monday(row: dict[str, Any]) -> datetime:
        local = row["t"].astimezone(MARKET_TZ)
        return datetime.combine(local.date() - timedelta(days=local.weekday()), time.min, MARKET_TZ)

    result = []
    for start, group in groupby(rows, key=monday):
        items = list(group)
        result.append(
            {
                "t": start,
                "open": items[0]["open"],
                "close": items[-1]["close"],
                "high": max(r["high"] for r in items),
                "low": min(r["low"] for r in items),
                "volume": sum(r["volume"] for r in items),
            }
        )
    return result


def state(row: dict[str, Any], interval: str, as_of: datetime, settings: Settings) -> str:
    local = as_of.astimezone(MARKET_TZ)
    stamp = row["t"].astimezone(MARKET_TZ)
    if interval == "5m":
        return "closed" if row["t"] + timedelta(minutes=5) <= as_of else "forming"
    if interval == "W":
        final_at = datetime.combine(
            stamp.date() + timedelta(days=7), settings.daily_bar_final_next_day_ist, MARKET_TZ
        )
        return "finalized" if final_at <= as_of else "forming"
    final_at = datetime.combine(
        stamp.date() + timedelta(days=1), settings.daily_bar_final_next_day_ist, MARKET_TZ
    )
    if as_of >= final_at:
        return "finalized"
    if stamp.date() == local.date() and local.time() < settings.intraday_final_after_ist:
        return "forming"
    return "closed_provisional"


def build_report(
    request: AnalysisInput,
    instrument: dict[str, Any],
    rows: list[dict[str, Any]],
    as_of: datetime,
    generated_at: datetime,
    settings: Settings,
    warnings: list[str],
    observed_at: datetime | None = None,
    quote: dict[str, Any] | None = None,
    chart_limit: int | None = None,
) -> dict[str, Any]:
    interval = {"intraday": "5m", "swing": "D", "positional": "W"}[request.mode]
    current_day_observed = bool(
        rows and rows[-1]["t"].astimezone(MARKET_TZ).date() == as_of.astimezone(MARKET_TZ).date()
    )
    if interval == "W":
        rows = weekly(rows)
    limitations = list(warnings)
    limitations.append("Phase 1: trend evidence only; no entry recommendation or probability.")
    if request.as_of is not None:
        limitations.append(
            "Reconstructed from currently stored history, not a historical data vintage. "
            "Later price adjustments may be reflected. Fetch-time knowledge is not proven."
        )
    if instrument["kind"] == "index":
        limitations.append("No synthetic volume or VWAP is calculated for indices.")
    chart = []
    segment: list[Bar] = []
    incomplete = 0
    unanchored = False
    for row in rows:
        candle_state = state(row, interval, as_of, settings)
        good = interval != "5m" or row.get("minutes") == 5
        if (
            interval == "5m"
            and segment
            and row["t"].astimezone(MARKET_TZ).date()
            == datetime.fromtimestamp(segment[-1].t, MARKET_TZ).date()
            and row["t"].timestamp() - segment[-1].t > 300
        ):
            incomplete += 1
            segment = []
        if interval == "5m" and row.get("session_open") is None:
            unanchored = True
        if not good and candle_state != "forming":
            incomplete += 1
            segment = []
        bar = Bar(
            int(row["t"].timestamp()),
            row["open"],
            row["high"],
            row["low"],
            row["close"],
            row["volume"],
        )
        if candle_state in ("closed", "finalized") and good:
            segment.append(bar)
        chart.append(
            {
                "t": bar.t,
                "open_paisa": bar.open,
                "high_paisa": bar.high,
                "low_paisa": bar.low,
                "close_paisa": bar.close,
                "volume": None if instrument["kind"] == "index" else bar.volume,
                "state": candle_state,
                "complete": good,
                "ema_20_paisa": None,
                "ema_50_paisa": None,
            }
        )
    if incomplete:
        limitations.append(f"{incomplete} incomplete buckets; indicators restart after each gap.")
    if unanchored:
        limitations.append(
            "Some session opens are inferred from observed minutes; calendar coverage is missing."
        )
    values: dict[str, Any] = {}
    if segment:
        series = calculate(segment, settings.analytics_periods)
        values = {key: series[key][-1] for key in series}
        if instrument["kind"] == "index":
            for key in ("volume_sma", "relative_volume", "obv"):
                values[key] = None
        by_t = {bar.t: i for i, bar in enumerate(segment)}
        for point in chart:
            if point["t"] in by_t:
                i = by_t[point["t"]]
                for period in (20, 50):
                    key = f"ema_{period}_paisa"
                    point[key] = series.get(key, [None] * len(segment))[i]
    latest = chart[-1] if chart else None
    evidence = []
    trend = "unavailable"
    if segment:
        close = segment[-1].close
        ema20, ema50 = values.get("ema_20_paisa"), values.get("ema_50_paisa")
        if ema20 is not None and ema50 is not None:
            trend = (
                "bullish"
                if close > ema20 > ema50
                else "bearish"
                if close < ema20 < ema50
                else "mixed"
            )
            evidence.append(
                "Last usable closed candle is above EMA 20 and EMA 50."
                if close > max(ema20, ema50)
                else "Last usable closed candle is below EMA 20 and EMA 50."
                if close < min(ema20, ema50)
                else "Price sits between the moving averages; direction is mixed."
            )
    status = (
        "unavailable"
        if latest is None
        else "partial"
        if warnings or incomplete or unanchored
        else "ok"
    )
    local = as_of.astimezone(MARKET_TZ)
    regular_window = (
        local.weekday() < 5 and time(9, 15) <= local.time() < settings.intraday_final_after_ist
    )
    latest_end = (
        rows[-1].get("last_input_at", rows[-1]["t"]) + timedelta(minutes=1)
        if rows and interval == "5m"
        else observed_at
        if current_day_observed
        else None
    )
    age = max(0, int((as_of - latest_end).total_seconds())) if latest_end else None
    # The quote and the candles run on different clocks: intraday bars are ingested in
    # one batch after the close, so mid-session they are a day behind even while the
    # quote is seconds old. A stale candle series must not mark a verified quote stale.
    bars_stale = bool(
        request.as_of is None
        and interval == "5m"
        and regular_window
        and (age is None or age > settings.analysis_stale_seconds)
    )
    if bars_stale:
        status = "partial" if latest else "unavailable"
        limitations.append(
            "Intraday candles are stale or unavailable; a current technical assessment "
            "cannot be made. Historical readings remain available as evidence."
        )
    quote_age: int | None = None
    quote_stale = False
    if quote is not None and request.as_of is None:
        quote_time = quote.get("last_trade_at") or quote.get("broker_timestamp")
        quote_age = (
            max(0, int((as_of - datetime.fromisoformat(quote_time)).total_seconds()))
            if quote_time
            else None
        )
        if regular_window and (quote_age is None or quote_age > settings.analysis_stale_seconds):
            quote_stale = True
            status = "partial"
            limitations.append(
                "Quote trade time is stale or unverified; "
                "a recent receipt is not proof of a new trade."
            )
    # With no quote the candles are the only price, so their staleness governs.
    delayed = quote_stale if quote is not None else bars_stale
    if delayed and quote is None:
        status = "partial" if latest else "unavailable"
        limitations.append(
            "Live price freshness is not verified; "
            "do not treat the displayed close as a current quote."
        )
    if latest is None:
        headline = "No usable price history"
        action = "Log in to Kite from Admin and retry, or choose an instrument with stored history."
    elif delayed:
        headline = "Stored observations only — current price unverified"
        action = (
            "Check the Kite connection and refresh. "
            "Wait for current data before assessing direction."
        )
    elif bars_stale:
        headline = "Intraday assessment unavailable — candles are stale"
        action = "Wait for current completed candles and refresh the analysis."
    else:
        headline = (
            f"{interval} trend: {trend}"
            if trend != "unavailable"
            else "Price available; trend needs more closed candles"
        )
        action = (
            "Wait for the forming candle to close before treating its move as confirmed."
            if latest["state"] == "forming"
            else "Review the closed-candle evidence; this report does not recommend an entry."
        )
    deferred = {
        name: {"status": "not_implemented", "reason": reason}
        for name, reason in {
            "multi_timeframe": "Phase 2: combined timeframe interpretation.",
            "structure": "Phase 2: dynamic support, resistance and market structure.",
            "volume": "Phase 2: session VWAP and time-of-day volume intelligence.",
            "related_instruments": "Phase 3: sourced constituent, sector and peer relationships.",
            "context": "Phase 3: dated market context and news.",
            "derivatives": "Phase 4: integrated chain and position analysis.",
            "position": "Phase 4: position risks and scenario P&L.",
            "changes": "Phase 5: interpretation of changes across saved snapshots.",
        }.items()
    }
    return {
        "schema_version": 1,
        "engine_version": VERSION,
        "symbol": instrument["symbol"],
        "kind": instrument["kind"],
        "derivatives_available": instrument["derivatives_available"],
        "mode": request.mode,
        "interval": interval,
        "as_of": as_of.astimezone(UTC).isoformat(),
        "generated_at": generated_at.astimezone(UTC).isoformat(),
        "status": status,
        "summary": {"headline": headline, "next_step": action, "evidence": evidence},
        "price": quote
        or {
            "paisa": latest["close_paisa"] if latest else None,
            "bar_at": latest["t"] if latest else None,
            "basis": "last available candle close",
        },
        "freshness": {
            "status": "historical_reconstruction"
            if request.as_of
            else "delayed_or_missing"
            if delayed
            else "observed"
            if regular_window
            else "outside_regular_hours",
            # Two different clocks: the quote can be seconds old while the candles it is
            # charted against are a day behind, because 1m bars land in one batch after
            # the close. Reporting a single "age" conflated them.
            "age_seconds": age,
            "bars_age_seconds": age,
            "bars_stale": bars_stale,
            "quote_age_seconds": quote_age,
            "quote_timestamp": quote.get("broker_timestamp") if quote else None,
            "last_trade_at": quote.get("last_trade_at") if quote else None,
            "bars_through": segment[-1].t if segment else None,
            "session_schedule": "regular_hours_assumed; special sessions not verified",
        },
        "trend": {
            "direction": "unavailable" if bars_stale else trend,
            "basis": "historical readings only; current candles stale"
            if bars_stale
            else "usable closed candles only",
            "latest_closed_at": segment[-1].t if segment else None,
            "values": values,
        },
        "chart": chart[-(chart_limit or settings.analysis_chart_bars) :],
        "limitations": limitations,
        "position_input": request.position.model_dump() if request.position else None,
        "sections": deferred,
        "refresh_seconds": settings.analysis_refresh_seconds,
    }
