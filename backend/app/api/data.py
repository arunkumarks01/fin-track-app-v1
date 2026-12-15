"""Data-foundation endpoints.

GET  /api/data/coverage        → the Phase-1 gate report (read-only)
GET  /api/data/jobs            → last ingestion job state
POST /api/data/ingest/daily    → start universe refresh + daily backfill (bearer, background)
POST /api/data/ingest/intraday → start the newest-first 1-minute backfill (bearer, background)
POST /api/data/ingest/intraday-catchup → today's closed 1m bars for the watchlist (bearer)
GET  /api/data/coverage/intraday → calendar-aware 1-minute completeness
GET  /api/data/bars            → derived intraday bars (THE shared derivation; read-only)
POST /api/data/ingest/nse-archive → NSE archive load + adjustment analysis (bearer)
POST /api/data/ingest/reference  → NSE delivery % + participant positions (bearer)
POST /api/data/adjustments/analyse → re-measure Kite's adjustment (bearer)
POST /api/data/repair/provisional → audited repair of provisional 1d bars (bearer)
GET  /api/data/adjustments[?symbol] → measured adjustment summary / one symbol's windows
GET  /api/data/as-traded       → official as-traded 1d (NSE) or derived 1m bars, with quality
GET  /api/data/repairs         → audited repairs + acceptance vs NSE official closes
GET  /api/data/symbols         → the universe (chart symbol search)
GET  /api/data/stock?symbol    → one stock: names, NSE actions vs Kite, data health
GET  /api/data/reference[?days] → 1e ledger + FII/DII/Pro/Client derivatives positions
POST /api/data/ingest/news | ingest/fred → fetch now (bearer)
GET  /api/data/news, /macro    → recent headlines + feed status; FRED series + status
POST /api/data/ingest/tbill    → fetch the newest RBI 91-day T-bill result now (bearer)
POST /api/data/tbill/verify    → record a verified T-bill result by hand (bearer)
GET  /api/data/tbill           → stored T-bill auction results, newest first
POST /api/data/calendar/import → reviewed economic-calendar CSV, all-or-nothing (bearer)
GET  /api/data/calendar[?days] → upcoming economic events with their source links
GET  /api/data/ticks           → 1d: tick capture status, Parquet export ledger, chain snapshots
GET  /api/data/quote?symbols   → newest captured tick per symbol, with its age (live price)
GET  /api/data/chain?underlying → the newest raw option-chain snapshot of one underlying
GET  /api/data/candles         → paged chart candles per interval, adjusted or as-traded
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from decimal import Decimal

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from app.core.tradingdate import MARKET_TZ
from app.data.adjustment_report import adjustments_summary, repairs_report, symbol_adjustments
from app.data.candles import CandleRequestError, UnknownSymbol, candles, symbols
from app.data.coverage import coverage_report, current_universe_coverage
from app.data.econ_calendar import (
    CalendarImportError,
    import_calendar,
    parse_calendar_csv,
    upcoming,
)
from app.data.fo_report import fo_summary
from app.data.instruments import GIFT_NIFTY_SYMBOL
from app.data.intraday import DERIVED_MINUTES, derive_bars
from app.data.intraday_coverage import intraday_report, review_sessions
from app.data.jobs import IngestRunner
from app.data.nse_constituents import get_latest_constituents, load_index_constituents
from app.data.nse_load import reset_archive_day
from app.data.nse_reference import DATASETS
from app.data.participant_usable import reviewed_participants
from app.data.rbi_tbill import TERM_DAYS, continuous_rate_bps
from app.data.reference_report import (
    macro_latest,
    participant_positions,
    recent_news,
    reference_counts,
    reference_ledger,
)
from app.data.stock import stock_profile
from app.data.tick_report import latest_chain, latest_quotes, ticks_status

router = APIRouter(prefix="/api/data")


@router.get("/participant-reviewed")
async def get_reviewed_participants(request: Request) -> JSONResponse:
    """Research-only source values with explicit quality and gap metadata."""
    async with request.app.state.pool.acquire() as conn:
        report = await reviewed_participants(
            conn, request.app.state.settings.participant_total_tolerance_contracts
        )
    return JSONResponse(report)


def _runner(request: Request) -> IngestRunner:
    runner: IngestRunner = request.app.state.ingest
    return runner


@router.get("/coverage")
async def get_coverage(request: Request) -> JSONResponse:
    async with request.app.state.pool.acquire() as conn:
        report = await coverage_report(
            conn, request.app.state.settings, request.app.state.clock.now()
        )
    return JSONResponse(report.to_dict())


@router.get("/jobs")
async def get_jobs(request: Request) -> JSONResponse:
    runner = _runner(request)
    return JSONResponse({"busy": runner.busy, "last": runner.last.to_dict()})


@router.post("/ingest/daily")
async def start_daily_ingest(
    request: Request,
    refresh_universe: bool = True,
    symbols: str | None = None,
    reset_cursor: bool = False,
) -> JSONResponse:
    """`symbols` = comma-separated EXCHANGE:TRADINGSYMBOL list to limit the run;
    `reset_cursor=true` (requires `symbols`) re-fetches those symbols' full history."""
    runner = _runner(request)
    wanted = [s.strip() for s in symbols.split(",") if s.strip()] if symbols else None
    if reset_cursor and not wanted:
        return JSONResponse(
            {"started": False, "detail": "reset_cursor requires an explicit symbols list"},
            status_code=422,
        )
    if not request.app.state.settings.kite_configured:
        return JSONResponse({"started": False, "detail": "Kite not configured"}, status_code=503)
    if request.app.state.kite_sessions.current() is None:
        return JSONResponse(
            {"started": False, "detail": "No valid Kite session — log in first"},
            status_code=409,
        )
    started = runner.start(
        lambda: runner.daily_ingest(wanted, refresh=refresh_universe, reset=reset_cursor)
    )
    if not started:
        return JSONResponse(
            {"started": False, "detail": "an ingestion job is already running"}, status_code=409
        )
    return JSONResponse({"started": True}, status_code=202)


