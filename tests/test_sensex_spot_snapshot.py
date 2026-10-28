
from datetime import datetime, timezone

import pytest

from core.services.options.sensex_spot_snapshot import SensexSpotSnapshot


SNAPSHOT_TIME = datetime(
    2026, 10, 26, 10, 0, 0, tzinfo=timezone.utc
)


def make_response(ltp):
    return {
        "fetched": [
            {
                "symbolToken": "1",
                "exchange": "BSE",
                "tradingSymbol": "BSX",
                "ltp": ltp,
            }
        ]
    }


def build_snapshot(ltp):
    return SensexSpotSnapshot.from_market_data(
        response=make_response(ltp),
        snapshot_time=SNAPSHOT_TIME,
    )


@pytest.mark.parametrize("ltp", [0, -1, float("nan"), float("inf"), -float("inf")])
def test_rejects_non_positive_or_non_finite_ltp(ltp):
    with pytest.raises(ValueError, match="LTP"):
        build_snapshot(ltp)


@pytest.mark.parametrize("ltp", [None, "invalid", ""])
def test_rejects_missing_or_non_numeric_ltp(ltp):
    with pytest.raises(ValueError, match="LTP"):
        build_snapshot(ltp)


def test_builds_snapshot_from_valid_ltp():
    snapshot = build_snapshot("74321.5")

    assert snapshot.spot == 74321.5
    assert snapshot.exchange == "BSE"
    assert snapshot.trading_symbol == "BSX"
    assert snapshot.symbol_token == "1"
    assert snapshot.snapshot_time == SNAPSHOT_TIME


def test_rejects_response_without_fetched_data():
    with pytest.raises(ValueError, match="no fetched market data"):
        SensexSpotSnapshot.from_market_data(
            response={"fetched": []},
            snapshot_time=SNAPSHOT_TIME,
        )


def test_rejects_response_without_matching_token():
    with pytest.raises(ValueError, match="token"):
        SensexSpotSnapshot.from_market_data(
            response=make_response(74321.5),
            snapshot_time=SNAPSHOT_TIME,
            symbol_token="999",
        )

def test_rejects_timezone_naive_snapshot_time():
    with pytest.raises(ValueError, match="timezone-aware"):
        SensexSpotSnapshot(
            snapshot_time=datetime(2026, 10, 26, 10, 0, 0),
            exchange="BSE",
            trading_symbol="BSX",
            symbol_token="1",
            spot=74321.5,
        )


@pytest.mark.parametrize(
    "spot",
    [0, -1, float("nan"), float("inf"), -float("inf"), "invalid"],
)
def test_rejects_invalid_spot_during_direct_construction(spot):
    with pytest.raises(ValueError):
        SensexSpotSnapshot(
            snapshot_time=SNAPSHOT_TIME,
            exchange="BSE",
            trading_symbol="BSX",
            symbol_token="1",
            spot=spot,
        )


def test_accepts_timezone_aware_direct_construction():
    snapshot = SensexSpotSnapshot(
        snapshot_time=SNAPSHOT_TIME,
        exchange="BSE",
        trading_symbol="BSX",
        symbol_token="1",
        spot="74321.5",
    )

    assert snapshot.spot == 74321.5
