"""Broker positions must stay separate from the paper simulation and never hide a bad status."""

import unittest
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock

from fintrack_mcp.server import get_broker_positions


class FakeResponse:
    def __init__(self, payload: dict) -> None:
        self._payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return self._payload


class BrokerPositionsTests(unittest.IsolatedAsyncioTestCase):
    async def test_merges_positions_and_holdings_when_ok(self) -> None:
        positions_payload = {
            "status": "ok",
            "net": [{"tradingsymbol": "RELIANCE", "exchange": "NSE"}],
            "day": [],
            "generated_at": "2026-12-11T10:00:00+05:30",
        }
        holdings_payload = {"status": "ok", "holdings": [{"tradingsymbol": "INFY", "exchange": "NSE"}]}

        async def fake_get(path: str) -> FakeResponse:
            if path == "/api/kite/positions":
                return FakeResponse(positions_payload)
            if path == "/api/kite/holdings":
                return FakeResponse(holdings_payload)
            raise AssertionError(f"unexpected path {path}")

        http = AsyncMock()
        http.get.side_effect = fake_get

        @asynccontextmanager
        async def client():
            yield http

        import fintrack_mcp.server as server

        original = server._client
        server._client = client
        try:
            result = await get_broker_positions()
        finally:
            server._client = original

        self.assertEqual(result["data"]["status"], "ok")
        self.assertEqual(result["data"]["net_positions"][0]["tradingsymbol"], "RELIANCE")
        self.assertEqual(result["data"]["holdings"][0]["tradingsymbol"], "INFY")
        self.assertFalse(any("status" in w.lower() for w in result["warnings"]))

    async def test_not_logged_in_status_is_warned_not_hidden(self) -> None:
        positions_payload = {
            "status": "not_logged_in",
            "net": [],
            "day": [],
            "generated_at": "2026-12-11T10:00:00+05:30",
        }
        holdings_payload = {"status": "not_logged_in", "holdings": []}

        async def fake_get(path: str) -> FakeResponse:
            if path == "/api/kite/positions":
                return FakeResponse(positions_payload)
            return FakeResponse(holdings_payload)

        http = AsyncMock()
        http.get.side_effect = fake_get

        @asynccontextmanager
        async def client():
            yield http

        import fintrack_mcp.server as server

        original = server._client
        server._client = client
        try:
            result = await get_broker_positions()
        finally:
            server._client = original

        self.assertEqual(result["data"]["status"], "not_logged_in")
        self.assertTrue(any("not_logged_in" in w for w in result["warnings"]))

    async def test_filters_to_requested_symbol(self) -> None:
        positions_payload = {
            "status": "ok",
            "net": [
                {"tradingsymbol": "RELIANCE", "exchange": "NSE"},
                {"tradingsymbol": "INFY", "exchange": "NSE"},
            ],
            "day": [],
            "generated_at": "2026-12-11T10:00:00+05:30",
        }
        holdings_payload = {"status": "ok", "holdings": []}

        async def fake_get(path: str) -> FakeResponse:
            if path == "/api/kite/positions":
                return FakeResponse(positions_payload)
            return FakeResponse(holdings_payload)

        http = AsyncMock()
        http.get.side_effect = fake_get

        @asynccontextmanager
        async def client():
            yield http

        import fintrack_mcp.server as server

        original = server._client
        server._client = client
        try:
            result = await get_broker_positions(symbol="NSE:RELIANCE")
        finally:
            server._client = original

        self.assertEqual(len(result["data"]["net_positions"]), 1)
        self.assertEqual(result["data"]["net_positions"][0]["tradingsymbol"], "RELIANCE")


if __name__ == "__main__":
    unittest.main()