MAX_BARS_SPAN_DAYS = 31


def _guard_start(request: Request) -> JSONResponse | None:
    if not request.app.state.settings.kite_configured:
        return JSONResponse({"started": False, "detail": "Kite not configured"}, status_code=503)
    if request.app.state.kite_sessions.current() is None:
        return JSONResponse(
            {"started": False, "detail": "No valid Kite session — log in first"},
            status_code=409,
        )
    return None


@router.post("/ingest/intraday")
async def start_intraday_ingest(request: Request, symbols: str | None = None) -> JSONResponse:
    blocked = _guard_start(request)
    if blocked is not None:
        return blocked
    runner = _runner(request)
    wanted = [s.strip() for s in symbols.split(",") if s.strip()] if symbols else None
    if not runner.start(lambda: runner.intraday_ingest(wanted)):
        return JSONResponse(
            {"started": False, "detail": "an ingestion job is already running"}, status_code=409
        )
    return JSONResponse({"started": True}, status_code=202)


@router.post("/ingest/index-valuation")
async def start_index_valuation(request: Request, sessions: int = 5) -> JSONResponse:
    """Load NSE's index valuation (P/E, P/B, trailing dividend yield) for recent sessions.

    The dividend yield feeds IV and Greeks per underlying; without it they stay unavailable.
    """
    blocked = _guard_start(request)
    if blocked is not None:
        return blocked
    runner = _runner(request)
    if runner.busy:
        return JSONResponse(
            {"started": False, "detail": "an ingestion job is already running"}, status_code=409
        )
    state = await runner.index_valuation_ingest(sessions)
    return JSONResponse(state.to_dict(), status_code=200 if state.status == "ok" else 503)


@router.post("/ingest/intraday-catchup")
async def start_intraday_catchup(request: Request) -> JSONResponse:
    """Pull today's closed 1m bars for INTRADAY_CATCHUP_SYMBOLS (bearer, foreground).

    Runs on INTRADAY_CATCHUP_CRON during the session; this is the manual trigger.
    """
    blocked = _guard_start(request)
    if blocked is not None:
        return blocked
    runner = _runner(request)
    if runner.busy:
        return JSONResponse(
            {"started": False, "detail": "an ingestion job is already running"}, status_code=409
        )
    state = await runner.intraday_catchup()
    return JSONResponse(state.to_dict(), status_code=200 if state.status == "ok" else 503)


@router.get("/coverage/intraday")
async def get_intraday_coverage(request: Request, review: str | None = None) -> JSONResponse:
    async with request.app.state.pool.acquire() as conn:
        report = await intraday_report(
            conn,
            request.app.state.clock.now(),
            request.app.state.settings.intraday_analysis_start,
        )
        report["current"] = await current_universe_coverage(
            conn, request.app.state.settings, request.app.state.clock.now()
        )
        if review:
            report["review"] = {"symbol": review, "sessions": await review_sessions(conn, review)}
    return JSONResponse(report)


