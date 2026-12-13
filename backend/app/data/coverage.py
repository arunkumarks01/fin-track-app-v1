"""Coverage report — the Phase-1 trust gate (BUILD_PLAN; ARCHITECTURE §5).

Gate (all must hold, thresholds from config):
  1. ≥ COVERAGE_MIN_SYMBOL_PCT % of active universe symbols are *sufficient*:
     ≥ COVERAGE_MIN_CLEAN_DAILY_BARS clean daily bars AND ≤ COVERAGE_MAX_WEEKDAY_GAP_PCT of
     weekdays missing between their first and last bar (holes are not depth);
  2. every index is sufficient and its oldest bar is on/before COVERAGE_INDEX_OLDEST_BY;
  3. zero duplicate trading dates.
Quarantine counts only *unresolved* rows: a quarantined row whose trading date later got a
clean bar (e.g. re-stamped on a re-run) is history, not a hole.
An empty universe FAILS (fail closed). Per-symbol `scorable` (sufficient + fresh) is what the
later scoring pipeline will consult; staleness is reported, never hidden.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from typing import Any

from app.core.config import Settings
from app.core.tradingdate import MARKET_TZ, trading_date_of
from app.data.extract_daily import last_completed_session, last_final_daily_session
from app.data.validate import weekdays_between


@dataclass(frozen=True)
class SymbolCoverage:
    symbol: str
    kind: str
    clean_bars: int
    oldest: date | None
    newest: date | None
    duplicate_dates: int
    quarantined: int  # unresolved
    quarantined_total: int
    flagged: int
    weekday_gap_pct: float | None  # % of weekdays listing..newest without a bar (incl. holidays)
    stale_weekdays: int | None
    sufficient: bool
    fresh: bool
    insufficient_reason: str | None = None
    listing: date | None = None  # start of the real history (ghost segments before it)
    pre_listing_bars: int = 0
    suspended_weekdays: int = 0  # long NSE no-trading gaps after listing (not missing data)

    @property
    def scorable(self) -> bool:
        return self.sufficient and self.fresh


@dataclass
class CoverageReport:
    generated_at: datetime
    as_of_session: date
    thresholds: dict[str, Any]
    symbols: list[SymbolCoverage] = field(default_factory=list)
    checks: dict[str, bool] = field(default_factory=dict)
    failures: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return bool(self.checks) and all(self.checks.values())

    def to_dict(self) -> dict[str, Any]:
        sufficient = sum(s.sufficient for s in self.symbols)
        current = sum(s.newest is not None and s.newest >= self.as_of_session for s in self.symbols)
        indices = [s for s in self.symbols if s.kind == "index"]
        market_current = (
            bool(indices)
            and all(s.newest is not None and s.newest >= self.as_of_session for s in indices)
            and current / len(self.symbols) * 100 >= self.thresholds["min_symbol_pct"]
        )
        return {
            "passed": self.passed,
            "historical_coverage_passed": self.passed,
            "market_current": market_current,
            "ready_for_signals": self.passed and market_current,
            "generated_at": self.generated_at.isoformat(),
            "as_of_session": self.as_of_session.isoformat(),
            "thresholds": {k: str(v) for k, v in self.thresholds.items()},
            "checks": self.checks,
            "failures": self.failures,
            "summary": {
                "symbols": len(self.symbols),
                "sufficient": sufficient,
                "sufficient_pct": round(100 * sufficient / len(self.symbols), 1)
                if self.symbols
                else 0.0,
                "scorable": sum(s.scorable for s in self.symbols),
                "current": current,
                "stale": sum(not s.fresh for s in self.symbols),
                "clean_bars": sum(s.clean_bars for s in self.symbols),
                "quarantined": sum(s.quarantined for s in self.symbols),
                "quarantined_total": sum(s.quarantined_total for s in self.symbols),
                "insufficient": [
                    {"symbol": s.symbol, "reason": s.insufficient_reason}
                    for s in self.symbols
                    if not s.sufficient
                ],
                "duplicate_dates": sum(s.duplicate_dates for s in self.symbols),
            },
            "symbols": [
                {
                    **asdict(s),
                    "oldest": s.oldest and s.oldest.isoformat(),
                    "listing": s.listing and s.listing.isoformat(),
                    "pre_listing_bars": s.pre_listing_bars,
                    "suspended_weekdays": s.suspended_weekdays,
                    "newest": s.newest and s.newest.isoformat(),
                    "scorable": s.scorable,
                }
                for s in self.symbols
            ],
        }


# Long gaps in a symbol's Kite series during which NSE (per the archive ledger) had at least
# $1 trading sessions but NO trading for the symbol. Such a gap is:
#   pre-listing  — if NSE never traded the symbol before it: the bars before it are ghosts
#                  (SBICARD's Jan-2015 bars vs its 2020-03-16 listing) → flagged, not counted;
#   suspension   — if NSE did trade it before (FORCEMOT 2023-10-26 → 2024-02-13): real history
#                  on both sides; the suspended weekdays are not missing data.
# Gaps the archive can't vouch for (fewer ledger sessions) are neither: they stay "missing".
_NO_TRADING_GAPS_SQL = """
WITH b AS (
    SELECT symbol, d, lag(d) OVER (PARTITION BY symbol ORDER BY d) AS prev
    FROM (SELECT symbol, (ts AT TIME ZONE 'Asia/Kolkata')::date AS d
          FROM app.ohlcv_candles c JOIN app.universe u USING (symbol)
          WHERE c.timeframe = '1d' AND u.kind = 'equity') x
)
SELECT b.symbol, b.prev, b.d,
       EXISTS (SELECT 1 FROM app.nse_bhav n
                WHERE n.symbol = b.symbol AND n.trade_date <= b.prev) AS traded_before
