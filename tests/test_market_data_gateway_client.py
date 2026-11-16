from unittest.mock import Mock, patch

import pytest
import requests

from backend.services.market_data_gateway import (
    MarketDataGatewayClient,
    MarketDataGatewayError,
    MarketDataGatewayRateLimitError,
)


@pytest.fixture
def client():
    return MarketDataGatewayClient(
        base_url="http://127.0.0.1:8002",
        api_key="test-key",
        timeout=2.0,
    )


def test_request_sends_gateway_key(client):
    response = Mock()
    response.ok = True
    response.json.return_value = {"status": "ok"}

    with patch(
        "backend.services.market_data_gateway.requests.request",
        return_value=response,
    ) as request_mock:
        result = client._request("GET", "/health")

    assert result == {"status": "ok"}
    assert request_mock.call_args.kwargs["headers"] == {
        "X-Gateway-Key": "test-key"
    }
    assert request_mock.call_args.kwargs["timeout"] == 2.0


def test_request_classifies_rate_limit(client):
    response = Mock()
    response.ok = False
    response.status_code = 502
    response.text = "Access denied because of exceeding access rate"

    with patch(
        "backend.services.market_data_gateway.requests.request",
        return_value=response,
    ):
        with pytest.raises(MarketDataGatewayRateLimitError):
            client._request("GET", "/market/candles")


def test_request_rejects_other_http_errors(client):
    response = Mock()
    response.ok = False
    response.status_code = 503
    response.text = "Service unavailable"

    with patch(
        "backend.services.market_data_gateway.requests.request",
        return_value=response,
    ):
        with pytest.raises(
            MarketDataGatewayError,
            match="HTTP 503",
        ):
            client._request("GET", "/market/candles")


def test_request_translates_connection_errors(client):
    with patch(
        "backend.services.market_data_gateway.requests.request",
        side_effect=requests.ConnectionError("connection refused"),
    ):
        with pytest.raises(
            MarketDataGatewayError,
            match="connection failed",
        ):
            client._request("GET", "/market/candles")


def test_request_rejects_invalid_json(client):
    response = Mock()
    response.ok = True
    response.json.side_effect = ValueError("invalid JSON")

    with patch(
        "backend.services.market_data_gateway.requests.request",
        return_value=response,
    ):
        with pytest.raises(
            MarketDataGatewayError,
            match="invalid JSON",
        ):
            client._request("GET", "/market/candles")


@pytest.mark.parametrize("payload", [[], "unexpected", None])
def test_request_rejects_non_dictionary_json(client, payload):
    response = Mock()
    response.ok = True
    response.json.return_value = payload

    with patch(
        "backend.services.market_data_gateway.requests.request",
        return_value=response,
    ):
        with pytest.raises(
            MarketDataGatewayError,
            match="unexpected response format",
        ):
            client._request("GET", "/market/candles")