@router.get("/bars")
async def get_bars(
    request: Request, symbol: str, timeframe: str, start: date, end: date
) -> JSONResponse:
    if timeframe != "1m" and timeframe not in DERIVED_MINUTES:
        return JSONResponse({"detail": f"unsupported timeframe {timeframe!r}"}, status_code=422)
    if symbol == GIFT_NIFTY_SYMBOL and timeframe != "1m":
        return JSONResponse(
            {"detail": "GIFT Nifty is available only at its native 1-minute interval here"},
            status_code=422,
        )
    if end < start or (end - start).days > MAX_BARS_SPAN_DAYS:
        return JSONResponse(
            {"detail": f"start..end must span 0..{MAX_BARS_SPAN_DAYS} days"}, status_code=422
        )
    async with request.app.state.pool.acquire() as conn:
        bars = await derive_bars(conn, symbol, timeframe, start, end)
    return JSONResponse(
        {
            "symbol": symbol,
            "timeframe": timeframe,
            "prices": "integer paisa",
            "bars": [
                {
                    "t": b.bucket.isoformat(),
                    "o": b.open,
                    "h": b.high,
                    "l": b.low,
                    "c": b.close,
                    "v": b.volume,
                    "minutes": b.minutes,
                    "anchored": b.anchored,
                }
                for b in bars
            ],
        }
    )


def _busy() -> JSONResponse:
    return JSONResponse(
        {"started": False, "detail": "an ingestion job is already running"}, status_code=409
    )


@router.post("/ingest/nse-archive")
async def start_nse_archive(request: Request, retry_missing: bool = False) -> JSONResponse:
    runner = _runner(request)
    if not runner.start(lambda: runner.nse_archive_ingest(retry_missing)):
        return _busy()
    return JSONResponse({"started": True}, status_code=202)


@router.post("/ingest/reference")
async def start_reference(
    request: Request, datasets: str | None = None, retry_missing: bool = False
) -> JSONResponse:
    runner = _runner(request)
    wanted = [d.strip() for d in datasets.split(",") if d.strip()] if datasets else None
    unknown = [d for d in wanted or [] if d not in DATASETS]
    if unknown:
        return JSONResponse({"detail": f"unknown dataset(s): {unknown}"}, status_code=422)
    if not runner.start(lambda: runner.reference_ingest(wanted, retry_missing)):
        return _busy()
    return JSONResponse({"started": True}, status_code=202)


@router.post("/adjustments/analyse")
async def start_adjustment_analysis(request: Request, symbols: str | None = None) -> JSONResponse:
    runner = _runner(request)
    wanted = [s.strip() for s in symbols.split(",") if s.strip()] if symbols else None
    if not runner.start(lambda: runner.adjustment_analysis(wanted)):
        return _busy()
    return JSONResponse({"started": True}, status_code=202)


@router.post("/repair/provisional")
async def start_provisional_repair(request: Request) -> JSONResponse:
    blocked = _guard_start(request)
    if blocked is not None:
        return blocked
    runner = _runner(request)
    if not runner.start(runner.repair_provisional):
        return _busy()
    return JSONResponse({"started": True}, status_code=202)


@router.get("/adjustments")
async def get_adjustments(request: Request, symbol: str | None = None) -> JSONResponse:
    async with request.app.state.pool.acquire() as conn:
        if symbol:
            return JSONResponse(await symbol_adjustments(conn, symbol))
        return JSONResponse(
            await adjustments_summary(
                conn, request.app.state.settings, request.app.state.clock.now()
            )
        )


@router.get("/repairs")
async def get_repairs(request: Request) -> JSONResponse:
    async with request.app.state.pool.acquire() as conn:
        return JSONResponse(await repairs_report(conn))


