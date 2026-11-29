"""Portfolio advisor routes — named portfolios with per-holding pipeline analysis."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from app.portfolio import analysis as portfolio_analysis
from app.portfolio import store as portfolio_store

router = APIRouter(prefix="/api/portfolio")


class PortfolioInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=500)


class HoldingInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    symbol: str = Field(pattern=r"^[A-Za-z]+:[A-Za-z0-9 .&_-]{1,64}$")
    quantity: int = Field(ge=1)
    cost_paisa: int = Field(ge=1)


def _strip_internal(result: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in result.items() if not k.startswith("_")}


@router.get("/portfolios")
async def list_portfolios(request: Request) -> Any:
    async with request.app.state.pool.acquire() as conn:
        return {"portfolios": await portfolio_store.list_portfolios(conn)}


@router.post("/portfolios", status_code=201)
async def create_portfolio(body: PortfolioInput, request: Request) -> Any:
    async with request.app.state.pool.acquire() as conn:
        pid = await portfolio_store.create_portfolio(conn, body.name, body.description)
    return {"id": pid}


@router.get("/portfolios/{portfolio_id}")
async def get_portfolio(portfolio_id: int, request: Request) -> Any:
    async with request.app.state.pool.acquire() as conn:
        p = await portfolio_store.get_portfolio(conn, portfolio_id)
    if p is None:
        raise HTTPException(404, "Portfolio not found")
    return p


@router.delete("/portfolios/{portfolio_id}", status_code=204)
async def delete_portfolio(portfolio_id: int, request: Request) -> None:
    async with request.app.state.pool.acquire() as conn:
        ok = await portfolio_store.delete_portfolio(conn, portfolio_id)
    if not ok:
        raise HTTPException(404, "Portfolio not found")


@router.put("/portfolios/{portfolio_id}/holdings")
async def upsert_holding(portfolio_id: int, body: HoldingInput, request: Request) -> Any:
    async with request.app.state.pool.acquire() as conn:
        p = await portfolio_store.get_portfolio(conn, portfolio_id)
        if p is None:
            raise HTTPException(404, "Portfolio not found")
        await portfolio_store.upsert_holding(
            conn, portfolio_id, body.symbol, body.quantity, body.cost_paisa
        )
    return {"ok": True}


@router.delete("/portfolios/{portfolio_id}/holdings/{symbol:path}")
async def remove_holding(portfolio_id: int, symbol: str, request: Request) -> Any:
    async with request.app.state.pool.acquire() as conn:
        ok = await portfolio_store.remove_holding(conn, portfolio_id, symbol)
    if not ok:
        raise HTTPException(404, "Holding not found")
    return {"ok": True}


@router.get("/portfolios/{portfolio_id}/analysis")
async def analyse_portfolio(portfolio_id: int, request: Request) -> Any:
    async with request.app.state.pool.acquire() as conn:
        p = await portfolio_store.get_portfolio(conn, portfolio_id)
    if p is None:
        raise HTTPException(404, "Portfolio not found")

    settings = request.app.state.settings
    now = datetime.now(UTC)
    results = await portfolio_analysis.analyse_portfolio(
        request.app.state.pool, portfolio_id, now, settings
    )
    # Strip internal pipeline keys before sending to client
    cleaned = [_strip_internal(r) for r in results]

    total_cost = sum(r["cost_paisa"] for r in results)
    total_unrealized = sum(r["unrealized_paisa"] or 0 for r in results)

    return {
        "portfolio_id": portfolio_id,
        "name": p["name"],
        "total_cost_paisa": total_cost,
        "total_unrealized_paisa": total_unrealized,
        "holdings": cleaned,
    }
