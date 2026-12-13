"""BTST tool must surface candidates, no-trade days and the enabled flag honestly."""

import unittest
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock

from fintrack_mcp.server import get_btst_candidates


class FakeResponse:
    def __init__(self, payload: dict) -> None:
        self._payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return self._payload


def _patched_client(http: AsyncMock):
    import fintrack_mcp.server as server

    @asynccontextmanager
    async def client():
        yield http

    return server, client


class BtstCandidatesTests(unittest.IsolatedAsyncioTestCase):
    async def test_returns_history_with_no_warnings_when_enabled(self) -> None:
        payload = {
            "enabled": True,
            "history": [
                {
                    "trade_day": "2026-12-10",
                    "candidates_found": 1,
                    "candidates": [{"symbol": "NSE:RELIANCE", "direction": "bullish"}],
                }
            ],
        }
        http = AsyncMock()
        http.get.return_value = FakeResponse(payload)
        server, client = _patched_client(http)
        original = server._client
        server._client = client
        try:
            result = await get_btst_candidates()
        finally:
            server._client = original

        self.assertEqual(result["data"], payload)
        self.assertEqual(result["warnings"], [])

    async def test_no_trade_day_is_kept_not_hidden(self) -> None:
        payload = {
            "enabled": True,
            "history": [
                {
                    "trade_day": "2026-12-10",
                    "candidates_found": 0,
                    "candidates": [],
                    "note": "No symbol met the BTST criteria this session.",
                }
            ],
        }
        http = AsyncMock()
        http.get.return_value = FakeResponse(payload)
        server, client = _patched_client(http)
        original = server._client
        server._client = client
        try:
            result = await get_btst_candidates()
        finally:
            server._client = original

        self.assertEqual(result["data"]["history"][0]["candidates_found"], 0)
        self.assertIn("No symbol met", result["data"]["history"][0]["note"])

    async def test_disabled_scanning_is_warned(self) -> None:
        payload = {"enabled": False, "history": []}
        http = AsyncMock()
        http.get.return_value = FakeResponse(payload)
        server, client = _patched_client(http)
        original = server._client
        server._client = client
        try:
            result = await get_btst_candidates()
        finally:
            server._client = original

        self.assertTrue(any("disabled" in w for w in result["warnings"]))

    async def test_passes_through_ranking_comparison_scenarios_and_event_risk_untouched(
        self,
    ) -> None:
        """The tool is schema-agnostic passthrough; the backend's richer BTST fields —
        ranking, cash-vs-options comparison, gap scenarios, event risk, premarket outcome —
        must reach the caller exactly as the backend returned them, not be dropped."""
        candidate = {
            "symbol": "NSE:RELIANCE",
            "direction": "bullish",
            "rank": 1,
            "rank_score": 0.0245,
            "rank_change": {"status": "new", "note": "Newly identified this scan."},
            "comparison": {
                "cash": {"actionable": True, "note": "...", "max_loss_note": "..."},
                "options": {"available": False, "reason": "No eligible contract."},
            },
            "scenarios": [{"scenario": "flat", "gap_pct": 0.0}],
            "event_risk": {
                "recent_announcements": [],
                "upcoming_board_meetings": [],
                "economic_events": [],
                "flagged": False,
            },
            "still_active": True,
            "invalidated_at": None,
            "premarket_outcome": "gap_up",
            "premarket_price_paisa": 255000,
            "premarket_checked_at": "2026-12-12T09:18:00+05:30",
        }
        payload = {
            "enabled": True,
            "history": [
                {"trade_day": "2026-12-11", "candidates_found": 1, "candidates": [candidate]}
            ],
        }
        http = AsyncMock()
        http.get.return_value = FakeResponse(payload)
        server, client = _patched_client(http)
        original = server._client
        server._client = client
        try:
            result = await get_btst_candidates()
        finally:
            server._client = original

        self.assertEqual(result["data"]["history"][0]["candidates"][0], candidate)

    async def test_backend_error_is_reported_not_raised(self) -> None:
        http = AsyncMock()
        http.get.side_effect = RuntimeError("boom")
        server, client = _patched_client(http)
        original = server._client
        server._client = client
        try:
            result = await get_btst_candidates()
        finally:
            server._client = original

        self.assertIsNone(result["data"])
        self.assertIn("btst", result["missing_fields"])


if __name__ == "__main__":
    unittest.main()
