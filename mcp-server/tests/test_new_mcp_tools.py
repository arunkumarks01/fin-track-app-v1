"""New MCP tools added for event studies, Telegram notification management, the trading
journal, and the broker-positions risk_summary passthrough — closing the UI/MCP parity gap
left by the parallel workflow build-out.
"""

import unittest
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock

import fintrack_mcp.server as server
from fintrack_mcp.server import (
    get_broker_positions,
    get_event_study_catalog,
    get_journal_missed_opportunities,
    get_notification_history,
    get_notification_settings,
    get_trading_journal,
    run_event_study,
)


class FakeResponse:
    def __init__(self, payload: dict) -> None:
        self._payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return self._payload


def _patched_client(get_by_path: dict[str, dict]):
    async def fake_get(path: str, params: dict | None = None) -> FakeResponse:
        if path not in get_by_path:
            raise AssertionError(f"unexpected path {path}")
        return FakeResponse(get_by_path[path])

    http = AsyncMock()
    http.get.side_effect = fake_get

    @asynccontextmanager
    async def client():
        yield http

    return client


class NewToolTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self._original_client = server._client

    async def asyncTearDown(self) -> None:
        server._client = self._original_client

    async def test_broker_positions_passes_through_risk_summary(self) -> None:
        server._client = _patched_client(
            {
                "/api/kite/positions": {
                    "status": "ok",
                    "net": [{"tradingsymbol": "RELIANCE", "exchange": "NSE"}],
                    "day": [],
                    "generated_at": "2026-12-12T10:00:00+05:30",
                    "risk_summary": {"state": "normal", "overnight_exposure_bps": 1200},
                },
                "/api/kite/holdings": {"status": "ok", "holdings": []},
            }
        )
        result = await get_broker_positions()
        self.assertEqual(result["data"]["risk_summary"]["state"], "normal")

    async def test_event_study_catalog_passes_through(self) -> None:
        server._client = _patched_client(
            {"/api/backtest/event-studies": {"studies": [{"name": "rsi_extension"}]}}
        )
        result = await get_event_study_catalog()
        self.assertEqual(result["data"]["studies"][0]["name"], "rsi_extension")

    async def test_run_event_study_rejects_unknown_study_without_a_network_call(self) -> None:
        server._client = _patched_client({})
        result = await run_event_study(
            study="not_a_study", symbol="NSE:RELIANCE", start_day="2026-01-01", end_day="2026-02-01"
        )
        self.assertIsNone(result["data"])
        self.assertIn("Unknown study", result["warnings"][0])

    async def test_run_event_study_routes_to_the_right_path(self) -> None:
        server._client = _patched_client(
            {
                "/api/backtest/event-studies/rsi-extension": {
                    "sample_size": 12,
                    "limitations": ["Small sample"],
                }
            }
        )
        result = await run_event_study(
            study="rsi_extension",
            symbol="NSE:RELIANCE",
            start_day="2026-01-01",
            end_day="2026-02-01",
        )
        self.assertEqual(result["data"]["sample_size"], 12)
        self.assertEqual(result["warnings"], ["Small sample"])

    async def test_notification_settings_assembles_all_three_calls(self) -> None:
        server._client = _patched_client(
            {
                "/api/notifications/status": {"telegram_configured": True},
                "/api/notifications/preferences": {"categories": []},
                "/api/notifications/quiet-hours": {"start": "22:00", "end": "07:00"},
            }
        )
        result = await get_notification_settings()
        self.assertTrue(result["data"]["status"]["telegram_configured"])
        self.assertEqual(result["data"]["quiet_hours"]["start"], "22:00")

    async def test_notification_history_passes_through(self) -> None:
        server._client = _patched_client(
            {"/api/notifications/deliveries": {"deliveries": [{"category": "btst", "status": "sent"}]}}
        )
        result = await get_notification_history(limit=10)
        self.assertEqual(result["data"]["deliveries"][0]["status"], "sent")

    async def test_trading_journal_passes_through(self) -> None:
        server._client = _patched_client(
            {"/api/paper/accounts/2/journal": {"entries": [{"symbol": "NSE:RELIANCE"}]}}
        )
        result = await get_trading_journal(account_id=2)
        self.assertEqual(result["data"]["entries"][0]["symbol"], "NSE:RELIANCE")

    async def test_missed_opportunities_passes_through(self) -> None:
        server._client = _patched_client(
            {
                "/api/paper/accounts/2/journal-missed-opportunities": {
                    "entries": [{"symbol": "NSE:INFY"}]
                }
            }
        )
        result = await get_journal_missed_opportunities(account_id=2)
        self.assertEqual(result["data"]["entries"][0]["symbol"], "NSE:INFY")


if __name__ == "__main__":
    unittest.main()
