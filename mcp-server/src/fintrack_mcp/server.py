"""FinTrack MCP server — read-only market intelligence and paper-trading context for NSE.

Implements the full FinTrack MCP tool spec.  All tools return structured JSON with
schema_version, as_of (IST), timezone, market_status, warnings and missing_fields.

Configuration (environment variables):
  FINTRACK_BASE_URL   — e.g. https://fintrack.arunkumarks.com  (no trailing slash)
  FINTRACK_API_TOKEN  — API_AUTH_TOKEN from the backend .env
"""

from __future__ import annotations

import os
from datetime import UTC, datetime, time
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

import httpx
from mcp.server.mcpserver import MCPServer

_BASE_URL = os.environ.get("FINTRACK_BASE_URL", "http://127.0.0.1:8000")
_TOKEN = os.environ.get("FINTRACK_API_TOKEN", "")
_TZ = ZoneInfo("Asia/Kolkata")

# NSE index symbols → F&O underlying symbol used in bhavcopy and option chain.
_FO_UNDERLYING: dict[str, str] = {
    "NIFTY 50": "NIFTY",
    "NIFTY50": "NIFTY",
    "NIFTY BANK": "BANKNIFTY",
    "NIFTYBANK": "BANKNIFTY",
    "BANKNIFTY": "BANKNIFTY",
    "NIFTY FIN SERVICE": "FINNIFTY",
    "FINNIFTY": "FINNIFTY",
    "NIFTY MID SELECT": "MIDCPNIFTY",
    "NIFTY NEXT 50": "NIFTYNXT50",
    "INDIA VIX": "INDIAVIX",
}


def _bar_date(bar: dict[str, Any] | None) -> Any:
    """The IST trading date of a bar. Daily bars are stamped 00:00 IST of their date."""
    if not bar or bar.get("t") is None:
        return None
    return datetime.fromtimestamp(bar["t"], _TZ).date()


def _prev_close_before(daily_bars: list[dict[str, Any]], ref_date: Any) -> int | None:
    """Close of the newest daily session STRICTLY BEFORE ref_date.

    Indexing off the end instead (bars[-2]) is only right when the newest stored bar is
    the displayed one. A 1d bar is final only the next morning, so mid-session the newest
    stored bar is already the prior close and bars[-2] silently reports the session before
    that. Anchoring to the displayed bar's own date is correct for a live tick, a stored
    1m bar of any age, and the daily-close fallback alike.
    """
    if ref_date is None:
        return None
    for bar in reversed(daily_bars):
        day = _bar_date(bar)
        if day is not None and day < ref_date:
            close = bar.get("c")
            return int(close) if close is not None else None
    return None


def _fo_underlying(symbol: str) -> str:
    """Convert NSE:NIFTY BANK → BANKNIFTY, NSE:RELIANCE → RELIANCE."""
    ts = symbol.split(":", 1)[-1] if ":" in symbol else symbol
    return _FO_UNDERLYING.get(ts.upper(), ts.upper())


mcp = MCPServer("FinTrack")

SCHEMA_VERSION = "fintrack-mcp.v1"


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def _client() -> httpx.AsyncClient:
    headers = {"Authorization": f"Bearer {_TOKEN}"} if _TOKEN else {}
    return httpx.AsyncClient(base_url=_BASE_URL, headers=headers, timeout=60.0)


def _now_ist() -> str:
    return datetime.now(UTC).astimezone(_TZ).isoformat()


def _market_status(now_ist: datetime | None = None) -> str:
    t = (now_ist or datetime.now(UTC).astimezone(_TZ)).time()
    if time(9, 15) <= t <= time(15, 30):
        return "open"
    if time(15, 30) < t <= time(16, 0):
        return "post_close"
    return "closed"


def _wrap(
    data: Any, warnings: list[str] | None = None, missing: list[str] | None = None
) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "as_of": _now_ist(),
        "timezone": "Asia/Kolkata",
        "market_status": _market_status(),
        "data": data,
        "warnings": warnings or [],
        "missing_fields": missing or [],
    }


async def _get(http: httpx.AsyncClient, path: str, **params: Any) -> Any:
    resp = await http.get(
        path, params={k: v for k, v in params.items() if v is not None}
    )
    resp.raise_for_status()
    return resp.json()


def _indicator_readiness(
    data: dict[str, Any], interval: str, latest_values: dict[str, Any]
) -> dict[str, Any]:
    """Describe technical-data readiness without implying a live trade is safe."""
    intraday = interval in ("1m", "3m", "5m", "15m", "30m", "1h")
    freshness = data.get("freshness") or {}
    status = data.get("status")
    reasons: list[str] = []
    if freshness.get("stale") is True:
        state = "withheld"
        reasons.append("Candle data is stale or unavailable for the expected session.")
    elif status and status not in ("ok",):
        state = "withheld"
        reasons.append(f"Indicator data is not usable: {status}.")
    elif freshness.get("stale") is not False or not status:
        state = "unverified"
        reasons.append("Candle freshness or indicator status was not provided.")
    elif intraday and _market_status() == "open":
        state = "unverified"
        reasons.append(
            "Within-session candle freshness has not been validated against an interval-specific threshold."
        )
    else:
        state = "available"

    supplementary_missing = []
    if intraday:
        for name, field in (
            ("vwap", "vwap_paisa"),
            ("opening_range", "opening_range_high_paisa"),
        ):
            if latest_values.get(field) is None:
                supplementary_missing.append(name)
    return {
        "technical_assessment": state,
        "critical_reasons": reasons,
        "supplementary_missing": supplementary_missing,
        "live_trade_assessment": "unverified",
        "note": "Indicator readiness does not verify a live price or other inputs required for a trade.",
    }


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------


