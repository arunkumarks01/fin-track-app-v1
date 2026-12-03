"""Bounded on-demand observations, isolated from finalized ingestion."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from app.broker.kite.client import KiteClient, KiteError, parse_candle
from app.core.clock import Clock
from app.core.config import Settings
from app.core.money import rupees_to_paisa
from app.core.tradingdate import MARKET_TZ
from app.data.candles import UnknownSymbol


async def current_quote(
    kite: KiteClient | None, symbol: str, clock: Clock
) -> dict[str, Any] | None:
    if kite is None:
        return None
    try:
        quotes = await kite.quote([symbol])
        q = quotes.get(symbol)
        if not isinstance(q, dict):
            return None
        price = int(rupees_to_paisa(q["last_price"]))
        if price <= 0:
            return None

        def timestamp(value: Any) -> str | None:
            if not isinstance(value, str) or value.startswith("0000"):
                return None
            parsed = datetime.fromisoformat(value)
            return (
                parsed.replace(tzinfo=MARKET_TZ) if parsed.tzinfo is None else parsed
            ).isoformat()

        return {
            "paisa": price,
            "basis": "last traded price from Kite",
            "received_at": clock.now().isoformat(),
            "broker_timestamp": timestamp(q.get("timestamp")),
            "last_trade_at": timestamp(q.get("last_trade_time")),
        }
    except (KiteError, KeyError, TypeError, ValueError, ArithmeticError):
        return None


async def resolve(conn: Any, symbol: str, settings: Settings) -> dict[str, Any]:
    exchange, ticker = symbol.split(":", 1)
    row = await conn.fetchrow(
        """SELECT i.instrument_token,u.kind FROM app.instruments i
           LEFT JOIN app.universe u ON u.symbol=$1
           WHERE i.exchange=$2 AND i.tradingsymbol=$3
             AND (i.instrument_type='EQ' OR u.kind='index')""",
        symbol,
        exchange,
        ticker,
    )
    if row is None:
        row = await conn.fetchrow(
            "SELECT instrument_token,kind FROM app.universe WHERE symbol=$1", symbol
        )
    if row is None:
        raise UnknownSymbol(symbol)
    underlying = next(
        (key for key, value in settings.chain_index_spot.items() if value == symbol), ticker
    )
    derivatives = await conn.fetchval(
        """SELECT EXISTS(SELECT 1 FROM app.instruments WHERE exchange='NFO'
           AND name=$1 AND instrument_type IN ('FUT','CE','PE'))""",
        underlying,
    )
    return {
        "symbol": symbol,
        "kind": row["kind"] or "equity",
        "token": row["instrument_token"],
        "derivatives_available": bool(derivatives),
    }


async def observe(
    conn: Any,
    kite: KiteClient | None,
    instrument: dict[str, Any],
    timeframe: str,
    now: datetime,
    settings: Settings,
    clock: Clock,
) -> list[str]:
    """Capture native broker candles; no scanner tables or universe changes."""
    if kite is None:
        return ["Kite is not configured; using stored history only."]
    cached = await conn.fetchval(
        "SELECT max(observed_at) FROM app.market_analysis_observations "
        "WHERE symbol=$1 AND timeframe=$2",
        instrument["symbol"],
        timeframe,
    )
    if cached and (now - cached).total_seconds() < settings.analysis_source_cache_seconds:
        return []
    days = settings.analysis_intraday_days if timeframe == "1m" else settings.analysis_daily_days
    interval = "minute" if timeframe == "1m" else "day"
    start = now - timedelta(days=days)
    if cached:
        latest = await conn.fetchval(
            "SELECT max(ts) FROM app.market_analysis_observations WHERE symbol=$1 AND timeframe=$2",
            instrument["symbol"],
            timeframe,
        )
        if latest:
            overlap = timedelta(minutes=10) if timeframe == "1m" else timedelta(days=3)
            start = max(start, latest - overlap)
    parsed: dict[datetime, Any] = {}
    try:
        while start < now:
            end = min(now, start + timedelta(days=settings.kite_window_days[interval]))
            records = await kite.historical_raw(instrument["token"], interval, start, end)
            for raw in records:
                bar = parse_candle(raw)
                if (
                    min(bar.open, bar.low, bar.close) <= 0
                    or bar.volume < 0
                    or not bar.low <= bar.open <= bar.high
                    or not bar.low <= bar.close <= bar.high
                ):
                    raise ValueError("Broker returned an invalid OHLCV candle")
                if bar.ts in parsed and parsed[bar.ts] != bar:
                    raise ValueError("Broker returned conflicting duplicate candles")
                if bar.ts <= now:
                    parsed[bar.ts] = bar
            start = end
    except (KiteError, ValueError) as exc:
        return [f"Current-session refresh unavailable ({type(exc).__name__}); stored data only."]
    # Use actual observation time, never pretend freshly fetched data was known earlier.
    observed = clock.now()
    if not parsed:
        return ["Broker returned no candles; stored data only."]
    await conn.executemany(
        """INSERT INTO app.market_analysis_observations
           (symbol,timeframe,ts,observed_at,open,high,low,close,volume)
           VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9)
           ON CONFLICT(symbol,timeframe,ts) DO UPDATE SET
           observed_at=excluded.observed_at,open=excluded.open,high=excluded.high,
           low=excluded.low,close=excluded.close,volume=excluded.volume""",
        [
            (
                instrument["symbol"],
                timeframe,
                b.ts,
                observed,
                b.open,
                b.high,
                b.low,
                b.close,
                b.volume,
            )
            for b in parsed.values()
        ],
    )
    return []


async def input_bars(
    conn: Any,
    symbol: str,
    interval: str,
    as_of: datetime,
    live: bool,
    settings: Settings,
) -> list[dict[str, Any]]:
    if interval == "5m":
        rows = await conn.fetch(
            "SELECT * FROM app.market_analysis_minutes($1,$2,$3,$4,interval '5 minutes')",
            symbol,
            as_of - timedelta(days=settings.analysis_intraday_days),
            as_of,
            live,
        )
        return [dict(r) for r in rows]
    # Daily history uses next-morning finality. Only a live request may add today's
    # observed provisional daily bar. Historical requests never consume its full OHLC.
    cutoff = settings.daily_bar_final_next_day_ist
    local = as_of.astimezone(MARKET_TZ)
    final_date = local.date() - timedelta(days=1 + (local.time() < cutoff))
    rows = await conn.fetch(
        """WITH candidates AS (
           SELECT ts,open,high,low,close,volume,0 AS priority
           FROM app.ohlcv_candles WHERE symbol=$1 AND timeframe='1d' AND ts>=$2
             AND (ts AT TIME ZONE 'Asia/Kolkata')::date<=$3
             AND NOT EXISTS(SELECT 1 FROM app.ohlcv_flags f WHERE f.symbol=$1
                 AND f.timeframe='1d' AND f.ts=ohlcv_candles.ts AND f.flag='pre_listing')
           UNION ALL
           SELECT ts,open,high,low,close,volume,1 FROM app.market_analysis_observations
           WHERE symbol=$1 AND timeframe='D' AND ts>=$2 AND observed_at<=$4
             AND ((ts AT TIME ZONE 'Asia/Kolkata')::date<=$3
                  OR ($5 AND ts<=$4))
         ) SELECT DISTINCT ON(ts) ts AS t,open,high,low,close,volume
         FROM candidates ORDER BY ts,priority ASC""",
        symbol,
        as_of - timedelta(days=settings.analysis_daily_days),
        final_date,
        as_of,
        live,
    )
    return [dict(r) for r in rows]
