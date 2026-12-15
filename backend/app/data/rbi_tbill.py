"""RBI 91-day T-bill auction results: the shared risk-free rate assumption.

`app/analytics/assumptions.py` resolves this point-in-time for every option-pricing consumer
(chain, Greeks, position risk scenarios, scoring, BTST). RBI publishes auction results only as
HTML press releases -- no CSV/JSON feed, unlike every other archive this project reads -- so
this module leans on infrastructure that already exists rather than inventing its own RSS
fetch: the `rbi_press` feed in `settings.news_feeds` is already polled every
`news_fetch_cron` by `app/data/news.py` into `app.news_items`, deduplicated by link, with a
real RSS/Atom parser (defusedxml) instead of a hand-rolled one. This module only (1) finds the
newest `app.news_items` row from that feed whose title mentions T-Bills, (2) fetches that
one linked page, and (3) parses its auction-result table.

The page itself has no stable URL pattern to hardcode: checked live 2026-12-14, RBI's newer
CMS per-release permalinks (website.rbi.org.in/web/rbi/-/press-releases/...) now 301 to the
bare homepage, while the older `rbi.org.in/scripts/BS_PressReleaseDisplay.aspx?prid=<id>` style
still works -- evidence RBI's site is mid-migration. Going through `app.news_items` sidesteps
needing to track which pattern is current: the feed always links whatever RBI is actually
serving right now.

The page is a table: a row labelled "Cut-off price / Yield" holds three columns in a fixed
order -- 91 Days, 182 Days, 364 Days -- each a 4-decimal cut-off price (per Rs.100 face value)
followed by "(YTM: X.XXXX%)" on the next line. Flattened to plain text this reads as one
label followed by three (price, YTM) pairs in order, so the first pair after the label is
always the 91-day result. If that anchor or the pair right after it cannot be found with
confidence, nothing is stored -- a government page can change its template at any time, and
the "fail closed, never guess" law applies here more than anywhere else in this codebase,
since there genuinely is no clean source to fall back on. `POST /api/data/tbill/verify`
exists for exactly that gap: a result recorded by hand, same as a reviewed CSV import.

The auction date is taken from the press release's own publish date (already captured as
`published_at` in `app.news_items`) rather than re-parsed from page text: RBI publishes these
same-day, and it is one fewer place for a template change to break this fetcher.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import date, datetime
from math import log as ln
from typing import Any

import httpx

from app.core.config import Settings
from app.core.tradingdate import MARKET_TZ

log = logging.getLogger(__name__)

TERM_DAYS = 91  # the only tenor this project uses for the risk-free rate
NEWS_SOURCE = "rbi_press"

_TITLE_PATTERN = re.compile(r"t-?bills?|treasury\s*bills?", re.IGNORECASE)
_TAG = re.compile(r"<[^>]+>")
_CUTOFF_ANCHOR = re.compile(r"cut[\s-]*off\s*price", re.IGNORECASE)
_PRICE_YTM = re.compile(
    r"(\d{2,3}\.\d{2,4})\s{0,80}\(\s*YTM\s*[:\-]?\s*([\d.]+)\s*%\s*\)",
    re.IGNORECASE | re.DOTALL,
)


class RbiTBillError(RuntimeError):
    """A press release could not be parsed with confidence. Never guessed -- skipped."""


@dataclass(frozen=True)
class TBillResult:
    term_days: int
    auction_date: date
    cutoff_price_1e4: int
    ytm_simple_bps: int | None
    rate_continuous_bps: int
    source_url: str
    raw_excerpt: str


def continuous_rate_bps(cutoff_price_1e4: int, term_days: int) -> int:
    """r_cc = ln(100/price) / (days/365), in bps -- the exact conversion documented against
    app/core/config.py's analytics_option_rate_bps (98.5000/91d -> 606bps)."""
    price = cutoff_price_1e4 / 10_000
    r_cc = ln(100 / price) / (term_days / 365)
    return round(r_cc * 10_000)


