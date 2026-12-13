"""Real Kite positions/holdings: paisa-exact parsing, honest status, never fabricated."""

from __future__ import annotations

from datetime import datetime, timedelta

import httpx
import pytest

from app.broker.kite.client import KiteClient
from app.broker.kite.positions import live_holdings, live_positions
from app.broker.kite.session import KiteSession
from app.core.tradingdate import MARKET_TZ
from tests.conftest import SettingsFactory
from tests.fixtures.clock import FrozenClock
from tests.fixtures.kite_http import KITE_KEY, KITE_SECRET, FakeKiteHTTP, kite_error, kite_ok

NOW = datetime(2026, 11, 19, 10, 0, tzinfo=MARKET_TZ)

POSITION_ROW = {
    "tradingsymbol": "RELIANCE",
    "exchange": "NSE",
    "instrument_token": 738561,
    "product": "CNC",
    "quantity": 10,
    "overnight_quantity": 10,
    "multiplier": 1,
    "average_price": 2500.5,
    "close_price": 2510.0,
    "last_price": 2515.25,
    "value": -25005.0,
    "pnl": 147.5,
    "m2m": 147.5,
    "unrealised": 147.5,
    "realised": 0,
    "buy_quantity": 10,
    "buy_price": 2500.5,
    "buy_value": 25005.0,
    "buy_m2m": 25005.0,
    "sell_quantity": 0,
    "sell_price": 0,
    "sell_value": 0,
    "sell_m2m": 0,
    "day_buy_quantity": 0,
    "day_sell_quantity": 0,
}

HOLDING_ROW = {
    "tradingsymbol": "INFY",
    "exchange": "NSE",
    "instrument_token": 408065,
    "isin": "INE009A01021",
    "product": "CNC",
    "price": 0,
    "quantity": 5,
    "t1_quantity": 0,
    "realised_quantity": 5,
    "collateral_quantity": 0,
    "collateral_type": "",
    "average_price": 1510.5,
    "last_price": 1512.5,
    "close_price": 1510.0,
    "pnl": 10.0,
    "day_change": 2.5,
    "day_change_percentage": 0.17,
}


class FakeSessions:
    def __init__(self, valid: bool = True) -> None:
        self.session: KiteSession | None = (
            KiteSession("AB1234", "acc_tok", NOW, NOW + timedelta(hours=20)) if valid else None
        )

    def current(self) -> KiteSession | None:
        return self.session

    async def invalidate(self, reason: str) -> None:
        self.session = None


def make_client(
    make_settings: SettingsFactory, fake: FakeKiteHTTP, *, logged_in: bool = True
) -> KiteClient:
    clock = FrozenClock(NOW)
    settings = make_settings(kite_api_key=KITE_KEY, kite_api_secret=KITE_SECRET)
    http = httpx.AsyncClient(transport=fake.transport())

    async def sleep(seconds: float) -> None:
        clock.advance(seconds)

    return KiteClient(http, settings, FakeSessions(valid=logged_in), clock, sleep)


async def test_positions_request_shape(make_settings: SettingsFactory) -> None:
    fake = FakeKiteHTTP()
    fake.on("GET", "/portfolio/positions", kite_ok({"net": [POSITION_ROW], "day": []}))
    client = make_client(make_settings, fake)
    data = await client.positions()
    assert data["net"][0]["tradingsymbol"] == "RELIANCE"
    assert data["day"] == []


async def test_holdings_request_shape(make_settings: SettingsFactory) -> None:
    fake = FakeKiteHTTP()
    fake.on("GET", "/portfolio/holdings", kite_ok([HOLDING_ROW]))
    client = make_client(make_settings, fake)
    data = await client.holdings()
    assert data[0]["tradingsymbol"] == "INFY"


