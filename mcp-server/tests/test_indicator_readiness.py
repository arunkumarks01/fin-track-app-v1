"""Critical candle readiness must not be confused with optional indicators."""
import unittest
from unittest.mock import patch

from fintrack_mcp.server import _indicator_readiness


class IndicatorReadinessTests(unittest.TestCase):
    def test_stale_candles_withhold_technical_assessment(self):
        result = _indicator_readiness({"status": "stale_source", "freshness": {"stale": True}}, "5m", {})
        self.assertEqual(result["technical_assessment"], "withheld")
        self.assertEqual(result["supplementary_missing"], ["vwap", "opening_range"])
        self.assertEqual(result["live_trade_assessment"], "unverified")

    def test_missing_supplementary_fields_do_not_block_current_indicators(self):
        with patch("fintrack_mcp.server._market_status", return_value="closed"):
            result = _indicator_readiness({"status": "ok", "freshness": {"stale": False}}, "5m", {})
        self.assertEqual(result["technical_assessment"], "available")
        self.assertIn("vwap", result["supplementary_missing"])

    def test_open_session_date_alone_cannot_verify_intraday_freshness(self):
        with patch("fintrack_mcp.server._market_status", return_value="open"):
            result = _indicator_readiness({"status": "ok", "freshness": {"stale": False}}, "5m", {})
        self.assertEqual(result["technical_assessment"], "unverified")

    def test_unknown_freshness_is_not_reported_as_ready(self):
        result = _indicator_readiness({"status": "ok"}, "D", {})
        self.assertEqual(result["technical_assessment"], "unverified")

    def test_warming_up_withholds_assessment(self):
        result = _indicator_readiness({"status": "warming_up", "freshness": {"stale": False}}, "D", {})
        self.assertEqual(result["technical_assessment"], "withheld")


if __name__ == "__main__":
    unittest.main()