@mcp.tool()
async def get_trading_context(
    symbol: str,
    horizon: str = "intraday",
    timeframes: str = "5m,D",
    expiry: str | None = None,
    as_of: str | None = None,
) -> dict[str, Any]:
    """Primary entry point. Returns consolidated market, technical, derivative and
    paper-position context for one instrument in a single call.

    Args:
        symbol:     Canonical instrument symbol, e.g. NSE:NIFTY BANK, NSE:RELIANCE.
        horizon:    'premarket', 'intraday', or 'swing'.  Controls which sections are included.
        timeframes: Comma-separated intervals to include, e.g. '1m,5m,15m,D'.
        expiry:     Optional expiry date (YYYY-MM-DD) for derivative context.
        as_of:      Optional ISO-8601 timestamp for historical reconstruction.

    Returns a compact summary with:
      - Price and freshness
      - Trend direction and key EMA/ATR values across each requested timeframe
      - Multi-timeframe agreement
      - Market structure (support/resistance, breakout status)
      - Volume context (VWAP, relative volume)
      - Strategy signals
      - Paper positions for this instrument (if any)
      - Open paper orders for this instrument (if any)
      - Market regime (VIX, breadth, FII bias)
      - Explicit missing coverage and warnings
    """
    sym = symbol.upper()
    mode = "swing" if horizon == "swing" else "intraday"
    warnings: list[str] = []
    missing: list[str] = []

    # Parse the requested timeframes — default to 5m+D so existing callers are unaffected.
    requested_tfs = [t.strip() for t in timeframes.split(",") if t.strip()] or [
        "5m",
        "D",
    ]
    intraday_tfs = [t for t in requested_tfs if t not in ("D", "W")]
    is_market_open = _market_status() == "open"

    async with _client() as http:
        # Core market analysis (structure, volume, signals)
        try:
            analysis_resp = await http.post(
                "/api/market-analysis/analyze",
                json={"symbol": sym, "mode": mode},
            )
            analysis_resp.raise_for_status()
            analysis = analysis_resp.json()
        except Exception as exc:
            warnings.append(f"Market analysis unavailable: {exc}")
            analysis = {}

        # Live price: the tick capture is the only source current during the session.
        live_price: dict[str, Any] | None = None
        try:
            q_resp = await http.get("/api/data/quote", params={"symbols": sym})
            q_resp.raise_for_status()
            q_json = q_resp.json()
            tick = q_json.get("quotes", {}).get(sym)
            if tick and tick.get("ltp_paisa"):
                live_price = {
                    "last_paisa": tick["ltp_paisa"],
                    "bid_paisa": tick.get("bid_paisa"),
                    "ask_paisa": tick.get("ask_paisa"),
                    "volume": tick.get("volume"),
                    "bar_ts": tick.get("ts"),
                    "data_age_seconds": tick.get("age_seconds"),
                    "interval": "tick",
                    "source": "live_tick_capture",
                    "capture_connected": q_json.get("capture_connected"),
                }
                if not q_json.get("capture_connected"):
                    warnings.append(
                        f"Tick capture is not connected — this price is "
                        f"{tick.get('age_seconds')}s old and will not update."
                    )
        except Exception:
            missing.append("live_tick_price")

        # Per-timeframe indicators for every requested interval.
        tf_indicators: dict[str, Any] = {}
        for tf in requested_tfs:
            try:
                # Ask for the running session's completed bars on intraday timeframes.
                # The backend ignores this for non-tracked symbols and daily intervals,
                # and labels whatever it returns, so it is safe to request always.
                tf_data = await _get(
                    http,
                    "/api/analytics/indicators",
                    symbol=sym,
                    interval=tf,
                    count=50,
                    provisional="true" if tf != "D" else "false",
                )
                # Rows are {t, usable_bars, status, values:{...}} — the indicator
                # numbers are nested under "values" and carry _paisa/_pct suffixes.
                rows = tf_data.get("rows", [])
                latest_bar = rows[-1] if rows else {}
                vals = latest_bar.get("values") or {}
                tf_indicators[tf] = {
                    "interval": tf,
                    "bar_count": len(rows),
                    "latest": {
                        "ts": latest_bar.get("t"),
                        "bar_status": latest_bar.get("status"),
                        "usable_bars": latest_bar.get("usable_bars"),
                        "ema_20_paisa": vals.get("ema_20_paisa"),
                        "ema_50_paisa": vals.get("ema_50_paisa"),
                        "ema_200_paisa": vals.get("ema_200_paisa"),
                        "sma_20_paisa": vals.get("sma_20_paisa"),
                        "rsi_pct": vals.get("rsi_pct"),
                        "atr_paisa": vals.get("atr_paisa"),
                        "adx": vals.get("adx"),
                        "macd_paisa": vals.get("macd_paisa"),
                        "macd_signal_paisa": vals.get("macd_signal_paisa"),
                        "bollinger_upper_paisa": vals.get("bollinger_upper_paisa"),
                        "bollinger_lower_paisa": vals.get("bollinger_lower_paisa"),
                    },
                    # Analytics deliberately excludes the unfinished day, so these say
                    # which session the indicators actually reach.
                    "latest_benchmark_session": tf_data.get("latest_benchmark_session"),
                    "behind_benchmark": tf_data.get("behind_benchmark"),
                    "status": tf_data.get("status"),
                    # Provisional means the running session is included; its bars are
                    # complete but the session is not, so readings can still change.
                    "provisional": tf_data.get("provisional"),
                    "basis": tf_data.get("basis"),
                    "latest_candle_ts": tf_data.get("latest_candle_ts"),
                    "completed_bars_through": tf_data.get("completed_bars_through"),
                }
            except Exception as exc:
                tf_indicators[tf] = {"interval": tf, "error": str(exc)}
                missing.append(f"indicators_{tf}")

        # Paper positions for this symbol
        try:
            account_resp = await http.get("/api/paper/accounts/2")
            account_resp.raise_for_status()
            account_data = account_resp.json()
            positions = [
                p for p in account_data.get("positions", []) if p.get("symbol") == sym
            ]
            pending_orders = [
                o
                for o in account_data.get("orders", [])
                if o.get("symbol") == sym
                and o.get("status") in ("pending", "partially_filled")
            ]
        except Exception as exc:
            warnings.append(f"Paper account unavailable: {exc}")
            positions = []
            pending_orders = []

        # Regime from latest swing scan
        try:
            scans_resp = await http.get("/api/scoring/scans?mode=swing")
            scans_resp.raise_for_status()
            regime = (scans_resp.json().get("latest") or {}).get("regime")
        except Exception:
            regime = None
            missing.append("market_regime")

    trend = analysis.get("trend", {})
    structure = analysis.get("structure", {})
    vol = analysis.get("volume_context", {})
    summary = analysis.get("summary", {})
    mtf = analysis.get("multi_timeframe", {})
    signals = analysis.get("strategy_signals", {})
    analysis_price = analysis.get("price", {})

    # Compose the price block: prefer the live tick, else the stored analysis price.
    price_block: dict[str, Any]
    if live_price:
        price_block = {**live_price, "currency": "INR_paisa"}
    else:
        price_block = {
            "last_paisa": analysis_price.get("last_paisa"),
            "basis": analysis_price.get("basis"),
            "source": "market_analysis_stored_candle",
            "currency": "INR_paisa",
        }
        if is_market_open:
            warnings.append(
                "No live tick for this symbol. The shown price is from stored candles, "
                "which hold yesterday's close during market hours (1m bars batch-load "
                "at 16:40 IST; NIFTY 50 and NIFTY BANK are the exception and refresh "
                "every 5 minutes intraday)."
            )

    if is_market_open:
        warnings.append(
            "The indicators in trend/per_timeframe are computed from STORED bars, which "
            "for most symbols do not include today's session until the 16:40 IST ingest "
            "(NIFTY 50 / NIFTY BANK refresh every 5 minutes intraday instead). Only price "
            "(from the tick capture) is live."
        )

    if horizon == "premarket" and _market_status() != "closed":
        warnings.append(
            "Pre-market horizon requested but market is currently open or in post-close."
        )

    if expiry:
        missing.append(
            "derivatives_context — use get_option_chain or get_futures_data for expiry-specific data"
        )

    return _wrap(
        {
            "symbol": sym,
            "horizon": horizon,
            "analysis_id": analysis.get("analysis_id"),
            "status": analysis.get("status", "unavailable"),
            "price": price_block,
            "freshness": analysis.get("freshness"),
            "timeframes_requested": requested_tfs,
            "per_timeframe": tf_indicators,
            "trend": {
                "direction": trend.get("direction"),
                "ema_20_paisa": trend.get("values", {}).get("ema_20_paisa"),
                "ema_50_paisa": trend.get("values", {}).get("ema_50_paisa"),
                "atr_paisa": trend.get("values", {}).get("atr_paisa"),
                "rsi_pct": trend.get("values", {}).get("rsi_pct"),
                "adx": trend.get("values", {}).get("adx"),
            },
            "multi_timeframe": {
                "agreement": mtf.get("agreement"),
                "timeframes": mtf.get("timeframes", []),
                "basis": mtf.get("basis"),
                "note": (
                    "Bull/bear agreement across intraday and daily timeframes. This section's "
                    "daily values come from a DIFFERENT engine than per_timeframe['D'] above "
                    "(the market-analysis report, not /api/analytics/indicators), and may "
                    "anchor to a different last session: when the official Kite daily close "
                    "for the latest session is not yet available, this section may fall back "
                    "to a same-day self-observed bar one session more recent than "
                    "per_timeframe's strictly-finalized basis. Expect the two sections' daily "
                    "EMA/RSI to diverge slightly in that case — neither is wrong, they answer "
                    "'as of which session?' differently. Check each section's own basis/status "
                    "field rather than assuming they agree."
                ),
            },
            "structure": {
                "status": structure.get("status"),
                "reason": structure.get("reason"),
                "levels": structure.get("levels", []),
                "consolidation": structure.get("consolidation"),
            },
            "volume": {
                "status": vol.get("status"),
                "reason": vol.get("reason"),
                "vwap_paisa": vol.get("vwap_paisa"),
                "relative_volume": vol.get("relative_volume"),
                "note": "VWAP is approximate intraday estimate; not tick-precise.",
            },
            "summary": {
                "headline": summary.get("headline"),
                "next_step": summary.get("next_step"),
                "evidence": summary.get("evidence", []),
            },
            "strategy_signals": signals,
            "derivatives_available": analysis.get("derivatives_available"),
            "paper_positions": positions,
            "paper_pending_orders": pending_orders,
            "market_regime": regime,
            "limitations": analysis.get("limitations", []),
        },
        warnings=warnings,
        missing=missing,
    )


