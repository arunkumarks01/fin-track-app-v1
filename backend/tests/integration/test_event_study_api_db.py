"""Event-study catalog and routes against real verified daily history."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

import httpx
import pytest

from app.core.tradingdate import MARKET_TZ, canonical_daily_ts
from app.data.instruments import UniverseMember, sync_universe
from app.db.migrate import migrate
from app.main import create_app
from tests.conftest import build_settings
from tests.fixtures.clock import FrozenClock

pytestmark = pytest.mark.db

NOW = datetime(2026, 2, 1, 10, tzinfo=MARKET_TZ)
SYMBOL = "NSE:AAA"
FIRST = date(2026, 1, 5)
CLOSES = [100, 102, 104, 103, 101, 97, 90, 80, 75, 85, 88, 92]


async def _seed(db: Any) -> None:
    await migrate(db)
    await sync_universe(
        db,
        [UniverseMember(SYMBOL, 101, "equity"), UniverseMember("NSE:NIFTY 50", 10, "index")],
        NOW,
    )
    days = [FIRST + timedelta(days=i) for i in range(len(CLOSES))]
    await db.executemany(
        "INSERT INTO app.nse_archive_files(trade_date,status,fetched_at) VALUES($1,'ok',$2)",
        [(d, NOW) for d in days],
    )
    await db.executemany(
        """INSERT INTO app.nse_bhav
           (symbol,trade_date,prev_close,open,high,low,close,volume)
           VALUES($1,$2,$3,$3,$4,$5,$3,1000)""",
        [(SYMBOL, d, p, p + 3, p - 3) for d, p in zip(days, CLOSES, strict=True)],
    )
    await db.executemany(
        """INSERT INTO app.ohlcv_candles(symbol,timeframe,ts,open,high,low,close,volume)
           VALUES('NSE:NIFTY 50','1d',$1,1000,1000,1000,1000,1000)""",
        [(canonical_daily_ts(d, MARKET_TZ),) for d in days],
    )


async def test_catalog_lists_every_study_with_a_plain_english_question(
    db: Any, test_dsn: str
) -> None:
    await migrate(db)
    app = create_app(build_settings(database_url=test_dsn), clock=FrozenClock(NOW))
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client,
    ):
        response = await client.get("/api/backtest/event-studies")
        assert response.status_code == 200
        ids = {s["id"] for s in response.json()["studies"]}
        assert ids == {
            "overnight-gap",
            "rsi-extension",
            "ema-extension",
            "retest",
            "closing-momentum",
            "day-of-week",
        }


async def test_rsi_extension_route_runs_against_verified_history(db: Any, test_dsn: str) -> None:
    await _seed(db)
    app = create_app(build_settings(database_url=test_dsn), clock=FrozenClock(NOW))
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client,
    ):
        response = await client.get(
            "/api/backtest/event-studies/rsi-extension",
            params={
                "symbol": SYMBOL,
                "start_day": str(FIRST),
                "end_day": str(FIRST + timedelta(days=len(CLOSES))),
                "period": 3,
                "direction": "oversold",
                "threshold": 30,
            },
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["definition"]["direction"] == "oversold"
        assert body["sample_size"] == 1
        assert body["observations"][0]["forward_return_pct"] < 0


async def test_overnight_gap_route_still_works_unchanged(db: Any, test_dsn: str) -> None:
    await _seed(db)
    app = create_app(build_settings(database_url=test_dsn), clock=FrozenClock(NOW))
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client,
    ):
        response = await client.get(
            "/api/backtest/event-studies/overnight-gap",
            params={
                "symbol": SYMBOL,
                "start_day": str(FIRST),
                "end_day": str(FIRST + timedelta(days=len(CLOSES))),
            },
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["sample_size"] == len(CLOSES) - 1
        assert "median_gap_pct" in body
        assert "stdev_gap_pct" in body


async def test_unknown_symbol_is_rejected(db: Any, test_dsn: str) -> None:
    await migrate(db)
    app = create_app(build_settings(database_url=test_dsn), clock=FrozenClock(NOW))
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client,
    ):
        response = await client.get(
            "/api/backtest/event-studies/closing-momentum",
            params={"symbol": "NSE:ZZZ", "start_day": "2026-01-01", "end_day": "2026-02-01"},
        )
        assert response.status_code == 404