def parse_auction_page(text: str, source_url: str, auction_date: date) -> TBillResult:
    """Extract the 91-day cut-off price/YTM from a fetched press-release page's HTML.

    Raises RbiTBillError when the table's shape does not match what RBI is known to
    publish -- never falls back to a guessed number.
    """
    plain = " ".join(_TAG.sub(" ", text).split())
    anchor = _CUTOFF_ANCHOR.search(plain)
    if anchor is None:
        raise RbiTBillError("no 'cut-off price' row found on the page")
    window = plain[anchor.end() : anchor.end() + 400]
    match = _PRICE_YTM.search(window)
    if match is None:
        raise RbiTBillError("no (price, YTM) pair found after the cut-off price row")
    try:
        price_1e4 = round(float(match.group(1)) * 10_000)
        ytm_bps = round(float(match.group(2)) * 100)
    except ValueError as exc:
        raise RbiTBillError(f"unparseable price/YTM: {match.group(0)!r}") from exc
    if not (9_000 <= price_1e4 <= 1_000_000):  # 0.90 .. 100.00 per Rs.100 face value
        raise RbiTBillError(f"cut-off price out of range: {price_1e4}")
    return TBillResult(
        term_days=TERM_DAYS,
        auction_date=auction_date,
        cutoff_price_1e4=price_1e4,
        ytm_simple_bps=ytm_bps,
        rate_continuous_bps=continuous_rate_bps(price_1e4, TERM_DAYS),
        source_url=source_url,
        raw_excerpt=match.group(0)[:2000],
    )


@dataclass
class TBillIngestReport:
    checked_at: datetime
    found_link: str | None = None
    stored: int = 0
    stopped_reason: str | None = None

    def totals(self) -> dict[str, Any]:
        return {
            "found_link": self.found_link,
            "stored": self.stored,
            "stopped_reason": self.stopped_reason,
        }


async def _candidate_links(conn: Any, limit: int) -> list[tuple[str, str, datetime | None]]:
    rows = await conn.fetch(
        """SELECT link, title, published_at FROM app.news_items
           WHERE source = $1 ORDER BY coalesce(published_at, fetched_at) DESC LIMIT 200""",
        NEWS_SOURCE,
    )
    return [
        (r["link"], r["title"], r["published_at"])
        for r in rows
        if _TITLE_PATTERN.search(r["title"] or "")
    ][:limit]


async def run_tbill_ingest(
    pool: Any, http: httpx.AsyncClient, settings: Settings, now: datetime
) -> TBillIngestReport:
    """Best-effort: find the newest matching rbi_press item, fetch and parse it.

    Finding nothing (a quiet week between auctions, the feed not yet caught up, no title
    match) is a no-op, not an error -- `stopped_reason` stays None. A page that fails to
    parse logs a warning and is also a no-op: the previous stored rate, or the dated config
    fallback, remains in effect until a human verifies one via POST /api/data/tbill/verify.
    """
    report = TBillIngestReport(checked_at=now)
    async with pool.acquire() as conn:
        candidates = await _candidate_links(conn, limit=5)
    if not candidates:
        report.stopped_reason = "no rbi_press item mentions T-Bills yet"
        return report
    link, title, published_at = candidates[0]
    report.found_link = link
    if published_at is None:
        report.stopped_reason = f"'{title}' has no publish date to use as the auction date"
        return report
    try:
        resp = await http.get(link, headers={"User-Agent": settings.nse_user_agent}, timeout=30.0)
    except httpx.TransportError as exc:
        report.stopped_reason = f"{link} unreachable: {type(exc).__name__}"
        return report
    if resp.status_code != 200:
        report.stopped_reason = f"{link} returned HTTP {resp.status_code}"
        return report
    try:
        result = parse_auction_page(resp.text, link, published_at.astimezone(MARKET_TZ).date())
    except RbiTBillError as exc:
        log.warning("rbi_tbill: could not parse %s: %s", link, exc)
        report.stopped_reason = f"could not parse {link}: {exc}"
        return report
    async with pool.acquire() as conn:
        tag = await conn.execute(
            """INSERT INTO app.tbill_auctions
                   (term_days, auction_date, cutoff_price_1e4, ytm_simple_bps,
                    rate_continuous_bps, source_url, raw_excerpt, fetched_at, verified)
               VALUES ($1, $2, $3, $4, $5, $6, $7, $8, false)
               ON CONFLICT (term_days, auction_date) DO NOTHING""",
            result.term_days,
            result.auction_date,
            result.cutoff_price_1e4,
            result.ytm_simple_bps,
            result.rate_continuous_bps,
            result.source_url,
            result.raw_excerpt,
            now,
        )
    report.stored = 1 if tag == "INSERT 0 1" else 0
    return report
