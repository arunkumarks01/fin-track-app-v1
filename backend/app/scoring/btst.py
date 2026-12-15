"""BTST (buy-today-sell-tomorrow): late-session cash + options candidates.

Identified only from `BTST_EVAL_AFTER_IST` using already-closed intraday bars — the forming
bar is never read (`indicator_report(provisional=True)`'s own guarantee). A scan day with
zero qualifying candidates is itself a recorded outcome (`app.btst_scans`), never silence.
Historical gap evidence (overall and Friday-only) uses only sessions strictly before the
candidate's own trade day — never the day being predicted. Cash and options sides are shown
side by side; a symbol with no eligible contract still gets a cash-only candidate, badged.

A trade day is scanned repeatedly through the eligible window (`BTST_SCAN_CRON`), not once:
each run re-ranks every matched candidate by evidence strength (never a win probability) and
records how its rank changed since the previous scan the same day. A candidate that stops
matching is marked inactive, never deleted — every signal and transition is preserved for
research. `reassess()` (verified next-session bhavcopy) and `premarket_check()` (a live quote
shortly after that session's open) are deliberately separate and never write each other's
columns: one is provisional, the other is the audited record.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import date, datetime, time, timedelta
from typing import Any, Literal

from app.analytics.chain import option_report, years_to_expiry
from app.analytics.options import PricingAssumptions, build_model, greeks
from app.analytics.technical import indicator_report
from app.backtest.event_study import overnight_gap_study
from app.backtest.history import verified_daily_history
from app.broker.kite.client import KiteClient, KiteError
from app.core.config import Settings
from app.core.money import rupees_to_paisa
from app.core.tradingdate import MARKET_TZ
from app.data.econ_calendar import upcoming
from app.risk.report import next_session
from app.scoring.contracts import option_candidate
from app.scoring.rules import Strategy, assess, rule

Direction = Literal["bullish", "bearish"]
_DIRECTIONS: tuple[Direction, ...] = ("bullish", "bearish")
_OPTION_TYPE: dict[Direction, Literal["CE", "PE"]] = {"bullish": "CE", "bearish": "PE"}


def btst_strategy(direction: Direction) -> Strategy:
    bullish = direction == "bullish"
    return Strategy(
        id=f"btst_{direction}",
        name=f"BTST {direction}",
        mode="intraday",
        direction="long" if bullish else "short",
        rules=(
            rule(
                "Closing above the session VWAP" if bullish else "Closing below the session VWAP",
                "close_paisa",
                ">" if bullish else "<",
                "vwap_paisa",
            ),
            rule(
                "Held above the opening range" if bullish else "Held below the opening range",
                "close_paisa",
                ">" if bullish else "<",
                "opening_range_high_paisa" if bullish else "opening_range_low_paisa",
            ),
            rule(
                "Short-term trend confirms the direction",
                "ema_20_paisa",
                ">" if bullish else "<",
                "ema_50_paisa",
            ),
        ),
        invalidation=(
            "The next session opens back through today's close in the opposite direction."
        ),
    )


def assess_btst_direction(direction: Direction, values: Mapping[str, Any]) -> dict[str, Any]:
    # shorts_enabled=True: "short" here means a bearish view (e.g. buying puts), not an
    # equity short sale restricted elsewhere.
    return assess(btst_strategy(direction), values, {}, True)


def _conviction_score(evidence: list[dict[str, Any]]) -> float:
    """How comfortably the WEAKEST rule passed, as a relative margin — never a probability.
    Used only to rank already-matched candidates against each other."""
    margins = []
    for row in evidence:
        observed, threshold = row.get("observed"), row.get("threshold")
        if not isinstance(observed, int | float) or not isinstance(threshold, int | float):
            continue
        if threshold == 0:
            continue
        margins.append(abs(observed - threshold) / abs(threshold))
    return min(margins) if margins else 0.0


def _time_decay(
    contract: Mapping[str, Any], chain: Mapping[str, Any], next_session: date | None
) -> dict[str, Any] | None:
    """Today's theta at the current spot/IV, and a linear estimate of decay through to the
    next session. A simplification (constant spot and IV), never a quote."""
    rate_bps, dividend = chain.get("rate_bps"), chain.get("dividend") or {}
    dividend_bps = dividend.get("bps_continuous")
    iv_pct, spot = contract.get("iv_pct"), chain.get("spot_paisa")
    snapshot_at = contract.get("snapshot_at")
    if rate_bps is None or dividend_bps is None or not iv_pct or not spot or not snapshot_at:
        return None
    expiry = date.fromisoformat(contract["expiry"])
    now = datetime.fromisoformat(snapshot_at).astimezone(MARKET_TZ)
    years_now = years_to_expiry(expiry, now, False)
    if years_now <= 0:
        return None
    assumptions = PricingAssumptions(
        rate_bps / 10000, dividend_bps / 10000, dividend.get("upcoming_cash_dividends") or ()
    )
    model = build_model(spot, contract["strike_paisa"], years_now, assumptions, contract["type"])
    g = greeks(model, iv_pct / 100)
    overnight_paisa = None
    if next_session is not None:
        at_open = datetime.combine(next_session, time(9, 20), MARKET_TZ)
        years_next = years_to_expiry(expiry, at_open, False)
        if years_next > 0:
            overnight_paisa = round(g.theta_paisa_per_day * (years_now - years_next) * 365)
    return {
        "theta_paisa_per_day": round(g.theta_paisa_per_day, 2),
        "days_to_expiry": round(years_now * 365, 1),
        "estimated_decay_to_next_session_paisa": overnight_paisa,
        "note": "Linear extrapolation of today's theta at constant spot and IV, not a quote.",
    }


def _comparison(
    direction: Direction,
    contract: Mapping[str, Any] | None,
    chain: Mapping[str, Any],
    trade_day: date,
    next_session_day: date | None,
) -> dict[str, Any]:
    """Cash-versus-options, side by side: liquidity, IV, time decay and weekend risk."""
    cash_actionable = direction == "bullish"
    weekend_days = (next_session_day - trade_day).days if next_session_day else None
    weekend_risk = weekend_days is not None and weekend_days > 1
    result: dict[str, Any] = {
        "cash": {
            "actionable": cash_actionable,
            "note": (
                "Buy today, sell tomorrow in the underlying — the actionable BTST trade."
                if cash_actionable
                else "No retail cash BTST short exists for a bearish view; shown as context only."
            ),
            "max_loss_note": "Unlimited downside to zero; no time decay; full capital required.",
        },
        "options": None,
    }
    if contract is None:
        result["options"] = {"available": False, "reason": "No eligible contract."}
        return result
    bid, ask = contract.get("bid_paisa"), contract.get("ask_paisa")
    spread_bps = None
    if bid and ask:
        mid = (bid + ask) / 2
        spread_bps = round((ask - bid) / mid * 10000, 1) if mid else None
    oi = contract.get("oi")
    strike_note = (
        f"Limited to the premium paid ({contract['type']} {contract['strike_paisa']}p strike)."
    )
    result["options"] = {
        "available": True,
        "max_loss_note": strike_note,
        "liquidity": {
            "oi": oi,
            "spread_bps": spread_bps,
            "assessment": "adequate" if oi and oi > 0 else "unknown",
        },
        "iv_pct": contract.get("iv_pct"),
        "time_decay": _time_decay(contract, chain, next_session_day),
        "weekend_risk": weekend_risk,
        "weekend_risk_note": (
            f"This hold spans {weekend_days} calendar day(s) to the next session; the premium "
            "decays through the gap with no corresponding trading session."
            if weekend_risk
            else None
        ),
    }
    return result


def _project_option_value(
    contract: Mapping[str, Any],
    chain: Mapping[str, Any],
    projected_spot: int,
    next_session_day: date,
) -> int | None:
    rate_bps, dividend = chain.get("rate_bps"), chain.get("dividend") or {}
    dividend_bps = dividend.get("bps_continuous")
    iv_pct = contract.get("iv_pct")
    if rate_bps is None or dividend_bps is None or not iv_pct:
        return None
    expiry = date.fromisoformat(contract["expiry"])
    at_open = datetime.combine(next_session_day, time(9, 20), MARKET_TZ)
    years = years_to_expiry(expiry, at_open, False)
    if years <= 0:
        return None
    assumptions = PricingAssumptions(
        rate_bps / 10000, dividend_bps / 10000, dividend.get("upcoming_cash_dividends") or ()
    )
    model = build_model(
        projected_spot, contract["strike_paisa"], years, assumptions, contract["type"]
    )
    return max(0, round(model.price(iv_pct / 100)))


def _gap_scenarios(
    close_paisa: int,
    contract: Mapping[str, Any] | None,
    chain: Mapping[str, Any],
    historical: Mapping[str, Any],
    next_session_day: date | None,
    settings: Settings,
) -> list[dict[str, Any]]:
    """Forward gap-up / flat / gap-down projections — never the retrospective, verified
    outcome that only `reassess()` records. Magnitude comes from this symbol's own overall
    historical gap study; falls back to a configured default with too small a sample."""
    overall = historical.get("overall", {})
    default = settings.btst_gap_scenario_default_pct
    up = overall.get("average_gap_up_pct")
    down = overall.get("average_gap_down_pct")
    up_pct = up if up is not None else default
    down_pct = abs(down) if down is not None else default
    scenarios = []
    for name, pct in (("gap_up", up_pct), ("flat", 0.0), ("gap_down", -down_pct)):
        projected_open = round(close_paisa * (1 + pct / 100))
        option_value = (
            _project_option_value(contract, chain, projected_open, next_session_day)
            if contract is not None and next_session_day is not None
            else None
        )
        scenarios.append(
            {
                "scenario": name,
                "gap_pct": round(pct, 2),
                "projected_open_paisa": projected_open,
                "cash_pnl_per_share_paisa": projected_open - close_paisa,
                "option_value_paisa": option_value,
            }
        )
    return scenarios


async def _event_risk(
    conn: Any, symbol: str, trade_day: date, next_session_day: date | None
) -> dict[str, Any]:
    """Recent company announcements, an upcoming board meeting and economic events that
    overlap the hold — flagged, never scored or used to filter candidates."""
    announcements = await conn.fetch(
        """SELECT announced_on, category, body FROM app.announcements
           WHERE symbol=$1 AND announced_on >= $2 ORDER BY announced_on DESC LIMIT 5""",
        symbol,
        trade_day - timedelta(days=2),
    )
    meetings_end = (next_session_day or trade_day) + timedelta(days=5)
    meetings = await conn.fetch(
        """SELECT meeting_date, purpose, is_results FROM app.board_meetings
           WHERE symbol=$1 AND meeting_date BETWEEN $2 AND $3 ORDER BY meeting_date""",
        symbol,
        trade_day,
        meetings_end,
    )
    events = await upcoming(conn, trade_day, next_session_day) if next_session_day else []
    recent = [
        {
            "announced_on": r["announced_on"].isoformat(),
            "category": r["category"],
            "body": r["body"],
        }
        for r in announcements
    ]
    upcoming_meetings = [
        {
            "meeting_date": r["meeting_date"].isoformat(),
            "purpose": r["purpose"],
            "is_results": r["is_results"],
        }
        for r in meetings
    ]
    return {
        "recent_announcements": recent,
        "upcoming_board_meetings": upcoming_meetings,
        "economic_events": events,
        "flagged": bool(recent or upcoming_meetings or events),
    }


async def evaluate_symbol(
    conn: Any, symbol: str, as_of: datetime, settings: Settings
) -> dict[str, Any] | None:
    """One symbol's BTST evaluation at `as_of`. None if the underlying data isn't usable
    (stale, insufficient history, behind benchmark) — never fabricated."""
    market = await indicator_report(
        conn,
        symbol,
        "5m",
        as_of,
        min(2, settings.analytics_max_result_bars),
        settings,
        include_scoring_inputs=True,
        provisional=True,
    )
    rows = market["rows"]
    latest = rows[-1] if rows else None
    if (
        not latest
        or latest["values"] is None
        or market["behind_benchmark"]
        or market.get("freshness", {}).get("stale", False)
    ):
        return None
    values = latest["values"]
    evaluations = {d: assess_btst_direction(d, values) for d in _DIRECTIONS}
    direction = next((d for d in _DIRECTIONS if evaluations[d]["status"] == "matched"), None)
    if direction is None:
        return None
    close = values.get("close_paisa")
    if not isinstance(close, int) or close <= 0:
        return None

    ticker = symbol.partition(":")[2]
    underlying = "NIFTY" if ticker == "NIFTY 50" else ticker
    chain = await option_report(conn, underlying, as_of, settings)
    contract = option_candidate(
        chain, "intraday", _OPTION_TYPE[direction], values, settings.scoring
    )

    return {
        "symbol": symbol,
        "direction": direction,
        "close_paisa": close,
        "latest_bar": latest["t"],
        "evidence": evaluations[direction]["evidence"],
        "invalidation": evaluations[direction]["invalidation"],
        "option_contract": contract.get("contract"),
        "option_status": contract["status"],
        "option_reason": contract.get("reason"),
        "_chain": chain,
    }


async def historical_gap_context(
    conn: Any, symbol: str, direction: Direction, trade_day: date, settings: Settings
) -> dict[str, Any]:
    """Overall and Friday-only close-to-next-open gap stats for this symbol, using only
    sessions strictly before `trade_day` — the day being predicted is never included."""
    start = trade_day - timedelta(days=365 * settings.btst_history_years)
    end = trade_day - timedelta(days=1)
    bars, benchmark = await verified_daily_history(conn, symbol, start, end)
    # A bullish BTST wants a positive location in the day's range (confirms the close); the
    # gap study itself is direction-neutral — only the minimum close-location filter differs.
    min_location = 0.6 if direction == "bullish" else 0.0
    overall = overnight_gap_study(bars, benchmark, min_close_location=min_location)
    friday = overnight_gap_study(bars, benchmark, friday_only=True, min_close_location=min_location)
    return {"overall": overall, "friday_only": friday}


def _rank_change(
    new_score: float, new_rank: int, previous: Mapping[str, Any] | None
) -> dict[str, Any] | None:
    if previous is None:
        return {"status": "new", "note": "Newly identified this scan."}
    old_rank, old_score = previous["rank"], float(previous["rank_score"])
    if old_rank is None:
        return {"status": "reappeared", "note": "Matched again after dropping out earlier today."}
    if old_rank == new_rank:
        return {"status": "unchanged", "previous_rank": old_rank, "new_rank": new_rank}
    direction_word = "widened" if new_score > old_score else "narrowed"
    return {
        "status": "moved",
        "previous_rank": old_rank,
        "new_rank": new_rank,
        "previous_score": round(old_score, 4),
        "new_score": round(new_score, 4),
        "note": f"Rank {old_rank}→{new_rank}: confirmation margin {direction_word} from "
        f"{old_score:.2%} to {new_score:.2%}.",
    }


async def scan(pool: Any, settings: Settings, as_of: datetime) -> dict[str, Any]:
    """Evaluate the F&O-aware equity universe for BTST candidates and persist the result,
    including an explicit no-trade record when nothing qualifies. Safe to call repeatedly
    through the eligible window: each call re-ranks and explains what changed since the
    immediately preceding scan the same trade day."""
    local = as_of.astimezone(MARKET_TZ)
    if local.weekday() >= 5:
        return {"stopped_reason": "Not a trading day"}
    if local.time() < settings.btst_eval_after_ist:
        return {"stopped_reason": f"BTST evaluation starts at {settings.btst_eval_after_ist} IST"}
    trade_day = local.date()

    async with pool.acquire() as conn:
        is_first_scan = not await conn.fetchval(
            "SELECT 1 FROM app.btst_scans WHERE trade_day=$1 LIMIT 1", trade_day
        )
        symbols = [
            row["symbol"]
            for row in await conn.fetch(
                "SELECT symbol FROM app.universe WHERE active AND kind='equity' "
                "AND symbol LIKE 'NSE:%' ORDER BY symbol"
            )
        ]
    if not symbols:
        return {"stopped_reason": "No active NSE equities in the universe"}

    expected_next = await _next_session_for_any(pool, symbols, trade_day, settings)

    candidates: list[dict[str, Any]] = []
    for symbol in symbols:
        async with (
            pool.acquire() as conn,
            conn.transaction(isolation="repeatable_read", readonly=True),
        ):
            evaluated = await evaluate_symbol(conn, symbol, as_of, settings)
            if evaluated is None:
                continue
            historical = await historical_gap_context(
                conn, symbol, evaluated["direction"], trade_day, settings
            )
            chain = evaluated.pop("_chain")
            comparison = _comparison(
                evaluated["direction"],
                evaluated["option_contract"],
                chain,
                trade_day,
                expected_next,
            )
            scenarios = _gap_scenarios(
                evaluated["close_paisa"],
                evaluated["option_contract"],
                chain,
                historical,
                expected_next,
                settings,
            )
            event_risk = await _event_risk(conn, symbol, trade_day, expected_next)
        candidates.append(
            {
                **evaluated,
                "historical": historical,
                "comparison": comparison,
                "scenarios": scenarios,
                "event_risk": event_risk,
            }
        )

    for c in candidates:
        c["rank_score"] = _conviction_score(c["evidence"])
    candidates.sort(key=lambda c: c["rank_score"], reverse=True)
    for i, c in enumerate(candidates, start=1):
        c["rank"] = i

    async with pool.acquire() as conn:
        previous_rows = await conn.fetch(
            """SELECT symbol, direction, rank, rank_score FROM app.btst_candidates
               WHERE trade_day=$1 AND still_active""",
            trade_day,
        )
    previous = {(r["symbol"], r["direction"]): r for r in previous_rows}
    current_keys = {(c["symbol"], c["direction"]) for c in candidates}
    invalidated_keys = sorted(set(previous) - current_keys)

    changed = is_first_scan or bool(invalidated_keys)
    for c in candidates:
        prior = previous.get((c["symbol"], c["direction"]))
        c["rank_change"] = _rank_change(c["rank_score"], c["rank"], prior)
        if prior is None or prior["rank"] != c["rank"]:
            changed = True

    async with pool.acquire() as conn, conn.transaction():
        await conn.execute(
            """INSERT INTO app.btst_scans(trade_day,scanned_at,symbols_evaluated,
                   candidates_found,note)
               VALUES ($1,$2,$3,$4,$5) ON CONFLICT DO NOTHING""",
            trade_day,
            as_of,
            len(symbols),
            len(candidates),
            None if candidates else "No symbol met the BTST criteria this session.",
        )
        if candidates:
            await conn.executemany(
                """INSERT INTO app.btst_candidates
                   (trade_day,symbol,direction,identified_at,last_seen_at,still_active,
                    close_paisa,evidence,option_contract,historical,rank,rank_score,
                    rank_change,comparison,scenarios,event_risk,next_session)
                   VALUES ($1,$2,$3,$4,$4,true,$5,$6::jsonb,$7::jsonb,$8::jsonb,$9,$10,
                           $11::jsonb,$12::jsonb,$13::jsonb,$14::jsonb,$15)
                   ON CONFLICT (trade_day,symbol,direction) DO UPDATE SET
                       last_seen_at=EXCLUDED.last_seen_at, still_active=true,
                       invalidated_at=NULL, close_paisa=EXCLUDED.close_paisa,
                       evidence=EXCLUDED.evidence, option_contract=EXCLUDED.option_contract,
                       historical=EXCLUDED.historical, rank=EXCLUDED.rank,
                       rank_score=EXCLUDED.rank_score, rank_change=EXCLUDED.rank_change,
                       comparison=EXCLUDED.comparison, scenarios=EXCLUDED.scenarios,
                       event_risk=EXCLUDED.event_risk""",
                [
                    (
                        trade_day,
                        c["symbol"],
                        c["direction"],
                        as_of,
                        c["close_paisa"],
                        json.dumps(
                            {
                                "evidence": c["evidence"],
                                "invalidation": c["invalidation"],
                                "latest_bar": c["latest_bar"],
                            },
                            allow_nan=False,
                        ),
                        json.dumps(c["option_contract"], allow_nan=False)
                        if c["option_contract"]
                        else None,
                        json.dumps(c["historical"], allow_nan=False),
                        c["rank"],
                        c["rank_score"],
                        json.dumps(c["rank_change"], allow_nan=False),
                        json.dumps(c["comparison"], allow_nan=False),
                        json.dumps(c["scenarios"], allow_nan=False),
                        json.dumps(c["event_risk"], allow_nan=False),
                        expected_next,
                    )
                    for c in candidates
                ],
            )
            await conn.executemany(
                """INSERT INTO app.btst_rank_history
                       (trade_day,scanned_at,symbol,direction,rank,rank_score,still_active)
                   VALUES ($1,$2,$3,$4,$5,$6,true)
                   ON CONFLICT DO NOTHING""",
                [
                    (trade_day, as_of, c["symbol"], c["direction"], c["rank"], c["rank_score"])
                    for c in candidates
                ],
            )
        if invalidated_keys:
            await conn.executemany(
                """UPDATE app.btst_candidates SET still_active=false, invalidated_at=$2
                   WHERE trade_day=$1 AND still_active
                     AND symbol=$3 AND direction=$4""",
                [(trade_day, as_of, symbol, direction) for symbol, direction in invalidated_keys],
            )
    return {
        "trade_day": trade_day.isoformat(),
        "scanned_at": as_of.isoformat(),
        "is_first_scan_today": is_first_scan,
        "changed_since_last_scan": changed,
        "symbols_evaluated": len(symbols),
        "candidates_found": len(candidates),
        "candidates": candidates,
        "invalidated": [{"symbol": s, "direction": d} for s, d in invalidated_keys],
    }


async def _next_session_for_any(
    pool: Any, symbols: list[str], trade_day: date, settings: Settings
) -> date | None:
    if not symbols:
        return None
    async with pool.acquire() as conn:
        return await next_session(conn, symbols[0], trade_day, settings)


def _candidate_row(c: Any) -> dict[str, Any]:
    # Stored as one jsonb blob ({evidence, invalidation, latest_bar} -- see scan()'s INSERT);
    # the API contract is a bare evidence array, so unwrap here rather than leak the wrapper.
    evidence_blob = json.loads(c["evidence"])
    return {
        "symbol": c["symbol"],
        "direction": c["direction"],
        "close_paisa": c["close_paisa"],
        "evidence": evidence_blob["evidence"],
        "invalidation": evidence_blob.get("invalidation"),
        "option_contract": json.loads(c["option_contract"]) if c["option_contract"] else None,
        "historical": json.loads(c["historical"]),
        "rank": c["rank"],
        "rank_score": float(c["rank_score"]) if c["rank_score"] is not None else None,
        "rank_change": json.loads(c["rank_change"]) if c["rank_change"] else None,
        "comparison": json.loads(c["comparison"]) if c["comparison"] else None,
        "scenarios": json.loads(c["scenarios"]) if c["scenarios"] else None,
        "event_risk": json.loads(c["event_risk"]) if c["event_risk"] else None,
        "still_active": c["still_active"],
        "invalidated_at": c["invalidated_at"].isoformat() if c["invalidated_at"] else None,
        "next_session": c["next_session"].isoformat() if c["next_session"] else None,
        "outcome": c["outcome"],
        "next_open_paisa": c["next_open_paisa"],
        "gap_pct": float(c["gap_pct"]) if c["gap_pct"] is not None else None,
        "reassessed_at": c["reassessed_at"].isoformat() if c["reassessed_at"] else None,
        "premarket_outcome": c["premarket_outcome"],
        "premarket_price_paisa": c["premarket_price_paisa"],
        "premarket_checked_at": (
            c["premarket_checked_at"].isoformat() if c["premarket_checked_at"] else None
        ),
    }


_FULL_CANDIDATE_QUERY = """
    SELECT symbol, direction, close_paisa, evidence, option_contract, historical,
           rank, rank_score, rank_change, comparison, scenarios, event_risk,
           still_active, invalidated_at, next_session, outcome, next_open_paisa,
           gap_pct, reassessed_at, premarket_outcome, premarket_price_paisa,
           premarket_checked_at
    FROM app.btst_candidates WHERE trade_day=$1 ORDER BY rank NULLS LAST, symbol, direction
