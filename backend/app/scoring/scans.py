"""Scheduled, stored scans. Model evaluation and on-demand requests share one path."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from app.core.config import Settings
from app.core.tradingdate import MARKET_TZ
from app.data.candles import UnknownSymbol
from app.scoring.regime import compute_regime
from app.scoring.reports import candidate_report
from app.scoring.rules import Mode


async def scan_universe(
    pool: Any, settings: Settings, as_of: datetime, mode: Mode
) -> dict[str, Any]:
    local = as_of.astimezone(MARKET_TZ)
    if mode == "intraday" and local.time() < settings.intraday_final_after_ist:
        return {
            "skipped": "Awaiting finalized intraday bars",
            "stopped_reason": "Awaiting finalized intraday bars",
        }

    # Mark close-scan bars as provisional (1d bars are final from next day 08:15 IST).
    # The morning scan at 09:20 uses prior-day finalized candles.
    # The close scan at 15:40 uses same-day candles that are still provisional.
    from datetime import time as _time

    is_provisional = (
        mode == "swing"
        and local.time() >= _time(14, 0)
        and local.time() < settings.daily_bar_final_next_day_ist
    )

    slot = as_of.replace(second=0, microsecond=0)

    async with pool.acquire() as conn:
        symbols = await conn.fetch(
            "SELECT symbol, kind FROM app.universe WHERE active AND kind IN ('equity', 'index') "
            "AND symbol LIKE 'NSE:%' ORDER BY kind, symbol"
        )
        if await conn.fetchval(
            "SELECT 1 FROM app.scoring_scans WHERE mode=$1 AND as_of=$2", mode, slot
        ):
            return {
                "skipped": "This scan is already stored",
                "stopped_reason": "This scan is already stored",
            }
        if not symbols:
            return {"stopped_reason": "No active NSE equities or indices in the universe"}

        # Compute regime once for the whole scan (avoids N identical DB queries).
        regime = await compute_regime(conn, as_of, settings)

    matches = []
    unavailable = []

    for row in symbols:
        symbol = row["symbol"]
        try:
            async with (
                pool.acquire() as conn,
                conn.transaction(isolation="repeatable_read", readonly=True),
            ):
                evaluated = await candidate_report(
                    conn,
                    symbol,
                    mode,
                    slot,
                    settings,
                    "underlying",
                    regime=regime,
                )
        except UnknownSymbol:
            unavailable.append(symbol)
            continue

        t = evaluated["latest_bar"]
        if mode == "intraday" and (
            t is None or datetime.fromtimestamp(t, MARKET_TZ).date() != local.date()
        ):
            unavailable.append(symbol)
            continue
        if evaluated["data_status"] not in ("ok", "warming_up"):
            unavailable.append(symbol)
            continue

        qualified = [e for e in evaluated["evaluations"] if e["status"] == "matched"]
        if qualified:
            # score already computed inside candidate_report (news=None); strip internal keys.
            public_report = {
                key: value for key, value in evaluated.items() if not key.startswith("_")
            }
            matches.append({**public_report, "evaluations": qualified})

    # Sort by pipeline score descending (blocked candidates sort to bottom)
    matches.sort(
        key=lambda m: (
            not m.get("score", {}).get("blocked", False),
            m.get("score", {}).get("total", 0),
        ),
        reverse=True,
    )

    report: dict[str, Any] = {
        "as_of": slot.isoformat(),
        "mode": mode,
        "provisional": is_provisional,
        "regime": {
            "label": regime.label,
            "score": regime.score,
            "vix_close_bps": regime.vix_close_bps,
            "vix_regime": regime.vix_regime,
            "breadth_pct": regime.breadth_pct,
            "fii_long_bps": regime.fii_long_bps,
            "detail": regime.detail,
        },
        "symbols_evaluated": len(symbols) - len(unavailable),
        "symbols_unavailable": unavailable,
        "matches": matches,
    }

    async with pool.acquire() as conn:
        await conn.execute(
            """INSERT INTO app.scoring_scans(mode,as_of,report)
               VALUES ($1,$2,$3::jsonb) ON CONFLICT DO NOTHING""",
            mode,
            slot,
            json.dumps(report, allow_nan=False),
        )

    return {
        "inserted": sum(len(row["evaluations"]) for row in matches),
        "regime": report["regime"],
        "provisional": is_provisional,
        "progress": {
            "inserted": sum(len(row["evaluations"]) for row in matches),
            "errors": len(unavailable),
        },
    }


async def latest_scan(conn: Any, mode: Mode) -> dict[str, Any] | None:
    report = await conn.fetchval(
        "SELECT report FROM app.scoring_scans WHERE mode=$1 ORDER BY as_of DESC LIMIT 1", mode
    )
    return dict(json.loads(report)) if report else None


async def scan_history(conn: Any, mode: Mode) -> list[dict[str, Any]]:
    rows = await conn.fetch(
        "SELECT report FROM app.scoring_scans WHERE mode=$1 ORDER BY as_of DESC LIMIT 30", mode
    )
    return [dict(json.loads(row["report"])) for row in rows]