@mcp.tool()
async def resolve_instrument(
    symbol: str,
    exchange: str = "NSE",
    expiry: str | None = None,
    strike: float | None = None,
    option_type: str | None = None,
) -> dict[str, Any]:
    """Resolve a symbol to its canonical instrument record — segment, lot size, tick size, expiry.

    Args:
        symbol:      Trading symbol, e.g. NIFTY BANK, RELIANCE, BANKNIFTY.
        exchange:    Exchange prefix — NSE (default), NFO, BSE.
        expiry:      Optional expiry date (YYYY-MM-DD) for futures or options.
        strike:      Optional strike price in rupees for options.
        option_type: 'CE' or 'PE' for options.

    Returns canonical symbol, instrument type, lot size, tick size, and expiry if applicable.
    For ambiguous queries, returns multiple matches with disambiguation hints.
    """
    warnings: list[str] = []
    missing: list[str] = []

    query = symbol.upper()
    if exchange.upper() == "NFO" or expiry or strike is not None or option_type:
        params: dict[str, Any] = {"underlying": _fo_underlying(query)}
        if expiry:
            params["expiry"] = expiry
        if strike is not None:
            paisa = Decimal(str(strike)) * 100
            if paisa != paisa.to_integral_value() or paisa < 0:
                return _wrap(
                    None,
                    warnings=["Strike must be a nonnegative paisa amount."],
                    missing=["instrument"],
                )
            params["strike_paisa"] = int(paisa)
        if option_type:
            params["option_type"] = option_type.upper()
        async with _client() as http:
            try:
                resp = await http.get("/api/data/resolve-derivative", params=params)
                if resp.status_code == 404:
                    return _wrap(
                        None,
                        warnings=[
                            "No matching NFO contract in the current instrument master."
                        ],
                        missing=["instrument"],
                    )
                resp.raise_for_status()
                return _wrap({"query": query, "exchange": "NFO", **resp.json()})
            except Exception as exc:
                return _wrap(
                    None,
                    warnings=[f"Derivative resolution failed: {exc}"],
                    missing=["instrument"],
                )

    async with _client() as http:
        try:
            resp = await http.get("/api/market-analysis/symbols", params={"q": query})
            resp.raise_for_status()
            symbols = resp.json().get("symbols", [])
        except Exception as exc:
            return _wrap(
                None, warnings=[f"Symbol search failed: {exc}"], missing=["instrument"]
            )

    # Filter by exchange prefix
    full_sym = f"{exchange.upper()}:{query}"
    exact = [s for s in symbols if s["symbol"] == full_sym]
    candidates = exact if exact else symbols

    if not candidates:
        return _wrap(
            None,
            warnings=[f"No instruments found matching '{symbol}' on {exchange}."],
            missing=["instrument"],
        )

    return _wrap(
        {
            "query": query,
            "exchange": exchange,
            "matches": candidates[:10],
            "note": "symbol field is in EXCHANGE:TRADINGSYMBOL format used by all FinTrack tools.",
        },
        warnings=warnings,
        missing=missing,
    )


@mcp.tool()
async def get_market_snapshot(
    symbols: str,
) -> dict[str, Any]:
    """Get the latest available price, OHLC and volume for one or more instruments.

    Args:
        symbols: Comma-separated symbols in EXCHANGE:TRADINGSYMBOL format,
                 e.g. 'NSE:NIFTY BANK,NSE:RELIANCE,NSE:TCS'.

    Returns last price, prior close, change, volume and timestamp for each symbol.
    During market hours the price comes from the live tick capture (seconds old) and
    carries data_age_seconds; outside it, from the last stored candle.
    """
    warnings: list[str] = []
    missing: list[str] = []
    results: dict[str, Any] = {}
    is_open = _market_status() == "open"
    wanted = [s.strip().upper() for s in symbols.split(",") if s.strip()]

    # Live ticks are the only source with today's prices while the session runs.
    live_quotes: dict[str, Any] = {}
    capture_connected = False
    async with _client() as http:
        try:
            q = await _get(http, "/api/data/quote", symbols=",".join(wanted))
            live_quotes = q.get("quotes", {})
            capture_connected = bool(q.get("capture_connected"))
        except Exception:
            pass

    async with _client() as http:
        for sym in wanted:
            try:
                # Use the candle service for OHLC: the indicators endpoint's rows carry
                # only indicator values under "values", with no close price at all.
                daily = await _get(
                    http, "/api/data/candles", symbol=sym, interval="D", count=4
                )
                daily_bars = daily.get("bars", [])
                daily_latest = daily_bars[-1] if daily_bars else None
                # Each branch below shows a different price, so each needs the close of the
                # session before ITS OWN date — resolved per branch, never by end-indexing.
                prev_close = _prev_close_before(daily_bars, datetime.now(_TZ).date())

                entry: dict[str, Any] = {"symbol": sym}

                # A live tick, when capture is running, is the only price that is current.
                tick = live_quotes.get(sym)
                if tick and tick.get("ltp_paisa"):
                    tick_age = tick.get("age_seconds")
                    entry.update(
                        {
                            "last_paisa": tick["ltp_paisa"],
                            "avg_price_paisa": tick.get("atp_paisa"),
                            "volume": tick.get("volume"),
                            "oi": tick.get("oi"),
                            "bid_paisa": tick.get("bid_paisa"),
                            "ask_paisa": tick.get("ask_paisa"),
                            "buy_qty": tick.get("buy_qty"),
                            "sell_qty": tick.get("sell_qty"),
                            "bar_ts": tick.get("ts"),
                            "data_age_seconds": tick_age,
                            "interval": "tick",
                            "source": "live_tick_capture",
                            "prev_close_paisa": prev_close,
                            "change_vs_prev_close_bps": (
                                round(
                                    (tick["ltp_paisa"] - prev_close)
                                    * 10000
                                    // prev_close
                                )
                                if prev_close
                                else None
                            ),
                        }
                    )
                    if not capture_connected:
                        warnings.append(
                            f"{sym}: tick capture is NOT connected — this price is "
                            f"{tick_age}s old and will not update."
                        )
                    results[sym] = entry
                    continue

                # No live tick: fall back to stored candles, which are batch-loaded
                # at 16:40 IST and therefore hold nothing for today during the session.
                bar_used: dict[str, Any] | None = None
                try:
                    intraday = await _get(
                        http, "/api/data/candles", symbol=sym, interval="1m", count=2
                    )
                    bars_1m = intraday.get("bars", [])
                    if bars_1m:
                        bar_used = bars_1m[-1]
                except Exception:
                    pass

                now_ts = datetime.now(UTC).timestamp()

                if bar_used:
                    bar_age_s = int(now_ts - (bar_used.get("t") or 0))
                    stale = bar_age_s > 7200  # stale if older than 2 hours
                    # This 1m bar may be from an earlier session, so compare against the
                    # close before ITS date, not before today.
                    bar_prev_close = _prev_close_before(daily_bars, _bar_date(bar_used))
                    entry.update(
                        {
                            "last_paisa": bar_used.get("c"),
                            "open_paisa": bar_used.get("o"),
                            "high_paisa": bar_used.get("h"),
                            "low_paisa": bar_used.get("l"),
                            "volume": bar_used.get("v"),
                            "bar_ts": bar_used.get("t"),
                            "data_age_seconds": bar_age_s,
                            "interval": "1m",
                            "source": "stored_1m_candle",
                            "prev_close_paisa": bar_prev_close,
                            "change_vs_prev_close_bps": (
                                round(
                                    (bar_used["c"] - bar_prev_close)
                                    * 10000
                                    // bar_prev_close
                                )
                                if bar_prev_close and bar_used.get("c")
                                else None
                            ),
                        }
                    )
                    if stale and is_open:
                        warnings.append(
                            f"{sym}: 1m candle is {bar_age_s // 3600}h{(bar_age_s % 3600) // 60}m old "
                            f"(batch-loaded at 16:40 IST after market close — today's bars not yet available). "
                            f"Showing most recent stored bar."
                        )
                elif daily_latest:
                    # Here the newest daily bar IS the displayed price, so its own prior
                    # session is the reference — not the same value as the live branch uses.
                    latest_prev_close = _prev_close_before(
                        daily_bars, _bar_date(daily_latest)
                    )
                    entry.update(
                        {
                            "last_paisa": daily_latest.get("c"),
                            "open_paisa": daily_latest.get("o"),
                            "high_paisa": daily_latest.get("h"),
                            "low_paisa": daily_latest.get("l"),
                            "volume": daily_latest.get("v"),
                            "bar_ts": daily_latest.get("t"),
                            "interval": "D",
                            "source": "stored_daily_close",
                            "prev_close_paisa": latest_prev_close,
                            "change_bps": (
                                round(
                                    (daily_latest["c"] - latest_prev_close)
                                    * 10000
                                    // latest_prev_close
                                )
                                if latest_prev_close and daily_latest.get("c")
                                else None
                            ),
                        }
                    )
                    if is_open:
                        warnings.append(
                            f"{sym}: no 1m bars available; showing yesterday's daily close."
                        )
                else:
                    entry["error"] = "No candles available"
                    missing.append(sym)

                results[sym] = entry

            except Exception as exc:
                results[sym] = {"symbol": sym, "error": str(exc)}
                missing.append(sym)

    if is_open:
        if capture_connected:
            warnings.append(
                "Live prices are from the Kite tick capture (seconds old) — check each "
                "symbol's data_age_seconds. Stored 1m/daily bars update separately; check "
                "their bar_ts before using indicators."
            )
        else:
            warnings.append(
                "Tick capture is NOT connected, so no price here is current. Stored bars "
                "may be from earlier sessions; check bar_ts and data_age_seconds."
            )
    else:
        warnings.append(
            "Market is closed. Stored prices may be from different sessions; check each "
            "bar_ts and data_age_seconds before using them."
        )
    return _wrap(results, warnings=warnings, missing=missing)


