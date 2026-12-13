"""Paper replay routes. The existing bearer gate protects every state change."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Annotated, Any, Literal, Self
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
    # Decision quality is the user's own contemporaneous-knowledge judgement of the DECISION,
    # kept distinct from the position's P&L (sandbox/store.py) — a good decision can still lose
    # money and a lucky one can still win; never derived automatically from the outcome.
    decision_quality: Literal["good", "neutral", "poor"] | None = None
    decision_quality_note: str | None = Field(default=None, min_length=1, max_length=1000)


def _journal_row(r: Any) -> dict[str, Any]:
    return {
        "id": r["id"],
        "symbol": r["symbol"],
        "open_day": r["open_day"].isoformat(),
        "thesis": r["thesis"],
        "review": r["review"],
        "decision_quality": r["decision_quality"],
        "decision_quality_note": r["decision_quality_note"],
        "created_at": r["created_at"].isoformat(),
        "updated_at": r["updated_at"].isoformat(),
    }


_JOURNAL_COLUMNS = (
    "id, symbol, open_day, thesis, review, decision_quality, decision_quality_note, "
    "created_at, updated_at"
)


@router.get("/accounts/{account_id}/journal")
async def journal_list(
    request: Request,
    account_id: int,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> dict[str, Any]:
    """Return all journal entries for an account, newest first."""
    async with request.app.state.pool.acquire() as conn:
        rows = await conn.fetch(
            f"""
            SELECT {_JOURNAL_COLUMNS}
              FROM app.paper_journal
             WHERE account_id = $1
             ORDER BY open_day DESC, id DESC
             LIMIT $2
            """,  # noqa: S608 — fixed column list constant, no user input
            account_id,
            limit,
        )
    return {"entries": [_journal_row(r) for r in rows]}


@router.put("/accounts/{account_id}/journal")
async def journal_upsert(
    request: Request,
    account_id: int,
    data: JournalInput,
) -> dict[str, Any]:
    """Create or update a journal entry. Requires admin token (mutating).

    Checked explicitly (read, then insert or update) rather than a single upsert statement:
    `thesis` has a NOT-NULL CHECK, and Postgres validates a proposed row's CHECK constraints
    before ON CONFLICT resolution decides whether to keep it — so a single
    `INSERT ... VALUES (coalesce($thesis, ''), ...) ON CONFLICT DO UPDATE` fails even when the
    conflicting row already has a valid thesis and only `review` is being added.
    """
    if data.thesis is None and data.review is None and data.decision_quality is None:
        raise HTTPException(422, detail="Provide thesis, review or decision_quality")
    async with request.app.state.pool.acquire() as conn:
        exists = await conn.fetchval("SELECT id FROM app.paper_accounts WHERE id = $1", account_id)
        if not exists:
            raise HTTPException(404, detail="Paper account not found")

        existing = await conn.fetchrow(
            """SELECT id FROM app.paper_journal
                WHERE account_id = $1 AND symbol = $2 AND open_day = $3""",
            account_id,
            data.symbol,
            data.open_day,
        )
        if existing is None:
            if data.thesis is None:
                raise HTTPException(422, detail="A new entry's first field must be a thesis")
            row = await conn.fetchrow(
                f"""INSERT INTO app.paper_journal
                        (account_id, symbol, open_day, thesis, review,
                         decision_quality, decision_quality_note)
                    VALUES ($1, $2, $3, $4, $5, $6, $7)
                    RETURNING {_JOURNAL_COLUMNS}""",  # noqa: S608 — fixed column list, no input
                account_id,
                data.symbol,
                data.open_day,
                data.thesis,
                data.review,
                data.decision_quality,
                data.decision_quality_note,
            )
        else:
            row = await conn.fetchrow(
                f"""UPDATE app.paper_journal
                       SET thesis                = coalesce($2, thesis),
                           review                = coalesce($3, review),
                           decision_quality      = coalesce($4, decision_quality),
                           decision_quality_note  = coalesce($5, decision_quality_note),
                           updated_at             = now()
                     WHERE id = $1
                 RETURNING {_JOURNAL_COLUMNS}""",  # noqa: S608 — fixed column list, no input
                existing["id"],
                data.thesis,
                data.review,
                data.decision_quality,
                data.decision_quality_note,
            )
    if row is None:
        raise HTTPException(500, detail="Journal upsert failed")
    return _journal_row(row)


class JournalEvidenceInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    source: str = Field(min_length=1, max_length=60)
    note: str = Field(min_length=1, max_length=1000)
    captured_at: datetime | None = None


@router.get("/accounts/{account_id}/journal/{journal_id}/evidence")
async def journal_evidence_list(
    request: Request, account_id: int, journal_id: int
) -> dict[str, Any]:
    """The decision's timed evidence timeline, oldest first — never edited, only extended."""
    async with request.app.state.pool.acquire() as conn:
        owner = await conn.fetchval(
            "SELECT account_id FROM app.paper_journal WHERE id = $1", journal_id
        )
        if owner != account_id:
            raise HTTPException(404, detail="Journal entry not found")
        rows = await conn.fetch(
            """SELECT id, captured_at, source, note FROM app.paper_journal_evidence
               WHERE journal_id = $1 ORDER BY captured_at, id""",
            journal_id,
        )
    return {
        "entries": [
            {
                "id": r["id"],
                "captured_at": r["captured_at"].isoformat(),
                "source": r["source"],
                "note": r["note"],
            }
            for r in rows
        ]
    }


