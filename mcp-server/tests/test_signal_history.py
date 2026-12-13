"""Scanner history must preserve the data returned by the shared backend."""
import unittest
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, patch

from fintrack_mcp.server import get_scanner_signal_history


class SignalHistoryTests(unittest.IsolatedAsyncioTestCase):
    async def test_passes_filters_and_retains_evidence(self):
        @asynccontextmanager
        async def client():
            yield object()

        payload = {"observations": [{"symbol": "NSE:AAA", "evaluation_status": "no_match"}]}
        fetch = AsyncMock(return_value=payload)
        with patch("fintrack_mcp.server._client", client), patch("fintrack_mcp.server._get", fetch):
            result = await get_scanner_signal_history("intraday", "nse:aaa", 20)
        self.assertEqual(result["data"], payload)
        self.assertEqual(fetch.await_args.kwargs, {"mode": "intraday", "symbol": "NSE:AAA", "limit": 20})

    async def test_rejects_unknown_horizon(self):
        result = await get_scanner_signal_history("weekly")
        self.assertIn("signals", result["missing_fields"])
