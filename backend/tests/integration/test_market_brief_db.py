from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any

import pytest

from app.core.tradingdate import MARKET_TZ
from app.data.coverage import current_universe_coverage
from app.data.extract_daily import last_completed_session
from app.data.instruments import GIFT_NIFTY_SYMBOL, INDIA_VIX_SYMBOL
from app.db.migrate import migrate
from app.scoring.market_brief import (
    global_context,
    market_brief,
    recent_announcements,
    sector_breadth,
)
from tests.conftest import build_settings
from tests.fixtures.clock import FrozenClock

pytestmark = pytest.mark.db


@dataclass
class _FakeKite:
    quotes: dict[str, dict[str, Any]] = field(default_factory=dict)

    async def quote(self, keys: list[str]) -> dict[str, Any]:
        return {k: self.quotes[k] for k in keys if k in self.quotes}


async def _insert_universe(db: Any, symbol: str, kind: str, token: int, now: datetime) -> None:
    await db.execute(
        "INSERT INTO app.universe(symbol,instrument_token,kind,refreshed_at) VALUES($1,$2,$3,$4)",
        symbol,
        token,
        kind,
        now,
    )


async def _insert_daily(db: Any, symbol: str, day: datetime, close: int, prior_close: int) -> None:
    for d, c in ((day, prior_close), (day.replace(day=day.day + 1), close)):
        await db.execute(
            """INSERT INTO app.ohlcv_candles(symbol,timeframe,ts,open,high,low,close,volume)
               VALUES($1,'1d',$2,$3,$3,$3,$3,1000)""",
            symbol,
            d,
            c,
        )


async def test_sector_breadth_counts_advancers_and_decliners_by_industry(db: Any) -> None:
    await migrate(db)
    today = datetime(2026, 12, 10, 10, 0, tzinfo=MARKET_TZ).date()
    for sym, industry in (
        ("NSE:AAA", "Banks"),
        ("NSE:BBB", "Banks"),
        ("NSE:CCC", "IT"),
    ):
        await db.execute(
            """INSERT INTO app.index_constituents
               (index_symbol,member_symbol,company_name,industry,series,isin,effective_date)
               VALUES('NSE:NIFTY 50',$1,$1,$2,'EQ','ISIN',$3)""",
            sym,
            industry,
            today,
        )
    day0 = datetime(2026, 12, 9, 0, 0, tzinfo=MARKET_TZ)
    await _insert_daily(db, "NSE:AAA", day0, close=11000, prior_close=10000)  # up
    await _insert_daily(db, "NSE:BBB", day0, close=9000, prior_close=10000)  # down
    await _insert_daily(db, "NSE:CCC", day0, close=10000, prior_close=10000)  # flat

    result = await sector_breadth(db, "NSE:NIFTY 50", today)
    assert result is not None
    assert result["constituents"] == 3
    banks = next(s for s in result["sectors"] if s["industry"] == "Banks")
    expected_banks = {
        "industry": "Banks",
        "members": 2,
        "advancers": 1,
        "decliners": 1,
        "unchanged": 0,
    }
    assert banks == expected_banks
    it = next(s for s in result["sectors"] if s["industry"] == "IT")
    assert it["advancers"] == 0
    assert it["decliners"] == 0
    assert it["unchanged"] == 1


async def test_sector_breadth_is_none_without_any_constituents(db: Any) -> None:
    await migrate(db)
    as_of = datetime(2026, 12, 10, tzinfo=MARKET_TZ).date()
    assert await sector_breadth(db, "NSE:NIFTY 50", as_of) is None


async def test_global_context_is_none_without_kite_never_a_guess() -> None:
    clock = FrozenClock(datetime(2026, 12, 10, tzinfo=MARKET_TZ))
    assert await global_context(None, clock) is None


