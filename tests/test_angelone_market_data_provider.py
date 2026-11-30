"""Regression tests for the Angel One market-data provider."""

from datetime import date, datetime

import math
import pandas as pd
import pytest

from core.services.trading.angelone_market_data_provider import (
    AngelOneMarketDataProvider,
)
from core.services.trading.instrument_models import (
    Exchange,
    Instrument,
    InstrumentType,
    OptionType,
)

from core.services.trading.market_data_provider import (
    MarketDataProviderError,
    MarketDataRateLimitError,
    MarketDataRequest,
)
from backend.services.market_data_gateway import (
    MarketDataGatewayError,
    MarketDataGatewayRateLimitError,
)


class FakeGatewayClient:
    """Fake gateway client for isolated provider tests."""

    def __init__(self, response=None, error=None):
        self.response = response or {"data": []}
        self.error = error
        self.received_params = None
        self.received_ltp_params = None

    def get_ltp(self, exchange, trading_symbol, symbol_token):
        self.received_ltp_params = {
            "exchange": exchange,
            "trading_symbol": trading_symbol,
            "symbol_token": symbol_token,
        }

        if self.error is not None:
            raise self.error

        return self.response

    def get_candles(self, params):
        self.received_params = params

        if self.error is not None:
            raise self.error

        return self.response


def make_request():
    instrument = Instrument(
        symbol="SENSEX",
        instrument_type=InstrumentType.INDEX,
        exchange=Exchange.BSE,
        symbol_token="99919000",
    )
    return MarketDataRequest(instrument=instrument)


def test_get_history_returns_normalized_ohlcv_result():
    client = FakeGatewayClient(
        response={
            "data": [
                ["2026-10-09T09:15:00+05:30", 82000, 82100, 81900, 82050, 1500],
                ["2026-10-09T09:16:00+05:30", 82050, 82200, 82000, 82150, 1800],
            ]
        }
    )
    provider = AngelOneMarketDataProvider(client=client)

    result = provider.get_history(make_request())

    assert result.instrument.symbol == "SENSEX"
    assert result.source == "ANGELONE"
    assert isinstance(result.retrieved_at, datetime)
    assert isinstance(result.data, pd.DataFrame)
    assert list(result.data.columns) == [
        "timestamp",
        "open",
        "high",
        "low",
        "close",
        "volume",
    ]
    assert result.rows == 2
    assert result.data.iloc[0]["close"] == 82050.0
    assert result.data.iloc[1]["volume"] == 1800.0
    assert client.received_params["exchange"] == "BSE"
    assert client.received_params["symboltoken"] == "99919000"


def test_get_history_returns_empty_dataframe_for_empty_response():
    provider = AngelOneMarketDataProvider(
        client=FakeGatewayClient(response={"data": []})
    )

    result = provider.get_history(make_request())

    assert result.empty
    assert result.rows == 0
    assert result.source == "ANGELONE"


def test_get_history_translates_gateway_rate_limit():
    client = FakeGatewayClient(error=MarketDataGatewayRateLimitError("rate limit"))
    provider = AngelOneMarketDataProvider(client=client)

    with pytest.raises(MarketDataRateLimitError, match="rate limit"):
        provider.get_history(make_request())


def test_get_history_translates_gateway_errors():
    client = FakeGatewayClient(error=MarketDataGatewayError("gateway unavailable"))
    provider = AngelOneMarketDataProvider(client=client)

    with pytest.raises(
        MarketDataProviderError,
        match="historical data request failed",
    ):
        provider.get_history(make_request())


def test_get_history_rejects_invalid_candle_values():
    provider = AngelOneMarketDataProvider(
        client=FakeGatewayClient(
            response={
                "data": [
                    ["2026-10-09T09:15:00+05:30", "invalid", 82100, 81900, 82050, 1500]
                ]
            }
        )
    )

    with pytest.raises(
        MarketDataProviderError,
        match="invalid candle data",
    ):
        provider.get_history(make_request())


def test_get_history_rejects_unsupported_interval():
    provider = AngelOneMarketDataProvider(
        client=FakeGatewayClient(response={"data": []})
    )
    request = make_request()
    request = MarketDataRequest(
        instrument=request.instrument,
        interval="2m",
    )

    with pytest.raises(MarketDataProviderError):
        provider.get_history(request)


@pytest.mark.parametrize(
    "candle",
    [
        # High is below the open.
        ["2026-10-09T09:15:00+05:30", 82000, 81900, 81800, 81950, 1500],
        # Low is above the open.
        ["2026-10-09T09:15:00+05:30", 82000, 82200, 82100, 82150, 1500],
        # Volume cannot be negative.
        ["2026-10-09T09:15:00+05:30", 82000, 82100, 81900, 82050, -1],
    ],
)
def test_get_history_rejects_inconsistent_ohlcv(candle):
    provider = AngelOneMarketDataProvider(
        client=FakeGatewayClient(response={"data": [candle]})
    )

    with pytest.raises(MarketDataProviderError):
        provider.get_history(make_request())


