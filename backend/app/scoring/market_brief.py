"""Explain stored market regime observations without inventing missing context.

Reuses existing stored data (index constituents, announcements, economic events, GIFT Nifty /
India VIX quotes) rather than a second calculation path — nothing here recomputes an indicator
or score that another module already owns.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from app.broker.kite.client import KiteClient
from app.core.clock import Clock
from app.core.config import Settings
from app.core.tradingdate import MARKET_TZ
from app.data.coverage import current_universe_coverage
from app.data.econ_calendar import upcoming
from app.data.instruments import GIFT_NIFTY_SYMBOL, INDIA_VIX_SYMBOL
from app.data.reference_report import recent_news
from app.market_analysis.source import current_quote

SECTOR_INDEX_SYMBOL = "NSE:NIFTY 50"
ANNOUNCEMENT_LOOKBACK_DAYS = 3
ANNOUNCEMENT_LIMIT = 10


async def sector_breadth(conn: Any, index_symbol: str, as_of: date) -> dict[str, Any] | None:
    """Advancers/decliners by industry among an index's current constituents, from the two
    most recent stored daily closes per member. Returns None only when no member has two
    stored closes yet (never a guess)."""
    total = await conn.fetchval(
        """SELECT count(*) FROM app.index_constituents WHERE index_symbol=$1
           AND effective_date=(SELECT max(effective_date) FROM app.index_constituents
                                WHERE index_symbol=$1 AND effective_date<=$2)""",
        index_symbol,
        as_of,
    )
    if not total:
        return None
    rows = await conn.fetch(
        """WITH latest AS (
               SELECT member_symbol AS symbol, industry FROM app.index_constituents
               WHERE index_symbol=$1 AND effective_date=(
                   SELECT max(effective_date) FROM app.index_constituents
                   WHERE index_symbol=$1 AND effective_date<=$2)
           ),
           closes AS (
               SELECT c.symbol, c.ts, c.close,
                      row_number() OVER (PARTITION BY c.symbol ORDER BY c.ts DESC) AS rn
               FROM app.ohlcv_candles c JOIN latest l ON l.symbol=c.symbol
               WHERE c.timeframe='1d'
           ),
           changes AS (
               SELECT a.symbol, a.ts AS last_ts, a.close AS last_close, b.close AS prev_close,
                      l.industry
               FROM closes a JOIN closes b ON b.symbol=a.symbol AND b.rn=2
               JOIN latest l ON l.symbol=a.symbol
               WHERE a.rn=1
           )
           SELECT industry, max(last_ts) AS last_ts, count(*) AS members,
                  count(*) FILTER (WHERE last_close > prev_close) AS advancers,
                  count(*) FILTER (WHERE last_close < prev_close) AS decliners
           FROM changes GROUP BY industry ORDER BY industry""",
        index_symbol,
        as_of,
    )
    if not rows:
        return None
    sample = sum(r["members"] for r in rows)
    return {
        "index_symbol": index_symbol,
        "constituents": total,
        "sample_size": sample,
        "as_of": max(r["last_ts"] for r in rows).isoformat(),
        "basis": "last two stored daily closes per constituent; not necessarily today's session",
        "sectors": [
            {
                "industry": r["industry"],
                "members": r["members"],
                "advancers": r["advancers"],
                "decliners": r["decliners"],
                "unchanged": r["members"] - r["advancers"] - r["decliners"],
            }
            for r in rows
        ],
    }


async def global_context(kite: KiteClient | None, clock: Clock) -> dict[str, Any] | None:
    """GIFT Nifty (overnight/global proxy) and India VIX live quotes, where Kite is logged in."""
    gift = await current_quote(kite, GIFT_NIFTY_SYMBOL, clock)
    vix = await current_quote(kite, INDIA_VIX_SYMBOL, clock)
    if gift is None and vix is None:
        return None
    return {"gift_nifty": gift, "india_vix": vix}


async def recent_announcements(conn: Any, as_of: date) -> list[dict[str, Any]]:
    """Market-wide recent company announcements — context, not filtered to a watchlist."""
    rows = await conn.fetch(
        """SELECT symbol, announced_on, category, body FROM app.announcements
           WHERE announced_on >= $1 ORDER BY announced_on DESC, id DESC LIMIT $2""",
        as_of - timedelta(days=ANNOUNCEMENT_LOOKBACK_DAYS),
        ANNOUNCEMENT_LIMIT,
    )
    return [
        {
            "symbol": r["symbol"],
            "announced_on": r["announced_on"].isoformat(),
            "category": r["category"],
            "body": r["body"],
        }
        for r in rows
    ]


def regime_assessment(scans: dict[str, Any]) -> dict[str, Any]:
    latest = scans.get("latest") or {}
    history = scans.get("history") or []
    regime = latest.get("regime") or {}
    previous = next((s for s in history[1:] if s.get("regime")), None)
    prior_regime = previous.get("regime", {}) if previous else {}
    label = regime.get("label")
    current = bool(scans.get("latest_current"))
    missing = [
        name
        for name, key in (
            ("volatility", "vix_close_bps"),
            ("breadth", "breadth_pct"),
            ("FII futures positioning", "fii_long_bps"),
        )
        if regime.get(key) is None
    ]
    missing.append("FII/DII cash-segment flows (only F&O positioning is stored, see above)")

    components = []
    if regime.get("breadth_pct") is not None:
        components.append(
            (
                "breadth",
                1 if regime["breadth_pct"] >= 60 else -1 if regime["breadth_pct"] <= 40 else 0,
            )
        )
    if regime.get("fii_long_bps") is not None:
        components.append(
            (
                "FII futures positioning",
                1
                if regime["fii_long_bps"] >= 5500
                else -1
                if regime["fii_long_bps"] <= 4500
                else 0,
            )
        )
    conflict = []
    positive = [name for name, value in components if value == 1]
    negative = [name for name, value in components if value == -1]
    if positive and negative:
        conflict.append(
            f"{', '.join(positive)} and {', '.join(negative)} point in opposite directions."
        )
    if regime.get("vix_regime") in ("high", "elevated") and positive:
        conflict.append(
            "Elevated volatility warrants caution despite supportive " + ", ".join(positive) + "."
        )

    change = []
    if previous:
        if label != prior_regime.get("label"):
            old_label = prior_regime.get("label", "unknown")
            change.append(f"Regime changed from {old_label} to {label or 'unknown'}.")
        for key, name, divisor, suffix in (
            ("breadth_pct", "Breadth", 1, " percentage points"),
            ("fii_long_bps", "FII futures long share", 100, " percentage points"),
            ("vix_close_bps", "VIX", 100, " points"),
        ):
            if regime.get(key) is not None and prior_regime.get(key) is not None:
                diff = (regime[key] - prior_regime[key]) / divisor
                if diff:
                    change.append(f"{name} changed {diff:+g}{suffix}.")
        if not change:
            change.append(
                "No change in the available regime components since the previous saved scan."
            )

    if not regime:
        summary = "Market assessment unavailable: no saved scan with regime data."
    elif not current:
        summary = (
            "The latest saved market assessment is not confirmed current. "
            "Use its evidence as historical context only."
        )
    else:
        summary = f"The latest saved scan classifies the market as {label or 'unknown'}. "
        summary += "Use this as context for individual setups, not as a trade signal."

    return {
        "assessment": summary,
        "as_of": latest.get("as_of"),
        "source": "saved swing scan",
        "current": current,
        "expected_source_session": scans.get("expected_source_session"),
        "regime": regime or None,
        "changes": change,
        "previous_as_of": previous.get("as_of") if previous else None,
        "conflicts": conflict,
        "missing": missing,
        "history": [
            {"as_of": s.get("as_of"), "regime": s.get("regime")} for s in history if s.get("regime")
        ],
        "limitations": [
            "Saved scan regime uses daily data; it is not a live intraday assessment.",
            "Market-wide classifications do not establish an individual stock's direction.",
        ],
    }


async def market_brief(
    conn: Any,
    scans: dict[str, Any],
    kite: KiteClient | None,
    clock: Clock,
    settings: Settings,
) -> dict[str, Any]:
    """Shared Market Command Centre assessment for the dashboard, API and MCP."""
    brief = regime_assessment(scans)
    now = clock.now()
    today = now.astimezone(MARKET_TZ).date()
    news = await recent_news(conn, 5)
    events = await upcoming(conn, today, today + timedelta(days=7))
    announcements = await recent_announcements(conn, today)
    sector = await sector_breadth(conn, SECTOR_INDEX_SYMBOL, today)
    quote = await current_quote(kite, "NSE:NIFTY 50", clock)
    glob = await global_context(kite, clock)
    universe_coverage = await current_universe_coverage(conn, settings, now)
    brief["context"] = {
        "news": news,
        "events": events,
        "nifty_quote": quote,
        "announcements": announcements,
        "sector_breadth": sector,
        "global": glob,
        "universe_coverage": universe_coverage,
    }
    if not events:
        brief["missing"].append("economic events")
    if sector is None:
        brief["missing"].append("sector rotation")
    if glob is None:
        brief["missing"].append("global markets")
    return brief
