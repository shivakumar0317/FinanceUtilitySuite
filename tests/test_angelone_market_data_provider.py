"""Regression tests for the Angel One market-data provider."""

from datetime import datetime

import pandas as pd
import pytest

from core.services.trading.angelone_market_data_provider import (
    AngelOneMarketDataProvider,
)
from core.services.trading.instrument_models import (
    Exchange,
    Instrument,
    InstrumentType,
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
    client = FakeGatewayClient(
        error=MarketDataGatewayRateLimitError("rate limit")
    )
    provider = AngelOneMarketDataProvider(client=client)

    with pytest.raises(MarketDataRateLimitError, match="rate limit"):
        provider.get_history(make_request())


def test_get_history_translates_gateway_errors():
    client = FakeGatewayClient(
        error=MarketDataGatewayError("gateway unavailable")
    )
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