import pytest
from fastapi import HTTPException

from app.api import market
from app.services.angelone_service import AngelOneRateLimitError


@pytest.mark.parametrize(
    ("route", "service_method", "kwargs"),
    [
        (
            market.get_ltp,
            "ltp",
            {
                "exchange": "BSE",
                "trading_symbol": "SENSEX",
                "symbol_token": "1",
            },
        ),
        (
            market.get_candles,
            "candles",
            {
                "exchange": "BSE",
                "symbol_token": "1",
                "interval": "FIVE_MINUTE",
                "fromdate": "2026-10-15 09:15",
                "todate": "2026-10-15 09:30",
            },
        ),
    ],
)
def test_rate_limit_maps_to_429(monkeypatch, route, service_method, kwargs):
    monkeypatch.setattr(
        market._service,
        "_authenticated",
        True,
    )
    monkeypatch.setattr(
        market._service,
        service_method,
        lambda *args, **kw: (_ for _ in ()).throw(
            AngelOneRateLimitError("exceeding access rate")
        ),
    )

    with pytest.raises(HTTPException) as exc_info:
        route(**kwargs)

    assert exc_info.value.status_code == 429


@pytest.mark.parametrize(
    ("route", "service_method", "kwargs"),
    [
        (
            market.get_ltp,
            "ltp",
            {
                "exchange": "BSE",
                "trading_symbol": "SENSEX",
                "symbol_token": "1",
            },
        ),
        (
            market.get_candles,
            "candles",
            {
                "exchange": "BSE",
                "symbol_token": "1",
                "interval": "FIVE_MINUTE",
                "fromdate": "2026-10-15 09:15",
                "todate": "2026-10-15 09:30",
            },
        ),
    ],
)
def test_generic_failure_maps_to_502(monkeypatch, route, service_method, kwargs):
    monkeypatch.setattr(
        market._service,
        "_authenticated",
        True,
    )
    monkeypatch.setattr(
        market._service,
        service_method,
        lambda *args, **kw: (_ for _ in ()).throw(
            RuntimeError("Broker failure")
        ),
    )

    with pytest.raises(HTTPException) as exc_info:
        route(**kwargs)

    assert exc_info.value.status_code == 502
    assert exc_info.value.detail == "Broker failure"