@mcp.tool()
async def get_live_quote(
    symbols: str,
    lookback_minutes: int = 120,
) -> dict[str, Any]:
    """Get the latest LIVE tick price per symbol, with full depth and its exact age.

    Args:
        symbols:          Comma-separated EXCHANGE:TRADINGSYMBOL, max 50,
                          e.g. 'NSE:RELIANCE,NSE:NIFTY 50'.
        lookback_minutes: How far back to accept a tick (default 120).

    This is the ONLY source of current prices during market hours. FinTrack's 1m candles
    batch-load at 16:40 IST after close (NIFTY 50 and NIFTY BANK are the exception: a
    mid-session catch-up refreshes those two every 5 minutes; every other symbol holds
    nothing for today until 16:40). Daily (D) candles land later still — only the next
    morning (~08:30 IST), once Kite's overnight close is final. Use this tool, not
    get_market_snapshot's candles, for live prices on any symbol.

    Ticks flow only while the capture job holds a Kite WebSocket (from ~08:58 IST to the
    close, trading days). Always read `capture_connected` and each quote's
    `age_seconds`: if capture is down, the prices are frozen at whenever it stopped.
    Prices are integer paisa; bid/ask and buy/sell quantity come from the depth packet.
    """
    wanted = [s.strip().upper() for s in symbols.split(",") if s.strip()]
    if not wanted:
        return _wrap(None, warnings=["symbols is required"], missing=["quotes"])

    async with _client() as http:
        try:
            data = await _get(
                http,
                "/api/data/quote",
                symbols=",".join(wanted),
                lookback_minutes=lookback_minutes,
            )
        except Exception as exc:
            return _wrap(
                None, warnings=[f"Quote fetch failed: {exc}"], missing=["quotes"]
            )

    warnings: list[str] = []
    if not data.get("capture_connected"):
        warnings.append(
            "Tick capture is NOT connected — these prices are frozen at the age shown "
            "and will not update. Outside 08:58-15:40 IST on a trading day this is expected."
        )
    stale = [
        f"{s} ({q.get('age_seconds')}s)"
        for s, q in data.get("quotes", {}).items()
        if (q.get("age_seconds") or 0) > 60
    ]
    if stale:
        warnings.append(f"Quotes older than 60s: {', '.join(stale)}")

    return _wrap(data, warnings=warnings, missing=data.get("missing", []))


@mcp.tool()
async def get_historical_candles(
    symbol: str,
    interval: str = "D",
    limit: int = 100,
    adjustment: str = "adjusted",
) -> dict[str, Any]:
    """Fetch OHLCV candles for a symbol.

    Args:
        symbol:     EXCHANGE:TRADINGSYMBOL, e.g. NSE:RELIANCE.
        interval:   Bar interval — '1m', '3m', '5m', '15m', '30m', '1h', 'D', 'W'.
        limit:      Number of closed candles (max 500, default 100).
        adjustment: 'adjusted' (default, Kite-adjusted for splits/dividends) or 'as_traded'.

    Returns candles with timestamps (Unix seconds), OHLCV in paisa, and completeness status.
    1-minute bars are available from the ingest start date; 'as_traded' is only for 1m and D.
    """
    warnings: list[str] = []
    missing: list[str] = []

    if adjustment == "as_traded" and interval not in ("1m", "D"):
        warnings.append(
            "as_traded adjustment is only available for 1m and D intervals; returning adjusted bars."
        )
        adjustment = "adjusted"

    async with _client() as http:
        try:
            data = await _get(
                http,
                "/api/data/candles",
                symbol=symbol.upper(),
                interval=interval,
                adjustment="raw" if adjustment == "as_traded" else adjustment,
                count=min(limit, 500),
            )
        except httpx.HTTPStatusError as exc:
            err = (
                exc.response.json()
                if exc.response.headers.get("content-type", "").startswith(
                    "application/json"
                )
                else str(exc)
            )
            return _wrap(
                None, warnings=[f"Candle fetch failed: {err}"], missing=["candles"]
            )

    bars = data.get("bars", [])
    return _wrap(
        {
            "symbol": symbol.upper(),
            "interval": interval,
            "adjustment": adjustment,
            "count": len(bars),
            "bars": bars,
            "completeness": data.get("completeness"),
            "note": "open/high/low/close are in integer paisa (divide by 100 for INR). t is Unix seconds UTC.",
            "source": "stored_kite_candles",
        },
        warnings=warnings,
        missing=missing,
    )


@mcp.tool()
async def get_technical_indicators(
    symbol: str,
    interval: str = "D",
    count: int = 50,
) -> dict[str, Any]:
    """Get OHLCV bars with technical indicators: EMA-20, EMA-50, RSI, ATR, ADX, volume SMA.

    Also includes VWAP (intraday only), prior-day levels, support/resistance levels
    from the market analysis engine, and opening range (intraday only).

    Args:
        symbol:   EXCHANGE:TRADINGSYMBOL, e.g. NSE:NIFTY BANK.
        interval: '1m', '3m', '5m', '15m', '30m', '1h', 'D', or 'W'.
        count:    Number of bars (default 50, max 500).

    Returns bars with indicators and a summary of the latest closed-bar values.
    """
    warnings: list[str] = []
    missing: list[str] = []

    async with _client() as http:
        try:
            data = await _get(
                http,
                "/api/analytics/indicators",
                symbol=symbol.upper(),
                interval=interval,
                count=min(count, 500),
                provisional=interval in ("1m", "3m", "5m", "15m", "30m", "1h"),
            )
        except httpx.HTTPStatusError as exc:
            err = (
                exc.response.json()
                if exc.response.headers.get("content-type", "").startswith(
                    "application/json"
                )
                else str(exc)
            )
            return _wrap(
                None,
                warnings=[f"Indicator fetch failed: {err}"],
                missing=["indicators"],
            )

    # Check which fields are actually missing vs present in the response.
    bars = data.get("bars", []) or data.get("rows", [])
    latest_bar: dict[str, Any] = bars[-1] if bars else {}
    latest_values = latest_bar.get("values") or {}
    if interval in ("1m", "3m", "5m", "15m", "30m", "1h"):
        if latest_values.get("vwap_paisa") is None:
            missing.append(
                "vwap — only available intraday when sufficient bars exist in this session"
            )
        if latest_values.get("opening_range_high_paisa") is None:
            missing.append("opening_range — unavailable for this session")

    # Expose data freshness clearly.
    freshness = data.get("freshness") or {}
    latest_ts = latest_bar.get("t")
    if freshness.get("stale"):
        warnings.append(
            f"Indicators are stale: latest candle session {freshness.get('latest_candle_session')}; "
            f"expected {freshness.get('expected_session')}."
        )
    elif data.get("provisional") and _market_status() == "open":
        age = freshness.get("candle_age_seconds")
        if age is not None and age > 900:
            warnings.append(f"Intraday indicators lag the market by {age} seconds.")

    return _wrap(
        {
            "symbol": symbol.upper(),
            "interval": interval,
            "latest_bar_ts": latest_ts,
            "latest_bar_ts_note": "Unix seconds UTC — convert to IST for local time",
            "freshness": freshness,
            **data,
            "assessment_readiness": _indicator_readiness(data, interval, latest_values),
            "note": "EMA periods, RSI period and ATR period are from FinTrack analytics config. Units: paisa for prices, % for RSI.",
            "source": "fintrack_analytics_engine",
        },
        warnings=warnings,
        missing=missing,
    )