@router.get("/as-traded")
async def get_as_traded(
    request: Request, symbol: str, grain: str, start: date, end: date
) -> JSONResponse:
    """Official as-traded prices: 1d straight from NSE's bhavcopy (exact); 1m derived as
    stored ÷ measured factor, NULL (never guessed) where the day isn't usable."""
    if grain not in ("1d", "1m"):
        return JSONResponse({"detail": "grain must be 1d or 1m"}, status_code=422)
    limit = MAX_BARS_SPAN_DAYS if grain == "1m" else 3700
    if end < start or (end - start).days > limit:
        return JSONResponse({"detail": f"start..end must span 0..{limit} days"}, status_code=422)
    async with request.app.state.pool.acquire() as conn:
        if grain == "1d":
            rows = await conn.fetch(
                """SELECT trade_date, open, high, low, close, volume FROM app.nse_bhav
                   WHERE symbol = $1 AND trade_date BETWEEN $2 AND $3 ORDER BY 1""",
                symbol,
                start,
                end,
            )
            bars = [
                {
                    "t": r["trade_date"].isoformat(),
                    "o": r["open"],
                    "h": r["high"],
                    "l": r["low"],
                    "c": r["close"],
                    "v": r["volume"],
                    "quality": "official",
                }
                for r in rows
            ]
        else:
            lo = datetime.combine(start, time.min, MARKET_TZ)
            hi = datetime.combine(end + timedelta(days=1), time.min, MARKET_TZ)
            rows = await conn.fetch(
                "SELECT * FROM app.minute_as_traded($1, $2, $3)", symbol, lo, hi
            )
            bars = [
                {
                    "t": r["ts"].isoformat(),
                    "o": r["open"],
                    "h": r["high"],
                    "l": r["low"],
                    "c": r["close"],
                    "v": r["volume"],
                    "quality": r["quality"],
                }
                for r in rows
            ]
    return JSONResponse({"symbol": symbol, "grain": grain, "prices": "integer paisa", "bars": bars})


@router.post("/nse-archive/reset-day")
async def reset_nse_archive_day(
    request: Request, day: date, reason: str, purge: bool = False
) -> JSONResponse:
    """Queue one archive day for a single re-fetch; `purge=true` deletes its stored official
    rows first, each logged to app.data_repairs (audited). Bearer-protected."""
    if not reason.strip():
        return JSONResponse({"detail": "a reason is required (it is logged)"}, status_code=422)
    if _runner(request).busy:
        return _busy()
    async with request.app.state.pool.acquire() as conn, conn.transaction():
        deleted = await reset_archive_day(
            conn, day, purge, reason.strip(), request.app.state.clock.now()
        )
    return JSONResponse({"day": day.isoformat(), "purged_rows": deleted, "queued": True})


@router.get("/symbols")
async def get_symbols(request: Request) -> JSONResponse:
    async with request.app.state.pool.acquire() as conn:
        return JSONResponse({"symbols": await symbols(conn)})


@router.get("/resolve-derivative")
async def resolve_derivative(
    request: Request,
    underlying: str,
    expiry: date | None = None,
    strike_paisa: int | None = None,
    option_type: str | None = None,
) -> JSONResponse:
    """Resolve an exact current NFO contract from the stored Kite instrument master."""
    kind = option_type.upper() if option_type else None
    if kind is not None and kind not in ("FUT", "CE", "PE"):
        return JSONResponse({"detail": "option_type must be FUT, CE, or PE"}, status_code=422)
    if strike_paisa is not None and strike_paisa < 0:
        return JSONResponse({"detail": "strike_paisa must be nonnegative"}, status_code=422)
    async with request.app.state.pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT exchange, tradingsymbol, name, instrument_type, expiry,
                      strike, tick_size, lot_size, refreshed_at
               FROM app.instruments
               WHERE exchange='NFO' AND (name=$1 OR tradingsymbol=$1)
                 AND ($2::date IS NULL OR expiry=$2)
                 AND ($3::bigint IS NULL OR strike=$3)
                 AND ($4::text IS NULL OR instrument_type=$4)
               ORDER BY expiry, tradingsymbol LIMIT 20""",
            underlying.upper(),
            expiry,
            strike_paisa,
            kind,
        )
    if not rows:
        return JSONResponse({"detail": "No matching NFO contract in the instrument master"}, 404)
    return JSONResponse(
        {
            "matches": [
                {
                    "symbol": f"{row['exchange']}:{row['tradingsymbol']}",
                    "underlying": row["name"],
                    "instrument_type": row["instrument_type"],
                    "expiry": row["expiry"].isoformat() if row["expiry"] else None,
                    "strike_paisa": row["strike"],
                    "tick_size_paisa": row["tick_size"],
                    "lot_size": row["lot_size"],
                    "refreshed_at": row["refreshed_at"].isoformat(),
                }
                for row in rows
            ]
        }
    )


@router.get("/stock")
async def get_stock(request: Request, symbol: str) -> JSONResponse:
    """Everything stored about one universe member (read-only): names, NSE actions and how
    Kite's measured prices relate to them, daily + 1m data health."""
    async with request.app.state.pool.acquire() as conn:
        profile = await stock_profile(
            conn, request.app.state.settings, request.app.state.clock.now(), symbol
        )
    if profile is None:
        return JSONResponse({"detail": f"{symbol} is not in the universe"}, status_code=404)
    return JSONResponse(profile)


