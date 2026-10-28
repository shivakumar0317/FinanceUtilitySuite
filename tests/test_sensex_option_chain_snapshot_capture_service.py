
from datetime import datetime, timezone

import pytest

from core.services.options.sensex_option_chain_snapshot_capture_service import (
    SensexOptionChainSnapshotCaptureService,
)

import pandas as pd

from core.services.options.market_snapshot import MarketSnapshot


class FakeMarketData:
    authenticated = True

    def __init__(self):
        self.calls = 0

    def market_data(self, *_args, **_kwargs):
        self.calls += 1
        raise AssertionError(
            "Market data must not be requested for an invalid timestamp."
        )


class FakeScripMaster:
    """Prevent tests from loading the real scrip-master cache."""

    def index_options(self, **_kwargs):
        raise AssertionError(
            "Scrip-master lookup must not occur for an invalid timestamp."
        )


@pytest.mark.parametrize(
    "snapshot_time",
    [
        datetime(2026, 10, 26, 10, 0, 0),
        "2026-10-26T10:00:00",
    ],
)
def test_capture_rejects_invalid_timestamp_before_market_data(
    snapshot_time,
):
    market_data = FakeMarketData()

    service = SensexOptionChainSnapshotCaptureService(
        market_data=market_data,
        scrip_master=FakeScripMaster(),
    )

    with pytest.raises(
        ValueError,
        match="snapshot_time must be a timezone-aware datetime",
    ):
        service.capture(
            expiry="2026-10-29",
            snapshot_time=snapshot_time,
        )

    assert market_data.calls == 0

def test_capture_passes_valid_timestamp_to_spot_capture():
    from unittest.mock import Mock

    from core.services.options.sensex_spot_snapshot import (
        SensexSpotSnapshot,
    )

    captured_at = datetime(
        2026, 10, 26, 10, 0, tzinfo=timezone.utc
    )

    spot = SensexSpotSnapshot(
        snapshot_time=captured_at,
        exchange="BSE",
        trading_symbol="BSX",
        symbol_token="1",
        spot=74321.5,
    )

    contracts = pd.DataFrame(
        [
            {
                "token": "74300CE",
                "symbol": "SENSEX74300CE",
                "name": "SENSEX",
                "exch_seg": "BFO",
                "expiry": "2026-10-29",
                "strike": 74300.0,
                "option_type": "CE",
                "lot_size": 20,
                "tick_size": 0.05,
            },
            {
                "token": "74300PE",
                "symbol": "SENSEX74300PE",
                "name": "SENSEX",
                "exch_seg": "BFO",
                "expiry": "2026-10-29",
                "strike": 74300.0,
                "option_type": "PE",
                "lot_size": 20,
                "tick_size": 0.05,
            },
        ]
    )

    class FakeMarketDataWithQuotes:
        authenticated = True

        def market_data(self, mode, exchange_tokens):
            if "BSE" in exchange_tokens:
                return {
                    "fetched": [
                        {
                            "symbolToken": "1",
                            "exchange": "BSE",
                            "tradingSymbol": "BSX",
                            "ltp": 74321.5,
                        }
                    ]
                }

            return {
                "fetched": [
                    {
                        "symbolToken": "74300CE",
                        "tradingSymbol": "SENSEX74300CE",
                        "ltp": 120.0,
                    },
                    {
                        "symbolToken": "74300PE",
                        "tradingSymbol": "SENSEX74300PE",
                        "ltp": 115.0,
                    },
                ]
            }

    class FakeResolver:
        def resolve(self, _spot, *, expiry, below_atm, above_atm):
            from core.services.options.sensex_atm_resolver import (
                SensexStrikeWindow,
            )

            return (
                SensexStrikeWindow(
                    spot=74321.5,
                    atm_strike=74300.0,
                    strike_step=100.0,
                    strikes=(74300.0,),
                    expiry=expiry,
                    below_atm=below_atm,
                    above_atm=above_atm,
                ),
                contracts,
            )

    class FakeRepository:
        def __init__(self):
            self.saved = []

        def save_many(self, snapshots):
            self.saved.extend(snapshots)
            return []

    service = SensexOptionChainSnapshotCaptureService(
        market_data=FakeMarketDataWithQuotes(),
        scrip_master=FakeScripMaster(),
        repository=FakeRepository(),
        resolver=FakeResolver(),
    )

    service._capture_spot = Mock(return_value=spot)

    result = service.capture(
        expiry="2026-10-29",
        below_atm=0,
        above_atm=0,
        snapshot_time=captured_at,
    )

    service._capture_spot.assert_called_once_with(
        snapshot_time=captured_at
    )
    assert result.captured_at == captured_at
    assert len(result.snapshots) == 2
    assert all(
        snapshot.snapshot_time == captured_at
        for snapshot in result.snapshots
    )



