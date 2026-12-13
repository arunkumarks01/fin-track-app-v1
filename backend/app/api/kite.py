"""Kite login endpoints (v1 flow, v2 storage + CSRF state).

GET  /api/kite/login-url  → Kite login URL carrying a one-time `state` nonce
GET  /api/kite/callback   → Kite redirects here; verifies state, exchanges the token
GET  /api/kite/status     → honest connection + expiry status
POST /api/kite/logout     → bearer-protected (middleware); clears local + remote session
"""

from __future__ import annotations

import html
import json
import logging
import secrets
from datetime import datetime

from apscheduler.triggers.cron import CronTrigger
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from app.broker.kite.auth import (
    KiteLoginError,
    KiteNotConfiguredError,
    exchange_request_token,
    invalidate_remote,
    login_url,
)
from app.broker.kite.client import KiteClient
from app.broker.kite.position_monitor import enrich_positions
from app.broker.kite.positions import live_holdings, live_positions
from app.broker.kite.session import SessionStore
from app.core.config import Settings
from app.core.logging import SECRETS
from app.core.scheduler import register_job
from app.core.tradingdate import MARKET_TZ

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/kite")

STATE_TTL_SECONDS = 600
_STATE_KEY = "kite:login_state:"


class KiteCredentialsInput(BaseModel):
    api_key: SecretStr = Field(min_length=1, max_length=128)
    api_secret: SecretStr = Field(min_length=1, max_length=256)


@router.get("/credentials")
async def kite_credentials_status(request: Request) -> JSONResponse:
    configured = _settings(request).kite_configured
    return JSONResponse({"configured": configured})


@router.post("/credentials")
async def save_kite_credentials(body: KiteCredentialsInput, request: Request) -> JSONResponse:
    current: Settings = _settings(request)
    api_key = body.api_key.get_secret_value().strip()
    api_secret = body.api_secret.get_secret_value().strip()
    if not api_key or not api_secret:
        return JSONResponse({"detail": "API key and secret cannot be blank"}, 422)
    runner = request.app.state.ingest
    if runner.active:
        return JSONResponse({"detail": "Wait for the active ingestion job to finish"}, 409)

    payload = json.dumps({"key": api_key, "secret": api_secret}, separators=(",", ":"))
    cipher_key = current.api_auth_token.get_secret_value()
    async with request.app.state.pool.acquire() as conn:
        await conn.execute(
            """INSERT INTO app.kite_credentials(singleton,ciphertext)
               VALUES (true,pgp_sym_encrypt($1,$2))
               ON CONFLICT (singleton) DO UPDATE
               SET ciphertext=EXCLUDED.ciphertext, updated_at=now()""",
            payload,
            cipher_key,
        )

    updated = current.model_copy(
        update={
            "kite_api_key": SecretStr(api_key),
            "kite_api_secret": SecretStr(api_secret),
        }
    )
    request.app.state.settings = updated
    SECRETS.register(updated.secret_values())
    kite = getattr(request.app.state, "analysis_kite", None)
    if kite is None:
        kite = KiteClient(
            request.app.state.http,
            updated,
            _sessions(request),
            request.app.state.clock,
        )
        request.app.state.analysis_kite = kite
        register_job(
            request.app.state.scheduler,
            request.app.state.job_services["ticks_capture"],
            CronTrigger.from_crontab(updated.ticks_capture_cron, timezone=MARKET_TZ),
            job_id="ticks_capture",
        )
        register_job(
            request.app.state.scheduler,
            request.app.state.job_services["option_chain"],
            CronTrigger.from_crontab(updated.chain_cron, timezone=MARKET_TZ),
            job_id="option_chain",
        )
    else:
        kite._s = updated
        kite._api_key = api_key
    runner._client = kite
    for name in ("ingest", "capture", "chain"):
        service = getattr(request.app.state, name, None)
        if service is not None:
            service._s = updated
    request.app.state.chain._client = kite
    await _sessions(request).invalidate("Kite credentials changed; log in again")
    return JSONResponse({"configured": True, "login_required": True})


def _settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def _sessions(request: Request) -> SessionStore:
    store: SessionStore = request.app.state.kite_sessions
    return store


def _not_configured() -> JSONResponse:
    return JSONResponse(
        {"configured": False, "detail": "KITE_API_KEY / KITE_API_SECRET not set"},
        status_code=503,
    )