@router.get("/reference")
async def get_reference(request: Request, days: int = 20) -> JSONResponse:
    """Phase 1e load ledger + the latest `days` sessions of FII/DII/Pro/Client positions."""
    if not 1 <= days <= 250:
        return JSONResponse({"detail": "days must be 1..250"}, status_code=422)
    today = request.app.state.clock.now().astimezone(MARKET_TZ).date()
    async with request.app.state.pool.acquire() as conn:
        return JSONResponse(
            {
                "ledger": await reference_ledger(conn),
                "participants": await participant_positions(conn, days),
                "sources": {
                    **await reference_counts(conn, today),
                    "fred_key_configured": request.app.state.settings.fred_api_key is not None,
                },
            }
        )


@router.post("/ingest/fo-history")
async def start_fo_history(request: Request, retry_missing: bool = False) -> JSONResponse:
    runner = _runner(request)
    if not runner.start(lambda: runner.fo_history_ingest(retry_missing)):
        return _busy()
    return JSONResponse({"started": True}, status_code=202)


@router.get("/fo")
async def get_fo(request: Request) -> JSONResponse:
    """F&O history coverage: ledger by status, stored range, rows, and the biggest underlyings."""
    async with request.app.state.pool.acquire() as conn:
        return JSONResponse(await fo_summary(conn))


