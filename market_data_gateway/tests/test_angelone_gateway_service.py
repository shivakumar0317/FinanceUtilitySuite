from unittest.mock import patch

import pytest

from app.services.angelone_service import (
    AngelOneRateLimitError,
    AngelOneService,
)


@pytest.fixture
def service():
    with patch("app.services.angelone_service.SmartConnect"):
        instance = AngelOneService()
        instance._authenticated = True
        return instance


def test_ltp_returns_broker_data(service):
    expected = {"ltp": 75000.0}
    service._client.ltpData.return_value = {
        "status": True,
        "data": expected,
    }

    result = service.ltp("BSE", "SENSEX", "1")

    assert result == expected
    service._client.ltpData.assert_called_once_with(
        "BSE", "SENSEX", "1"
    )


def test_ltp_rejects_unsuccessful_broker_response(service):
    service._client.ltpData.return_value = {
        "status": False,
        "message": "Request failed",
    }

    with pytest.raises(RuntimeError, match="Request failed"):
        service.ltp("BSE", "SENSEX", "1")


def test_candles_returns_broker_data(service):
    expected = [["2026-10-15T09:15:00+05:30", 100, 105, 99, 103, 500]]
    service._client.getCandleData.return_value = {
        "status": True,
        "data": expected,
    }

    result = service.candles({"interval": "FIVE_MINUTE"})

    assert result == expected
    service._client.getCandleData.assert_called_once_with(
        {"interval": "FIVE_MINUTE"}
    )


def test_candles_rejects_unsuccessful_broker_response(service):
    service._client.getCandleData.return_value = {
        "status": False,
        "message": "Access denied because of exceeding access rate",
    }

    with pytest.raises(RuntimeError, match="exceeding access rate"):
        service.candles({"interval": "FIVE_MINUTE"})


def test_service_rejects_unauthenticated_ltp_request(service):
    service._authenticated = False

    with pytest.raises(RuntimeError, match="not authenticated"):
        service.ltp("BSE", "SENSEX", "1")

    service._client.ltpData.assert_not_called()

def test_candles_classifies_explicit_rate_limit(service):
    service._client.getCandleData.return_value = {
        "status": False,
        "message": "Access denied because of exceeding access rate",
    }

    with pytest.raises(AngelOneRateLimitError, match="exceeding access rate"):
        service.candles({"interval": "FIVE_MINUTE"})


def test_candles_preserves_ordinary_broker_failure(service):
    service._client.getCandleData.return_value = {
        "status": False,
        "message": "Invalid candle parameters",
    }

    with pytest.raises(RuntimeError, match="Invalid candle parameters") as exc_info:
        service.candles({"interval": "FIVE_MINUTE"})

    assert not isinstance(exc_info.value, AngelOneRateLimitError)