from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock

import asyncpg
import httpx
import pytest

from app.core.tradingdate import MARKET_TZ
from app.db.migrate import migrate
from app.main import create_app
from tests.conftest import TEST_TOKEN, build_settings
from tests.fixtures.clock import FrozenClock

pytestmark = pytest.mark.db


@pytest.mark.parametrize(
    ("symbol", "kind", "has_derivatives"),
    [
        ("NSE:NIFTY BANK", "index", True),
        ("NSE:HDFCBANK", "equity", True),
        ("NSE:CASHONLY", "equity", False),
    ],
)
async def test_analyze_live_save_reload_and_asof_without_scoring(
    db: Any,
    test_dsn: str,
    symbol: str,
    kind: str,
    has_derivatives: bool,
) -> None:
    await migrate(db)
    now = datetime(2026, 12, 3, 10, 17, 30, tzinfo=MARKET_TZ)
    ticker = symbol.split(":", 1)[1]
    await db.execute(
        """INSERT INTO app.instruments(instrument_token,exchange_token,tradingsymbol,
           exchange,segment,instrument_type,tick_size,lot_size,refreshed_at)
           VALUES(1,1,$1,'NSE','NSE','EQ',5,1,$2)""",
        ticker,
        now,
    )
    if kind == "index":
        await db.execute(
            "INSERT INTO app.universe(symbol,instrument_token,kind,refreshed_at) "
            "VALUES($1,1,$2,$3)",
            symbol,
            kind,
            now,
        )
    if has_derivatives:
        underlying = "BANKNIFTY" if kind == "index" else ticker
        await db.execute(
            """INSERT INTO app.instruments(instrument_token,exchange_token,tradingsymbol,
               name,exchange,segment,instrument_type,tick_size,lot_size,refreshed_at)
               VALUES(2,2,'TESTFUT',$1,'NFO','NFO-FUT','FUT',5,1,$2)""",
            underlying,
            now,
        )
    start = now.replace(hour=9, minute=15, second=0)
    raw = [
        [(start + timedelta(minutes=i)).isoformat(), 100 + i, 102 + i, 99 + i, 101 + i, 100]
        for i in range(90)
    ]
    kite = AsyncMock()
    kite.quote.return_value = {}
    kite.historical_raw.return_value = raw
    app = create_app(build_settings(database_url=test_dsn), clock=FrozenClock(now))
    pool = await asyncpg.create_pool(test_dsn, min_size=1, max_size=2)
    app.state.pool = pool
    app.state.analysis_kite = kite
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://t"
        ) as client:
            path = "/api/market-analysis/analyze"
            body = {"symbol": symbol, "mode": "intraday"}
            assert (await client.post(path, json=body)).status_code == 401
            headers = {"Authorization": f"Bearer {TEST_TOKEN}"}
            response = await client.post(path, json=body, headers=headers)
            assert response.status_code == 201, response.text
            result = response.json()
            assert result["derivatives_available"] == has_derivatives
            assert result["chart"][-1]["state"] == "forming"
            assert result["chart"][-1]["t"] == int(start.replace(hour=10, minute=15).timestamp())
            assert await db.fetchval("SELECT count(*) FROM app.ohlcv_1m") == 0
            assert await db.fetchval("SELECT count(*) FROM app.ohlcv_candles") == 0
            assert await db.fetchval("SELECT count(*) FROM app.scoring_scans") == 0
            saved = await client.get(f"/api/market-analysis/analyses/{result['analysis_id']}")
            assert saved.json() == result
            history = await client.get("/api/market-analysis/history", params={"symbol": symbol})
            assert history.json()["history"][0]["analysis_id"] == result["analysis_id"]
            historical = await client.post(
                path, json={**body, "as_of": now.isoformat()}, headers=headers
            )
            assert historical.status_code == 201, historical.text
            # Live 10:17 minute is excluded at historical 10:17:30; only closed minutes.
            assert (
                historical.json()["chart"][-1]["close_paisa"] < result["chart"][-1]["close_paisa"]
            )
            assert kite.historical_raw.await_count >= 2  # intraday and daily inputs
            assert len(result["multi_timeframe"]["timeframes"]) == 2
            assert result["structure"]["status"] in ("partial", "unavailable")
            assert len(result["strategy_signals"]["signals"]) == 5
            assert len(result["chart"]) <= app.state.settings.analysis_chart_bars
            assert (
                await client.post(
                    path,
                    json={**body, "as_of": (now + timedelta(days=1)).isoformat()},
                    headers=headers,
                )
            ).status_code == 422
            assert (await client.get("/api/market-analysis/analyses/999999")).status_code == 404
    finally:
        await pool.close()


async def test_analysis_sql_matches_shared_derivation_on_special_session(db: Any) -> None:
    await migrate(db)
    start = datetime(2026, 11, 1, 18, tzinfo=MARKET_TZ)
    await db.execute("INSERT INTO app.instrument_ids(symbol) VALUES('NSE:TEST')")
    sid = await db.fetchval("SELECT sid FROM app.instrument_ids WHERE symbol='NSE:TEST'")
    await db.execute(
        """INSERT INTO app.exchange_sessions(exchange,session_date,session_open,
           expected_minutes,benchmark,refreshed_at) VALUES('NSE',$1,$2,30,'NSE:TEST',$3)""",
        start.date(),
        start,
        start + timedelta(minutes=30),
    )
    await db.executemany(
        """INSERT INTO app.ohlcv_1m(ts,sid,open,high,low,close,volume)
           VALUES($1,$2,10000,10200,9900,10100,100)""",
        [(start + timedelta(minutes=i), sid) for i in range(30)],
    )
    end = start + timedelta(minutes=30)
    old = await db.fetch(
        "SELECT bucket,open,high,low,close,volume "
        "FROM app.intraday_bars('NSE:TEST',interval '5 minutes',$1,$2)",
        start,
        end,
    )
    new = await db.fetch(
        "SELECT t,open,high,low,close,volume "
        "FROM app.market_analysis_minutes('NSE:TEST',$1,$2,false,interval '5 minutes')",
        start,
        end,
    )
    assert [tuple(r) for r in old] == [tuple(r) for r in new]
    await db.execute(
        """INSERT INTO app.market_analysis_observations
           (symbol,timeframe,ts,observed_at,open,high,low,close,volume)
           VALUES('NSE:TEST','1m',$1,$2,20000,20200,19900,20100,100)""",
        start,
        end,
    )
    mixed = await db.fetch(
        "SELECT t,open,high,low,close,volume "
        "FROM app.market_analysis_minutes('NSE:TEST',$1,$2,true,interval '5 minutes')",
        start,
        end,
    )
    assert [tuple(r) for r in old] == [tuple(r) for r in mixed]
    cutoff = start + timedelta(minutes=12)
    query = (
        "SELECT t,open,high,low,close,volume FROM app.market_analysis_minutes"
        "('NSE:TEST',$1,$2,false,interval '5 minutes')"
    )
    before = await db.fetch(query, start, cutoff)
    await db.execute("UPDATE app.ohlcv_1m SET high=999999,close=999999 WHERE ts>=$1", cutoff)
    after = await db.fetch(query, start, cutoff)
    assert [tuple(r) for r in before] == [tuple(r) for r in after]
