"""NSE index constituent lists — downloaded from nsearchives.nseindia.com.

One load per index per day is enough; runs ON CONFLICT DO NOTHING so reruns
are safe.  A 403 is a refusal — never worked around, never spoofed.
"""

from __future__ import annotations

import csv
import io
import logging
from datetime import date
from typing import Any

import httpx

from app.core.config import Settings

log = logging.getLogger(__name__)

# Maps canonical FinTrack index symbol → NSE archive CSV path.
# Format: "Company Name","Industry","Symbol","Series","ISIN Code"
_INDEX_URLS: dict[str, str] = {
    "NSE:NIFTY 50": "https://nsearchives.nseindia.com/content/indices/ind_nifty50list.csv",
    "NSE:NIFTY BANK": "https://nsearchives.nseindia.com/content/indices/ind_niftybankindex.csv",
    "NSE:NIFTY FIN SERVICE": "https://nsearchives.nseindia.com/content/indices/ind_niftyfinancialservicesindex.csv",
    "NSE:NIFTY IT": "https://nsearchives.nseindia.com/content/indices/ind_niftyit.csv",
    "NSE:NIFTY MIDCAP 150": "https://nsearchives.nseindia.com/content/indices/ind_niftymidcap150index.csv",
    "NSE:NIFTY NEXT 50": "https://nsearchives.nseindia.com/content/indices/ind_niftynext50list.csv",
    "NSE:NIFTY AUTO": "https://nsearchives.nseindia.com/content/indices/ind_niftyautoindex.csv",
    "NSE:NIFTY PHARMA": "https://nsearchives.nseindia.com/content/indices/ind_niftypharmaindex.csv",
}


async def load_index_constituents(
    pool: Any,
    http_client: httpx.AsyncClient,
    settings: Settings,
) -> dict[str, Any]:
    """Download and store index constituent lists from NSE archive. Returns summary."""
    today = date.today()
    summary: dict[str, Any] = {}

    for index_symbol, url in _INDEX_URLS.items():
        try:
            resp = await http_client.get(
                url,
                headers={"User-Agent": settings.nse_user_agent},
                follow_redirects=True,
            )
        except Exception as exc:
            log.warning("constituents: %s: network error: %s", index_symbol, exc)
            summary[index_symbol] = {"status": "error", "reason": str(exc)}
            continue

        if resp.status_code == 403:
            log.warning("constituents: %s: 403 Forbidden — stopped", index_symbol)
            summary[index_symbol] = {"status": "refused_403"}
            continue
        if resp.status_code == 404:
            log.warning("constituents: %s: 404 — gap, skipping", index_symbol)
            summary[index_symbol] = {"status": "not_found_404"}
            continue
        if resp.status_code != 200:
            log.warning("constituents: %s: HTTP %d", index_symbol, resp.status_code)
            summary[index_symbol] = {"status": "error", "reason": f"HTTP {resp.status_code}"}
            continue

        try:
            rows = _parse_csv(resp.text)
        except Exception as exc:
            log.warning("constituents: %s: parse error: %s", index_symbol, exc)
            summary[index_symbol] = {"status": "error", "reason": f"parse: {exc}"}
            continue

        if not rows:
            summary[index_symbol] = {"status": "empty"}
            continue

        inserted = 0
        async with pool.acquire() as conn:
            for row in rows:
                result = await conn.fetchval(
                    """INSERT INTO app.index_constituents
                           (index_symbol, member_symbol, company_name, industry,
                            series, isin, effective_date)
                       VALUES ($1, $2, $3, $4, $5, $6, $7)
                       ON CONFLICT DO NOTHING
                       RETURNING 1""",
                    index_symbol,
                    row["member_symbol"],
                    row["company_name"],
                    row["industry"],
                    row["series"],
                    row["isin"],
                    today,
                )
                if result:
                    inserted += 1

        log.info("constituents: %s: %d members (%d new)", index_symbol, len(rows), inserted)
        summary[index_symbol] = {"status": "ok", "members": len(rows), "inserted": inserted}

    return summary


def _parse_csv(text: str) -> list[dict[str, str]]:
    """Parse NSE constituent CSV. Columns: Company Name, Industry, Symbol, Series, ISIN Code."""
    reader = csv.DictReader(io.StringIO(text.strip()))
    rows = []
    for record in reader:
        # Strip all keys and values; skip blank rows.
        clean = {k.strip(): (v.strip() if v else "") for k, v in record.items() if k}
        symbol = clean.get("Symbol", "").strip()
        if not symbol:
            continue
        rows.append(
            {
                "member_symbol": f"NSE:{symbol}",
                "company_name": clean.get("Company Name") or clean.get("Company Name ", ""),
                "industry": clean.get("Industry", ""),
                "series": clean.get("Series", "EQ") or "EQ",
                "isin": clean.get("ISIN Code", ""),
            }
        )
    return rows


async def get_latest_constituents(
    conn: Any,
    index_symbol: str,
    as_of: date | None = None,
) -> list[dict[str, Any]] | None:
    """Return the most recent constituent list for index_symbol, optionally as of a date."""
    date_filter = as_of or date.today()
    rows = await conn.fetch(
        """SELECT member_symbol, company_name, industry, series, isin, weight_pct, effective_date
           FROM app.index_constituents
           WHERE index_symbol = $1
             AND effective_date = (
                 SELECT MAX(effective_date) FROM app.index_constituents
                 WHERE index_symbol = $1 AND effective_date <= $2
             )
           ORDER BY member_symbol""",
        index_symbol,
        date_filter,
    )
    if not rows:
        return None
    return [dict(r) for r in rows]