@mcp.tool()
async def get_option_chain(
    underlying: str,
    expiry: str | None = None,
    strike_range: int = 10,
) -> dict[str, Any]:
    """Get the option chain for an underlying — CE/PE prices, OI, volume and PCR.

    Args:
        underlying:   Underlying index or stock, e.g. NSE:NIFTY BANK, NSE:NIFTY 50.
        expiry:       Expiry date YYYY-MM-DD.  Omit for the nearest expiry.
        strike_range: Number of strikes above and below ATM to include (default 10).

    Note: Option chain data comes from 5-minute NSE snapshots stored by FinTrack.
    IV and Greeks (delta, gamma, theta, vega, rho) are computed per-contract using
    Black-Scholes-Merton when a valid two-sided quote exists. Spread is computed from bid/ask.
    """
    warnings: list[str] = []
    missing = ["theoretical_price"]

    sym = underlying.upper()
    async with _client() as http:
        try:
            # Backend expects `underlying` (not `symbol`) — the F&O tradingsymbol.
            fo_sym = _fo_underlying(sym)
            params: dict[str, Any] = {"underlying": fo_sym}
            resp = await http.get("/api/analytics/options", params=params)
            resp.raise_for_status()
            data = resp.json()
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                return _wrap(
                    None,
                    warnings=[
                        f"No option chain data for {sym}. Ensure the symbol is a valid NSE F&O underlying and that chain snapshots have been captured."
                    ],
                    missing=["option_chain"],
                )
            return _wrap(
                None,
                warnings=[f"Option chain fetch failed: {exc}"],
                missing=["option_chain"],
            )
        except Exception as exc:
            return _wrap(
                None,
                warnings=[f"Option chain unavailable: {exc}"],
                missing=["option_chain"],
            )

    warnings.append(
        "IV and Greeks use Black-Scholes-Merton with positive two-sided quote midpoint. "
        "The risk-free rate comes from RBI's own 91-day T-bill auctions and the dividend "
        "yield is resolved per underlying (NSE's published trailing yield for an index; "
        "FinTrack's own verified corporate-action history for a stock, with a real zero "
        "told apart from data that simply doesn't reach far back enough) — never a single "
        "global assumption. Check pricing_inputs in the response for each one's source, "
        "effective date and freshness; a stock near an ex-dividend date before expiry "
        "prices that payout discretely instead of smearing it into the yield."
    )
    warnings.append(
        "Bid/ask spread is derived from stored bid and ask. OI change compares with the prior session; intraday OI change compares with the prior same-session snapshot when available."
    )
    warnings.append(
        "greeks.gamma_per_paisa, greeks.theta_paisa_per_day, greeks.vega_paisa_per_vol_point, "
        "greeks.rho_paisa_per_rate_point — all in integer-paisa units."
    )

    # Filter expiries and strikes.
    spot_paisa: int | None = data.get("spot_paisa")
    all_expiries: list[dict[str, Any]] = data.get("expiries", [])

    if expiry:
        filtered_expiries = [e for e in all_expiries if e.get("expiry") == expiry]
        if not filtered_expiries:
            warnings.append(
                f"No data for expiry {expiry}. Available: {[e.get('expiry') for e in all_expiries]}"
            )
    else:
        filtered_expiries = all_expiries[:1]  # nearest expiry only

    if spot_paisa and filtered_expiries:
        for exp in filtered_expiries:
            contracts = exp.get("contracts", [])
            # Find ATM index across sorted unique strikes.
            strikes = sorted({c["strike_paisa"] for c in contracts})
            if strikes:
                atm_idx = min(
                    range(len(strikes)), key=lambda i: abs(strikes[i] - spot_paisa)
                )
                lo, hi = (
                    max(0, atm_idx - strike_range),
                    min(len(strikes) - 1, atm_idx + strike_range),
                )
                valid = set(strikes[lo : hi + 1])
                exp["contracts"] = [c for c in contracts if c["strike_paisa"] in valid]
                exp["atm_strike_paisa"] = strikes[atm_idx]
                exp["strikes_shown"] = len(valid)
                exp["strikes_total"] = len(strikes)

    result = {
        **{k: v for k, v in data.items() if k != "expiries"},
        "expiries": filtered_expiries,
    }
    return _wrap(result, warnings=warnings, missing=missing)


@mcp.tool()
async def get_futures_data(
    underlying: str,
    expiry: str | None = None,
) -> dict[str, Any]:
    """Get daily futures data for an underlying — price, basis, OI, volume from NSE F&O bhavcopy.

    Args:
        underlying: Underlying index or stock, e.g. NSE:NIFTY BANK, NSE:RELIANCE.
        expiry:     Optional expiry date YYYY-MM-DD to filter to one contract.

    Returns the most recent available daily record(s) from NSE F&O bhavcopy.
    Rollover analysis and intraday futures prices are not available.
    """
    warnings: list[str] = [
        "Futures history is from NSE's end-of-day F&O bhavcopy. "
        "For intraday futures price use get_market_snapshot with the futures symbol.",
    ]
    missing = [
        "intraday_futures_oi",
        "intraday_futures_price",
        "rollover_cost",
        "bid_ask_spread",
        "live_basis",
    ]

    sym = underlying.upper()
    # Map index display names to F&O underlying symbols (e.g. "NIFTY BANK" → "BANKNIFTY")
    fo_sym = _fo_underlying(sym)

    async with _client() as http:
        try:
            # The endpoint takes underlying/opt_type/days, not symbol/instrument_type.
            # NSE's F&O bhavcopy lags by days, so look back far enough to find a session.
            params: dict[str, Any] = {
                "underlying": fo_sym,
                "opt_type": "FUT",
                "days": 30,
            }
            if expiry:
                params["expiry"] = expiry
            resp = await http.get("/api/data/fo-daily", params=params)
            if resp.status_code == 404:
                warnings.append(
                    f"No futures data found for {sym} (queried as F&O symbol '{fo_sym}'). "
                    "F&O bhavcopy may be stale or this underlying has no traded futures."
                )
                missing.append("futures_data")
                return _wrap(None, warnings=warnings, missing=missing)
            resp.raise_for_status()
            data = resp.json()
        except Exception as exc:
            warnings.append(f"Futures data unavailable: {exc}.")
            missing.append("futures_data")
            return _wrap(None, warnings=warnings, missing=missing)

    warnings.append(
        "Daily data is from NSE F&O bhavcopy — end-of-day settlement prices and OI."
    )
    warnings.append(
        "'Long buildup' and 'short covering' labels are inferences from price+OI direction; treat as signals, not confirmations."
    )

    # Also fetch intraday OI if available (requires Kite and the futures_oi_intraday job).
    intraday_oi: dict[str, Any] | None = None
    async with _client() as http:
        try:
            oi_resp = await http.get(
                "/api/data/futures-oi",
                params={"underlying": fo_sym, "interval": "5m", "limit": 80},
            )
            if oi_resp.status_code == 200:
                intraday_oi = oi_resp.json()
                missing[:] = [m for m in missing if m != "intraday_futures_oi"]
            elif oi_resp.status_code == 404:
                warnings.append("No intraday futures OI snapshots for this underlying.")
        except Exception:
            pass
    if intraday_oi is None:
        warnings.append("Intraday futures OI is unavailable for this underlying.")

    return _wrap(
        {**data, "intraday_oi": intraday_oi},
        warnings=warnings,
        missing=missing,
    )


@mcp.tool()
async def get_index_constituents(
    index: str,
) -> dict[str, Any]:
    """Get index constituents — weights, price changes and estimated breadth.

    Args:
        index: Index symbol, e.g. NSE:NIFTY 50, NSE:NIFTY BANK, NSE:NIFTY IT.

    Note: Constituent weights come from NSE's published index methodology files.
    Per-constituent VWAP and intraday estimated index contribution are not available.
    """
    warnings: list[str] = []
    missing = [
        "vwap_per_constituent",
        "estimated_index_contribution",
        "weight_dates_intraday",
    ]

    sym = index.upper()
    async with _client() as http:
        try:
            resp = await http.get(
                "/api/data/index-constituents", params={"symbol": sym}
            )
            if resp.status_code == 404:
                warnings.append(
                    f"No constituent data loaded for {sym}. "
                    "POST /api/data/ingest/index-constituents to fetch from NSE."
                )
                missing.append("constituents")
                return _wrap(None, warnings=warnings, missing=missing)
            resp.raise_for_status()
            data = resp.json()
        except Exception as exc:
            warnings.append(f"Constituent data unavailable: {exc}")
            missing.append("constituents")
            return _wrap(None, warnings=warnings, missing=missing)

    warnings.append(
        "weight_pct is ALWAYS null: NSE's constituent CSVs carry only company name, "
        "industry, symbol, series and ISIN — no weights. Index weights are published "
        "in NSE's monthly factsheet PDFs, or must be derived from free-float market cap. "
        "Do not compute weighted index contribution from this response; membership and "
        "sector are the usable fields."
    )
    missing.append("weight_pct — not published in NSE's constituent CSVs")
    return _wrap(data, warnings=warnings, missing=missing)


@mcp.tool()
async def get_market_brief() -> dict[str, Any]:
    """Get the same saved market assessment, changes and limitations shown on the dashboard."""
    async with _client() as http:
        try:
            response = await http.get("/api/scoring/market-brief")
            response.raise_for_status()
            brief = response.json()
        except Exception as exc:
            return _wrap(
                None,
                warnings=[f"Market assessment unavailable: {exc}"],
                missing=["market_assessment"],
            )
    warnings = list(brief.get("limitations") or [])
    if not brief.get("current"):
        warnings.append("Saved assessment is not confirmed current.")
    return _wrap(brief, warnings=warnings, missing=brief.get("missing") or [])