@router.get("/login-url")
async def get_login_url(request: Request) -> JSONResponse:
    settings = _settings(request)
    if not settings.kite_configured:
        return _not_configured()
    state = secrets.token_urlsafe(24)
    request.app.state.cache.setex(_STATE_KEY + state, STATE_TTL_SECONDS, True)
    return JSONResponse({"login_url": login_url(settings, state)})


def _page(title: str, message: str, ok: bool, status: int) -> HTMLResponse:
    colour = "#16a34a" if ok else "#dc2626"
    mark = "✓" if ok else "✕"
    body = (
        f"<!doctype html><meta charset=utf-8><title>{html.escape(title)}</title>"
        f"<body style='font-family:system-ui;background:#0a0a0a;color:#e5e5e5;padding:3rem'>"
        f"<h1 style='color:{colour}'>{mark} {html.escape(title)}</h1>"
        f"<p>{html.escape(message)}</p><p>You can close this tab.</p></body>"
    )
    return HTMLResponse(body, status_code=status)


@router.get("/callback")
async def callback(
    request: Request,
    request_token: str = "",
    status: str = "",
    state: str = "",
) -> HTMLResponse:
    settings = _settings(request)
    if not settings.kite_configured:
        return _page("Kite not configured", "Set KITE_API_KEY / KITE_API_SECRET.", False, 503)
    cache = request.app.state.cache
    if not state or not cache.delete(_STATE_KEY + state):
        log.warning("kite callback rejected: unknown or reused state")
        return _page(
            "Login rejected",
            "This login wasn't started from FinTrack (or the link expired). Start again.",
            False,
            400,
        )
    if status != "success" or not request_token:
        return _page("Login cancelled", f"Kite returned status {status!r}.", False, 400)
    try:
        session = await exchange_request_token(request.app.state.http, settings, request_token)
    except KiteLoginError as exc:
        log.warning("kite login failed: %s", exc)
        return _page("Login failed", "Kite rejected the token exchange. Try again.", False, 502)
    await _sessions(request).save(session)
    # A login can happen after the morning capture job has already failed for lack
    # of a session. Start the remaining capture window without overriding a paused job.
    now = request.app.state.clock.now()
    start, end = request.app.state.capture.window(now)
    job = request.app.state.scheduler.get_job("ticks_capture")
    if (
        now.astimezone(MARKET_TZ).weekday() < 5
        and start <= now < end
        and job is not None
        and job.next_run_time is not None
    ):
        service = request.app.state.job_services.get("ticks_capture")
        if service is not None:
            request.app.state.ingest.start_service("ticks_capture", service)
    expires = session.expires_at.astimezone(MARKET_TZ).strftime("%d %b %H:%M IST")
    return _page("Kite connected", f"Logged in as {session.user_id}. Expires {expires}.", True, 200)


@router.get("/positions")
async def kite_positions(request: Request) -> JSONResponse:
    """Read-only: the real Kite account's open net and day positions.

    FinTrack never places or modifies a live order (PAPER_MODE=true); this only observes
    positions the user already manages directly in Kite. Each position is additionally
    enriched with any recorded thesis/stop/target, a best-effort match against a FinTrack
    signal, a risk state (normal/warning/breach) and a risk scenario — never fabricated:
    missing inputs leave the corresponding field absent or explicitly `unavailable`.
    """
    kite = getattr(request.app.state, "analysis_kite", None)
    result = await live_positions(kite)
    result["generated_at"] = request.app.state.clock.now().isoformat()
    if result["net"] or result["day"]:
        async with request.app.state.pool.acquire() as conn:
            now = request.app.state.clock.now()
            settings = _settings(request)
            net = await enrich_positions(conn, settings, result["net"], now)
            day = await enrich_positions(conn, settings, result["day"], now)
            result["net"] = net["positions"]
            result["day"] = day["positions"]
            result["risk_summary"] = net["summary"]
    return JSONResponse(result)


class PositionPlanInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    exchange: str = Field(min_length=1, max_length=20)
    tradingsymbol: str = Field(min_length=1, max_length=40)
    thesis: str | None = Field(default=None, min_length=1, max_length=1000)
    stop_paisa: int | None = Field(default=None, gt=0)
    target_paisa: int | None = Field(default=None, gt=0)


