import pytest
from fastapi import HTTPException

from app.api import sensex
from app.services.angelone_service import AngelOneRateLimitError


def test_sensex_uses_correct_bse_index_token(monkeypatch):
    monkeypatch.setattr(sensex._service, "_authenticated", True)

    captured = {}

    def mock_market_data(mode, exchange_tokens):
        captured["mode"] = mode
        captured["exchange_tokens"] = exchange_tokens
        return {"fetched": True}

    monkeypatch.setattr(
        sensex._service,
        "market_data",
        mock_market_data,
    )

    result = sensex.get_sensex()

    assert captured["mode"] == "LTP"
    assert captured["exchange_tokens"] == {"BSE": ["99919000"]}
    assert result == {"status": "ok", "data": {"fetched": True}}


def test_sensex_rate_limit_maps_to_429(monkeypatch):
    monkeypatch.setattr(sensex._service, "_authenticated", True)

    def mock_market_data(*args, **kwargs):
        raise AngelOneRateLimitError("exceeding access rate")

    monkeypatch.setattr(
        sensex._service,
        "market_data",
        mock_market_data,
    )

    with pytest.raises(HTTPException) as exc_info:
        sensex.get_sensex()

    assert exc_info.value.status_code == 429


def test_sensex_generic_failure_maps_to_502(monkeypatch):
    monkeypatch.setattr(sensex._service, "_authenticated", True)

    def mock_market_data(*args, **kwargs):
        raise RuntimeError("Broker failure")

    monkeypatch.setattr(
        sensex._service,
        "market_data",
        mock_market_data,
    )

    with pytest.raises(HTTPException) as exc_info:
        sensex.get_sensex()

    assert exc_info.value.status_code == 502
