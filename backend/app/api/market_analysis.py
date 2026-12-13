"""Versioned analysis snapshots, independently of trading strategy matches."""

from __future__ import annotations

import asyncio
import hashlib
import json
from datetime import timedelta
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request

from app.data.candles import UnknownSymbol
from app.market_analysis.models import AnalysisInput, AnalysisResult
from app.market_analysis.phase2 import structure, volume_context
from app.market_analysis.report import build_report
from app.market_analysis.source import current_quote, input_bars, observe, resolve
from app.market_analysis.strategy_signals import daily_signals

router = APIRouter(prefix="/api/market-analysis")


@router.get("/symbols")
async def symbols(request: Request, q: str = Query(default="", max_length=80)) -> Any:
    async with request.app.state.pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT symbol,kind FROM (
                 SELECT symbol,kind FROM app.universe WHERE active
                 UNION
                 SELECT i.exchange||':'||i.tradingsymbol AS symbol,'equity' AS kind
                 FROM app.instruments i WHERE i.exchange IN ('NSE','BSE') AND i.instrument_type='EQ'
                   AND NOT EXISTS(SELECT 1 FROM app.universe u
                     WHERE u.symbol=i.exchange||':'||i.tradingsymbol)
               ) s WHERE symbol ILIKE '%'||$1||'%' ORDER BY kind DESC,symbol LIMIT 30""",
            q,
        )
    return {"symbols": [dict(r) for r in rows]}


@router.post("/analyze", status_code=201, response_model=AnalysisResult)
async def analyze(request: Request, body: AnalysisInput) -> Any:
    try:
        return await run_analysis(request, body)
    except TimeoutError as exc:
        raise HTTPException(
            504, "Analysis timed out. Check the data connection and retry."
        ) from exc


async def run_analysis(request: Request, body: AnalysisInput) -> Any:
    cfg = request.app.state.settings
    clock = request.app.state.clock
    now = clock.now()
    if body.as_of is not None and body.as_of > now:
        raise HTTPException(422, "as_of must not be in the future")
    if request.app.state.analysis_lock.locked():
        raise HTTPException(409, "Another analysis is running. Retry when it completes.")
    body = body.model_copy(update={"symbol": body.symbol.upper()})
    async with (
        request.app.state.analysis_lock,
        asyncio.timeout(cfg.analysis_timeout_seconds),
        request.app.state.pool.acquire() as conn,
    ):
        try:
            instrument = await resolve(conn, body.symbol, cfg)
        except UnknownSymbol as exc:
            raise HTTPException(404, "Choose a stock or index in the instrument master") from exc
        warnings = []
        quote = None
        if body.as_of is None:
            warnings = await observe(
                conn,
                request.app.state.analysis_kite,
                instrument,
                "1m" if body.mode == "intraday" else "D",
                now,
                cfg,
                clock,
            )
            quote = await current_quote(request.app.state.analysis_kite, body.symbol, clock)
            other = "D" if body.mode == "intraday" else "1m"
            if body.mode == "intraday":
                warnings += await observe(
                    conn, request.app.state.analysis_kite, instrument, other, now, cfg, clock
                )
        as_of = body.as_of or clock.now()
        async with conn.transaction(isolation="repeatable_read"):
            rows = await input_bars(
                conn,
                body.symbol,
                "5m" if body.mode == "intraday" else "D",
                as_of,
                body.as_of is None,
                cfg,
            )
            report = await asyncio.to_thread(
                build_report,
                body,
                instrument,
                rows,
                as_of,
                clock.now(),
                cfg,
                warnings,
                await conn.fetchval(
                    "SELECT max(observed_at) FROM app.market_analysis_observations WHERE symbol=$1",
                    body.symbol,
                ),
                quote,
                2000 if body.mode == "intraday" else None,
            )
            comparison_mode = "swing" if body.mode in ("intraday", "positional") else "positional"
            comparison_rows = await input_bars(
                conn, body.symbol, "D", as_of, body.as_of is None, cfg
            )
            comparison = await asyncio.to_thread(
                build_report,
                body.model_copy(update={"mode": comparison_mode}),
                instrument,
                comparison_rows,
                as_of,
                clock.now(),
                cfg,
                [],
                None,
                None,
            )
            directions = [report["trend"]["direction"], comparison["trend"]["direction"]]
            agreement = (
                "unavailable"
                if "unavailable" in directions
                else "conflict"
                if set(directions) == {"bullish", "bearish"}
                else "aligned"
                if directions[0] == directions[1] and directions[0] != "mixed"
                else "mixed"
            )
            report["multi_timeframe"] = {
                "agreement": agreement,
                "timeframes": [
                    {
                        "interval": r["interval"],
                        "direction": r["trend"]["direction"],
                        "latest_closed_at": r["trend"]["latest_closed_at"],
                        "values": r["trend"]["values"],
                    }
                    for r in (report, comparison)
                ],
                "basis": (
                    "Complete closed candles; current daily and weekly candles "
                    "are excluded until finalized."
                ),
            }
            report["structure"] = structure(report["chart"], report["interval"])
            report["volume_context"] = volume_context(
                report["chart"], instrument["kind"], report["interval"], as_of
            )
            if report["freshness"].get("bars_stale"):
                for section in (report["structure"], report["volume_context"]):
                    section["status"] = "unavailable"
                    section["reason"] = (
                        "Current intraday candles are stale; values describe historical data only."
                    )
            report["chart"] = report["chart"][-cfg.analysis_chart_bars :]
            report["strategy_signals"] = await asyncio.to_thread(
                daily_signals, comparison_rows, as_of, cfg
            )
            report["sections"].pop("multi_timeframe", None)
            report["sections"]["structure"] = {
                "status": report["structure"]["status"],
                "reason": report["structure"]["reason"],
            }
            report["sections"]["volume"] = {
                "status": report["volume_context"]["status"],
                "reason": report["volume_context"]["reason"],
            }
            if agreement == "conflict":
                report["summary"]["evidence"].append(
                    "Timeframes conflict: the selected and comparison trends "
                    "point in opposite directions."
                )
            report["engine_version"] = "market-analysis.phase2.v1"
            report["limitations"] = [
                s.replace("Phase 1: trend evidence only;", "Analysis only;")
                for s in report["limitations"]
            ]
            report["configuration_key"] = hashlib.sha256(
                cfg.analytics_periods.model_dump_json().encode()
            ).hexdigest()
            report["sources"] = {
                "candles": "Kite-native observations / stored Kite history",
                "historical_basis": "currently stored adjusted history",
                "current_session": "provisional; isolated from finalized storage",
            }
            analysis_id = await conn.fetchval(
                """INSERT INTO app.market_analysis_snapshots
                   (symbol,mode,as_of,generated_at,report) VALUES($1,$2,$3,$4,$5::jsonb)
                   RETURNING id""",
                body.symbol,
                body.mode,
                as_of,
                clock.now(),
                json.dumps(report, allow_nan=False),
            )
        # Bounded provisional cache. Saved reports retain their original inputs/outputs.
        await conn.execute(
            "DELETE FROM app.market_analysis_observations WHERE symbol=$1 AND "
            "((timeframe='1m' AND ts<$2) OR (timeframe='D' AND ts<$3))",
            body.symbol,
            clock.now() - timedelta(days=cfg.analysis_observation_retention_days),
            clock.now() - timedelta(days=cfg.analysis_daily_days),
        )
    return {**report, "analysis_id": analysis_id}


@router.get("/analyses/{analysis_id}", response_model=AnalysisResult)
async def analysis(request: Request, analysis_id: int) -> Any:
    async with request.app.state.pool.acquire() as conn:
        value = await conn.fetchval(
            "SELECT report FROM app.market_analysis_snapshots WHERE id=$1", analysis_id
        )
    if value is None:
        raise HTTPException(404, "Analysis snapshot not found")
    return {**json.loads(value), "analysis_id": analysis_id}


@router.get("/history")
async def history(
    request: Request,
    symbol: str = Query(max_length=80),
    mode: str = Query(default="intraday", pattern="^(intraday|swing|positional)$"),
) -> Any:
    async with request.app.state.pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT id AS analysis_id,as_of,mode,report->'summary'->>'headline' AS headline
               FROM app.market_analysis_snapshots WHERE symbol=$1 AND mode=$2
               ORDER BY as_of DESC,id DESC LIMIT 30""",
            symbol.upper(),
            mode,
        )
    return {"history": [dict(r) for r in rows]}
