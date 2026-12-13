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


@pytest.mark.parametrize("mode", ["swing", "intraday"])
async def test_matched_pipeline_candidates_are_saved_without_internal_objects(
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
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
    conn.fetch.side_effect = [[{"symbol": "NSE:AAA", "kind": "equity"}], []]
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

    result = await scan_universe(Pool(), build_settings(), now, mode)  # type: ignore[arg-type]

    assert result["inserted"] == 1
    conn.execute.assert_awaited_once()
    _, mode, stored_at, payload = conn.execute.call_args.args
    assert mode in ("swing", "intraday")
    assert stored_at == now
    saved = json.loads(payload)
    candidate = saved["matches"][0]
    assert candidate["score"] == score.to_dict()
    assert candidate["evaluations"] == [{"id": "year_breakout_long", "status": "matched"}]
    assert not any(key.startswith("_") for key in candidate)
    records = conn.executemany.call_args.args[1]
    assert [record[5] for record in records] == ["matched", "no_match"]
    assert json.loads(records[1][-1])["id"] == "rsi_bounce_long"


def test_lifecycle_does_not_invalidate_when_data_is_unavailable() -> None:
    from app.scoring.scans import signal_lifecycle

    assert signal_lifecycle("matched", None) == "confirmed"
    assert signal_lifecycle("no_match", "matched") == "invalidated"
    assert signal_lifecycle("unavailable", "matched") == "unavailable"
    assert signal_lifecycle("no_match", "no_match") == "not_matched"
    assert signal_lifecycle("developing", None) == "developing"
    assert signal_lifecycle("developing", "matched") == "weakening"
    assert signal_lifecycle("no_match", "developing") == "invalidated"


def test_developing_requires_explicit_sufficient_available_conditions() -> None:
    from app.scoring.rules import scan_status

    evidence = [{"result": result} for result in ("pass", "pass", "fail")]
    assert scan_status({"status": "no_match", "evidence": evidence}) == "developing"
    evidence[-1]["result"] = "unavailable"
    assert scan_status({"status": "unavailable", "evidence": evidence}) == "unavailable"
    assert scan_status({"status": "no_match", "evidence": evidence[:2]}) == "no_match"
