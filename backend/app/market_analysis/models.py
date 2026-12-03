"""Versioned, strategy-independent analysis contracts."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Mode = Literal["intraday", "swing", "positional"]


class PositionInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    instrument: Literal["equity", "future", "option"]
    side: Literal["long", "short"]
    units: int = Field(gt=0)
    entry_paisa: int = Field(gt=0)


class AnalysisInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    symbol: str = Field(pattern=r"^[A-Z]+:[A-Za-z0-9 .&_-]{1,64}$")
    mode: Mode = "intraday"
    as_of: datetime | None = None
    position: PositionInput | None = None

    @field_validator("as_of")
    @classmethod
    def aware_timestamp(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            raise ValueError("as_of must include a timezone")
        return value


class Summary(BaseModel):
    headline: str
    next_step: str
    evidence: list[str]


class ChartPoint(BaseModel):
    t: int
    open_paisa: int
    high_paisa: int
    low_paisa: int
    close_paisa: int
    volume: int | None
    state: Literal["closed", "forming", "finalized", "closed_provisional"]
    complete: bool
    ema_20_paisa: float | None
    ema_50_paisa: float | None


class AnalysisResult(BaseModel):
    """Public report schema exported in OpenAPI for future tool adapters."""

    model_config = ConfigDict(extra="forbid")
    analysis_id: int
    schema_version: Literal[1]
    engine_version: str
    configuration_key: str
    symbol: str
    kind: Literal["index", "equity"]
    derivatives_available: bool
    mode: Mode
    interval: Literal["5m", "D", "W"]
    as_of: datetime
    generated_at: datetime
    status: Literal["ok", "partial", "unavailable"]
    summary: Summary
    price: dict[str, Any]
    freshness: dict[str, Any]
    trend: dict[str, Any]
    chart: list[ChartPoint]
    limitations: list[str]
    position_input: PositionInput | None
    sections: dict[str, dict[str, str]]
    refresh_seconds: int
    sources: dict[str, str]
    multi_timeframe: dict[str, Any] = Field(default_factory=dict)
    structure: dict[str, Any] = Field(default_factory=dict)
    volume_context: dict[str, Any] = Field(default_factory=dict)
    strategy_signals: dict[str, Any] = Field(default_factory=dict)