@router.get("/fo-daily")
async def get_fo_daily_records(
    request: Request,
    underlying: str,
    opt_type: str = "FUT",
    days: int = 30,
    expiry: str | None = None,
) -> JSONResponse:
    """Recent daily F&O records for one underlying from NSE bhavcopy.

    opt_type: FUT (default), CE, or PE.
    days: how many trading days back to look (default 30).
    expiry: optional YYYY-MM-DD to filter to one contract.
    """
    opt_upper = opt_type.upper()
    if opt_upper not in ("FUT", "CE", "PE"):
        return JSONResponse({"detail": "opt_type must be FUT, CE, or PE"}, status_code=422)

    underlying_upper = underlying.upper()
    cutoff = request.app.state.clock.now().astimezone(MARKET_TZ).date() - timedelta(days=days)
    expiry_date: date | None = None
    if expiry:
        try:
            expiry_date = date.fromisoformat(expiry)
        except ValueError:
            return JSONResponse({"detail": "expiry must be YYYY-MM-DD"}, status_code=422)

    async with request.app.state.pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT trade_date, underlying, kind, expiry, opt_type,
                      open_paisa, high_paisa, low_paisa, close_paisa, settle_paisa,
                      contracts, open_interest, oi_change, lot_size, underlying_paisa
               FROM app.fo_daily
               WHERE underlying = $1 AND opt_type = $2
                 AND trade_date >= $3
                 AND ($4::date IS NULL OR expiry = $4)
               ORDER BY trade_date DESC, expiry ASC
               LIMIT 500""",
            underlying_upper,
            opt_upper,
            cutoff,
            expiry_date,
        )

    if not rows:
        return JSONResponse(
            {"detail": f"No {opt_upper} records for {underlying_upper} in the last {days} days"},
            status_code=404,
        )

    return JSONResponse(
        {
            "underlying": underlying_upper,
            "opt_type": opt_upper,
            "count": len(rows),
            "records": [
                {
                    "trade_date": r["trade_date"].isoformat(),
                    "expiry": r["expiry"].isoformat(),
                    "open_paisa": r["open_paisa"],
                    "high_paisa": r["high_paisa"],
                    "low_paisa": r["low_paisa"],
                    "close_paisa": r["close_paisa"],
                    "settle_paisa": r["settle_paisa"],
                    "contracts": r["contracts"],
                    "open_interest": r["open_interest"],
                    "oi_change": r["oi_change"],
                    "lot_size": r["lot_size"],
                    "underlying_paisa": r["underlying_paisa"],
                }
                for r in rows
            ],
        }
    )


@router.get("/ticks")
async def get_ticks(request: Request) -> JSONResponse:
    """Slice 1d status: live capture, recent runs, Parquet export ledger, chain snapshots."""
    cap = (
        getattr(request.app.state, "capture", None)
        if request.app.state.settings.kite_configured
        else None
    )
    async with request.app.state.pool.acquire() as conn:
        return JSONResponse(
            await ticks_status(conn, cap.stats.to_dict() if cap is not None else None)
        )


@router.get("/quote")
async def get_quote(request: Request, symbols: str, lookback_minutes: int = 120) -> JSONResponse:
    """Latest captured tick per symbol — the only live price source during market hours.

    `app.ohlcv_1m` is batch-loaded after the close, so it holds nothing for today while
    the session runs; these ticks do. Each quote carries `age_seconds`, and the response
    says whether capture is currently connected: a large age means capture stopped.
    """
    wanted = [s.strip().upper() for s in symbols.split(",") if s.strip()]
    if not wanted:
        return JSONResponse({"detail": "symbols is required"}, status_code=422)
    if len(wanted) > 50:
        return JSONResponse({"detail": "at most 50 symbols per call"}, status_code=422)
    if not 1 <= lookback_minutes <= 1440:
        return JSONResponse({"detail": "lookback_minutes must be 1..1440"}, status_code=422)

    now = request.app.state.clock.now()
    async with request.app.state.pool.acquire() as conn:
        quotes = await latest_quotes(conn, wanted, now, lookback_minutes)

    cap = getattr(request.app.state, "capture", None)
    connected = bool(cap is not None and cap.stats.to_dict().get("connected"))
    return JSONResponse(
        {
            "as_of": now.isoformat(),
            "capture_connected": connected,
            "source": "app.ticks (Kite WebSocket capture)",
            "prices": "integer paisa",
            "found": len(quotes),
            "missing": [s for s in wanted if s not in quotes],
            "quotes": quotes,
            "note": (
                "Ticks flow only while the capture job holds a WebSocket (from "
                "TICKS_CAPTURE_CRON until the close, trading days). When capture_connected "
                "is false, age_seconds tells you how old the last price really is."
            ),
        }
    )


@router.get("/chain")
async def get_chain(request: Request, underlying: str) -> JSONResponse:
    async with request.app.state.pool.acquire() as conn:
        chain = await latest_chain(conn, underlying.upper())
    if chain is None:
        return JSONResponse({"detail": f"no snapshot stored for {underlying}"}, status_code=404)
    return JSONResponse(chain)


@router.post("/ingest/news")
async def start_news(request: Request) -> JSONResponse:
    state = await _runner(request).news_fetch()
    return JSONResponse(state.to_dict(), status_code=200 if state.status == "ok" else 503)


@router.post("/ingest/fred")
async def start_fred(request: Request) -> JSONResponse:
    state = await _runner(request).fred_fetch()
    return JSONResponse(state.to_dict(), status_code=200 if state.status == "ok" else 503)


@router.post("/ingest/tbill")
async def start_tbill(request: Request) -> JSONResponse:
    state = await _runner(request).tbill_ingest()
    return JSONResponse(state.to_dict(), status_code=200 if state.status == "ok" else 503)


class TBillVerifyInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    auction_date: date
    cutoff_price: Decimal = Field(gt=0, lt=100)  # per Rs.100 face value, e.g. 98.5651
    ytm_simple_pct: Decimal | None = Field(default=None, gt=0, lt=100)
    source_url: str = Field(min_length=1, max_length=500)


@router.post("/tbill/verify")
async def post_tbill_verify(request: Request, body: TBillVerifyInput) -> JSONResponse:
    """Record a verified RBI 91-day T-bill result by hand — the manual fallback for when
    the automated fetch/parse (app/data/rbi_tbill.py) can't keep up, same spirit as the
    reviewed economic-calendar CSV import. Overwrites any existing row for the same date."""
    price_1e4 = round(body.cutoff_price * 10_000)
    ytm_bps = round(body.ytm_simple_pct * 100) if body.ytm_simple_pct is not None else None
    rate_bps = continuous_rate_bps(price_1e4, TERM_DAYS)
    now = request.app.state.clock.now()
    async with request.app.state.pool.acquire() as conn:
        await conn.execute(
            """INSERT INTO app.tbill_auctions
                   (term_days, auction_date, cutoff_price_1e4, ytm_simple_bps,
                    rate_continuous_bps, source_url, raw_excerpt, fetched_at, verified)
               VALUES ($1, $2, $3, $4, $5, $6, $7, $8, true)
               ON CONFLICT (term_days, auction_date) DO UPDATE SET
                   cutoff_price_1e4 = EXCLUDED.cutoff_price_1e4,
                   ytm_simple_bps = EXCLUDED.ytm_simple_bps,
                   rate_continuous_bps = EXCLUDED.rate_continuous_bps,
                   source_url = EXCLUDED.source_url,
                   raw_excerpt = EXCLUDED.raw_excerpt,
                   fetched_at = EXCLUDED.fetched_at,
                   verified = true""",
            TERM_DAYS,
            body.auction_date,
            price_1e4,
            ytm_bps,
            rate_bps,
            body.source_url,
            f"manually verified: {body.cutoff_price} per Rs.100 ({body.source_url})",
            now,
        )
    return JSONResponse(
        {
            "auctionDate": body.auction_date.isoformat(),
            "cutoffPrice": str(body.cutoff_price),
            "rateContinuousBps": rate_bps,
            "verified": True,
        }
    )


@router.get("/tbill")
async def get_tbill(request: Request, limit: int = 20) -> JSONResponse:
    if not 1 <= limit <= 200:
        return JSONResponse({"detail": "limit must be 1..200"}, status_code=422)
    async with request.app.state.pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT term_days, auction_date, cutoff_price_1e4, ytm_simple_bps,
                      rate_continuous_bps, source_url, fetched_at, verified
               FROM app.tbill_auctions ORDER BY auction_date DESC LIMIT $1""",
            limit,
        )
    return JSONResponse(
        {
            "auctions": [
                {
                    "termDays": r["term_days"],
                    "auctionDate": r["auction_date"].isoformat(),
                    "cutoffPrice": r["cutoff_price_1e4"] / 10_000,
                    "ytmSimpleBps": r["ytm_simple_bps"],
                    "rateContinuousBps": r["rate_continuous_bps"],
                    "sourceUrl": r["source_url"],
                    "fetchedAt": r["fetched_at"].isoformat(),
                    "verified": r["verified"],
                }
                for r in rows
            ]
        }
    )