@mcp.tool()
async def get_market_context(
    date: str | None = None,
) -> dict[str, Any]:
    """Get broad market context — VIX, FII/DII cash flows, participant F&O positioning, breadth.

    Args:
        date: Optional date YYYY-MM-DD for historical context. Defaults to latest available.

    Returns:
      - Market regime: VIX level and trend, breadth (% stocks above 50-day SMA)
      - FII/DII: Net cash-market flows (from NSE archive — typically published next day)
      - Participant F&O OI: Proprietary, FII, client long/short positions
      - GIFT Nifty is NOT in THIS tool's response, but IS available elsewhere: call
        get_market_brief for a live GIFT Nifty / India VIX quote (depends on an active
        Kite session; "unavailable" there means no one is logged into Kite right now).
      - Other global indices are NOT available anywhere in FinTrack — use an external source.
    """
    warnings: list[str] = []
    missing = ["gift_nifty", "global_indices", "sector_performance", "intraday_fii_dii"]

    async with _client() as http:
        # Regime from latest swing scan
        regime = None
        try:
            scans_resp = await http.get("/api/scoring/scans?mode=swing")
            scans_resp.raise_for_status()
            regime = (scans_resp.json().get("latest") or {}).get("regime")
        except Exception:
            missing.append("market_regime")

        # Participant F&O positioning (FII, DII, Pro, Client) from /api/data/reference.
        participant_data = None
        try:
            ref_params: dict[str, Any] = {"days": 5}
            if date:
                ref_params["days"] = 1  # single day context
            ref_resp = await http.get("/api/data/reference", params=ref_params)
            ref_resp.raise_for_status()
            ref_json = ref_resp.json()
            participant_data = {
                "sessions": ref_json.get("participants", []),
                "ledger_summary": {
                    k: v.get("newest") for k, v in ref_json.get("ledger", {}).items()
                },
            }
        except Exception as exc:
            missing.append("participant_fo_positions")
            warnings.append(f"Participant F&O positioning unavailable: {exc}")

    warnings.append(
        "This tool does not include GIFT Nifty or global indices. GIFT Nifty / India VIX "
        "ARE available from get_market_brief (live, via Kite — needs an active session); "
        "other global indices are not stored anywhere in FinTrack, use an external source."
    )
    warnings.append(
        "FII/DII cash-market flows (equity segment) are NOT stored. "
        "What IS available: participant F&O OI and volume (FII, DII, Pro, Client) from NSE's archive — "
        "these are futures + options contract positions, not cash equity inflows."
    )
    warnings.append(
        "'Long buildup' or 'short covering' inferences are directional signals, not confirmed outcomes."
    )

    return _wrap(
        {
            "market_regime": regime,
            "participant_fo_positions": participant_data,
            "gift_nifty": None,
            "global_indices": None,
            "sector_performance": None,
        },
        warnings=warnings,
        missing=missing,
    )


@mcp.tool()
async def scan_market(
    horizon: str = "swing",
    limit: int = 20,
) -> dict[str, Any]:
    """Get ranked universe scan results — breakout, relative strength, EMA crossovers.

    Args:
        horizon: 'swing' for the latest overnight swing scan (uses daily bars),
                 'intraday' for the latest intraday scan.
        limit:   Maximum candidates to return (default 20).

    Returns candidates ranked by pipeline score with matched strategy names,
    trend direction, stop/target levels, and regime context.
    """
    async with _client() as http:
        try:
            resp = await http.get(f"/api/scoring/scans?mode={horizon}")
            resp.raise_for_status()
            wrapper = resp.json()
        except Exception as exc:
            return _wrap(
                None, warnings=[f"Scan fetch failed: {exc}"], missing=["scan_results"]
            )

        latest = wrapper.get("latest") or {}
        if not wrapper.get("latest_current"):
            return _wrap(
                {
                    "horizon": horizon,
                    "as_of": latest.get("as_of"),
                    "expected_source_session": wrapper.get("expected_source_session"),
                    "count": 0,
                    "candidates": [],
                },
                warnings=["Saved scan is not confirmed current; candidates withheld."],
                missing=["current_scan_results"],
            )
        matches = latest.get("matches", [])[: max(0, min(limit, 50))]

        # Re-evaluate saved matches before presenting them as current candidates.
        plans_cache: dict[str, dict[str, Any]] = {}
        for m in matches:
            sym = m.get("symbol", "")
            try:
                cand_resp = await http.get(
                    "/api/scoring/candidates",
                    params={"symbol": sym, "mode": horizon},
                )
                if cand_resp.status_code == 200:
                    plans_cache[sym] = cand_resp.json()
            except Exception:
                pass

        quotes: dict[str, Any] = {}
        capture_connected = False
        if _market_status() == "open" and matches:
            try:
                quote_resp = await http.get(
                    "/api/data/quote",
                    params={
                        "symbols": ",".join(m.get("symbol", "") for m in matches[:50])
                    },
                )
                quote_resp.raise_for_status()
                quote_data = quote_resp.json()
                capture_connected = bool(quote_data.get("capture_connected"))
                quotes = quote_data.get("quotes", {}) if capture_connected else {}
            except Exception:
                pass

    condensed = []
    warnings = [
        "Scan results are stored snapshots; scores are rule scores, not win probabilities."
    ]
    if _market_status() == "open" and not capture_connected:
        warnings.append(
            "Live price and stop levels could not be verified because tick capture is unavailable."
        )
    invalidated: list[str] = []
    for m in matches:
        sym = m.get("symbol", "")
        score = m.get("score", {})
        evaluations = m.get("evaluations", [])

        current = plans_cache.get(sym)
        if current is None or current.get("data_status") not in ("ok", "warming_up"):
            invalidated.append(sym)
            continue
        quote = quotes.get(sym, {})
        quote_age = quote.get("age_seconds")
        price = (
            quote.get("ltp_paisa")
            if isinstance(quote_age, (int, float)) and 0 <= quote_age <= 60
            else None
        )

        # A stored strategy must still match and must not have breached its current stop.
        live_evals: dict[str, dict[str, Any]] = {}
        if current:
            for ev in current.get("evaluations", []):
                live_evals[ev.get("id", "")] = ev

        strategies = []
        for ev in evaluations:
            ev_id = ev.get("id", "")
            live = live_evals.get(ev_id)
            if live is None:
                continue
            status = live.get("status")
            evidence = live.get("evidence") or []
            developing = live.get("scan_status") == "developing"
            if status != "matched" and not developing:
                continue
            plan = live.get("trade_plan") or {}
            levels = plan.get("levels") or {}
            sizing = plan.get("sizing") or {}
            stop = levels.get("stop_paisa")
            if (
                price is not None
                and stop is not None
                and (
                    (ev.get("direction") == "long" and price <= stop)
                    or (ev.get("direction") == "short" and price >= stop)
                )
            ):
                invalidated.append(sym)
                continue
            strategies.append(
                {
                    "strategy": ev.get("name"),  # field is "name", not "strategy_name"
                    "direction": ev.get("direction"),
                    "status": "developing" if developing else "confirmed",
                    "evidence": evidence,
                    "invalidation": live.get("invalidation"),
                    "stop_paisa": levels.get("stop_paisa"),
                    "target_paisa": levels.get("target_paisa"),
                    "entry_paisa": levels.get("entry_paisa"),
                    "risk_reward": levels.get("risk_reward"),
                    "units": sizing.get("units"),
                    "conviction": live.get("conviction"),
                }
            )
        if not strategies:
            invalidated.append(sym)
            continue
        condensed.append(
            {
                "symbol": sym,
                "kind": m.get("kind"),
                "score": score.get("total"),
                "blocked": score.get("blocked"),
                "trend_direction": m.get("trend_direction")
                or (current.get("trend", {}) or {}).get("direction"),
                "strategies": strategies,
            }
        )

    return _wrap(
        {
            "horizon": horizon,
            "as_of": latest.get("as_of"),
            "provisional": latest.get("provisional"),
            "regime": latest.get("regime"),
            "count": len(condensed),
            "candidates": condensed,
            "note": "Scores are pipeline scores from FinTrack's swing strategy rules. Not a price prediction.",
        },
        warnings=warnings
        + (
            [
                f"Excluded changed or stop-breached candidates: {sorted(set(invalidated))}"
            ]
            if invalidated
            else []
        ),
    )


@mcp.tool()
async def get_scanner_signal_history(
    horizon: str = "swing", symbol: str | None = None, limit: int = 100
) -> dict[str, Any]:
    """Get retained scanner evaluations and contemporaneous evidence, including non-matches.

    Lifecycle states describe observed evaluations, not future outcomes. History starts
    when signal retention is enabled; older saved scans may not contain evaluations.
    """
    if horizon not in ("swing", "intraday"):
        return _wrap(
            None, warnings=["Horizon must be swing or intraday."], missing=["signals"]
        )
    params: dict[str, Any] = {"mode": horizon, "limit": max(1, min(limit, 1000))}
    if symbol:
        params["symbol"] = symbol.upper()
    async with _client() as http:
        try:
            data = await _get(http, "/api/scoring/signals", **params)
        except Exception as exc:
            return _wrap(
                None,
                warnings=[f"Signal history unavailable: {exc}"],
                missing=["signals"],
            )
    return _wrap(data)