FROM b
WHERE b.prev IS NOT NULL
  AND b.d - b.prev > $1                         -- cheap pre-filter (calendar days)
  AND (SELECT count(*) FROM app.nse_archive_files f
        WHERE f.status = 'ok' AND f.trade_date > b.prev AND f.trade_date < b.d) >= $1
  AND NOT EXISTS (SELECT 1 FROM app.nse_bhav n
                   WHERE n.symbol = b.symbol AND n.trade_date > b.prev AND n.trade_date < b.d)
ORDER BY b.symbol, b.d
"""


async def _without_jit(conn: Any) -> None:
    """These report queries span every daily chunk; Postgres' JIT spent ~1.8 s compiling ~600
    functions for a sub-second query. SET LOCAL ends with the caller's transaction."""
    await conn.execute("SET LOCAL jit = off")


async def no_trading_gaps(conn: Any, settings: Settings) -> list[Any]:
    async with conn.transaction():
        await _without_jit(conn)
        return list(await conn.fetch(_NO_TRADING_GAPS_SQL, settings.coverage_listing_gap_sessions))


async def listing_dates(conn: Any, settings: Settings) -> dict[str, Any]:
    """Equities whose real history starts after a verified pre-listing gap (see above)."""
    out: dict[str, Any] = {}
    for g in await no_trading_gaps(conn, settings):
        if not g["traded_before"]:
            out[g["symbol"]] = max(out.get(g["symbol"], g["d"]), g["d"])
    return out


# Quarantine/flag counts are aggregated ONCE (a per-symbol correlated subquery re-checked every
# quarantined row per symbol: ~2.5 s of the report).
_SQL = """
WITH qc AS (
    SELECT q.symbol, count(*) AS total,
           count(*) FILTER (WHERE q.ts IS NULL OR c2.ts IS NULL) AS unresolved
    FROM app.ohlcv_quarantine q
    LEFT JOIN app.ohlcv_candles c2
           ON c2.symbol = q.symbol AND c2.timeframe = '1d'
          AND c2.ts = date_trunc('day', q.ts AT TIME ZONE 'Asia/Kolkata')
                      AT TIME ZONE 'Asia/Kolkata'
    WHERE q.timeframe = '1d'
    GROUP BY q.symbol
), fc AS (
    SELECT symbol, count(*) AS flagged FROM app.ohlcv_flags WHERE timeframe = '1d' GROUP BY symbol
)
SELECT u.symbol, u.kind,
       count(c.ts) FILTER (WHERE l.listing IS NULL OR c.ts >= l.ts0)    AS bars,
       count(c.ts) FILTER (WHERE c.ts < l.ts0)                         AS pre_listing,
       min(c.ts)                                                     AS first_bar,
       min(c.ts) FILTER (WHERE l.listing IS NULL OR c.ts >= l.ts0)      AS oldest,
       max(c.ts)                                                     AS newest,
       count(c.ts) - count(DISTINCT (c.ts AT TIME ZONE 'Asia/Kolkata')::date) AS dupes,
       coalesce(max(qc.unresolved), 0)                              AS quarantined,
       coalesce(max(qc.total), 0)                                   AS quarantined_total,
       coalesce(max(fc.flagged), 0)                                 AS flagged
FROM app.universe u
LEFT JOIN app.ohlcv_candles c ON c.symbol = u.symbol AND c.timeframe = '1d'
LEFT JOIN (SELECT symbol, listing,
                  (listing::timestamp AT TIME ZONE 'Asia/Kolkata') AS ts0
           FROM unnest($1::text[], $2::date[]) AS t(symbol, listing)) l ON l.symbol = u.symbol
LEFT JOIN qc ON qc.symbol = u.symbol
LEFT JOIN fc ON fc.symbol = u.symbol
WHERE u.active AND ($3::text IS NULL OR u.symbol = $3)
GROUP BY u.symbol, u.kind
ORDER BY u.kind DESC, u.symbol
"""


