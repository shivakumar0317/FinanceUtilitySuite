
import pandas as pd

from core.services.trading.instrument_models import Exchange, Instrument, InstrumentType
from core.services.trading.market_universe import MarketUniverse, UniverseConfig
from core.services.trading.universe_scanner import (
    UniverseScanRequest,
    UniverseScanner,
)
from core.services.trading.opportunity_scanner import OpportunityScanner


class FakeFeatureEngine:
    def __init__(self, failed_symbols=()):
        self.failed_symbols = set(failed_symbols)

    def calculate(
        self,
        *,
        instrument,
        market_data,
        option_data,
        underlying_price,
        feature_quality_score,
    ):
        if instrument.symbol in self.failed_symbols:
            raise ValueError(f"Feature calculation failed for {instrument.symbol}")
        return object()


class FakeDecision:
    def __init__(self, symbol):
        self.symbol = symbol
        self.tradeable = True
        self.score = 80.0
        self.confidence = 75.0
        self.risk_reward_ratio = 2.0


class FakeDecisionEngine:
    def evaluate(self, features, **kwargs):
        return FakeDecision(kwargs["symbol"])


def make_request(symbol):
    instrument = Instrument(
        symbol=symbol,
        instrument_type=InstrumentType.INDEX,
        exchange=Exchange.BSE,
    )
    return UniverseScanRequest(
        instrument=instrument,
        market_data=pd.DataFrame(
            {
                "open": [100.0],
                "high": [101.0],
                "low": [99.0],
                "close": [100.5],
                "volume": [1000],
            }
        ),
        capital=3000.0,
        entry_price=100.0,
        stop_loss=95.0,
        target_price=110.0,
    )


def make_scanner(failed_symbols=()):
    scanner = OpportunityScanner(
        feature_engine=FakeFeatureEngine(failed_symbols),
        decision_engine=FakeDecisionEngine(),
    )
    return UniverseScanner(scanner=scanner)


def make_universe():
    return MarketUniverse(
        UniverseConfig(indices=("SENSEX",), exchange=Exchange.BSE)
    )


def test_all_successful_requests_are_complete():
    result = make_scanner().scan(
        make_universe(),
        [make_request("SENSEX"), make_request("NIFTY")],
    )

    assert result.expected_count == 2
    assert result.unresolved_count == 0
    assert result.request_batch_complete is True
    assert result.complete is False


def test_failed_request_is_reported_as_incomplete():
    result = make_scanner({"NIFTY"}).scan(
        make_universe(),
        [make_request("SENSEX"), make_request("NIFTY")],
    )

    assert result.expected_count == 2
    assert result.unresolved_count == 1
    assert result.request_batch_complete is False
    assert result.complete is False


def test_empty_request_batch_is_not_proof_of_universe_coverage():
    result = make_scanner().scan(make_universe(), [])

    assert result.expected_count == 0
    assert result.unresolved_count == 0
    assert result.request_batch_complete is True
    assert result.complete is False