"""CRUD operations for portfolios and their holdings."""

from __future__ import annotations

from typing import Any


async def create_portfolio(conn: Any, name: str, description: str | None = None) -> int:
    pid: int = await conn.fetchval(
        "INSERT INTO app.portfolios (name, description) VALUES ($1, $2) RETURNING id",
        name,
        description,
    )
    return pid


async def list_portfolios(conn: Any) -> list[dict[str, Any]]:
    rows = await conn.fetch(
        """SELECT p.id, p.name, p.description, p.created_at,
                  COUNT(h.id)::int AS holding_count
           FROM app.portfolios p
           LEFT JOIN app.portfolio_holdings h ON h.portfolio_id = p.id
           GROUP BY p.id
           ORDER BY p.created_at DESC"""
    )
    return [dict(r) for r in rows]


async def get_portfolio(conn: Any, portfolio_id: int) -> dict[str, Any] | None:
    p = await conn.fetchrow("SELECT * FROM app.portfolios WHERE id = $1", portfolio_id)
    if p is None:
        return None
    holdings = await conn.fetch(
        "SELECT * FROM app.portfolio_holdings WHERE portfolio_id = $1 ORDER BY added_at",
        portfolio_id,
    )
    return {**dict(p), "holdings": [dict(h) for h in holdings]}


async def upsert_holding(
    conn: Any,
    portfolio_id: int,
    symbol: str,
    quantity: int,
    cost_paisa: int,
) -> None:
    await conn.execute(
        """INSERT INTO app.portfolio_holdings (portfolio_id, symbol, quantity, cost_paisa)
           VALUES ($1, $2, $3, $4)
           ON CONFLICT (portfolio_id, symbol) DO UPDATE
               SET quantity   = excluded.quantity,
                   cost_paisa = excluded.cost_paisa""",
        portfolio_id,
        symbol,
        quantity,
        cost_paisa,
    )


async def remove_holding(conn: Any, portfolio_id: int, symbol: str) -> bool:
    r: str = await conn.execute(
        "DELETE FROM app.portfolio_holdings WHERE portfolio_id = $1 AND symbol = $2",
        portfolio_id,
        symbol,
    )
    return r != "DELETE 0"


async def delete_portfolio(conn: Any, portfolio_id: int) -> bool:
    r: str = await conn.execute("DELETE FROM app.portfolios WHERE id = $1", portfolio_id)
    return r != "DELETE 0"