@router.post("/accounts/{account_id}/journal/{journal_id}/evidence", status_code=201)
async def journal_evidence_add(
    request: Request, account_id: int, journal_id: int, data: JournalEvidenceInput
) -> dict[str, Any]:
    """Append one timed evidence note. Append-only: contemporaneous evidence is never rewritten."""
    captured_at = data.captured_at or request.app.state.clock.now()
    async with request.app.state.pool.acquire() as conn:
        owner = await conn.fetchval(
            "SELECT account_id FROM app.paper_journal WHERE id = $1", journal_id
        )
        if owner != account_id:
            raise HTTPException(404, detail="Journal entry not found")
        row = await conn.fetchrow(
            """INSERT INTO app.paper_journal_evidence (journal_id, captured_at, source, note)
               VALUES ($1, $2, $3, $4)
               RETURNING id, captured_at, source, note""",
            journal_id,
            captured_at,
            data.source,
            data.note,
        )
    return {
        "id": row["id"],
        "captured_at": row["captured_at"].isoformat(),
        "source": row["source"],
        "note": row["note"],
    }


@router.get("/accounts/{account_id}/journal-missed-opportunities")
async def journal_missed_opportunities(
    request: Request,
    account_id: int,
    since_day: Annotated[date | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
) -> dict[str, Any]:
    """Confirmed scanner signals this account never journalled — using only information that
    was available at the time (the scanner's own retained observation), never a later outcome.
    Honest surfaces: if the scanner retention table holds nothing yet, this is empty, not an
    error."""
    since_day = since_day or (request.app.state.clock.now().date() - timedelta(days=30))
    async with request.app.state.pool.acquire() as conn:
        has_table = await conn.fetchval(
            "SELECT to_regclass('app.scanner_observations') IS NOT NULL"
        )
        if not has_table:
            return {"entries": [], "note": "Scanner observation retention is not available yet."}
        rows = await conn.fetch(
            """
            SELECT DISTINCT so.symbol, (so.scan_at)::date AS signal_day,
                   min(so.scan_at) AS first_confirmed_at
              FROM app.scanner_observations so
             WHERE so.lifecycle_state = 'confirmed'
               AND so.scan_at::date >= $1
               AND NOT EXISTS (
                     SELECT 1 FROM app.paper_journal pj
                      WHERE pj.account_id = $2
                        AND pj.symbol = so.symbol
                        AND pj.open_day = so.scan_at::date
                   )
             GROUP BY so.symbol, so.scan_at::date
             ORDER BY so.scan_at::date DESC, so.symbol
             LIMIT $3
            """,
            since_day,
            account_id,
            limit,
        )
    return {
        "entries": [
            {
                "symbol": r["symbol"],
                "signal_day": r["signal_day"].isoformat(),
                "first_confirmed_at": r["first_confirmed_at"].isoformat(),
            }
            for r in rows
        ],
        "definition": (
            "A symbol whose scanner signal reached 'confirmed' on a day with no journal "
            "entry for that symbol/day in this account. Matches by calendar day, not strategy; "
            "a deliberately-skipped signal looks the same as a missed one."
        ),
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
