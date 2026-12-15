"""The shared, point-in-time option-pricing assumptions: risk-free rate and dividend yield.

Every consumer (option chain, Greeks, Kite position risk scenarios, scoring, BTST) calls
this instead of reading a flat settings field, so a backtest-style re-evaluation of a past
day sees only what was knowable then (RBI's rate as of that date, corporate-action data as
of that date) -- no look-ahead bias, the same guarantee `dividend_yield_as_of` already gives
indices. The rate is one number shared market-wide (a risk-free rate does not vary by
underlying); the dividend yield is resolved per underlying, never from a global default.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from math import log1p
from typing import Any

from app.core.config import Settings
from app.core.tradingdate import MARKET_TZ
from app.data.index_valuation import dividend_yield_as_of

# The share series that count as the stock itself (bonds/preference shares share the
# symbol but are not the equity), same filter the stock page already uses.
_EQUITY_SERIES = ("EQ", "BE", "BZ")


def continuous_bps_from_simple(simple_bps: int) -> int:
    """An annual-equivalent (simple) yield in bps as the continuously compounded rate
    Model needs: Model.discounts() is exp(-q*t), so q must be continuous: ln(1 + q)."""
    return round(log1p(simple_bps / 10_000) * 10_000)


async def resolve_rate_bps(conn: Any, as_of: date, settings: Settings) -> dict[str, Any]:
    """The newest real RBI 91-day T-bill result with auction_date <= as_of; failing that,
    the explicitly dated config fallback; failing that, unavailable. Already continuously
    compounded -- callers divide by 10_000 and use directly as Model.rate."""
    row = await conn.fetchrow(
        """SELECT auction_date, rate_continuous_bps, source_url, verified
           FROM app.tbill_auctions WHERE term_days = 91 AND auction_date <= $1
           ORDER BY auction_date DESC LIMIT 1""",
        as_of,
    )
    if row is not None:
        return {
            "bps": row["rate_continuous_bps"],
            "reason": None,
            "source": row["source_url"],
            "effective_date": row["auction_date"].isoformat(),
            "age_days": (as_of - row["auction_date"]).days,
            "verified": row["verified"],
            "methodology": "RBI 91-day T-bill cut-off price, continuously compounded ACT/365",
        }
    if settings.analytics_option_rate_bps is not None:
        return {
            "bps": settings.analytics_option_rate_bps,
            "reason": None,
            "source": "config_fallback",
            "effective_date": None,
            "age_days": None,
            "verified": False,
            "methodology": (
                "temporary, explicitly dated fallback (see ANALYTICS_OPTION_RATE_BPS "
                "in app/core/config.py) -- no RBI auction has been ingested yet"
            ),
        }
    return {
        "bps": None,
        "reason": "no_rate_available",
        "source": None,
        "effective_date": None,
        "age_days": None,
        "verified": False,
        "methodology": None,
    }


async def resolve_dividend_bps(
    conn: Any,
    underlying: str,
    as_of: date,
    settings: Settings,
    *,
    expiry: date | None = None,
) -> dict[str, Any]:
    """Index underlyings delegate straight to the existing, already point-in-time-correct
    NSE trailing yield. A stock underlying is resolved from FinTrack's own verified
    corporate-action data over the trailing `analytics_dividend_lookback_days`:

    - any matching dividend action with no stated amount -> unavailable
      ("unstated_dividend_amount"), never guessed.
    - the lookback window not fully covered by this symbol's own measured history
      (recent listing / recently added to the universe) -> unavailable
      ("missing_coverage"), never assumed zero.
    - full coverage, zero matching actions -> a real, confident zero
      ("confirmed_zero_corporate_actions").
    - one or more stated actions -> their sum as a trailing yield against the latest
      daily close on or before `as_of`.

    `upcoming_cash_dividends` lists any *future*, amount-stated action between `as_of` and
    `expiry` (when given), for Model's discrete escrow support -- always `[]` for an index
    (the continuous yield already covers that case) or when `expiry` is not given.
    """
    index_symbol = settings.chain_index_spot.get(underlying)
    if index_symbol is not None:
        found = await dividend_yield_as_of(
            conn, index_symbol, as_of, settings.analytics_dividend_max_age_days
        )
        bps = found.get("bps")
        return {
            **found,
            "index_symbol": index_symbol,
            "source": found.get("source") or "nse_index_valuation",
            "bps_continuous": continuous_bps_from_simple(bps) if bps is not None else None,
            "upcoming_cash_dividends": (),
        }

    symbol = f"NSE:{underlying}"
    window_start = as_of - timedelta(days=settings.analytics_dividend_lookback_days)
    rows = await conn.fetch(
        """SELECT ex_date, dividend_paisa FROM app.corporate_actions
           WHERE symbol = $1 AND series = ANY($2::text[]) AND 'dividend' = ANY(kinds)
             AND ex_date > $3 AND ex_date <= $4
           ORDER BY ex_date""",
        symbol,
        list(_EQUITY_SERIES),
        window_start,
        as_of,
    )
    if any(r["dividend_paisa"] is None for r in rows):
        return _unavailable("unstated_dividend_amount")

    covered = await conn.fetchval(
        "SELECT min(trade_date) <= $2 FROM app.adjustment_days WHERE symbol = $1",
        symbol,
        window_start,
    )
    if not covered:
        return _unavailable("missing_coverage")

    upcoming: tuple[tuple[float, int], ...] = ()
    if expiry is not None:
        future = await conn.fetch(
            """SELECT ex_date, dividend_paisa FROM app.corporate_actions
               WHERE symbol = $1 AND series = ANY($2::text[]) AND 'dividend' = ANY(kinds)
                 AND ex_date > $3 AND ex_date <= $4 AND dividend_paisa IS NOT NULL
               ORDER BY ex_date""",
            symbol,
            list(_EQUITY_SERIES),
            as_of,
            expiry,
        )
        as_of_dt = datetime.combine(as_of, time(9, 15), MARKET_TZ)
        upcoming = tuple(
            (
                (datetime.combine(r["ex_date"], time(9, 15), MARKET_TZ) - as_of_dt).days / 365,
                r["dividend_paisa"],
            )
            for r in future
        )

    total_paisa = sum(r["dividend_paisa"] for r in rows)
    if total_paisa == 0:
        return {
            "bps": 0,
            "bps_continuous": 0,
            "reason": None,
            "source": "confirmed_zero_corporate_actions",
            "effective_date": as_of.isoformat(),
            "upcoming_cash_dividends": upcoming,
        }

    price_row = await conn.fetchrow(
        """SELECT close FROM app.ohlcv_candles WHERE symbol = $1 AND timeframe = '1d'
           AND ts <= $2 ORDER BY ts DESC LIMIT 1""",
        symbol,
        datetime.combine(as_of, time(23, 59), MARKET_TZ),
    )
    if price_row is None or not price_row["close"]:
        return _unavailable("no_reference_price")

    bps = round(total_paisa / price_row["close"] * 10_000)
    return {
        "bps": bps,
        "bps_continuous": continuous_bps_from_simple(bps),
        "reason": None,
        "source": "corporate_actions_trailing",
        "effective_date": as_of.isoformat(),
        "window_days": settings.analytics_dividend_lookback_days,
        "reference_price_paisa": price_row["close"],
        "upcoming_cash_dividends": upcoming,
    }


def _unavailable(reason: str) -> dict[str, Any]:
    return {
        "bps": None,
        "bps_continuous": None,
        "reason": reason,
        "source": None,
        "upcoming_cash_dividends": (),
    }
