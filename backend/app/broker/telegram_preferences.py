"""Configurable Telegram category subscriptions and the global quiet-hours window.

Stored in the database (migration `0036_telegram_delivery.sql`) so an admin can change them
without a redeploy, the same pattern `app.kite_credentials` uses for runtime-editable config.
Critical categories are never read from here for suppression purposes — see
`app.broker.telegram_delivery.CRITICAL_CATEGORIES`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import time

import asyncpg


@dataclass(frozen=True)
class CategoryPreference:
    category: str
    enabled: bool
    cooldown_minutes: int


@dataclass(frozen=True)
class QuietHours:
    enabled: bool
    start_time: time
    end_time: time


async def get_preferences(conn: asyncpg.Connection) -> dict[str, CategoryPreference]:
    rows = await conn.fetch(
        "SELECT category, enabled, cooldown_minutes FROM app.notification_categories "
        "ORDER BY category"
    )
    return {
        r["category"]: CategoryPreference(r["category"], r["enabled"], r["cooldown_minutes"])
        for r in rows
    }


async def set_preference(
    conn: asyncpg.Connection,
    category: str,
    *,
    enabled: bool | None = None,
    cooldown_minutes: int | None = None,
) -> CategoryPreference:
    row = await conn.fetchrow(
        "SELECT category, enabled, cooldown_minutes FROM app.notification_categories "
        "WHERE category = $1",
        category,
    )
    if row is None:
        raise ValueError(f"unknown notification category: {category}")
    new_enabled = row["enabled"] if enabled is None else enabled
    new_cooldown = row["cooldown_minutes"] if cooldown_minutes is None else cooldown_minutes
    updated = await conn.fetchrow(
        """UPDATE app.notification_categories
           SET enabled = $2, cooldown_minutes = $3, updated_at = now()
           WHERE category = $1
           RETURNING category, enabled, cooldown_minutes""",
        category,
        new_enabled,
        new_cooldown,
    )
    if updated is None:
        raise RuntimeError(f"notification category {category!r} vanished during update")
    return CategoryPreference(updated["category"], updated["enabled"], updated["cooldown_minutes"])


async def get_quiet_hours(conn: asyncpg.Connection) -> QuietHours:
    row = await conn.fetchrow(
        "SELECT enabled, start_time, end_time FROM app.notification_quiet_hours WHERE singleton"
    )
    if row is None:
        raise RuntimeError("notification_quiet_hours singleton row missing (migration 0036)")
    return QuietHours(row["enabled"], row["start_time"], row["end_time"])


async def set_quiet_hours(
    conn: asyncpg.Connection,
    *,
    enabled: bool,
    start_time: time,
    end_time: time,
) -> QuietHours:
    row = await conn.fetchrow(
        """UPDATE app.notification_quiet_hours
           SET enabled = $1, start_time = $2, end_time = $3, updated_at = now()
           WHERE singleton
           RETURNING enabled, start_time, end_time""",
        enabled,
        start_time,
        end_time,
    )
    if row is None:
        raise RuntimeError("notification_quiet_hours singleton row missing (migration 0036)")
    return QuietHours(row["enabled"], row["start_time"], row["end_time"])
