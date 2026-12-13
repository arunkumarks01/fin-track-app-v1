"""The shared, category-aware Telegram sending path: preferences, quiet hours, dedup/cooldown
and a durable delivery ledger, on top of `telegram_notify.send_telegram_message`.

`send_telegram_message` itself is untouched (BTST's scheduled jobs call it directly and must
keep working unchanged). Every other caller should route through `send_notification` here so
one place enforces "never suppress a new or worsening critical condition" (UPGRADE_PLAN.md)
and keeps one durable record of what was sent, suppressed, or failed, and why.
"""

from __future__ import annotations

from datetime import datetime, time
from typing import cast

import asyncpg
import httpx

from app.broker.telegram_notify import send_telegram_message
from app.broker.telegram_preferences import get_preferences, get_quiet_hours
from app.core.config import Settings
from app.core.tradingdate import MARKET_TZ

# A code-level invariant, not a DB toggle: these are never suppressed, however an admin has
# configured `app.notification_categories` or quiet hours (UPGRADE_PLAN.md's explicit rule).
CRITICAL_CATEGORIES = frozenset({"risk_alert", "system_alert", "recovery", "test"})

_SUMMARY_MAX_LEN = 500


def _in_quiet_window(now_ist: time, start: time, end: time) -> bool:
    """True if `now_ist` falls in [start, end), wrapping midnight when start > end."""
    if start == end:
        return False
    if start < end:
        return start <= now_ist < end
    return now_ist >= start or now_ist < end


async def _last_sent_at(
    conn: asyncpg.Connection, dedupe_key: str, now: datetime, cooldown_minutes: int
) -> datetime | None:
    value = await conn.fetchval(
        """SELECT sent_at FROM app.notification_deliveries
           WHERE dedupe_key = $1 AND status = 'sent'
             AND sent_at > $2::timestamptz - ($3 * interval '1 minute')
           ORDER BY sent_at DESC LIMIT 1""",
        dedupe_key,
        now,
        cooldown_minutes,
    )
    return cast("datetime | None", value)


async def _log(
    conn: asyncpg.Connection,
    *,
    category: str,
    now: datetime,
    status: str,
    critical: bool,
    dedupe_key: str | None,
    text: str,
) -> None:
    await conn.execute(
        """INSERT INTO app.notification_deliveries
               (category, sent_at, status, critical, dedupe_key, summary)
           VALUES ($1, $2, $3, $4, $5, $6)""",
        category,
        now,
        status,
        critical,
        dedupe_key,
        text[:_SUMMARY_MAX_LEN],
    )


async def send_notification(
    pool: asyncpg.Pool,
    http: httpx.AsyncClient,
    settings: Settings,
    now: datetime,
    *,
    category: str,
    text: str,
    dedupe_key: str | None = None,
    critical: bool = False,
) -> dict[str, object]:
    """Route one notification through preferences, quiet hours and dedup, and log it.

    Returns `{"status": ...}` — one of "sent", "failed", "suppressed_disabled",
    "suppressed_quiet_hours", "suppressed_dedup". A critical category (or `critical=True`)
    bypasses every suppression path but is still logged as sent/failed.
    """
    is_critical = critical or category in CRITICAL_CATEGORIES
    local_time = now.astimezone(MARKET_TZ).time()
    async with pool.acquire() as conn:
        if not is_critical:
            prefs = await get_preferences(conn)
            pref = prefs.get(category)
            if pref is not None and not pref.enabled:
                await _log(
                    conn,
                    category=category,
                    now=now,
                    status="suppressed_disabled",
                    critical=is_critical,
                    dedupe_key=dedupe_key,
                    text=text,
                )
                return {"status": "suppressed_disabled"}

            quiet = await get_quiet_hours(conn)
            if quiet.enabled and _in_quiet_window(local_time, quiet.start_time, quiet.end_time):
                await _log(
                    conn,
                    category=category,
                    now=now,
                    status="suppressed_quiet_hours",
                    critical=is_critical,
                    dedupe_key=dedupe_key,
                    text=text,
                )
                return {"status": "suppressed_quiet_hours"}

            cooldown = pref.cooldown_minutes if pref is not None else 0
            if dedupe_key and cooldown > 0:
                last_sent = await _last_sent_at(conn, dedupe_key, now, cooldown)
                if last_sent is not None:
                    await _log(
                        conn,
                        category=category,
                        now=now,
                        status="suppressed_dedup",
                        critical=is_critical,
                        dedupe_key=dedupe_key,
                        text=text,
                    )
                    return {"status": "suppressed_dedup"}

        sent = await send_telegram_message(http, settings, text)
        status = "sent" if sent else "failed"
        await _log(
            conn,
            category=category,
            now=now,
            status=status,
            critical=is_critical,
            dedupe_key=dedupe_key,
            text=text,
        )
        return {"status": status}


async def list_deliveries(conn: asyncpg.Connection, limit: int) -> list[dict[str, object]]:
    rows = await conn.fetch(
        """SELECT category, sent_at, status, critical, dedupe_key, summary
           FROM app.notification_deliveries
           ORDER BY sent_at DESC
           LIMIT $1""",
        limit,
    )
    return [
        {
            "category": r["category"],
            "sent_at": r["sent_at"].isoformat(),
            "status": r["status"],
            "critical": r["critical"],
            "dedupe_key": r["dedupe_key"],
            "summary": r["summary"],
        }
        for r in rows
    ]
