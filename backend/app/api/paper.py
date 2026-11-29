"""Paper replay routes. The existing bearer gate protects every state change."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Self
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.risk.parameters import PaperMode
from app.sandbox import store
from app.sandbox.model import Instruction

router = APIRouter(prefix="/api/paper")


class AccountInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=60)
    start_day: date
    mode: PaperMode


class OrderInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: UUID
    instruction: Instruction


class StepInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_day: date | None


class ControlsInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    paused: bool | None = None
    killed: bool | None = None

    @model_validator(mode="after")
    def any_control(self) -> Self:
        if self.paused is None and self.killed is None:
            raise ValueError("Choose a control to update")
        return self


@router.get("/accounts")
async def accounts(request: Request) -> dict[str, Any]:
    async with request.app.state.pool.acquire() as conn:
        return await store.listing(conn, request.app.state.clock.now(), request.app.state.settings)


@router.post("/accounts", status_code=201)
async def create_account(request: Request, data: AccountInput) -> dict[str, Any]:
    try:
        async with request.app.state.pool.acquire() as conn:
            return await store.create(
                conn,
                data.name,
                data.start_day,
                data.mode,
                request.app.state.clock.now(),
                request.app.state.settings,
            )
    except store.PaperError as exc:
        raise HTTPException(exc.status, detail=str(exc)) from exc


@router.get("/accounts/{account_id}")
async def account(request: Request, account_id: int) -> dict[str, Any]:
    try:
        async with (
            request.app.state.pool.acquire() as conn,
            conn.transaction(isolation="repeatable_read", readonly=True),
        ):
            return await store.overview(conn, account_id)
    except store.PaperError as exc:
        raise HTTPException(exc.status, detail=str(exc)) from exc


@router.post("/accounts/{account_id}/orders", status_code=201)
async def submit(request: Request, account_id: int, order: OrderInput) -> dict[str, Any]:
    try:
        async with request.app.state.pool.acquire() as conn:
            return await store.submit(
                conn,
                account_id,
                order.request_id,
                order.instruction,
                request.app.state.clock.now(),
            )
    except store.PaperError as exc:
        raise HTTPException(exc.status, detail=str(exc)) from exc


@router.post("/accounts/{account_id}/orders/{order_id}/cancel")
async def cancel(request: Request, account_id: int, order_id: int) -> dict[str, bool]:
    try:
        async with request.app.state.pool.acquire() as conn:
            await store.cancel(conn, account_id, order_id)
    except store.PaperError as exc:
        raise HTTPException(exc.status, detail=str(exc)) from exc
    return {"cancelled": True}


@router.post("/accounts/{account_id}/advance")
async def advance(request: Request, account_id: int, data: StepInput) -> dict[str, Any]:
    try:
        async with request.app.state.pool.acquire() as conn:
            return await store.advance(
                conn,
                account_id,
                data.expected_day,
                request.app.state.clock.now(),
                request.app.state.settings,
            )
    except store.PaperError as exc:
        raise HTTPException(exc.status, detail=str(exc)) from exc


class JournalInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    symbol: str = Field(min_length=1, max_length=80)
    open_day: date
    thesis: str | None = Field(default=None, min_length=1, max_length=1000)
    review: str | None = Field(default=None, min_length=1, max_length=1000)


@router.get("/accounts/{account_id}/journal")
async def journal_list(
    request: Request,
    account_id: int,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> dict[str, Any]:
    """Return all journal entries for an account, newest first."""
    async with request.app.state.pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT id, symbol, open_day, thesis, review, created_at, updated_at
              FROM app.paper_journal
             WHERE account_id = $1
             ORDER BY open_day DESC, id DESC
             LIMIT $2
            """,
            account_id,
            limit,
        )
    return {
        "entries": [
            {
                "id": r["id"],
                "symbol": r["symbol"],
                "open_day": r["open_day"].isoformat(),
                "thesis": r["thesis"],
                "review": r["review"],
                "created_at": r["created_at"].isoformat(),
                "updated_at": r["updated_at"].isoformat(),
            }
            for r in rows
        ]
    }


@router.put("/accounts/{account_id}/journal")
async def journal_upsert(
    request: Request,
    account_id: int,
    data: JournalInput,
) -> dict[str, Any]:
    """Create or update a journal entry. Requires admin token (mutating)."""
    if data.thesis is None and data.review is None:
        raise HTTPException(422, detail="Provide thesis or review")
    async with request.app.state.pool.acquire() as conn:
        # Verify account exists
        exists = await conn.fetchval(
            "SELECT id FROM app.paper_accounts WHERE id = $1", account_id
        )
        if not exists:
            raise HTTPException(404, detail="Paper account not found")

        row = await conn.fetchrow(
            """
            INSERT INTO app.paper_journal
                (account_id, symbol, open_day, thesis, review)
            VALUES ($1, $2, $3, coalesce($4, ''), $5)
            ON CONFLICT (account_id, symbol, open_day) DO UPDATE
              SET thesis     = coalesce($4, app.paper_journal.thesis),
                  review     = coalesce($5, app.paper_journal.review),
                  updated_at = now()
            RETURNING id, symbol, open_day, thesis, review, created_at, updated_at
            """,
            account_id,
            data.symbol,
            data.open_day,
            data.thesis,
            data.review,
        )
    if row is None:
        raise HTTPException(500, detail="Journal upsert failed")
    return {
        "id": row["id"],
        "symbol": row["symbol"],
        "open_day": row["open_day"].isoformat(),
        "thesis": row["thesis"],
        "review": row["review"],
        "created_at": row["created_at"].isoformat(),
        "updated_at": row["updated_at"].isoformat(),
    }


@router.put("/controls")
async def update_controls(request: Request, data: ControlsInput) -> dict[str, bool]:
    async with request.app.state.pool.acquire() as conn:
        state = await conn.fetchrow(
            """UPDATE app.paper_controls SET paused=coalesce($1,paused),
                   killed=coalesce($2,killed) WHERE id RETURNING paused,killed""",
            data.paused,
            data.killed,
        )
    return dict(state)