@mcp.tool()
async def get_btst_candidates(limit: int = 10) -> dict[str, Any]:
    """Get recent BTST (buy-today-sell-tomorrow) scan days: candidates, evidence and outcomes.

    Each candidate is identified late in the session from already-closed intraday bars, then
    ranked against the others by `rank`/`rank_score` — the weakest evidence margin, never a
    probability — with `rank_change` explaining what moved since the immediately preceding
    scan the same trade day (a scan day can be re-run through the eligible window; only the
    latest scan of a day keeps full detail, an earlier superseded one keeps a rank-only
    snapshot). Each candidate carries: a cash close plus (when eligible) an options side,
    `comparison` (cash-vs-options: liquidity, IV, time decay, weekend risk), `scenarios`
    (gap-up/flat/gap-down projections), `event_risk` (recent announcements, upcoming board
    meetings, economic events over the hold), historical overnight-gap context for the
    symbol, `still_active`/`invalidated_at` (dropped from a later rescan the same day, kept
    for research, never deleted), `premarket_outcome` (a live, provisional check shortly
    after the next session opens — distinct from `outcome`, the audited, verified-bhavcopy
    result once the next session's close is final). A scan day with zero candidates is still
    returned (an explicit no-trade record), not silence. This is research/education only:
    FinTrack never places or gates an order on a BTST signal.

    Args:
        limit: Most recent scan days to return (default 10, max 90).
    """
    async with _client() as http:
        try:
            data = await _get(http, "/api/scoring/btst", limit=max(1, min(limit, 90)))
        except Exception as exc:
            return _wrap(
                None, warnings=[f"BTST history unavailable: {exc}"], missing=["btst"]
            )
    warnings = [] if data.get("enabled") else ["BTST scheduled scanning is disabled."]
    return _wrap(data, warnings=warnings)


@mcp.tool()
async def get_positions(
    symbol: str | None = None,
    account_id: int = 2,
) -> dict[str, Any]:
    """Get open paper positions, with entry price, quantity, mark price and unrealized P&L.

    Args:
        symbol:     Optional filter to one instrument (EXCHANGE:TRADINGSYMBOL).
        account_id: Paper account ID (default 2).

    Note: This is a paper-trading simulation account — not real money.
    """
    async with _client() as http:
        try:
            resp = await http.get(f"/api/paper/accounts/{account_id}")
            resp.raise_for_status()
            data = resp.json()
        except Exception as exc:
            return _wrap(
                None,
                warnings=[f"Paper account unavailable: {exc}"],
                missing=["positions"],
            )

    account_meta = data.get("account", {})
    positions = data.get("positions", [])
    if symbol:
        positions = [p for p in positions if p.get("symbol") == symbol.upper()]

    return _wrap(
        {
            "account_id": account_id,
            "account_name": account_meta.get("name"),
            "paper_mode": account_meta.get("paper_mode"),
            "positions": positions,
            "count": len(positions),
            "market_value_paisa": data.get("market_value_paisa"),
            "unrealized_paisa": data.get("unrealized_paisa"),
            "note": "Paper trading simulation only. All positions and P&L are simulated.",
        },
        warnings=["Paper trading simulation — not real execution."],
    )