async def test_global_context_reports_gift_nifty_and_india_vix_quotes() -> None:
    kite = _FakeKite(
        quotes={
            GIFT_NIFTY_SYMBOL: {
                "last_price": Decimal("25000.0"),
                "timestamp": "2026-12-10 09:00:00",
                "last_trade_time": "2026-12-10 09:00:00",
            },
            INDIA_VIX_SYMBOL: {
                "last_price": Decimal("13.5"),
                "timestamp": "2026-12-10 09:15:00",
                "last_trade_time": "2026-12-10 09:15:00",
            },
        }
    )
    clock = FrozenClock(datetime(2026, 12, 10, 9, 20, tzinfo=MARKET_TZ))
    result = await global_context(kite, clock)  # type: ignore[arg-type]
    assert result is not None
    assert result["gift_nifty"]["paisa"] == 2500000
    assert result["india_vix"]["paisa"] == 1350


async def test_recent_announcements_excludes_older_than_lookback(db: Any) -> None:
    await migrate(db)
    today = datetime(2026, 12, 10, tzinfo=MARKET_TZ).date()
    await db.execute(
        """INSERT INTO app.announcements(symbol,announced_on,category,body)
           VALUES('NSE:AAA',$1,'Results','Recent result')""",
        today,
    )
    await db.execute(
        """INSERT INTO app.announcements(symbol,announced_on,category,body)
           VALUES('NSE:BBB',$1,'Results','Old result')""",
        today.replace(day=1),
    )
    result = await recent_announcements(db, today)
    bodies = [r["body"] for r in result]
    assert "Recent result" in bodies
    assert "Old result" not in bodies


async def test_current_universe_coverage_reports_measured_pct_and_missing(db: Any) -> None:
    await migrate(db)
    settings = build_settings()
    now = datetime(2026, 12, 10, 16, 0, tzinfo=MARKET_TZ)
    await _insert_universe(db, "NSE:AAA", "equity", 1, now)
    await _insert_universe(db, "NSE:BBB", "equity", 2, now)
    sid = await db.fetchval(
        "INSERT INTO app.instrument_ids(symbol) VALUES('NSE:AAA') RETURNING sid"
    )
    actual_session = last_completed_session(now, settings.intraday_final_after_ist)
    await db.execute(
        """INSERT INTO app.intraday_session_status(sid,session_date,bars,expected,status)
           VALUES($1,$2,375,375,'complete')""",
        sid,
        actual_session,
    )
    result = await current_universe_coverage(db, settings, now)
    assert result["session_date"] == actual_session.isoformat()
    assert result["universe_size"] == 2
    assert result["with_current_candles"] == 1
    assert result["coverage_pct"] == 50.0
    assert result["missing_symbols"] == [{"symbol": "NSE:BBB", "kind": "equity"}]


async def test_market_brief_assembles_context_and_reflects_real_availability(db: Any) -> None:
    await migrate(db)
    now = datetime(2026, 12, 10, 14, 0, tzinfo=MARKET_TZ)
    today = now.date()
    await db.execute(
        """INSERT INTO app.economic_events
           (event_date,country,kind,title,source_url,imported_at)
           VALUES($1,'IN','rbi_policy','RBI policy day','https://example.test',$2)""",
        today,
        now,
    )
    await db.execute(
        """INSERT INTO app.index_constituents
           (index_symbol,member_symbol,company_name,industry,series,isin,effective_date)
           VALUES('NSE:NIFTY 50','NSE:AAA','AAA','Banks','EQ','ISIN',$1)""",
        today,
    )
    day0 = datetime(2026, 12, 9, 0, 0, tzinfo=MARKET_TZ)
    await _insert_daily(db, "NSE:AAA", day0, close=11000, prior_close=10000)

    settings = build_settings()
    clock = FrozenClock(now)
    brief = await market_brief(db, {"latest": None, "history": []}, None, clock, settings)

    assert brief["context"]["events"]
    assert brief["context"]["sector_breadth"] is not None
    assert brief["context"]["global"] is None
    assert brief["context"]["universe_coverage"]["universe_size"] == 0
    assert "economic events" not in brief["missing"]
    assert "sector rotation" not in brief["missing"]
    assert "global markets" in brief["missing"]
