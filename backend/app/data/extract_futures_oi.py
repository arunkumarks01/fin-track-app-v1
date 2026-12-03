"""Intraday near-month futures OI capture — 1-minute resolution.

Runs every 5 minutes during market hours.  For each configured underlying,
finds the nearest-expiry futures contract in app.instruments, fetches 1m
candles (with oi=True) since the last stored timestamp, and upserts into
app.futures_oi_1m.

This is separate from ohlcv_1m because futures contracts have different Kite
tokens from their equity/index underlyings, and rollover changes the contract
each month.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta
from typing import Any

from app.broker.kite.client import KiteClient, parse_candle
from app.core.config import Settings
from app.core.tradingdate import MARKET_TZ

log = logging.getLogger(__name__)

_MARKET_OPEN = time(9, 15)
_MARKET_CLOSE = time(15, 30)


async def run(
    pool: Any,
    kite: KiteClient,
    settings: Settings,
    clock: Any,
) -> dict[str, Any]:
    """Fetch near-month futures 1m candles (with OI) for tracked underlyings."""
    now = clock.now()
    local_now = now.astimezone(MARKET_TZ)
    today = local_now.date()
    today_open = datetime.combine(today, _MARKET_OPEN, MARKET_TZ)

    if not (local_now.time() >= _MARKET_OPEN):
        return {"skipped": "outside market hours"}

    summary: dict[str, Any] = {}

    for underlying in settings.futures_oi_underlyings:
        try:
            result = await _fetch_one(pool, kite, underlying, today, today_open, now)
            summary[underlying] = result
        except Exception as exc:
            log.warning("futures_oi: %s: %s", underlying, exc)
            summary[underlying] = {"status": "error", "reason": str(exc)}

    return summary


async def _fetch_one(
    pool: Any,
    kite: KiteClient,
    underlying: str,
    today: date,
    today_open: datetime,
    now: datetime,
) -> dict[str, Any]:
    async with pool.acquire() as conn:
        # Find the nearest-expiry futures contract.
        contract = await conn.fetchrow(
            """SELECT instrument_token, expiry FROM app.instruments
               WHERE instrument_type = 'FUT'
                 AND tradingsymbol LIKE $1 || '%'
                 AND expiry > $2
               ORDER BY expiry ASC LIMIT 1""",
            underlying,
            today,
        )
        if contract is None:
            return {
                "status": "no_contract",
                "reason": f"no active futures contract for {underlying}",
            }

        token: int = contract["instrument_token"]
        expiry: date = contract["expiry"]

        # Find the last stored ts for this underlying.
        last_ts: datetime | None = await conn.fetchval(
            "SELECT MAX(ts) FROM app.futures_oi_1m WHERE underlying = $1",
            underlying,
        )

    # _kite_ts() formats without TZ conversion, so pass IST-aware datetimes.
    since: datetime = (last_ts if last_ts is not None else today_open).astimezone(MARKET_TZ)
    fetch_to = (now - timedelta(seconds=30)).astimezone(MARKET_TZ)

    if since >= fetch_to:
        return {"status": "up_to_date", "expiry": expiry.isoformat()}

    candles_raw = await kite.historical_raw(
        token,
        "minute",
        since,
        fetch_to,
        oi=True,
    )

    if not candles_raw:
        return {"status": "no_new_bars", "expiry": expiry.isoformat()}

    rows_inserted = 0
    async with pool.acquire() as conn:
        for record in candles_raw:
            try:
                c = parse_candle(record)
            except Exception as exc:
                log.warning("futures_oi: %s: bad candle %r: %s", underlying, record, exc)
                continue

            if c.oi is None:
                continue  # Kite didn't return OI for this bar — skip

            result = await conn.fetchval(
                """INSERT INTO app.futures_oi_1m
                       (ts, underlying, expiry, close_paisa, volume, oi)
                   VALUES ($1, $2, $3, $4, $5, $6)
                   ON CONFLICT (underlying, ts) DO NOTHING
                   RETURNING 1""",
                c.ts,
                underlying,
                expiry,
                c.close,
                c.volume,
                c.oi,
            )
            if result:
                rows_inserted += 1

    log.info(
        "futures_oi: %s expiry=%s inserted=%d (fetched %d candles)",
        underlying,
        expiry,
        rows_inserted,
        len(candles_raw),
    )
    return {
        "status": "ok",
        "expiry": expiry.isoformat(),
        "rows": rows_inserted,
        "candles_fetched": len(candles_raw),
    }
