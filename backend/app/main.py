"""FinTrack v2 — single-process FastAPI app.

Boot order (fail closed — any error aborts startup):
config → masked logging → DB pool → migrations → chunk sizing → Kite session restore →
scheduler → serve.
Run: `uv run python -m app` (or `uvicorn app.main:create_app --factory`).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import asyncpg
import httpx
from apscheduler.triggers.cron import CronTrigger
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.admin import router as admin_router
from app.api.analytics import router as analytics_router
from app.api.backtest import router as backtest_router
from app.api.data import router as data_router
from app.api.health import router as health_router
from app.api.kite import router as kite_router
from app.api.market_analysis import router as market_analysis_router
from app.api.notifications import router as notifications_router
from app.api.options_payoff import router as options_payoff_router
from app.api.paper import router as paper_router
from app.api.portfolio import router as portfolio_router
from app.api.scoring import router as scoring_router
from app.broker.kite.client import KiteClient
from app.broker.kite.session import SessionStore
from app.broker.telegram_delivery import send_notification
from app.core.auth import BearerAuthMiddleware
from app.core.cache import MemoryCache
from app.core.clock import Clock, SystemClock
from app.core.config import Settings, get_settings
from app.core.kite_credentials import load as load_kite_credentials
from app.core.logging import setup_logging
from app.core.scheduler import build_scheduler, register_job
from app.core.tradingdate import MARKET_TZ
from app.data.jobs import (
    DAILY_INGEST_JOB_ID,
    DAILY_INGEST_RETRY_JOB_ID,
    INTRADAY_INGEST_JOB_ID,
    RBI_TBILL_INGEST_JOB_ID,
    IngestRunner,
)
from app.data.option_chain import OptionChain
from app.data.ticks import TickCapture
from app.db.migrate import migrate
from app.db.policies import apply_storage_policies
from app.db.pool import create_pool
from app.db.retention import CLEANUP_JOB_ID, ticks_cleanup_job
from app.sandbox import forward as forward_scan
from app.sandbox import intraday_monitor
from app.scoring import btst
from app.scoring.explainer import Explainer
from app.scoring.news_research import NewsResearch, make_complete, make_text_complete
from app.scoring.scans import scan_universe

__version__ = "0.0.1"

log = logging.getLogger(__name__)

# A lost database (e.g. the dev SSH tunnel dropping) is an honest 503 on every endpoint —
# never a raw 500 and never a stale or guessed answer (laws 2 + 9).
DB_UNAVAILABLE: tuple[type[Exception], ...] = (
    OSError,
    TimeoutError,
    asyncpg.InterfaceError,
    asyncpg.PostgresConnectionError,
)


async def _db_unavailable(request: Request, exc: Exception) -> JSONResponse:
    log.warning(
        "database unavailable on %s %s: %s", request.method, request.url.path, type(exc).__name__
    )
    return JSONResponse(
        {"detail": "database unavailable", "error": type(exc).__name__}, status_code=503
    )


def create_app(
    settings: Settings | None = None,
    clock: Clock | None = None,
    http_transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    """`http_transport` lets tests swap the network for `httpx.MockTransport`."""
    cfg = settings if settings is not None else get_settings()
    clk: Clock = clock if clock is not None else SystemClock()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        nonlocal cfg
        setup_logging(cfg.log_level, cfg.secret_values())
        pool = await create_pool(cfg)
        http = httpx.AsyncClient(transport=http_transport, timeout=cfg.kite_timeout_seconds)
        scheduler = None
        ingest: IngestRunner | None = None
        try:
            async with pool.acquire() as conn:
                await migrate(conn)
                cfg = await load_kite_credentials(cfg, conn)
                setup_logging(cfg.log_level, cfg.secret_values())
                await apply_storage_policies(conn, cfg)
                await conn.execute(
                    """UPDATE app.backtest_runs SET status='failed',
                              detail='Process restarted before result commit; rerun required'
                       WHERE status IN ('queued','running')"""
                )
            sessions = SessionStore(pool, clk)
            restored = await sessions.load()
            log.info("kite session %s", "restored" if restored else "not available")
            kite = KiteClient(http, cfg, sessions, clk) if cfg.kite_configured else None
            ingest = IngestRunner(pool, kite, cfg, clk, http=http)
            scheduler = build_scheduler(cfg)
            capture = TickCapture(pool, sessions, cfg, clk)
            chain = OptionChain(pool, kite, cfg, clk)

            async def capture_ticks() -> dict[str, Any]:
                result = await capture.run()
                return {
                    **result.to_dict(),
                    "stopped_reason": result.detail if result.status != "ok" else None,
                }

            async def snapshot_chain() -> dict[str, Any]:
                result = await chain.snapshot()
                return {**result.totals(), "stopped_reason": result.stopped_reason}

            async def _notify_scan_signals(mode: str, scan_at: Any) -> None:
                async with pool.acquire() as conn:
                    rows = await conn.fetch(
                        """SELECT DISTINCT symbol, lifecycle_state FROM app.scanner_observations
                           WHERE mode=$1 AND scan_at=$2
                             AND lifecycle_state IN ('confirmed','developing')
                           ORDER BY lifecycle_state, symbol""",
                        mode,
                        scan_at,
                    )
                confirmed = [r["symbol"] for r in rows if r["lifecycle_state"] == "confirmed"]
                developing = [r["symbol"] for r in rows if r["lifecycle_state"] == "developing"]
                if confirmed:
                    await send_notification(
                        pool,
                        http,
                        cfg,
                        clk.now(),
                        category="confirmed_signal",
                        text=f"Confirmed {mode} signal(s): " + ", ".join(confirmed),
                        dedupe_key=f"confirmed_signal:{mode}:{scan_at.isoformat()}",
                    )
                if developing:
                    await send_notification(
                        pool,
                        http,
                        cfg,
                        clk.now(),
                        category="developing_signal",
                        text=f"Developing {mode} signal(s): " + ", ".join(developing),
                        dedupe_key=f"developing_signal:{mode}:{scan_at.isoformat()}",
                    )

            async def scan_swing() -> dict[str, Any]:
                now = clk.now()
                result = await scan_universe(pool, cfg, now, "swing")
                if cfg.scoring_notify_enabled and result.get("inserted"):
                    await _notify_scan_signals("swing", now.replace(second=0, microsecond=0))
                return result

            async def scan_intraday() -> dict[str, Any]:
                now = clk.now()
                result = await scan_universe(pool, cfg, now, "intraday")
                if cfg.scoring_notify_enabled and result.get("inserted"):
                    await _notify_scan_signals("intraday", now.replace(second=0, microsecond=0))
                return result

            async def scan_live_intraday() -> dict[str, Any]:
                from datetime import time

                local = clk.now().astimezone(MARKET_TZ)
                if local.weekday() >= 5 or not time(9, 20) <= local.time() < time(15, 30):
                    return {"skipped": "Outside live trading hours"}
                return await scan_intraday()

            services = {
                "ticks_capture": ingest.service("ticks_capture", capture_ticks),
                "option_chain": ingest.service("option_chain", snapshot_chain),
                "scoring_swing": ingest.service("scoring_swing", scan_swing),
                "scoring_intraday": ingest.service("scoring_intraday", scan_intraday),
                "scoring_intraday_live": ingest.service(
                    "scoring_intraday_live", scan_live_intraday
                ),
            }
            if kite is not None:
                for name, cron in (
                    ("ticks_capture", cfg.ticks_capture_cron),
                    ("option_chain", cfg.chain_cron),
                ):
                    register_job(
                        scheduler,
                        services[name],
                        CronTrigger.from_crontab(cron, timezone=MARKET_TZ),
                        job_id=name,
                    )
            if cfg.scoring_scan_enabled:
                for job_id, service, cron in (
                    ("scoring_swing_morning", "scoring_swing", cfg.scoring_swing_morning_cron),
                    ("scoring_swing_close", "scoring_swing", cfg.scoring_swing_close_cron),
                    ("scoring_intraday", "scoring_intraday", cfg.scoring_intraday_cron),
                ):
                    register_job(
                        scheduler,
                        services[service],
                        CronTrigger.from_crontab(cron, timezone=MARKET_TZ),
                        job_id=job_id,
                    )
                if cfg.scoring_live_intraday_enabled:
                    register_job(
                        scheduler,
                        services["scoring_intraday_live"],
                        CronTrigger.from_crontab(
                            cfg.scoring_live_intraday_cron, timezone=MARKET_TZ
                        ),
                        job_id="scoring_intraday_live",
                    )
            if cfg.btst_scan_enabled:

                async def _btst_scan_job() -> dict[str, Any]:
                    result = await btst.scan(pool, cfg, clk.now())
                    candidates = result.get("candidates") or []
                    changed = bool(result.get("changed_since_last_scan"))
                    if candidates and changed:
                        lines = [
                            f"BTST: {len(candidates)} candidate(s), ranked by confirmation strength"
                        ]
                        for c in candidates:
                            line = f"  #{c['rank']} {c['symbol']} — {c['direction']}"
                            change = c.get("rank_change") or {}
                            if change.get("status") == "moved":
                                line += f" ({change['note']})"
                            lines.append(line)
                        invalidated = result.get("invalidated") or []
                        if invalidated:
                            dropped = ", ".join(i["symbol"] for i in invalidated)
                            lines.append(f"  No longer matching: {dropped}")
                        await send_notification(
                            pool,
                            http,
                            cfg,
                            clk.now(),
                            category="btst",
                            text="\n".join(lines),
                            dedupe_key=f"btst_scan:{result.get('trade_day')}",
                        )
                    elif (
                        not candidates
                        and result.get("is_first_scan_today")
                        and cfg.btst_notify_no_trade
                    ):
                        await send_notification(
                            pool,
                            http,
                            cfg,
                            clk.now(),
                            category="btst",
                            text="BTST: no symbol met the criteria this session (no-trade day).",
                            dedupe_key=f"btst_no_trade:{result.get('trade_day')}",
                        )
                    return result

                register_job(
                    scheduler,
                    ingest.service("btst_scan", _btst_scan_job),
                    CronTrigger.from_crontab(cfg.btst_scan_cron, timezone=MARKET_TZ),
                    job_id="btst_scan",
                )

                async def _btst_reassess_job() -> dict[str, Any]:
                    result = await btst.reassess(pool, cfg, clk.now())
                    outcomes = result.get("outcomes") or []
                    if outcomes:
                        lines = ["BTST: next-session outcomes"]
                        for o in outcomes:
                            gap = f"{o['gap_pct']:+.2f}%"
                            lines.append(
                                f"  {o['symbol']} ({o['direction']}): {o['outcome']} ({gap})"
                            )
                        await send_notification(
                            pool,
                            http,
                            cfg,
                            clk.now(),
                            category="btst",
                            text="\n".join(lines),
                            dedupe_key=f"btst_reassess:{clk.now().date().isoformat()}",
                        )
                    return result

                register_job(
                    scheduler,
                    ingest.service("btst_reassess", _btst_reassess_job),
                    CronTrigger.from_crontab(cfg.btst_reassess_cron, timezone=MARKET_TZ),
                    job_id="btst_reassess",
                )

                async def _btst_premarket_job() -> dict[str, Any]:
                    return await btst.premarket_check(pool, cfg, clk.now(), kite)

                register_job(
                    scheduler,
                    ingest.service("btst_premarket", _btst_premarket_job),
                    CronTrigger.from_crontab(cfg.btst_premarket_cron, timezone=MARKET_TZ),
                    job_id="btst_premarket",
                )
            register_job(
                scheduler,
                ticks_cleanup_job(pool, clk, cfg),
                CronTrigger.from_crontab(cfg.ticks_retention_cron, timezone=MARKET_TZ),
                job_id=CLEANUP_JOB_ID,
            )
            register_job(
                scheduler,
                ingest.daily_ingest,
                CronTrigger.from_crontab(cfg.daily_ingest_cron, timezone=MARKET_TZ),
                job_id=DAILY_INGEST_JOB_ID,
            )
            register_job(
                scheduler,
                ingest.daily_ingest_retry,
                CronTrigger.from_crontab(cfg.daily_ingest_retry_cron, timezone=MARKET_TZ),
                job_id=DAILY_INGEST_RETRY_JOB_ID,
            )
            register_job(
                scheduler,
                ingest.reference_ingest,
                CronTrigger.from_crontab(cfg.reference_ingest_cron, timezone=MARKET_TZ),
                job_id="reference_ingest",
            )
            register_job(
                scheduler,
                ingest.fo_history_ingest,
                CronTrigger.from_crontab(cfg.fo_history_ingest_cron, timezone=MARKET_TZ),
                job_id="fo_history_ingest",
            )
            register_job(
                scheduler,
                ingest.index_valuation_ingest,
                CronTrigger.from_crontab(cfg.index_valuation_ingest_cron, timezone=MARKET_TZ),
                job_id="index_valuation_ingest",
            )
            register_job(
                scheduler,
                ingest.intraday_ingest,
                CronTrigger.from_crontab(cfg.intraday_ingest_cron, timezone=MARKET_TZ),
                job_id=INTRADAY_INGEST_JOB_ID,
            )
            register_job(
                scheduler,
                ingest.news_fetch,
                CronTrigger.from_crontab(cfg.news_fetch_cron, timezone=MARKET_TZ),
                job_id="news_fetch",
            )
            register_job(
                scheduler,
                ingest.tbill_ingest,
                CronTrigger.from_crontab(cfg.rbi_tbill_ingest_cron, timezone=MARKET_TZ),
                job_id=RBI_TBILL_INGEST_JOB_ID,
            )
            if cfg.paper_forward_enabled and cfg.paper_forward_account_id is not None:
                _fwd_account = cfg.paper_forward_account_id

                async def _forward_scan_job() -> dict[str, Any]:
                    return await forward_scan.run(pool, cfg, clk.now(), _fwd_account)

                register_job(
                    scheduler,
                    _forward_scan_job,
                    CronTrigger.from_crontab(cfg.paper_forward_cron, timezone=MARKET_TZ),
                    job_id="paper_forward_scan",
                )

                async def _intraday_monitor_job() -> dict[str, Any]:
                    return await intraday_monitor.run(pool, _fwd_account, clk.now(), cfg)

                register_job(
                    scheduler,
                    _intraday_monitor_job,
                    CronTrigger.from_crontab(cfg.paper_intraday_monitor_cron, timezone=MARKET_TZ),
                    job_id="paper_intraday_monitor",
                )
            if kite is not None:

                async def _intraday_catchup_job() -> dict[str, Any]:
                    if sessions.current() is None:
                        return {"skipped": "kite session expired"}
                    return (await ingest.intraday_catchup()).to_dict()

                register_job(
                    scheduler,
                    _intraday_catchup_job,
                    CronTrigger.from_crontab(cfg.intraday_catchup_cron, timezone=MARKET_TZ),
                    job_id="intraday_catchup",
                )

                async def _ticks_watchdog_job() -> dict[str, Any]:
                    now = clk.now()
                    if sessions.current() is None:
                        return {"skipped": "no kite session"}
                    start_at, end_at = capture.window(now)
                    if now.astimezone(MARKET_TZ).weekday() >= 5 or not start_at <= now < end_at:
                        return {"skipped": "outside capture window"}
                    if capture.stats.to_dict().get("connected"):
                        return {"ok": "capturing"}
                    return {
                        "restarted": ingest.start_service(
                            "ticks_capture", services["ticks_capture"]
                        )
                    }

                register_job(
                    scheduler,
                    _ticks_watchdog_job,
                    CronTrigger.from_crontab(cfg.ticks_watchdog_cron, timezone=MARKET_TZ),
                    job_id="ticks_capture_watchdog",
                )

                from app.data import extract_futures_oi

                async def _futures_oi_job() -> dict[str, Any]:
                    if sessions.current() is None:
                        return {"skipped": "kite session expired"}
                    return await extract_futures_oi.run(pool, kite, cfg, clk)

                register_job(
                    scheduler,
                    _futures_oi_job,
                    CronTrigger.from_crontab(cfg.futures_oi_intraday_cron, timezone=MARKET_TZ),
                    job_id="futures_oi_intraday",
                )
            scheduler.start()
            app.state.pool = pool
            app.state.settings = cfg
            app.state.scheduler = scheduler
            app.state.cache = MemoryCache(clk, cfg.cache_max_entries)
            groq_key = cfg.groq_api_key.get_secret_value() if cfg.groq_api_key else None
            app.state.scoring_news = NewsResearch(
                app.state.cache,
                cfg.scoring,
                make_complete(groq_key, cfg.scoring.groq_model, http),
            )
            app.state.explainer = Explainer(
                app.state.cache,
                cfg.scoring,
                make_text_complete(groq_key, cfg.scoring.groq_model, http),
            )
            app.state.http = http
            app.state.kite_sessions = sessions
            app.state.analysis_kite = kite
            app.state.ingest = ingest
            app.state.capture = capture
            app.state.chain = chain
            app.state.job_services = services
            app.state.started_at = clk.now()
            log.info("FinTrack v2 %s started (env=%s, PAPER_MODE=true)", __version__, cfg.app_env)
            yield
        finally:
            if ingest is not None:
                await ingest.cancel()
            if scheduler is not None and scheduler.running:
                scheduler.shutdown(wait=False)
            await http.aclose()
            await pool.close()
            log.info("FinTrack v2 stopped")

    app = FastAPI(title="FinTrack v2", version=__version__, lifespan=lifespan)
    app.state.settings = cfg
    app.state.clock = clk
    app.state.analysis_lock = asyncio.Lock()
    app.add_middleware(BearerAuthMiddleware, token=cfg.api_auth_token)
    for exc_type in DB_UNAVAILABLE:
        app.add_exception_handler(exc_type, _db_unavailable)
    app.include_router(health_router)
    app.include_router(kite_router)
    app.include_router(data_router)
    app.include_router(admin_router)
    app.include_router(analytics_router)
    app.include_router(market_analysis_router)
    app.include_router(notifications_router)
    app.include_router(scoring_router)
    app.include_router(paper_router)
    app.include_router(options_payoff_router)
    app.include_router(portfolio_router)
    app.include_router(backtest_router)
    return app