def test_get_history_rejects_future_timestamp():
    future_timestamp = (
        pd.Timestamp.now(tz="UTC") + pd.Timedelta(minutes=5)
    ).isoformat()

    provider = AngelOneMarketDataProvider(
        client=FakeGatewayClient(
            response={"data": [[future_timestamp, 82000, 82100, 81900, 82050, 1500]]}
        )
    )

    with pytest.raises(MarketDataProviderError):
        provider.get_history(make_request())


@pytest.mark.parametrize(
    "timestamps",
    [
        # Duplicate timestamps.
        [
            "2026-10-09T09:15:00+05:30",
            "2026-10-09T09:15:00+05:30",
        ],
        # Out-of-order timestamps.
        [
            "2026-10-09T09:16:00+05:30",
            "2026-10-09T09:15:00+05:30",
        ],
    ],
)
def test_get_history_rejects_duplicate_or_out_of_order_timestamps(
    timestamps,
):
    provider = AngelOneMarketDataProvider(
        client=FakeGatewayClient(
            response={
                "data": [
                    [timestamps[0], 82000, 82100, 81900, 82050, 1500],
                    [timestamps[1], 82050, 82200, 82000, 82150, 1800],
                ]
            }
        )
    )

    with pytest.raises(MarketDataProviderError):
        provider.get_history(make_request())


def test_get_history_forwards_five_minute_interval():
    client = FakeGatewayClient(response={"data": []})
    provider = AngelOneMarketDataProvider(client=client)

    request = MarketDataRequest(
        instrument=make_request().instrument,
        interval="5m",
    )

    provider.get_history(request)

    assert client.received_params["interval"] == "FIVE_MINUTE"


@pytest.mark.parametrize(
    "value",
    [
        0,
        -1,
        float("nan"),
        float("inf"),
        float("-inf"),
        "invalid",
        None,
    ],
)
def test_extract_price_rejects_invalid_values(value):
    assert AngelOneMarketDataProvider._extract_price({"ltp": value}) is None


@pytest.mark.parametrize(
    ("response", "expected"),
    [
        ({"ltp": 123.45}, 123.45),
        ({"data": {"ltp": "456.78"}}, 456.78),
        ({"ltp": 0, "data": {"ltp": 123.45}}, 123.45),
        ({"ltp": float("nan"), "data": {"ltp": 123.45}}, 123.45),
    ],
)
def test_extract_price_returns_first_valid_positive_price(response, expected):
    result = AngelOneMarketDataProvider._extract_price(response)

    assert result == expected
    assert math.isfinite(result)
    assert result > 0


def test_get_option_data_uses_provider_interface_and_fails_closed():
    provider = AngelOneMarketDataProvider(client=FakeGatewayClient())
    instrument = Instrument(
        symbol="SENSEX_OPTION",
        instrument_type=InstrumentType.INDEX_OPTION,
        exchange=Exchange.BSE,
        symbol_token="12345",
        expiry=date(2026, 10, 22),
        strike=82000,
        option_type=OptionType.CE,
    )

    with pytest.raises(
        MarketDataProviderError,
        match="option data is not yet supported",
    ):
        provider.get_option_data(
            instrument,
            underlying_price=82000.0,
        )


def test_get_option_data_rejects_non_option_instrument():
    provider = AngelOneMarketDataProvider(client=FakeGatewayClient())
    instrument = make_request().instrument

    with pytest.raises(
        MarketDataProviderError,
        match="non-option instrument",
    ):
        provider.get_option_data(
            instrument,
            underlying_price=82000.0,
        )


def test_get_latest_price_returns_sensex_ltp():
    client = FakeGatewayClient(
        response={
            "status": "ok",
            "data": {"ltp": 83943.55},
        }
    )
    provider = AngelOneMarketDataProvider(client=client)

    price = provider.get_latest_price(make_request().instrument)

    assert price == 83943.55
    assert client.received_ltp_params == {
        "exchange": "BSE",
        "trading_symbol": "SENSEX",
        "symbol_token": "99919000",
    }


def test_get_latest_price_returns_none_on_gateway_error():
    client = FakeGatewayClient(error=MarketDataGatewayError("gateway unavailable"))
    provider = AngelOneMarketDataProvider(client=client)

    price = provider.get_latest_price(make_request().instrument)

    assert price is None


def test_get_latest_price_returns_none_for_invalid_response():
    client = FakeGatewayClient(
        response={
            "status": "ok",
            "data": {"ltp": 0},
        }
    )
    provider = AngelOneMarketDataProvider(client=client)

    price = provider.get_latest_price(make_request().instrument)

    assert price is None
