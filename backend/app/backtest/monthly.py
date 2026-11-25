"""Monthly P&L aggregation for completed v2 backtest runs."""

from __future__ import annotations

from typing import Any


async def monthly_pnl(conn: Any) -> list[dict[str, Any]]:
    """Realized P&L per calendar month x strategy, all completed v2 runs."""
    rows = await conn.fetch(
        """SELECT
               to_char(date_trunc('month', f.trade_day), 'YYYY-MM') AS month,
               r.strategy_id,
               COALESCE(SUM(f.realized_paisa), 0)::bigint AS net_paisa,
               COUNT(*) FILTER (WHERE f.realized_paisa <> 0)::int AS trades
           FROM app.backtest_fills f
           JOIN app.backtest_runs r ON r.id = f.run_id
           WHERE r.status = 'completed' AND r.strategy_revision = 2
           GROUP BY 1, 2
           ORDER BY 1, 2"""
    )
    return [dict(r) for r in rows]