@router.get("/news")
async def get_news(request: Request, limit: int = 50) -> JSONResponse:
    if not 1 <= limit <= 500:
        return JSONResponse({"detail": "limit must be 1..500"}, status_code=422)
    async with request.app.state.pool.acquire() as conn:
        return JSONResponse(await recent_news(conn, limit))


@router.get("/macro")
async def get_macro(request: Request) -> JSONResponse:
    async with request.app.state.pool.acquire() as conn:
        return JSONResponse(
            {
                "key_configured": request.app.state.settings.fred_api_key is not None,
                "series": await macro_latest(conn),
            }
        )


@router.post("/calendar/import")
async def post_calendar(request: Request) -> JSONResponse:
    """Body: the reviewed CSV (see app/data/econ_calendar.py). All-or-nothing."""
    try:
        text = (await request.body()).decode("utf-8-sig")
        events = parse_calendar_csv(text)
    except UnicodeDecodeError:
        return JSONResponse({"imported": 0, "problems": ["CSV must be UTF-8"]}, status_code=422)
    except CalendarImportError as exc:
        return JSONResponse({"imported": 0, "problems": exc.problems}, status_code=422)
    async with request.app.state.pool.acquire() as conn, conn.transaction():
        new = await import_calendar(conn, events, request.app.state.clock.now())
    return JSONResponse({"rows": len(events), "imported": new})


@router.get("/calendar")
async def get_calendar(request: Request, days: int = 30) -> JSONResponse:
    if not 1 <= days <= 400:
        return JSONResponse({"detail": "days must be 1..400"}, status_code=422)
    today = request.app.state.clock.now().astimezone(MARKET_TZ).date()
    async with request.app.state.pool.acquire() as conn:
        return JSONResponse(
            {
                "from": today.isoformat(),
                "events": await upcoming(conn, today, today + timedelta(days=days)),
            }
        )


@router.get("/candles")
async def get_candles(
    request: Request,
    symbol: str,
    interval: str,
    adjustment: str = "adjusted",
    before: int | None = None,
    count: int = 1000,
) -> JSONResponse:
    """Paged backwards from `before` (UTC seconds, exclusive). Read-only."""
    from datetime import UTC

    anchor = datetime.fromtimestamp(before, UTC) if before is not None else None
    try:
        async with request.app.state.pool.acquire() as conn:
            body = await candles(
                conn,
                symbol,
                interval,
                adjustment,
                anchor,
                count,
                request.app.state.settings.chart_max_bars,
            )
    except CandleRequestError as exc:
        return JSONResponse({"detail": str(exc)}, status_code=422)
    except UnknownSymbol:
        return JSONResponse({"detail": f"{symbol} is not in the universe"}, status_code=404)
    return JSONResponse(body)


