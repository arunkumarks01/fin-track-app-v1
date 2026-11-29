"""Candidate explanations, strategy definitions and on-demand news research."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict

from app.api.analytics import _as_of
from app.data.candles import CandleRequestError, UnknownSymbol
from app.scoring.explainer import Explainer
from app.scoring.news_research import NewsResearch, stored_news
from app.scoring.reports import candidate_report, save_strategy, serialize_strategy, strategy_rows
from app.scoring.rules import BUILT_INS, Instrument, Mode, Strategy
from app.scoring.scans import scan_history, scan_universe

router = APIRouter(prefix="/api/scoring")
Symbol = Annotated[str, Query(pattern=r"^[A-Za-z]+:[A-Za-z0-9 .&_-]{1,64}$")]


class StrategyInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool
    definition: Strategy


@router.get("/candidates")
async def candidates(
    request: Request,
    symbol: Symbol,
    mode: Mode = "swing",
    instrument: Instrument = "underlying",
    as_of: datetime | None = None,
    paper_account_id: Annotated[int | None, Query(ge=1)] = None,
) -> dict[str, Any]:
    anchor = _as_of(request, as_of)
    symbol = symbol.upper()
    settings = request.app.state.settings
    research: NewsResearch = request.app.state.scoring_news
    try:
        async with (
            request.app.state.pool.acquire() as conn,
            conn.transaction(isolation="repeatable_read", readonly=True),
        ):
            result = await candidate_report(
                conn,
                symbol,
                mode,
                anchor,
                settings,
                instrument,
                include_trade_plans=True,
                paper_account_id=paper_account_id,
            )
            sources = (
                await stored_news(conn, symbol, anchor, settings.scoring)
                if settings.scoring_news_enabled
                else []
            )
    except CandleRequestError as exc:
        raise HTTPException(422, detail=str(exc)) from exc
    except UnknownSymbol as exc:
        raise HTTPException(404, detail="Symbol is not in the universe") from exc
    except ValueError as exc:
        raise HTTPException(404, detail=str(exc)) from exc
    news_dict = (
        research.status(symbol, sources)
        if settings.scoring_news_enabled
        else {
            "status": "unknown",
            "reason": "News provider is disabled",
        }
    )
    result["news"] = news_dict
    # Update the news stage of the already-computed pipeline score (no DB call).
    result.pop("_ctx", None)
    result.pop("_prev_ctx", None)
    pipeline_score = result.pop("_pipeline_score", None)
    if pipeline_score is not None:
        result["score"] = pipeline_score.with_news(news_dict).to_dict()
    return result


@router.get("/strategies")
async def strategies(request: Request) -> dict[str, Any]:
    async with request.app.state.pool.acquire() as conn:
        custom = await strategy_rows(conn, request.app.state.clock.now())
    return {
        "built_in": [item.model_dump() for item in BUILT_INS],
        "custom": [serialize_strategy(row) for row in custom],
    }


@router.put("/strategies", status_code=201)
async def store_strategy(request: Request, change: StrategyInput) -> dict[str, int]:
    try:
        async with request.app.state.pool.acquire() as conn:
            revision = await save_strategy(
                conn, change.definition, change.enabled, request.app.state.clock.now()
            )
    except ValueError as exc:
        raise HTTPException(422, detail=str(exc)) from exc
    if revision is None:
        raise HTTPException(409, detail="Use the next revision of this strategy")
    return {"revision": revision}


@router.get("/explain")
async def explain_candidate(
    request: Request,
    symbol: Symbol,
    strategy_id: Annotated[str, Query(pattern=r"^[a-z][a-z0-9_]{0,63}$")],
    mode: Mode = "swing",
    instrument: Instrument = "underlying",
    as_of: datetime | None = None,
) -> dict[str, Any]:
    """Return a plain-English explanation for a matched candidate. Fail-closed."""
    if not request.app.state.settings.scoring_news_enabled:
        return {"explanation": None, "reason": "Explainer requires SCORING_NEWS_ENABLED"}
    anchor = _as_of(request, as_of)
    symbol = symbol.upper()
    settings = request.app.state.settings
    research: NewsResearch = request.app.state.scoring_news
    explainer: Explainer = request.app.state.explainer
    try:
        async with (
            request.app.state.pool.acquire() as conn,
            conn.transaction(isolation="repeatable_read", readonly=True),
        ):
            result = await candidate_report(
                conn,
                symbol,
                mode,
                anchor,
                settings,
                instrument,
                include_trade_plans=True,
            )
            sources = await stored_news(conn, symbol, anchor, settings.scoring)
    except (CandleRequestError, UnknownSymbol, ValueError) as exc:
        raise HTTPException(404, detail=str(exc)) from exc

    evaluation = next(
        (e for e in result.get("evaluations", []) if e.get("id") == strategy_id),
        None,
    )
    if evaluation is None or evaluation.get("status") != "matched":
        return {"explanation": None, "reason": "Strategy is not matched for this symbol"}

    news = research.status(symbol, sources) if sources else None
    as_of_date = anchor.strftime("%Y-%m-%d")
    text = await explainer.explain(
        symbol=symbol,
        strategy_id=strategy_id,
        mode=mode,
        instrument=instrument,
        strategy_name=evaluation.get("name", strategy_id),
        direction=evaluation.get("direction", ""),
        explanation=evaluation.get("explanation", ""),
        invalidation=evaluation.get("invalidation"),
        evidence=evaluation.get("evidence", []),
        trade_plan=evaluation.get("trade_plan"),
        conviction=evaluation.get("conviction"),
        news=news,
        as_of_date=as_of_date,
    )
    return {"explanation": text}


@router.get("/ask")
async def ask_about_candidate(
    request: Request,
    symbol: Symbol,
    strategy_id: Annotated[str, Query(pattern=r"^[a-z][a-z0-9_]{0,63}$")],
    question: Annotated[str, Query(max_length=300)],
    mode: Mode = "swing",
    instrument: Instrument = "underlying",
    as_of: datetime | None = None,
) -> dict[str, Any]:
    """Answer a follow-up question about a matched candidate. Fail-closed."""
    if not request.app.state.settings.scoring_news_enabled:
        return {"answer": None, "reason": "Explainer requires SCORING_NEWS_ENABLED"}
    question = question.strip()
    if not question:
        return {"answer": None, "reason": "Empty question"}
    anchor = _as_of(request, as_of)
    symbol = symbol.upper()
    settings = request.app.state.settings
    explainer: Explainer = request.app.state.explainer
    try:
        async with (
            request.app.state.pool.acquire() as conn,
            conn.transaction(isolation="repeatable_read", readonly=True),
        ):
            result = await candidate_report(
                conn,
                symbol,
                mode,
                anchor,
                settings,
                instrument,
                include_trade_plans=True,
            )
    except (CandleRequestError, UnknownSymbol, ValueError) as exc:
        raise HTTPException(404, detail=str(exc)) from exc

    evaluation = next(
        (e for e in result.get("evaluations", []) if e.get("id") == strategy_id),
        None,
    )
    if evaluation is None or evaluation.get("status") != "matched":
        return {"answer": None, "reason": "Strategy is not matched for this symbol"}

    # Retrieve the cached explanation text if available to give Q&A better context
    from app.scoring.explainer import _cache_key as _explain_key

    explain_key = _explain_key(symbol, strategy_id, mode, instrument, anchor.strftime("%Y-%m-%d"))
    explanation_text: str = request.app.state.cache.get(explain_key) or ""

    as_of_date = anchor.strftime("%Y-%m-%d")
    answer = await explainer.ask(
        symbol=symbol,
        strategy_id=strategy_id,
        mode=mode,
        instrument=instrument,
        strategy_name=evaluation.get("name", strategy_id),
        direction=evaluation.get("direction", ""),
        explanation_text=explanation_text,
        invalidation=evaluation.get("invalidation"),
        evidence=evaluation.get("evidence", []),
        trade_plan=evaluation.get("trade_plan"),
        question=question,
        as_of_date=as_of_date,
    )
    return {"answer": answer}


@router.post("/news")
async def research_news(request: Request, symbol: Symbol) -> dict[str, Any]:
    settings = request.app.state.settings
    if not settings.scoring_news_enabled:
        return {"status": "unknown", "reason": "News provider is disabled"}
    async with request.app.state.pool.acquire() as conn:
        sources = await stored_news(
            conn, symbol.upper(), request.app.state.clock.now(), settings.scoring
        )
    result: dict[str, Any] = await request.app.state.scoring_news.review(symbol.upper(), sources)
    return result


@router.get("/scans")
async def scans_history(request: Request, mode: Mode = "swing") -> dict[str, Any]:
    async with request.app.state.pool.acquire() as conn:
        history = await scan_history(conn, mode)
    return {
        "enabled": request.app.state.settings.scoring_scan_enabled,
        "latest": history[0] if history else None,
        "history": history,
    }


@router.post("/scan", status_code=202)
async def trigger_scan(request: Request, mode: Mode = "swing") -> dict[str, Any]:
    """Trigger an on-demand scan for the given mode. Auth-protected (mutating)."""
    settings = request.app.state.settings
    as_of = _as_of(request, None)
    result = await scan_universe(request.app.state.pool, settings, as_of, mode)
    return result
