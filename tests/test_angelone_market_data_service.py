
from unittest.mock import MagicMock, patch

import pytest

from core.services.options.angelone_market_data import (
    AngelOneMarketDataService,
)


@pytest.fixture
def service():
    with (
        patch.dict(
            "os.environ",
            {
                "ANGELONE_API_KEY": "test-api-key",
                "ANGELONE_CLIENT_CODE": "test-client",
                "ANGELONE_PASSWORD": "test-password",
                "ANGELONE_TOTP_SECRET": "JBSWY3DPEHPK3PXP",
            },
            clear=False,
        ),
        patch(
            "core.services.options.angelone_market_data.SmartConnect"
        ) as smart_connect,
        patch(
            "core.services.options.angelone_market_data.load_dotenv"
        ),
    ):
        client = MagicMock()
        smart_connect.return_value = client

        instance = AngelOneMarketDataService()
        instance._api = client

        yield instance, client


def test_missing_environment_variables_are_reported():
    with (
        patch.dict("os.environ", {}, clear=True),
        patch(
            "core.services.options.angelone_market_data.load_dotenv"
        ),
    ):
        with pytest.raises(
            RuntimeError,
            match="Missing Angel One environment variables",
        ):
            AngelOneMarketDataService()


def test_login_succeeds_with_access_token(service):
    instance, client = service
    client.generateSession.return_value = {
        "status": True,
        "message": "SUCCESS",
        "data": {"jwtToken": "mock-token"},
    }
    client.access_token = "mock-token"

    result = instance.login()

    assert result.status is True
    assert instance.authenticated is True
    client.generateSession.assert_called_once()
    client.getfeedToken.assert_called_once()


def test_login_rejects_missing_access_token(service):
    instance, client = service
    client.generateSession.return_value = {
        "status": True,
        "message": "SUCCESS",
        "data": {},
    }
    client.access_token = None

    result = instance.login()

    assert result.status is False
    assert result.errorcode == "NO_ACCESS_TOKEN"
    assert instance.authenticated is False


def test_ltp_returns_market_data(service):
    instance, client = service
    instance._authenticated = True
    client.access_token = "mock-token"
    client.ltpData.return_value = {
        "status": True,
        "data": {
            "symbol": "SENSEX",
            "ltp": 74321.5,
        },
    }

    result = instance.ltp("BSE", "BSX", "1")

    assert result["ltp"] == 74321.5
    client.ltpData.assert_called_once_with("BSE", "BSX", "1")


def test_ltp_raises_for_api_error(service):
    instance, client = service
    instance._authenticated = True
    client.access_token = "mock-token"
    client.ltpData.return_value = {
        "status": False,
        "message": "Invalid symbol token",
    }

    with pytest.raises(RuntimeError, match="LTP request failed"):
        instance.ltp("BSE", "BSX", "1")


def test_market_data_returns_data(service):
    instance, client = service
    instance._authenticated = True
    client.access_token = "mock-token"
    client.getMarketData.return_value = {
        "status": True,
        "data": {"fetched": [{"symbolToken": "1", "ltp": 100.0}]},
    }

    result = instance.market_data("LTP", {"BSE": ["1"]})

    assert result["fetched"][0]["ltp"] == 100.0


def test_market_data_raises_on_api_error(service):
    instance, client = service
    instance._authenticated = True
    client.access_token = "mock-token"
    client.getMarketData.return_value = {
        "status": False,
        "message": "Market data unavailable",
    }

    with pytest.raises(RuntimeError, match="market-data request failed"):
        instance.market_data("LTP", {"BSE": ["1"]})


def test_candles_returns_data(service):
    instance, client = service
    instance._authenticated = True
    client.access_token = "mock-token"
    client.getCandleData.return_value = {
        "status": True,
        "data": [["2026-10-28T09:15:00+05:30", 100, 105, 99, 103, 500]],
    }

    result = instance.candles({"symboltoken": "1"})

    assert len(result) == 1
    client.getCandleData.assert_called_once()


def test_oi_data_returns_data(service):
    instance, client = service
    instance._authenticated = True
    client.access_token = "mock-token"
    client.getOIData.return_value = {
        "status": True,
        "data": [{"symbolToken": "1", "opnInterest": 500}],
    }

    result = instance.oi_data({"symboltoken": "1"})

    assert result[0]["opnInterest"] == 500


def test_search_scrip_returns_data(service):
    instance, client = service
    instance._authenticated = True
    client.access_token = "mock-token"
    client.searchScrip.return_value = {
        "status": True,
        "data": [{"symbol": "SENSEX", "symboltoken": "1"}],
    }

    result = instance.search_scrip("BSE", "SENSEX")

    assert result[0]["symbol"] == "SENSEX"
    client.searchScrip.assert_called_once_with("BSE", "SENSEX")


def test_candles_raises_on_api_error(service):
    instance, client = service
    instance._authenticated = True
    client.access_token = "mock-token"
    client.getCandleData.return_value = {
        "status": False,
        "message": "Candle data unavailable",
    }

    with pytest.raises(RuntimeError, match="candle request failed"):
        instance.candles({"symboltoken": "1"})


def test_oi_data_raises_on_api_error(service):
    instance, client = service
    instance._authenticated = True
    client.access_token = "mock-token"
    client.getOIData.return_value = {
        "status": False,
        "message": "OI data unavailable",
    }

    with pytest.raises(RuntimeError, match="OI request failed"):
        instance.oi_data({"symboltoken": "1"})


def test_search_scrip_raises_on_api_error(service):
    instance, client = service
    instance._authenticated = True
    client.access_token = "mock-token"
    client.searchScrip.return_value = {
        "status": False,
        "message": "Scrip search unavailable",
    }

    with pytest.raises(RuntimeError, match="scrip search failed"):
        instance.search_scrip("BSE", "SENSEX")


def test_expired_token_reauthenticates_and_retries(service):
    instance, client = service
    instance._authenticated = True
    client.access_token = "old-token"

    client.ltpData.side_effect = [
        {"status": False, "message": "Invalid Token"},
        {
            "status": True,
            "data": {"symbol": "BSX", "ltp": 74321.5},
        },
    ]

    from core.services.options.angelone_market_data import AngelOneSession

    with patch.object(
        instance,
        "login",
        return_value=AngelOneSession(True, "SUCCESS"),
    ) as login:
        result = instance.ltp("BSE", "BSX", "1")

    assert result["ltp"] == 74321.5
    assert client.ltpData.call_count == 2
    login.assert_called_once()


def test_failed_reauthentication_raises(service):
    instance, client = service
    instance._authenticated = True
    client.access_token = "old-token"
    client.ltpData.return_value = {
        "status": False,
        "message": "Invalid Token",
    }

    from core.services.options.angelone_market_data import AngelOneSession

    with patch.object(
        instance,
        "login",
        return_value=AngelOneSession(False, "Authentication failed"),
    ):
        with pytest.raises(
            RuntimeError,
            match="Angel One re-authentication failed",
        ):
            instance.ltp("BSE", "BSX", "1")
