from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any
from unittest.mock import AsyncMock

import pytest

from app.core.tradingdate import MARKET_TZ
from app.scoring.pipeline import PipelineScore, PipelineStage
from app.scoring.regime import RegimeContext
from app.scoring.scans import scan_universe
from tests.conftest import build_settings


@pytest.mark.asyncio
async def test_intraday_scan_waits_for_finalized_bars() -> None:
    settings = build_settings()
    result = await scan_universe(
        None, settings, datetime(2026, 11, 23, 15, 59, tzinfo=MARKET_TZ), "intraday"
    )
    assert result == {
        "skipped": "Awaiting finalized intraday bars",
        "stopped_reason": "Awaiting finalized intraday bars",
    }


async def test_matched_pipeline_candidates_are_saved_without_internal_objects(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A real PipelineScore in a matched report must not prevent saving the scan."""
    now = datetime(2026, 12, 3, 9, 20, tzinfo=MARKET_TZ)
    score = PipelineScore(
        total=55,
        max_total=100,
        blocked=False,
        block_reasons=(),
        regime_label="neutral",
        setup_type="BREAKOUT",
        stages=(PipelineStage("TA", "Technical", 20, 25, False, None, "Uptrend"),),
    )
    regime = RegimeContext("neutral", 0, None, "normal", None, None, "Neutral market")
    conn = AsyncMock()
    conn.fetch.return_value = [{"symbol": "NSE:AAA", "kind": "equity"}]
    conn.fetchval.return_value = None

    @asynccontextmanager
    async def context(**kwargs: Any) -> AsyncIterator[Any]:
        yield conn

    conn.transaction = context

    class Pool:
        acquire = staticmethod(context)

    monkeypatch.setattr("app.scoring.scans.compute_regime", AsyncMock(return_value=regime))
    monkeypatch.setattr(
        "app.scoring.scans.candidate_report",
        AsyncMock(
            return_value={
                "symbol": "NSE:AAA",
                "latest_bar": int(now.timestamp()),
                "data_status": "ok",
                "evaluations": [
                    {"id": "year_breakout_long", "status": "matched"},
                    {"id": "rsi_bounce_long", "status": "no_match"},
                ],
                "score": score.to_dict(),
                "_pipeline_score": score,
                "_ctx": {"close_paisa": 10000},
                "_prev_ctx": {},
            }
        ),
    )

    result = await scan_universe(Pool(), build_settings(), now, "swing")

    assert result["inserted"] == 1
    conn.execute.assert_awaited_once()
    _, mode, stored_at, payload = conn.execute.call_args.args
    assert mode == "swing"
    assert stored_at == now
    saved = json.loads(payload)
    candidate = saved["matches"][0]
    assert candidate["score"] == score.to_dict()
    assert candidate["evaluations"] == [{"id": "year_breakout_long", "status": "matched"}]
    assert not any(key.startswith("_") for key in candidate)
