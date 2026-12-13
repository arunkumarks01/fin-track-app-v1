"""Enriches real Kite positions with risk state, a recorded thesis and a signal match.

Kept separate from `positions.py` (the raw, paisa-exact Kite parse) so that module stays a
pure, easily-tested translation of the broker response. Everything here is read-only and
additive: a position that cannot be enriched still shows, just without the extra fields.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from app.core.config import Settings
from app.risk.live import PositionPlan, correlated_exposure, portfolio_risk_summary
from app.risk.live import position_risk_state as _position_risk_state
from app.risk.live import risk_scenarios as _risk_scenarios


async def _plans(conn: Any, keys: list[tuple[str, str]]) -> dict[tuple[str, str], PositionPlan]:
    if not keys:
        return {}
    rows = await conn.fetch(
        """SELECT p.exchange, p.tradingsymbol, p.thesis, p.stop_paisa, p.target_paisa
           FROM app.kite_position_plans p
           JOIN unnest($1::text[], $2::text[]) AS k(exchange, tradingsymbol)
             ON k.exchange = p.exchange AND k.tradingsymbol = p.tradingsymbol""",
        [k[0] for k in keys],
        [k[1] for k in keys],
    )
    return {
        (r["exchange"], r["tradingsymbol"]): PositionPlan(
            r["thesis"], r["stop_paisa"], r["target_paisa"]
        )
        for r in rows
    }


async def _instruments(conn: Any, keys: list[tuple[str, str]]) -> dict[tuple[str, str], Any]:
    if not keys:
        return {}
    rows = await conn.fetch(
        """SELECT i.exchange, i.tradingsymbol, i.instrument_type, i.name
           FROM app.instruments i
           JOIN unnest($1::text[], $2::text[]) AS k(exchange, tradingsymbol)
             ON k.exchange = i.exchange AND k.tradingsymbol = i.tradingsymbol""",
        [k[0] for k in keys],
        [k[1] for k in keys],
    )
    return {(r["exchange"], r["tradingsymbol"]): r for r in rows}


async def _signal_match(
    conn: Any, exchange: str, underlying: str, since: datetime
) -> dict[str, Any] | None:
    symbol = f"{exchange}:{underlying}"
    btst = await conn.fetchrow(
        """SELECT direction, identified_at, still_active FROM app.btst_candidates
           WHERE symbol = $1 AND identified_at >= $2
           ORDER BY identified_at DESC LIMIT 1""",
        symbol,
        since,
    )
    if btst is not None:
        return {
            "source": "btst",
            "direction": btst["direction"],
            "at": btst["identified_at"].isoformat(),
            "still_active": btst["still_active"],
        }
    scan = await conn.fetchrow(
        """SELECT strategy_id, scan_at, evidence->>'direction' AS direction
           FROM app.scanner_observations
           WHERE symbol = $1 AND scan_at >= $2 AND evaluation_status = 'matched'
           ORDER BY scan_at DESC LIMIT 1""",
        symbol,
        since,
    )
    if scan is None:
        return None
    return {
        "source": "scanner",
        "strategy_id": scan["strategy_id"],
        "direction": scan["direction"],
        "at": scan["scan_at"].isoformat(),
    }


def _underlying_of(instrument: Any, tradingsymbol: str) -> str:
    if instrument is None:
        return tradingsymbol
    return tradingsymbol if instrument["instrument_type"] == "EQ" else instrument["name"]


async def enrich_positions(
    conn: Any, settings: Settings, rows: list[dict[str, Any]], as_of: datetime
) -> dict[str, Any]:
    """Attach a thesis/stop/target, a signal match, a risk scenario and an overall summary.

    `rows` are the already-parsed `KitePosition`-shaped dicts from `positions.py` (money
    fields suffixed `_paisa`). Returns `{"positions": [...], "summary": {...}}`.
    """
    risk = settings.risk
    keys = [(r["exchange"], r["tradingsymbol"]) for r in rows]
    plans = await _plans(conn, keys)
    instruments = await _instruments(conn, keys)
    since = as_of - timedelta(days=risk.live_signal_lookback_days)
    enriched: list[dict[str, Any]] = []
    underlyings: dict[str, str] = {}
    for row in rows:
        key = (row["exchange"], row["tradingsymbol"])
        instrument = instruments.get(key)
        underlying = _underlying_of(instrument, row["tradingsymbol"])
        plan = plans.get(key)
        state = _position_risk_state(row, plan, risk)
        scenarios = await _risk_scenarios(
            conn,
            row["exchange"],
            row["tradingsymbol"],
            row["quantity"],
            row.get("last_price_paisa"),
            as_of,
            settings,
        )
        notional = (
            abs(row["quantity"]) * row["last_price_paisa"]
            if isinstance(row.get("last_price_paisa"), int)
            else None
        )
        enriched_row = {
            **row,
            "thesis_plan": {
                "thesis": plan.thesis,
                "stop_paisa": plan.stop_paisa,
                "target_paisa": plan.target_paisa,
            }
            if plan is not None
            else None,
            "signal_match": await _signal_match(conn, row["exchange"], underlying, since),
            "risk_state": state["state"],
            "flags": state["flags"],
            "risk_scenarios": scenarios,
            "underlying": underlying,
            "notional_paisa": notional,
            "overnight": row.get("product") != "MIS",
        }
        enriched.append(enriched_row)
        underlyings[f"{key[0]}:{key[1]}"] = f"NSE:{underlying}"
    correlations = await correlated_exposure(conn, underlyings, as_of, risk)
    for row in enriched:
        row["correlation_bps"] = correlations.get(f"{row['exchange']}:{row['tradingsymbol']}")
    summary = portfolio_risk_summary(enriched, risk)
    return {"positions": enriched, "summary": summary}