async def symbol_coverage(
    conn: Any, settings: Settings, now: datetime, symbol: str
) -> SymbolCoverage | None:
    """One symbol's row of the daily gate report — the same numbers, computed the same way."""
    as_of = last_final_daily_session(now, settings.daily_bar_final_next_day_ist)
    rows = await _symbol_rows(conn, settings, as_of, symbol)
    return rows[0] if rows else None


async def coverage_report(conn: Any, settings: Settings, now: datetime) -> CoverageReport:
    as_of = last_final_daily_session(now, settings.daily_bar_final_next_day_ist)
    report = CoverageReport(
        generated_at=now,
        as_of_session=as_of,
        thresholds={
            "min_clean_daily_bars": settings.coverage_min_clean_daily_bars,
            "min_symbol_pct": settings.coverage_min_symbol_pct,
            "index_oldest_by": settings.coverage_index_oldest_by,
            "max_stale_weekdays": settings.coverage_max_stale_weekdays,
            "max_weekday_gap_pct": settings.coverage_max_weekday_gap_pct,
        },
    )
    report.symbols.extend(await _symbol_rows(conn, settings, as_of, None))
    return _gate(report, settings)


async def _symbol_rows(
    conn: Any, settings: Settings, as_of: date, only: str | None
) -> list[SymbolCoverage]:
    out: list[SymbolCoverage] = []
    gaps = await no_trading_gaps(conn, settings)
    listings: dict[str, Any] = {}
    for g in gaps:
        if not g["traded_before"]:
            listings[g["symbol"]] = max(listings.get(g["symbol"], g["d"]), g["d"])
    suspended: dict[str, int] = {}
    for g in gaps:
        start = listings.get(g["symbol"])
        if g["traded_before"] and (start is None or g["prev"] >= start):
            suspended[g["symbol"]] = suspended.get(g["symbol"], 0) + weekdays_between(
                g["prev"], g["d"]
            )
    async with conn.transaction():
        await _without_jit(conn)
        rows = await conn.fetch(_SQL, list(listings), list(listings.values()), only)
    for r in rows:
        oldest = r["oldest"] and trading_date_of(r["oldest"], MARKET_TZ)
        newest = r["newest"] and trading_date_of(r["newest"], MARKET_TZ)
        gap_pct = stale = None
        if oldest and newest:
            span = weekdays_between(oldest, newest) + (2 if newest > oldest else 1)
            span -= suspended.get(r["symbol"], 0)  # NSE didn't trade: not missing data
            gap_pct = round(100 * (1 - r["bars"] / span), 2)
            stale = weekdays_between(newest, as_of) + (1 if as_of > newest else 0)
        reason = None
        if r["bars"] < settings.coverage_min_clean_daily_bars:
            reason = f"{r['bars']} clean bars < {settings.coverage_min_clean_daily_bars}"
        elif gap_pct is not None and gap_pct > settings.coverage_max_weekday_gap_pct:
            reason = f"{gap_pct}% of weekdays missing > {settings.coverage_max_weekday_gap_pct}%"
        out.append(
            SymbolCoverage(
                symbol=r["symbol"],
                kind=r["kind"],
                clean_bars=r["bars"],
                oldest=oldest,
                newest=newest,
                duplicate_dates=r["dupes"],
                quarantined=r["quarantined"],
                quarantined_total=r["quarantined_total"],
                flagged=r["flagged"],
                weekday_gap_pct=gap_pct,
                stale_weekdays=stale,
                sufficient=reason is None,
                fresh=stale is not None and stale <= settings.coverage_max_stale_weekdays,
                insufficient_reason=reason,
                listing=oldest,
                pre_listing_bars=r["pre_listing"],
                suspended_weekdays=suspended.get(r["symbol"], 0),
            )
        )
    return out