@mcp.tool()
async def get_broker_positions(symbol: str | None = None) -> dict[str, Any]:
    """Get the real Kite account's open net/day positions and long-term holdings.

    Read-only: FinTrack never places or modifies a live order (PAPER_MODE=true). This
    only observes positions and holdings the user already manages directly in Kite — use
    get_positions for the separate paper-trading simulation.

    Args:
        symbol: Optional filter to one instrument (EXCHANGE:TRADINGSYMBOL).

    Each option position's risk_scenarios carries the resolved rate (RBI 91-day T-bill)
    and dividend (per-underlying, never a global default) under "assumptions", with their
    source and effective date; "available": false states why instead of guessing a Greek.
    """
    async with _client() as http:
        try:
            pos_resp = await http.get("/api/kite/positions")
            pos_resp.raise_for_status()
            positions = pos_resp.json()
        except Exception as exc:
            return _wrap(
                None, warnings=[f"Positions unavailable: {exc}"], missing=["positions"]
            )
        try:
            hold_resp = await http.get("/api/kite/holdings")
            hold_resp.raise_for_status()
            holdings = hold_resp.json()
        except Exception as exc:
            holdings = {"status": "unavailable", "holdings": []}
            warnings_extra = [f"Holdings unavailable: {exc}"]
        else:
            warnings_extra = []

    status = positions.get("status")
    warnings = list(warnings_extra)
    if status != "ok":
        warnings.append(
            f"Kite positions status: {status}. Values below may be empty or stale."
        )
    if holdings.get("status") not in ("ok",) and not warnings_extra:
        warnings.append(f"Kite holdings status: {holdings.get('status')}.")

    def _filter(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if not symbol:
            return rows
        key = symbol.upper()
        return [
            r
            for r in rows
            if key
            in (r.get("tradingsymbol"), f"{r.get('exchange')}:{r.get('tradingsymbol')}")
        ]

    net = _filter(positions.get("net", []))
    day = _filter(positions.get("day", []))
    held = _filter(holdings.get("holdings", []))
    if positions.get("unparseable") or holdings.get("unparseable"):
        warnings.append(
            "Some rows from Kite could not be parsed to exact paisa and were excluded."
        )

    return _wrap(
        {
            "status": status,
            "net_positions": net,
            "day_positions": day,
            "holdings": held,
            "generated_at": positions.get("generated_at"),
            "risk_summary": positions.get("risk_summary"),
        },
        warnings=warnings,
    )


@mcp.tool()
async def get_event_study_catalog() -> dict[str, Any]:
    """List every available event study with its plain-English research question and
    parameter schema, inspectable before running any study."""
    async with _client() as http:
        try:
            data = await _get(http, "/api/backtest/event-studies")
        except Exception as exc:
            return _wrap(
                None, warnings=[f"Catalog unavailable: {exc}"], missing=["catalog"]
            )
    return _wrap(data)


_EVENT_STUDY_PATHS = {
    "overnight_gap": "/api/backtest/event-studies/overnight-gap",
    "rsi_extension": "/api/backtest/event-studies/rsi-extension",
    "ema_extension": "/api/backtest/event-studies/ema-extension",
    "retest": "/api/backtest/event-studies/retest",
    "closing_momentum": "/api/backtest/event-studies/closing-momentum",
    "day_of_week": "/api/backtest/event-studies/day-of-week",
}


@mcp.tool()
async def run_event_study(
    study: str,
    symbol: str,
    start_day: str,
    end_day: str,
    period: int | None = None,
    direction: str | None = None,
    threshold: float | None = None,
    extension_pct: float | None = None,
    lookback_sessions: int | None = None,
    tolerance_pct: float | None = None,
    level: str | None = None,
    min_close_location: float | None = None,
    signal_weekday: str | None = None,
    horizon_sessions: int | None = None,
    friday_only: bool | None = None,
) -> dict[str, Any]:
    """Run one descriptive event study. Call get_event_study_catalog first to see the exact
    research question and which parameters each study accepts.

    Args:
        study: one of overnight_gap, rsi_extension, ema_extension, retest, closing_momentum,
            day_of_week.
        symbol: EXCHANGE:TRADINGSYMBOL.
        start_day, end_day: ISO YYYY-MM-DD.
        Remaining args are study-specific filters; pass only the ones the chosen study uses
        (see get_event_study_catalog) — unused ones are ignored.

    Every result is descriptive only: it reports sample size and distribution shape, never a
    validated probability. Review limitations and sample size before drawing conclusions.
    """
    path = _EVENT_STUDY_PATHS.get(study)
    if path is None:
        return _wrap(
            None,
            warnings=[
                f"Unknown study '{study}'. Call get_event_study_catalog for the list."
            ],
            missing=["study"],
        )
    try:
        async with _client() as http:
            data = await _get(
                http,
                path,
                symbol=symbol.upper(),
                start_day=start_day,
                end_day=end_day,
                period=period,
                direction=direction,
                threshold=threshold,
                extension_pct=extension_pct,
                lookback_sessions=lookback_sessions,
                tolerance_pct=tolerance_pct,
                level=level,
                min_close_location=min_close_location,
                signal_weekday=signal_weekday,
                horizon_sessions=horizon_sessions,
                friday_only=str(friday_only).lower()
                if friday_only is not None
                else None,
            )
    except Exception as exc:
        return _wrap(
            None, warnings=[f"Event study unavailable: {exc}"], missing=["study_result"]
        )
    return _wrap(data, warnings=data.get("limitations", []))


@mcp.tool()
async def get_notification_settings() -> dict[str, Any]:
    """Get Telegram notification configuration: whether it's configured, per-category
    subscription preferences (enabled/cooldown/critical), and the quiet-hours window."""
    async with _client() as http:
        try:
            status = await _get(http, "/api/notifications/status")
            preferences = await _get(http, "/api/notifications/preferences")
            quiet_hours = await _get(http, "/api/notifications/quiet-hours")
        except Exception as exc:
            return _wrap(
                None,
                warnings=[f"Notification settings unavailable: {exc}"],
                missing=["notification_settings"],
            )
    return _wrap(
        {"status": status, "preferences": preferences, "quiet_hours": quiet_hours}
    )


@mcp.tool()
async def get_notification_history(limit: int = 50) -> dict[str, Any]:
    """Get recent Telegram delivery history: what was sent, suppressed (quiet hours or
    dedup/cooldown) or failed, and when. Telegram is notification-only; nothing here reflects
    a trade decision.

    Args:
        limit: Maximum number of recent delivery records to return (default 50, max 500).
    """
    async with _client() as http:
        try:
            data = await _get(http, "/api/notifications/deliveries", limit=limit)
        except Exception as exc:
            return _wrap(
                None,
                warnings=[f"Delivery history unavailable: {exc}"],
                missing=["deliveries"],
            )
    return _wrap(data)


@mcp.tool()
async def get_trading_journal(account_id: int = 2, limit: int = 100) -> dict[str, Any]:
    """Get the paper account's decision journal: thesis, review, recorded decision quality
    (kept distinct from P&L) and contemporaneous timed evidence, newest first.

    Args:
        account_id: Paper account id (default 2).
        limit: Maximum entries to return (default 100, max 200).
    """
    async with _client() as http:
        try:
            data = await _get(
                http, f"/api/paper/accounts/{account_id}/journal", limit=limit
            )
        except Exception as exc:
            return _wrap(
                None, warnings=[f"Journal unavailable: {exc}"], missing=["journal"]
            )
    return _wrap(data)


@mcp.tool()
async def get_journal_missed_opportunities(
    account_id: int = 2, since_day: str | None = None, limit: int = 200
) -> dict[str, Any]:
    """Get confirmed scanner signals this account never journalled, using only the
    information that was available at the time (the scanner's own retained observation,
    never a later outcome) — helps review what was missed without hindsight bias.

    Args:
        account_id: Paper account id (default 2).
        since_day: ISO YYYY-MM-DD; defaults to 30 days back server-side.
        limit: Maximum entries to return (default 200, max 500).
    """
    async with _client() as http:
        try:
            data = await _get(
                http,
                f"/api/paper/accounts/{account_id}/journal-missed-opportunities",
                since_day=since_day,
                limit=limit,
            )
        except Exception as exc:
            return _wrap(
                None,
                warnings=[f"Missed-opportunities view unavailable: {exc}"],
                missing=["entries"],
            )
    return _wrap(data)


@mcp.tool()
async def get_trade_history(
    account_id: int = 2,
    symbol: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    """Get paper trading fill history — entry/exit pairs, costs and realized P&L.

    Args:
        account_id: Paper account ID (default 2).
        symbol:     Optional filter to one instrument.
        limit:      Maximum fills to return (default 50).

    Returns fills with entry/exit prices, quantities, fees and realized P&L.
    Strategy tags are stored only when entered via the forward scanner.
    """
    async with _client() as http:
        try:
            resp = await http.get(f"/api/paper/accounts/{account_id}")
            resp.raise_for_status()
            data = resp.json()
        except Exception as exc:
            return _wrap(
                None, warnings=[f"Paper account unavailable: {exc}"], missing=["fills"]
            )

    fills = data.get("fills", [])
    if symbol:
        fills = [f for f in fills if f.get("symbol") == symbol.upper()]
    fills = fills[:limit]

    return _wrap(
        {
            "account_id": account_id,
            "fills": fills,
            "count": len(fills),
            "note": "Paper trading simulation. Fees are simulated using configured brokerage parameters.",
        },
        warnings=["Paper trading simulation — not real execution."],
    )


@mcp.tool()
async def get_account_summary(account_id: int = 2) -> dict[str, Any]:
    """Get paper trading account summary — capital, available funds, realized/unrealized P&L.

    Args:
        account_id: Paper account ID (default 2).

    Returns cash balance, realized P&L, open position count, and exposure.
    """
    async with _client() as http:
        try:
            resp = await http.get(f"/api/paper/accounts/{account_id}")
            resp.raise_for_status()
            data = resp.json()
        except Exception as exc:
            return _wrap(
                None,
                warnings=[f"Paper account unavailable: {exc}"],
                missing=["account"],
            )

    account_meta = data.get("account", {})
    positions = data.get("positions", [])

    return _wrap(
        {
            "account_id": account_id,
            "account_name": account_meta.get("name"),
            "paper_mode": account_meta.get("paper_mode"),
            "capital_paisa": account_meta.get("capital_paisa"),
            "cash_paisa": account_meta.get("cash_paisa"),
            "realized_paisa": account_meta.get("realized_paisa"),
            "market_value_paisa": data.get("market_value_paisa"),
            "equity_paisa": data.get("equity_paisa"),
            "unrealized_paisa": data.get("unrealized_paisa"),
            "open_positions": len(positions),
            "currency": "INR_paisa",
            "note": "Paper trading simulation. All values are simulated.",
        },
        warnings=["Paper trading simulation — not real money."],
    )


@mcp.tool()
async def get_data_health(
    symbols: str | None = None,
) -> dict[str, Any]:
    """Check FinTrack data feed health — ingest freshness, Kite connection, scheduler status.

    Args:
        symbols: Optional comma-separated symbols to check coverage for.

    Returns overall system status, last ingest timestamps, scheduler job status,
    and per-symbol coverage if symbols are provided.
    """
    warnings: list[str] = []
    missing: list[str] = []

    async with _client() as http:
        try:
            health_resp = await http.get("/health")
            health = {"status_code": health_resp.status_code, **health_resp.json()}
        except Exception as exc:
            health = {"error": str(exc)}
            warnings.append("Health endpoint unavailable.")

        coverage = None
        try:
            cov_resp = await http.get("/api/data/coverage")
            cov_resp.raise_for_status()
            full_cov = cov_resp.json()
            if not full_cov.get("ready_for_signals", False):
                warnings.append(
                    "Market data is not current enough for trading signals."
                )
            if symbols:
                # Filter the symbols array to only the requested ones.
                sym_set = {s.strip().upper() for s in symbols.split(",") if s.strip()}
                all_sym = full_cov.get("symbols", [])
                filtered = [
                    s
                    for s in all_sym
                    if s.get("symbol", "").upper() in sym_set
                    or s.get("symbol", "").split(":", 1)[-1].upper() in sym_set
                ]
                coverage = {
                    **{k: v for k, v in full_cov.items() if k != "symbols"},
                    "symbols": filtered,
                    "filtered_to": sorted(sym_set),
                    "matched": len(filtered),
                    "not_found": sorted(
                        requested
                        for requested in sym_set
                        if not any(
                            requested == s.get("symbol", "").upper()
                            or requested
                            == s.get("symbol", "").split(":", 1)[-1].upper()
                            for s in filtered
                        )
                    ),
                }
            else:
                coverage = {k: v for k, v in full_cov.items() if k != "symbols"}
        except Exception:
            missing.append("candle_coverage")

    return _wrap(
        {
            "system": health,
            "coverage": coverage,
            "note": "System status checks database and scheduler. Use per-symbol coverage and candle freshness to assess market data.",
        },
        warnings=warnings,
        missing=missing,
    )


@mcp.tool()
async def study_overnight_gaps(
    symbol: str,
    start_day: str,
    end_day: str,
    friday_only: bool = False,
    min_close_location: float = 0.0,
) -> dict[str, Any]:
    """Study verified stock close-to-next-open gaps; not option or trade returns.

    Dates are ISO YYYY-MM-DD. min_close_location is 0 to 1 within the day's range.
    Review sample size, observations, missing sessions and limitations in the response.
    """
    try:
        async with _client() as http:
            data = await _get(
                http,
                "/api/backtest/event-studies/overnight-gap",
                symbol=symbol.upper(),
                start_day=start_day,
                end_day=end_day,
                friday_only=str(friday_only).lower(),
                min_close_location=min_close_location,
            )
    except Exception as exc:
        return _wrap(
            None, warnings=[f"Overnight study unavailable: {exc}"], missing=["study"]
        )
    return _wrap(data, warnings=data.get("limitations", []))


def _run_http() -> None:
    """Run as a Streamable HTTP MCP server (for Claude.ai / remote clients).

    Runs behind nginx which terminates TLS and proxies to 127.0.0.1:8002.
    We provide explicit TransportSecuritySettings so the SDK doesn't auto-enable
    DNS-rebinding protection that would block the proxied public hostname.
    """
    import os as _os
    import uvicorn
    from mcp.server.streamable_http import TransportSecuritySettings

    bind_host = _os.environ.get("MCP_HOST", "127.0.0.1")
    port = int(_os.environ.get("MCP_PORT", "8002"))
    public_host = _os.environ.get("MCP_PUBLIC_HOST", "fintrack.arunkumarks.com")

    # Allow both the public hostname (via nginx proxy) and direct localhost access.
    security = TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=[
            f"{public_host}",
            f"{public_host}:443",
            "127.0.0.1",
            "127.0.0.1:*",
            "localhost",
            "localhost:*",
        ],
        allowed_origins=[
            f"https://{public_host}",
            "http://127.0.0.1:*",
            "http://localhost:*",
        ],
    )

    starlette_app = mcp.streamable_http_app(
        stateless_http=True,
        transport_security=security,
        host=bind_host,
    )

    uvicorn.run(starlette_app, host=bind_host, port=port)


def _run_stdio() -> None:
    """Run as a stdio MCP server (for Claude Desktop)."""
    mcp.run(transport="stdio")


if __name__ == "__main__":
    import sys as _sys

    if "--http" in _sys.argv:
        _run_http()
    else:
        _run_stdio()
