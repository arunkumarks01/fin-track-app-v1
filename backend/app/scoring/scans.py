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
from app.scoring.rules import Mode, scan_status


async def scan_universe(
    pool: Any, settings: Settings, as_of: datetime, mode: Mode
) -> dict[str, Any]:
    local = as_of.astimezone(MARKET_TZ)
    # Mark close-scan bars as provisional (1d bars are final from next day 08:15 IST).
    # The morning scan at 09:20 uses prior-day finalized candles.
    # The close scan at 15:40 uses same-day candles that are still provisional.
    from datetime import time as _time

    is_provisional = mode == "intraday" or (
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
    observations: list[tuple[str, dict[str, Any], int | None]] = []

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
        source_unavailable = (
            mode == "intraday"
            and (t is None or datetime.fromtimestamp(t, MARKET_TZ).date() != local.date())
        ) or evaluated["data_status"] not in ("ok", "warming_up")
        # Do not infer an invalidated signal from stale or missing source data.
        for evaluation in evaluated["evaluations"]:
            observation = dict(evaluation)
            if source_unavailable:
                observation["status"] = "unavailable"
                observation["source_data_status"] = evaluated["data_status"]
            else:
                observation["status"] = scan_status(evaluation)
            observations.append((symbol, observation, t))
        if source_unavailable:
            unavailable.append(symbol)
            continue

        qualified = [
            {**e, "status": scan_status(e)}
            for e in evaluated["evaluations"]
            if scan_status(e) in ("matched", "developing")
        ]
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

    async with pool.acquire() as conn, conn.transaction():
        previous_rows = await conn.fetch(
            """SELECT DISTINCT ON (symbol, strategy_id, strategy_revision)
                      symbol, strategy_id, strategy_revision, evaluation_status
               FROM app.scanner_observations
               WHERE mode=$1 AND scan_at < $2 AND evaluation_status != 'unavailable'
               ORDER BY symbol, strategy_id, strategy_revision, scan_at DESC""",
            mode,
            slot,
        )
        previous = {
            (row["symbol"], row["strategy_id"], row["strategy_revision"]): row["evaluation_status"]
            for row in previous_rows
        }
        await conn.execute(
            """INSERT INTO app.scoring_scans(mode,as_of,report)
               VALUES ($1,$2,$3::jsonb) ON CONFLICT DO NOTHING""",
            mode,
            slot,
            json.dumps(report, allow_nan=False),
        )
        records = []
        for symbol, evaluation, latest_bar in observations:
            strategy_id = evaluation["id"]
            revision = evaluation.get("revision", 1)
            status = evaluation["status"]
            prior = previous.get((symbol, strategy_id, revision))
            state = signal_lifecycle(status, prior)
            records.append(
                (
                    mode,
                    slot,
                    symbol,
                    strategy_id,
                    revision,
                    status,
                    state,
                    latest_bar,
                    json.dumps(evaluation, allow_nan=False),
                )
            )
        if records:
            await conn.executemany(
                """INSERT INTO app.scanner_observations
                   (mode, scan_at, symbol, strategy_id, strategy_revision,
                    evaluation_status, lifecycle_state, latest_bar, evidence)
                   VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9::jsonb)
                   ON CONFLICT DO NOTHING""",
                records,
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


def signal_lifecycle(status: str, previous_status: str | None) -> str:
    """Describe observed transitions without treating missing evidence as invalidation."""
    if status == "matched":
        return "confirmed"
    if status == "developing":
        return "weakening" if previous_status == "matched" else "developing"
    if status == "no_match":
        return "invalidated" if previous_status in ("matched", "developing") else "not_matched"
    if status == "unavailable":
        return "unavailable"
    return status


async def signal_history(
    conn: Any, mode: Mode, symbol: str | None, limit: int
) -> list[dict[str, Any]]:
    rows = await conn.fetch(
        """SELECT scan_at, symbol, strategy_id, strategy_revision, evaluation_status,
                  lifecycle_state, latest_bar, evidence
           FROM app.scanner_observations
           WHERE mode=$1 AND ($2::text IS NULL OR symbol=$2)
           ORDER BY scan_at DESC, symbol, strategy_id LIMIT $3""",
        mode,
        symbol,
        limit,
    )
    return [
        {
            **dict(row),
            "evidence": json.loads(row["evidence"])
            if isinstance(row["evidence"], str)
            else row["evidence"],
        }
        for row in rows
    ]