@router.get("/index-constituents")
async def get_index_constituents_endpoint(
    request: Request,
    symbol: str,
    date: date | None = None,
) -> JSONResponse:
    """Latest constituent list for an NSE index (e.g. NSE:NIFTY BANK)."""
    as_of = date or request.app.state.clock.now().astimezone(MARKET_TZ).date()
    async with request.app.state.pool.acquire() as conn:
        rows = await get_latest_constituents(conn, symbol.upper(), as_of)
    if rows is None:
        return JSONResponse(
            {
                "detail": f"No constituent data for {symbol}. "
                "Run POST /api/data/ingest/index-constituents first."
            },
            status_code=404,
        )
    return JSONResponse(
        {
            "index_symbol": symbol.upper(),
            "as_of_date": rows[0]["effective_date"].isoformat() if rows else None,
            "count": len(rows),
            "members": [
                {
                    **{k: v for k, v in r.items() if k != "effective_date"},
                    "effective_date": r["effective_date"].isoformat(),
                }
                for r in rows
            ],
        }
    )


@router.post("/ingest/index-constituents")
async def ingest_index_constituents(request: Request) -> JSONResponse:
    """Download and store NSE index constituent lists. Auth-protected."""
    settings = request.app.state.settings
    http = request.app.state.http
    today = request.app.state.clock.now().astimezone(MARKET_TZ).date()
    summary = await load_index_constituents(request.app.state.pool, http, settings, today)
    ok = all(v.get("status") in ("ok", "not_found_404") for v in summary.values())
    return JSONResponse({"summary": summary}, status_code=200 if ok else 207)


@router.get("/futures-oi")
async def get_futures_oi(
    request: Request,
    underlying: str,
    interval: str = "1m",
    limit: int = 100,
) -> JSONResponse:
    """Intraday near-month futures OI bars for a tracked underlying (e.g. BANKNIFTY).

    interval: '1m' returns raw 1m rows; '5m', '15m', '30m', '1h' aggregate via windowed SQL.
    """
    underlying_up = underlying.upper()
    _VALID = {"1m", "5m", "15m", "30m", "1h"}
    if interval not in _VALID:
        return JSONResponse(
            {"detail": f"interval must be one of {sorted(_VALID)}"}, status_code=422
        )

    async with request.app.state.pool.acquire() as conn:
        if interval == "1m":
            rows = await conn.fetch(
                """SELECT ts, close_paisa, volume, oi, expiry
                   FROM app.futures_oi_1m
                   WHERE underlying = $1
                   ORDER BY ts DESC LIMIT $2""",
                underlying_up,
                min(limit, 1000),
            )
            bars = [
                {
                    "ts": int(r["ts"].timestamp()),
                    "close_paisa": r["close_paisa"],
                    "volume": r["volume"],
                    "oi": r["oi"],
                }
                for r in reversed(rows)
            ]
            expiry = rows[0]["expiry"].isoformat() if rows else None
        else:
            minutes = {"5m": 5, "15m": 15, "30m": 30, "1h": 60}[interval]
            rows = await conn.fetch(
                """SELECT
                       date_trunc('hour', ts) + INTERVAL '1 minute'
                           * (EXTRACT(minute FROM ts)::int / $3 * $3) AS window_ts,
                       (array_agg(close_paisa ORDER BY ts DESC))[1] AS close_paisa,
                       SUM(volume)::bigint AS volume,
                       (array_agg(oi ORDER BY ts DESC))[1] AS oi,
                       (array_agg(expiry ORDER BY ts DESC))[1] AS expiry
                   FROM app.futures_oi_1m
                   WHERE underlying = $1
                   GROUP BY 1
                   ORDER BY 1 DESC
                   LIMIT $2""",
                underlying_up,
                min(limit, 500),
                minutes,
            )
            bars = [
                {
                    "ts": int(r["window_ts"].timestamp()),
                    "close_paisa": r["close_paisa"],
                    "volume": r["volume"],
                    "oi": r["oi"],
                }
                for r in reversed(rows)
            ]
            expiry = rows[0]["expiry"].isoformat() if rows else None

    if not bars:
        return JSONResponse(
            {
                "detail": f"No futures OI data for {underlying_up}. Kite must be "
                "connected and the intraday job must have run."
            },
            status_code=404,
        )
    return JSONResponse(
        {
            "underlying": underlying_up,
            "expiry": expiry,
            "interval": interval,
            "count": len(bars),
            "bars": bars,
            "note": "close_paisa is futures price. oi is last OI in the interval "
            "(snapshot, not cumulative). ts is Unix seconds UTC.",
        }
    )
