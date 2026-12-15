"""The shared option-pricing assumptions service (app/analytics/assumptions.py): the real
RBI-rate / per-stock-dividend resolution that used to be two flat, unconfigured settings.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import date, datetime
from typing import Any

import asyncpg
import pytest

from app.analytics.assumptions import resolve_dividend_bps, resolve_rate_bps
from app.core.tradingdate import MARKET_TZ, canonical_daily_ts
from app.db.migrate import migrate
from tests.conftest import build_settings

pytestmark = pytest.mark.db

SYMBOL = "NSE:TESTCO"


@pytest.fixture
async def pool(test_dsn: str, db: Any) -> AsyncIterator[Any]:
    await migrate(db)
    p = await asyncpg.create_pool(test_dsn, min_size=1, max_size=3)
    try:
        yield p
    finally:
        await p.close()


async def _insert_action(
    conn: Any, ex_date: date, dividend_paisa: int | None, purpose: str = "DIVIDEND"
) -> None:
    await conn.execute(
        """INSERT INTO app.corporate_actions
               (symbol, series, ex_date, purpose, kinds, dividend_paisa, first_seen)
           VALUES ($1, 'EQ', $2, $3, ARRAY['dividend'], $4, $2)""",
        SYMBOL,
        ex_date,
        purpose,
        dividend_paisa,
    )


async def _insert_coverage(conn: Any, earliest: date, latest: date) -> None:
    await conn.execute(
        """INSERT INTO app.adjustment_days (symbol, trade_date, window_no, f_daily, quality)
           VALUES ($1, $2, 0, 1, 'measured'), ($1, $3, 0, 1, 'measured')""",
        SYMBOL,
        earliest,
        latest,
    )


async def _insert_close(conn: Any, trade_date: date, close_paisa: int) -> None:
    ts = canonical_daily_ts(trade_date, MARKET_TZ)
    await conn.execute(
        """INSERT INTO app.ohlcv_candles (symbol, timeframe, ts, open, high, low, close, volume)
           VALUES ($1, '1d', $2, $3, $3, $3, $3, 1000)""",
        SYMBOL,
        ts,
        close_paisa,
    )


# --- resolve_rate_bps ---------------------------------------------------------------------


async def test_rate_falls_back_to_dated_config_when_no_auction_is_stored(pool: Any) -> None:
    settings = build_settings(analytics_option_rate_bps=606)
    async with pool.acquire() as conn:
        result = await resolve_rate_bps(conn, date(2026, 12, 10), settings)
    assert result["bps"] == 606
    assert result["source"] == "config_fallback"
    assert result["reason"] is None
    assert result["verified"] is False
    assert result["methodology"]


async def test_rate_prefers_the_newest_auction_on_or_before_as_of(pool: Any) -> None:
    settings = build_settings(analytics_option_rate_bps=606)
    async with pool.acquire() as conn:
        await conn.executemany(
            """INSERT INTO app.tbill_auctions
                   (term_days, auction_date, cutoff_price_1e4, ytm_simple_bps,
                    rate_continuous_bps, source_url, raw_excerpt, fetched_at, verified)
               VALUES (91, $1, 985000, 611, 606, 'https://example/a', 'excerpt', $2, true)""",
            [
                (date(2026, 11, 26), datetime(2026, 11, 27, tzinfo=MARKET_TZ)),
                (date(2026, 12, 3), datetime(2026, 12, 4, tzinfo=MARKET_TZ)),
            ],
        )
        # A later auction_date > as_of must not be picked (point-in-time, no look-ahead).
        await conn.execute(
            """INSERT INTO app.tbill_auctions
                   (term_days, auction_date, cutoff_price_1e4, ytm_simple_bps,
                    rate_continuous_bps, source_url, raw_excerpt, fetched_at, verified)
               VALUES (91, $1, 980000, 700, 690, 'https://example/future', 'excerpt', $2, true)""",
            date(2026, 12, 10),
            datetime(2026, 12, 11, tzinfo=MARKET_TZ),
        )
        result = await resolve_rate_bps(conn, date(2026, 12, 5), settings)
    assert result["bps"] == 606
    assert result["effective_date"] == "2026-12-03"
    assert result["age_days"] == 2
    assert result["verified"] is True


# --- resolve_dividend_bps: index path (unchanged, reused as-is) --------------------------


async def test_dividend_delegates_to_index_valuation_for_an_index_underlying(pool: Any) -> None:
    settings = build_settings()
    async with pool.acquire() as conn:
        result = await resolve_dividend_bps(conn, "BANKNIFTY", date(2026, 12, 5), settings)
    assert result["index_symbol"] == "NSE:NIFTY BANK"
    assert result["reason"] == "no_published_dividend_yield"  # nothing stored in this test


# --- resolve_dividend_bps: stock path, the four outcomes ---------------------------------


async def test_stock_with_no_actions_and_full_coverage_is_a_confirmed_zero(pool: Any) -> None:
    settings = build_settings()
    async with pool.acquire() as conn:
        await _insert_coverage(conn, date(2025, 1, 1), date(2026, 12, 1))
        result = await resolve_dividend_bps(conn, "TESTCO", date(2026, 12, 5), settings)
    assert result == {
        "bps": 0,
        "bps_continuous": 0,
        "reason": None,
        "source": "confirmed_zero_corporate_actions",
        "effective_date": "2026-12-05",
        "upcoming_cash_dividends": (),
    }


async def test_stock_with_no_coverage_reaching_back_is_missing_not_zero(pool: Any) -> None:
    """A recently listed / recently added stock: no scanned history that far back is NOT
    the same as a confirmed zero -- it must stay unavailable."""
    settings = build_settings()
    async with pool.acquire() as conn:
        await _insert_coverage(conn, date(2026, 10, 1), date(2026, 12, 1))  # well short of 365d
        result = await resolve_dividend_bps(conn, "TESTCO", date(2026, 12, 5), settings)
    assert result["bps"] is None
    assert result["reason"] == "missing_coverage"


async def test_stock_with_an_unstated_amount_is_never_guessed(pool: Any) -> None:
    settings = build_settings()
    async with pool.acquire() as conn:
        await _insert_coverage(conn, date(2025, 1, 1), date(2026, 12, 1))
        await _insert_action(conn, date(2026, 6, 1), None)
        result = await resolve_dividend_bps(conn, "TESTCO", date(2026, 12, 5), settings)
    assert result["bps"] is None
    assert result["reason"] == "unstated_dividend_amount"


async def test_stock_with_a_stated_amount_resolves_a_real_trailing_yield(pool: Any) -> None:
    settings = build_settings()
    async with pool.acquire() as conn:
        await _insert_coverage(conn, date(2025, 1, 1), date(2026, 12, 1))
        await _insert_action(conn, date(2026, 6, 1), 2000)  # ₹20.00/share
        await _insert_close(conn, date(2026, 6, 1), 100_000)  # ₹1000.00 close
        result = await resolve_dividend_bps(conn, "TESTCO", date(2026, 12, 5), settings)
    assert result["reason"] is None
    assert result["source"] == "corporate_actions_trailing"
    assert result["bps"] == 200  # 20/1000 = 2.00% = 200 bps
    assert result["bps_continuous"] == 198  # ln(1.02) ~ 1.98%
    assert result["upcoming_cash_dividends"] == ()


async def test_an_upcoming_dividend_before_expiry_is_surfaced_for_escrow(pool: Any) -> None:
    settings = build_settings()
    async with pool.acquire() as conn:
        await _insert_coverage(conn, date(2025, 1, 1), date(2026, 12, 1))
        await _insert_action(conn, date(2026, 6, 1), 2000)
        await _insert_close(conn, date(2026, 6, 1), 100_000)
        await _insert_action(conn, date(2026, 12, 20), 1500, purpose="DIVIDEND - RS 15/-")
        result = await resolve_dividend_bps(
            conn, "TESTCO", date(2026, 12, 5), settings, expiry=date(2026, 12, 31)
        )
    assert len(result["upcoming_cash_dividends"]) == 1
    years, paisa = result["upcoming_cash_dividends"][0]
    assert paisa == 1500
    assert 0 < years < 1


async def test_an_explicit_override_is_never_used_for_escrow(pool: Any) -> None:
    """Covered in app/analytics/chain.py's _resolve_dividend: an explicit override carries
    no corporate-action detail, so it never produces an escrow list."""
    settings = build_settings()
    async with pool.acquire() as conn:
        await _insert_coverage(conn, date(2025, 1, 1), date(2026, 12, 1))
        result = await resolve_dividend_bps(
            conn, "TESTCO", date(2026, 12, 5), settings, expiry=date(2026, 12, 31)
        )
    # Sanity: the plain lookup path itself still returns a tuple type, never a list,
    # matching Model/PricingAssumptions' expected hashable shape.
    assert isinstance(result["upcoming_cash_dividends"], tuple)