def test_capture_preserves_timestamp_across_chain_and_repository():
    captured_at = datetime(
        2026, 10, 26, 10, 0, tzinfo=timezone.utc
    )

    contracts = pd.DataFrame(
        [
            {
                "token": "74300CE",
                "symbol": "SENSEX74300CE",
                "name": "SENSEX",
                "exch_seg": "BFO",
                "expiry": "2026-10-29",
                "strike": 74300.0,
                "option_type": "CE",
                "lot_size": 20,
                "tick_size": 0.05,
            },
            {
                "token": "74300PE",
                "symbol": "SENSEX74300PE",
                "name": "SENSEX",
                "exch_seg": "BFO",
                "expiry": "2026-10-29",
                "strike": 74300.0,
                "option_type": "PE",
                "lot_size": 20,
                "tick_size": 0.05,
            },
        ]
    )

    class FakeMarketDataWithQuotes:
        authenticated = True

        def __init__(self):
            self.calls = 0

        def market_data(self, mode, exchange_tokens):
            self.calls += 1

            if "BSE" in exchange_tokens:
                return {
                    "fetched": [
                        {
                            "symbolToken": "1",
                            "exchange": "BSE",
                            "tradingSymbol": "BSX",
                            "ltp": 74321.5,
                        }
                    ]
                }

            return {
                "fetched": [
                    {
                        "symbolToken": "74300CE",
                        "tradingSymbol": "SENSEX74300CE",
                        "ltp": 120.0,
                    },
                    {
                        "symbolToken": "74300PE",
                        "tradingSymbol": "SENSEX74300PE",
                        "ltp": 115.0,
                    },
                ]
            }

    class FakeResolver:
        def resolve(self, _spot, *, expiry, below_atm, above_atm):
            from core.services.options.sensex_atm_resolver import (
                SensexStrikeWindow,
            )

            window = SensexStrikeWindow(
                spot=74321.5,
                atm_strike=74300.0,
                strike_step=100.0,
                strikes=(74300.0,),
                expiry=expiry,
                below_atm=below_atm,
                above_atm=above_atm,
            )
            return window, contracts

    class FakeRepository:
        def __init__(self):
            self.saved = []

        def save_many(self, snapshots):
            self.saved.extend(snapshots)
            return []

    market_data = FakeMarketDataWithQuotes()
    repository = FakeRepository()

    service = SensexOptionChainSnapshotCaptureService(
        market_data=market_data,
        scrip_master=FakeScripMaster(),
        repository=repository,
        resolver=FakeResolver(),
    )

    result = service.capture(
        expiry="2026-10-29",
        below_atm=0,
        above_atm=0,
        snapshot_time=captured_at,
    )

    chain = result.to_chain_snapshot()

    assert result.captured_at == captured_at
    assert chain.captured_at == captured_at
    assert len(result.snapshots) == 2
    assert len(repository.saved) == 2
    assert all(
        isinstance(snapshot, MarketSnapshot)
        and snapshot.snapshot_time == captured_at
        for snapshot in result.snapshots
    )
    assert all(
        snapshot.snapshot_time == captured_at
        for snapshot in repository.saved
    )
    assert tuple(repository.saved) == result.snapshots