async def test_live_positions_converts_exact_paisa_both_books(
    make_settings: SettingsFactory,
) -> None:
    fake = FakeKiteHTTP()
    fake.on("GET", "/portfolio/positions", kite_ok({"net": [POSITION_ROW], "day": [POSITION_ROW]}))
    client = make_client(make_settings, fake)
    result = await live_positions(client)
    assert result["status"] == "ok"
    for book in ("net", "day"):
        row = result[book][0]
        assert row["average_price_paisa"] == 250050
        assert row["last_price_paisa"] == 251525
        assert row["pnl_paisa"] == 14750
        assert row["value_paisa"] == -2500500  # a short/negative value stays exact
        assert row["quantity"] == 10
        assert "unparseable" not in result


async def test_live_holdings_converts_exact_paisa_and_keeps_percentage_as_float(
    make_settings: SettingsFactory,
) -> None:
    fake = FakeKiteHTTP()
    fake.on("GET", "/portfolio/holdings", kite_ok([HOLDING_ROW]))
    client = make_client(make_settings, fake)
    result = await live_holdings(client)
    assert result["status"] == "ok"
    row = result["holdings"][0]
    assert row["average_price_paisa"] == 151050
    assert row["pnl_paisa"] == 1000
    assert row["day_change_percentage"] == pytest.approx(0.17)
    assert isinstance(row["day_change_percentage"], float)


async def test_live_positions_no_client_is_not_configured() -> None:
    assert (await live_positions(None))["status"] == "not_configured"
    assert (await live_holdings(None))["status"] == "not_configured"


async def test_live_positions_expired_session_is_not_logged_in(
    make_settings: SettingsFactory,
) -> None:
    fake = FakeKiteHTTP()
    client = make_client(make_settings, fake, logged_in=False)
    result = await live_positions(client)
    assert result == {"status": "not_logged_in", "net": [], "day": []}
    assert fake.requests == []  # never even attempted without a session


async def test_live_positions_kite_error_is_unavailable_not_fabricated(
    make_settings: SettingsFactory,
) -> None:
    fake = FakeKiteHTTP()
    fake.on("GET", "/portfolio/positions", kite_error(500, "GeneralException"))
    client = make_client(make_settings, fake)
    result = await live_positions(client)
    assert result == {"status": "unavailable", "net": [], "day": []}


async def test_unparseable_row_is_excluded_not_rounded(make_settings: SettingsFactory) -> None:
    """A sub-paisa amount is an error (law 9), never silently rounded; the row is excluded
    and flagged, and every other row still shows."""
    bad = {**POSITION_ROW, "pnl": 147.503}
    fake = FakeKiteHTTP()
    fake.on("GET", "/portfolio/positions", kite_ok({"net": [POSITION_ROW, bad], "day": []}))
    client = make_client(make_settings, fake)
    result = await live_positions(client)
    assert result["status"] == "ok"
    assert len(result["net"]) == 1
    assert result["net"][0]["pnl_paisa"] == 14750
    assert len(result["unparseable"]) == 1
    bad_row = result["unparseable"][0]
    assert bad_row["tradingsymbol"] == "RELIANCE"
    assert bad_row["book"] == "net"
    assert "sub-paisa precision not representable" in bad_row["reason"]


async def test_float_noise_past_the_second_decimal_is_rounded_not_excluded(
    make_settings: SettingsFactory,
) -> None:
    """Kite itself serializes some prices with IEEE-754 noise past the 2nd decimal
    (seen live: 'average_price': 1261.7000000000003). That is noise, not a genuine
    sub-paisa amount, so it resolves to the clean paisa value instead of being excluded —
    unlike a real ambiguous amount (test_unparseable_row_is_excluded_not_rounded)."""
    noisy = {**POSITION_ROW, "average_price": 1261.7000000000003}
    fake = FakeKiteHTTP()
    fake.on("GET", "/portfolio/positions", kite_ok({"net": [noisy], "day": []}))
    client = make_client(make_settings, fake)
    result = await live_positions(client)
    assert result["status"] == "ok"
    assert "unparseable" not in result
    assert result["net"][0]["average_price_paisa"] == 126170