@router.get("/positions/plans")
async def list_position_plans(request: Request) -> JSONResponse:
    """All recorded real-position thesis/stop/target notes, for the editing UI."""
    async with request.app.state.pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT exchange, tradingsymbol, thesis, stop_paisa, target_paisa,
                      created_at, updated_at
               FROM app.kite_position_plans ORDER BY updated_at DESC"""
        )
    return JSONResponse(
        {
            "plans": [
                {
                    "exchange": r["exchange"],
                    "tradingsymbol": r["tradingsymbol"],
                    "thesis": r["thesis"],
                    "stopPaisa": r["stop_paisa"],
                    "targetPaisa": r["target_paisa"],
                    "updatedAt": r["updated_at"].isoformat(),
                }
                for r in rows
            ]
        }
    )


@router.put("/positions/plan")
async def save_position_plan(body: PositionPlanInput, request: Request) -> JSONResponse:
    """Record (or clear) a manual thesis/stop/target for one real position. Bearer-protected."""
    if body.thesis is None and body.stop_paisa is None and body.target_paisa is None:
        raise HTTPException(422, detail="Provide at least one of thesis, stop_paisa, target_paisa")
    async with request.app.state.pool.acquire() as conn:
        row = await conn.fetchrow(
            """INSERT INTO app.kite_position_plans
                   (exchange, tradingsymbol, thesis, stop_paisa, target_paisa)
               VALUES ($1, $2, $3, $4, $5)
               ON CONFLICT (exchange, tradingsymbol) DO UPDATE
                 SET thesis = $3, stop_paisa = $4, target_paisa = $5, updated_at = now()
               RETURNING exchange, tradingsymbol, thesis, stop_paisa, target_paisa, updated_at""",
            body.exchange,
            body.tradingsymbol,
            body.thesis,
            body.stop_paisa,
            body.target_paisa,
        )
    if row is None:
        raise HTTPException(500, detail="Position plan save failed")
    return JSONResponse(
        {
            "exchange": row["exchange"],
            "tradingsymbol": row["tradingsymbol"],
            "thesis": row["thesis"],
            "stopPaisa": row["stop_paisa"],
            "targetPaisa": row["target_paisa"],
            "updatedAt": row["updated_at"].isoformat(),
        }
    )


@router.get("/holdings")
async def kite_holdings(request: Request) -> JSONResponse:
    """Read-only: the real Kite account's long-term equity holdings."""
    kite = getattr(request.app.state, "analysis_kite", None)
    result = await live_holdings(kite)
    result["generated_at"] = request.app.state.clock.now().isoformat()
    return JSONResponse(result)


@router.get("/status")
async def kite_status(request: Request) -> JSONResponse:
    settings = _settings(request)
    if not settings.kite_configured:
        return JSONResponse({"configured": False, "connected": False, "status": "not_configured"})
    store = _sessions(request)
    now: datetime = request.app.state.clock.now()
    stored = store.peek()
    if stored is None:
        return JSONResponse(
            {
                "configured": True,
                "connected": False,
                "status": "disconnected",
                "message": "Not logged in to Kite.",
            }
        )
    expires_ist = stored.expires_at.astimezone(MARKET_TZ)
    if not stored.is_valid(now):
        return JSONResponse(
            {
                "configured": True,
                "connected": False,
                "status": "expired",
                "user_id": stored.user_id,
                "expires_at": expires_ist.isoformat(),
                "message": "Kite session expired. Log in again.",
            }
        )
    hours_left = (stored.expires_at - now).total_seconds() / 3600
    return JSONResponse(
        {
            "configured": True,
            "connected": True,
            "status": "connected",
            "user_id": stored.user_id,
            "expires_at": expires_ist.isoformat(),
            "hours_left": round(hours_left, 1),
            "message": f"Session expires in {int(hours_left)}h — log in again before "
            f"{settings.kite_session_expiry_hour_ist:02d}:00 IST.",
        }
    )


@router.post("/logout")
async def logout(request: Request) -> JSONResponse:
    settings = _settings(request)
    store = _sessions(request)
    stored = store.peek()
    remote = False
    if stored is not None and settings.kite_configured:
        try:
            remote = await invalidate_remote(request.app.state.http, settings, stored.access_token)
        except KiteNotConfiguredError:
            remote = False
    await store.invalidate("user logout")
    return JSONResponse({"connected": False, "remote_invalidated": remote})