"""


async def scan_history(conn: Any, limit: int = 30) -> list[dict[str, Any]]:
    """Recent scan instants, newest first, including no-trade scans. `app.btst_candidates`
    keeps only each candidate's LATEST state, so the most recent scan of a trade day gets
    full detail from it; an earlier scan the same day (superseded by a later rescan) shows
    only the rank snapshot `app.btst_rank_history` recorded at that instant — honest about
    what this schema actually preserves, rather than reconstructing false historical detail.
    """
    scans = await conn.fetch(
        """SELECT trade_day, scanned_at, symbols_evaluated, candidates_found, note
           FROM app.btst_scans ORDER BY scanned_at DESC LIMIT $1""",
        limit,
    )
    latest_scan_at = {
        r["trade_day"]: r["latest"]
        for r in await conn.fetch(
            "SELECT trade_day, max(scanned_at) AS latest FROM app.btst_scans GROUP BY trade_day"
        )
    }
    out: list[dict[str, Any]] = []
    for scan_row in scans:
        trade_day = scan_row["trade_day"]
        if scan_row["scanned_at"] == latest_scan_at.get(trade_day):
            rows = await conn.fetch(_FULL_CANDIDATE_QUERY, trade_day)
            candidates = [_candidate_row(c) for c in rows]
        else:
            rows = await conn.fetch(
                """SELECT symbol, direction, rank, rank_score, still_active
                   FROM app.btst_rank_history WHERE trade_day=$1 AND scanned_at=$2
                   ORDER BY rank""",
                trade_day,
                scan_row["scanned_at"],
            )
            candidates = [
                {
                    "symbol": r["symbol"],
                    "direction": r["direction"],
                    "rank": r["rank"],
                    "rank_score": float(r["rank_score"]),
                    "still_active": r["still_active"],
                    "detail": "superseded_by_a_later_scan_the_same_day",
                }
                for r in rows
            ]
        out.append(
            {
                "trade_day": trade_day.isoformat(),
                "scanned_at": scan_row["scanned_at"].isoformat(),
                "symbols_evaluated": scan_row["symbols_evaluated"],
                "candidates_found": scan_row["candidates_found"],
                "note": scan_row["note"],
                "candidates": candidates,
            }
        )
    return out


async def reassess(pool: Any, settings: Settings, as_of: datetime) -> dict[str, Any]:
    """Resolve pending candidates once their next session's VERIFIED open is available.
    This is the audited outcome; it never reads or writes `premarket_*`."""
    local = as_of.astimezone(MARKET_TZ)
    async with pool.acquire() as conn:
        pending = await conn.fetch(
            """SELECT trade_day,symbol,direction,close_paisa,next_session
               FROM app.btst_candidates
               WHERE outcome='pending' AND next_session IS NOT NULL
                 AND next_session <= $1""",
            local.date(),
        )
        reassessed = 0
        outcomes: list[dict[str, Any]] = []
        for row in pending:
            next_bar = await conn.fetchrow(
                """SELECT open FROM app.nse_bhav b
                   JOIN app.nse_archive_files f USING (trade_date)
                   WHERE b.symbol=$1 AND b.trade_date=$2 AND f.status='ok'""",
                row["symbol"],
                row["next_session"],
            )
            if next_bar is None:
                continue  # not yet verified — leave pending, never guess
            open_paisa = next_bar["open"]
            gap_pct = round(100 * (open_paisa / row["close_paisa"] - 1), 4)
            bullish = row["direction"] == "bullish"
            if gap_pct == 0:
                outcome = "flat"
            elif (gap_pct > 0) == bullish:
                outcome = "gap_as_expected"
            else:
                outcome = "gap_against"
            await conn.execute(
                """UPDATE app.btst_candidates
                   SET outcome=$1, next_open_paisa=$2, gap_pct=$3, reassessed_at=$4
                   WHERE trade_day=$5 AND symbol=$6 AND direction=$7""",
                outcome,
                open_paisa,
                gap_pct,
                as_of,
                row["trade_day"],
                row["symbol"],
                row["direction"],
            )
            reassessed += 1
            outcomes.append(
                {
                    "symbol": row["symbol"],
                    "direction": row["direction"],
                    "outcome": outcome,
                    "gap_pct": gap_pct,
                }
            )
    return {"reassessed": reassessed, "outcomes": outcomes}


async def premarket_check(
    pool: Any, settings: Settings, as_of: datetime, kite: KiteClient | None
) -> dict[str, Any]:
    """A LIVE, provisional premarket/opening check from a Kite quote — explicitly separate
    from `reassess()`'s verified-bhavcopy outcome. Never writes `outcome`; always honest
    (`premarket_outcome='unavailable'`) when no usable quote exists, never a guess."""
    local = as_of.astimezone(MARKET_TZ)
    async with pool.acquire() as conn:
        pending = await conn.fetch(
            """SELECT trade_day, symbol, direction, close_paisa
               FROM app.btst_candidates
               WHERE next_session=$1 AND premarket_outcome IS NULL AND still_active""",
            local.date(),
        )
    if not pending:
        return {"checked": 0}
    quotes: dict[str, Any] = {}
    if kite is not None:
        symbols = sorted({row["symbol"] for row in pending})
        try:
            quotes = await kite.quote(symbols)
        except KiteError:
            quotes = {}
    checked = 0
    async with pool.acquire() as conn:
        for row in pending:
            price: int | None = None
            q = quotes.get(row["symbol"])
            if isinstance(q, dict):
                try:
                    price = int(rupees_to_paisa(q["last_price"]))
                except (KeyError, TypeError, ValueError, ArithmeticError):
                    price = None
            outcome = "unavailable"
            if price and price > 0:
                gap_pct = 100 * (price / row["close_paisa"] - 1)
                outcome = "flat" if gap_pct == 0 else ("gap_up" if gap_pct > 0 else "gap_down")
            else:
                price = None
            await conn.execute(
                """UPDATE app.btst_candidates
                   SET premarket_outcome=$1, premarket_price_paisa=$2, premarket_checked_at=$3
                   WHERE trade_day=$4 AND symbol=$5 AND direction=$6""",
                outcome,
                price,
                as_of,
                row["trade_day"],
                row["symbol"],
                row["direction"],
            )
            checked += 1
    return {"checked": checked}
