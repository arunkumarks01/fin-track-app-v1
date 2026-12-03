"""NSE's published daily index valuation — P/E, P/B and trailing dividend yield.

Source: nsearchives.nseindia.com/content/indices/ind_close_all_DDMMYYYY.csv, one row per
index per trading day. Same archive rules as slices 1c/1e/1f: honest User-Agent, a 403 is a
refusal that stops the load and is never worked around, a 404 is a gap that is not invented.

The dividend yield here is the Black-Scholes `q` input. It is a TRAILING measure — NSE
derives it from dividends already paid — so it is a proxy for the forward yield the model
actually wants, never a forecast. It differs sharply per index (0.51% PHARMA vs 3.53% IT on
2026-12-02), which is why there is no sound global default.
"""

from __future__ import annotations

import csv
import io
import logging
from datetime import date, datetime
from typing import Any

from app.data.nse_archive import NseArchiveClient

log = logging.getLogger(__name__)

DATASET = "index_valuation"

# NSE's "Index Name" spelling → FinTrack's canonical symbol. NSE writes these in title
# case ("Nifty Bank"); matching is case-insensitive, so only the wording matters here.
_NSE_INDEX_NAMES: dict[str, str] = {
    "nifty 50": "NSE:NIFTY 50",
    "nifty next 50": "NSE:NIFTY NEXT 50",
    "nifty bank": "NSE:NIFTY BANK",
    "nifty financial services": "NSE:NIFTY FIN SERVICE",
    "nifty midcap select": "NSE:NIFTY MID SELECT",
    "nifty it": "NSE:NIFTY IT",
    "nifty midcap 150": "NSE:NIFTY MIDCAP 150",
    "nifty auto": "NSE:NIFTY AUTO",
    "nifty pharma": "NSE:NIFTY PHARMA",
}


def valuation_url(indices_base: str, day: date) -> str:
    return f"{indices_base.rstrip('/')}/ind_close_all_{day.strftime('%d%m%Y')}.csv"


def _bps(value: str) -> int | None:
    """NSE prints the yield as a percentage, sometimes as '.98' with no leading zero.

    A blank or '-' means NSE published none for that index: that is a gap, not a zero.
    """
    text = value.strip()
    if not text or text in ("-", "NA", "nil"):
        return None
    bps = round(float(text) * 100)
    return bps if 0 <= bps <= 20000 else None


def _decimal(value: str) -> float | None:
    text = value.strip()
    if not text or text in ("-", "NA", "nil"):
        return None
    parsed = float(text)
    return parsed if parsed > 0 else None


def parse_index_valuation(text: str, source_file: str) -> list[dict[str, Any]]:
    """Parse one ind_close_all file. Only the indices FinTrack tracks are kept.

    A row whose close is unusable is skipped rather than stored at a guessed price.
    """
    rows: list[dict[str, Any]] = []
    for record in csv.DictReader(io.StringIO(text.strip())):
        clean = {k.strip(): (v or "").strip() for k, v in record.items() if k}
        symbol = _NSE_INDEX_NAMES.get(clean.get("Index Name", "").lower())
        if symbol is None:
            continue
        try:
            close = round(float(clean["Closing Index Value"]) * 100)
            day, month, year = clean["Index Date"].split("-")
            trade_date = date(int(year), int(month), int(day))
        except (KeyError, ValueError):
            continue
        if close <= 0:
            continue
        rows.append(
            {
                "index_symbol": symbol,
                "trade_date": trade_date,
                "close_paisa": close,
                "pe": _decimal(clean.get("P/E", "")),
                "pb": _decimal(clean.get("P/B", "")),
                "div_yield_bps": _bps(clean.get("Div Yield", "")),
                "source_file": source_file,
            }
        )
    return rows


async def load_index_valuation(
    pool: Any,
    archive: NseArchiveClient,
    indices_base_url: str,
    day: date,
    now: datetime,
) -> dict[str, Any]:
    """Load one session's index valuation. A 403 propagates; a 404 is reported as a gap."""
    url = valuation_url(indices_base_url, day)
    source_file = url.rsplit("/", 1)[-1]
    body = await archive.fetch_file(url)
    if body is None:
        return {"status": "missing", "date": day.isoformat(), "file": source_file}

    rows = parse_index_valuation(body.decode("utf-8", errors="replace"), source_file)
    if not rows:
        return {"status": "empty", "date": day.isoformat(), "file": source_file}

    async with pool.acquire() as conn:
        await conn.executemany(
            """INSERT INTO app.index_valuation
                   (index_symbol, trade_date, close_paisa, pe, pb,
                    div_yield_bps, source_file, fetched_at)
               VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
               ON CONFLICT (index_symbol, trade_date) DO NOTHING""",
            [
                (
                    r["index_symbol"],
                    r["trade_date"],
                    r["close_paisa"],
                    r["pe"],
                    r["pb"],
                    r["div_yield_bps"],
                    r["source_file"],
                    now,
                )
                for r in rows
            ],
        )
    with_yield = sum(1 for r in rows if r["div_yield_bps"] is not None)
    log.info("index_valuation %s: %d rows (%d with a yield)", day, len(rows), with_yield)
    return {
        "status": "ok",
        "date": day.isoformat(),
        "file": source_file,
        "rows": len(rows),
        "with_dividend_yield": with_yield,
    }


async def dividend_yield_as_of(
    conn: Any, index_symbol: str, as_of: date, max_age_days: int
) -> dict[str, Any]:
    """The newest trailing dividend yield PUBLISHED ON OR BEFORE `as_of`.

    Point-in-time by construction: an analysis stamped at T can only ever see a yield NSE
    had already published by T, so re-running an old analysis cannot silently pick up a
    yield that did not exist yet. Returns a reason instead of a number when there is
    nothing usable, so the caller can withhold IV and Greeks rather than guess.
    """
    row = await conn.fetchrow(
        """SELECT trade_date, div_yield_bps, source_file
           FROM app.index_valuation
           WHERE index_symbol = $1 AND trade_date <= $2 AND div_yield_bps IS NOT NULL
           ORDER BY trade_date DESC LIMIT 1""",
        index_symbol,
        as_of,
    )
    if row is None:
        return {"bps": None, "reason": "no_published_dividend_yield"}
    age = (as_of - row["trade_date"]).days
    if age > max_age_days:
        return {
            "bps": None,
            "reason": "dividend_yield_stale",
            "as_of_date": row["trade_date"].isoformat(),
            "age_days": age,
            "max_age_days": max_age_days,
        }
    return {
        "bps": row["div_yield_bps"],
        "reason": None,
        "as_of_date": row["trade_date"].isoformat(),
        "age_days": age,
        "source": row["source_file"],
        "basis": "NSE published trailing 12-month dividend yield; a proxy, not a forecast",
    }
