import pytest
from pydantic import ValidationError

from backend.schemas.trading_schema import TradingScanRequest


def make_instrument() -> dict:
    return {
        "symbol": "RELIANCE",
        "instrument_type": "EQUITY",
        "exchange": "NSE",
    }


def test_trading_scan_defaults_to_five_minute_interval():
    request = TradingScanRequest(
        instruments=[make_instrument()]
    )

    assert request.interval == "5m"


@pytest.mark.parametrize(
    "interval",
    ["1m", "3m", "10m", "15m", "30m", "1h", "1d"],
)
def test_trading_scan_rejects_unverified_intervals(interval):
    with pytest.raises(ValidationError):
        TradingScanRequest(
            instruments=[make_instrument()],
            interval=interval,
        )