def _gate(report: CoverageReport, settings: Settings) -> CoverageReport:
    symbols = report.symbols
    if not symbols:
        report.checks["universe_not_empty"] = False
        report.failures.append("universe is empty")
        return report
    report.checks["universe_not_empty"] = True

    pct = 100 * sum(s.sufficient for s in symbols) / len(symbols)
    report.checks["sufficient_symbols"] = pct >= settings.coverage_min_symbol_pct
    if not report.checks["sufficient_symbols"]:
        report.failures.append(
            f"only {pct:.1f}% of symbols are sufficient (≥{settings.coverage_min_clean_daily_bars} "
            f"clean bars, ≤{settings.coverage_max_weekday_gap_pct}% missing weekdays; "
            f"need {settings.coverage_min_symbol_pct}%)"
        )

    shallow = [
        s.symbol
        for s in symbols
        if s.kind == "index" and (s.oldest is None or s.oldest > settings.coverage_index_oldest_by)
    ]
    holey = [
        s.symbol
        for s in symbols
        if s.kind == "index"
        and s.oldest is not None
        and s.oldest <= settings.coverage_index_oldest_by
        and not s.sufficient
    ]
    indices = [s for s in symbols if s.kind == "index"]
    report.checks["indices_deep"] = bool(indices) and not shallow and not holey
    if not indices:
        report.failures.append("no indices in the universe")
    if shallow:
        report.failures.append(
            f"indices not back to {settings.coverage_index_oldest_by}: {shallow}"
        )
    if holey:
        report.failures.append(f"indices deep but with too many missing sessions: {holey}")

    dupes = sum(s.duplicate_dates for s in symbols)
    report.checks["zero_duplicates"] = dupes == 0
    if dupes:
        report.failures.append(f"{dupes} duplicate trading dates")
    return report


def format_report(report: CoverageReport, limit: int = 15) -> str:
    d = report.to_dict()
    s = d["summary"]
    lines = [
        f"COVERAGE GATE: {'PASS' if report.passed else 'FAIL'}   (as of session "
        f"{d['as_of_session']}, generated {d['generated_at']})",
        f"  symbols {s['symbols']}  sufficient {s['sufficient']} ({s['sufficient_pct']}%)  "
        f"scorable {s['scorable']}  stale {s['stale']}",
        f"  clean bars {s['clean_bars']}  quarantined {s['quarantined']}  "
        f"duplicate dates {s['duplicate_dates']}",
        "  checks: " + ", ".join(f"{k}={'ok' if v else 'FAIL'}" for k, v in report.checks.items()),
    ]
    lines += [f"  ✕ {f}" for f in report.failures]
    lines.append(
        f"  {'symbol':<26}{'kind':<7}{'bars':>6}  {'oldest':<11}{'newest':<11}"
        f"{'gap%':>6}{'stale':>6}{'quar':>5}  ok"
    )
    for c in report.symbols[:limit]:
        lines.append(
            f"  {c.symbol:<26}{c.kind:<7}{c.clean_bars:>6}  {c.oldest or '-'!s:<11}"
            f"{c.newest or '-'!s:<11}{c.weekday_gap_pct or '-'!s:>6}"
            f"{c.stale_weekdays if c.stale_weekdays is not None else '-'!s:>6}"
            f"{c.quarantined:>5}  {'✓' if c.scorable else '✕'}"
        )
    if len(report.symbols) > limit:
        lines.append(f"  … {len(report.symbols) - limit} more")
    return "\n".join(lines)


async def current_universe_coverage(conn: Any, settings: Settings, now: datetime) -> dict[str, Any]:
    """How much of the active universe has current (most recently finalized session's)
    intraday candles, per the existing per-instrument session classification
    (`app.intraday_session_status`, `session_calendar.classify`) — no second measure.

    This answers Phase 1's "measured coverage" acceptance target; it is a single session's
    currency, not the lifetime completeness `coverage_report`/`intraday_report` already cover.
    A symbol absent from this session may be a genuine gap or a session the exchange didn't
    trade that symbol (e.g. suspension) — `/api/data/coverage/intraday` carries that nuance.
    """
    session_date = last_completed_session(now, settings.intraday_final_after_ist)
    rows = await conn.fetch(
        """SELECT u.symbol, u.kind, s.status, s.bars, s.expected
           FROM app.universe u
           LEFT JOIN app.instrument_ids i ON i.symbol = u.symbol
           LEFT JOIN app.intraday_session_status s
             ON s.sid = i.sid AND s.session_date = $1
           WHERE u.active
           ORDER BY u.kind DESC, u.symbol""",
        session_date,
    )
    present = [r for r in rows if r["status"] is not None]
    missing = [dict(symbol=r["symbol"], kind=r["kind"]) for r in rows if r["status"] is None]
    total = len(rows)
    pct = round(100 * len(present) / total, 2) if total else 0.0
    return {
        "session_date": session_date.isoformat(),
        "universe_size": total,
        "with_current_candles": len(present),
        "coverage_pct": pct,
        "by_status": {
            status: sum(1 for r in present if r["status"] == status)
            for status in sorted({r["status"] for r in present})
        },
        "missing_symbols": missing,
        "note": (
            "A missing symbol may be a data gap or a session NSE did not trade it "
            "(e.g. suspension); see /api/data/coverage/intraday for history-aware detail."
        ),
    }
