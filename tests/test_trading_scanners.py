"""Regression tests for the Trading Recommendation System scanners."""

import pandas as pd
import pytest

from core.services.trading.instrument_models import (
    Exchange,
    Instrument,
    InstrumentType,
)
from core.services.trading.market_universe import (
    MarketUniverse,
    UniverseConfig,
)
from core.services.trading.opportunity_scanner import (
    OpportunityScanner,
    ScanInput,
)
from core.services.trading.universe_scanner import (
    UniverseScanRequest,
    UniverseScanner,
)


class FakeFeatureEngine:
    """Return a simple feature object or fail for selected symbols."""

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
    """Minimal decision object consumed by the ranker."""

    def __init__(self, symbol):
        self.symbol = symbol
        self.tradeable = True
        self.score = 80.0
        self.confidence = 75.0
        self.risk_reward_ratio = 2.0


class FakeDecisionEngine:
    """Return a deterministic decision for each successful instrument."""

    def evaluate(
        self,
        features,
        *,
        symbol,
        instrument_type,
        capital,
        entry_price,
        stop_loss,
        target_price,
        lot_size,
    ):
        return FakeDecision(symbol)


def make_instrument(symbol):
    return Instrument(
        symbol=symbol,
        instrument_type=InstrumentType.INDEX,
        exchange=Exchange.BSE,
    )


def make_scan_input(symbol):
    return ScanInput(
        instrument=make_instrument(symbol),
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


def make_universe_request(symbol):
    request = make_scan_input(symbol)

    return UniverseScanRequest(
        instrument=request.instrument,
        market_data=request.market_data,
        capital=request.capital,
        entry_price=request.entry_price,
        stop_loss=request.stop_loss,
        target_price=request.target_price,
        lot_size=request.lot_size,
        option_data=request.option_data,
        underlying_price=request.underlying_price,
        feature_quality_score=request.feature_quality_score,
    )


def make_scanner(failed_symbols=()):
    return OpportunityScanner(
        feature_engine=FakeFeatureEngine(failed_symbols),
        decision_engine=FakeDecisionEngine(),
    )


def make_universe():
    return MarketUniverse(
        UniverseConfig(
            indices=("SENSEX",),
            exchange=Exchange.BSE,
        )
    )


def test_scan_many_returns_all_successful_opportunities():
    scanner = make_scanner()

    result = scanner.scan_many(
        [
            make_scan_input("SENSEX"),
            make_scan_input("NIFTY"),
        ]
    )

    assert result.count == 2
    assert result.failure_count == 0
    assert result.requested_count == 2
    assert [item.instrument.symbol for item in result.opportunities] == [
        "SENSEX",
        "NIFTY",
    ]
    assert result.failures == ()


def test_scan_many_continues_after_instrument_failure():
    scanner = make_scanner(failed_symbols={"NIFTY"})

    result = scanner.scan_many(
        [
            make_scan_input("SENSEX"),
            make_scan_input("NIFTY"),
            make_scan_input("BANKNIFTY"),
        ]
    )

    assert result.count == 2
    assert result.failure_count == 1
    assert result.requested_count == 3

    assert [item.instrument.symbol for item in result.opportunities] == [
        "SENSEX",
        "BANKNIFTY",
    ]

    assert result.failures[0].symbol == "NIFTY"
    assert result.failures[0].error_type == "ValueError"
    assert "Feature calculation failed for NIFTY" in result.failures[0].message


def test_scan_many_reports_all_failures():
    scanner = make_scanner(failed_symbols={"SENSEX", "NIFTY"})

    result = scanner.scan_many(
        [
            make_scan_input("SENSEX"),
            make_scan_input("NIFTY"),
        ]
    )

    assert result.count == 0
    assert result.failure_count == 2
    assert result.requested_count == 2
    assert result.opportunities == ()

    assert {failure.symbol for failure in result.failures} == {
        "SENSEX",
        "NIFTY",
    }

    assert all(failure.error_type == "ValueError" for failure in result.failures)


def test_universe_scan_retains_successes_and_exposes_failures():
    scanner = make_scanner(failed_symbols={"NIFTY"})
    universe_scanner = UniverseScanner(scanner=scanner)

    result = universe_scanner.scan(
        make_universe(),
        [
            make_universe_request("SENSEX"),
            make_universe_request("NIFTY"),
            make_universe_request("BANKNIFTY"),
        ],
    )

    assert result.count == 2
    assert result.failure_count == 1
    assert result.requested_count == 3

    assert [item.symbol for item in result.ranked] == [
        "SENSEX",
        "BANKNIFTY",
    ]
    assert [failure.symbol for failure in result.failures] == ["NIFTY"]


def test_failed_instruments_never_appear_in_tradeable_results():
    scanner = make_scanner(failed_symbols={"NIFTY"})
    universe_scanner = UniverseScanner(scanner=scanner)

    result = universe_scanner.scan(
        make_universe(),
        [
            make_universe_request("SENSEX"),
            make_universe_request("NIFTY"),
        ],
        tradeable_only=True,
    )

    assert all(item.symbol != "NIFTY" for item in result.tradeable)
    assert [item.symbol for item in result.tradeable] == ["SENSEX"]
    assert [failure.symbol for failure in result.failures] == ["NIFTY"]


def test_single_instrument_scan_still_propagates_errors():
    scanner = make_scanner(failed_symbols={"NIFTY"})

    with pytest.raises(
        ValueError,
        match="Feature calculation failed for NIFTY",
    ):
        scanner.scan(make_scan_input("NIFTY"))


def test_opportunity_ranker_uses_directional_score_magnitude():
    from core.services.trading.opportunity_ranker import OpportunityRanker
    from core.services.trading.opportunity_scanner import Opportunity

    bullish = FakeDecision("BULLISH")
    bullish.score = 80.0

    bearish = FakeDecision("BEARISH")
    bearish.score = -90.0

    opportunities = [
        Opportunity(make_instrument("BULLISH"), bullish, object()),
        Opportunity(make_instrument("BEARISH"), bearish, object()),
    ]

    ranked = OpportunityRanker().rank(opportunities)

    assert [item.symbol for item in ranked] == ["BEARISH", "BULLISH"]


def test_opportunity_scanner_uses_directional_score_magnitude():
    from core.services.trading.opportunity_scanner import Opportunity

    bullish = FakeDecision("BULLISH")
    bullish.score = 80.0

    bearish = FakeDecision("BEARISH")
    bearish.score = -90.0

    opportunities = [
        Opportunity(make_instrument("BULLISH"), bullish, object()),
        Opportunity(make_instrument("BEARISH"), bearish, object()),
    ]

    ranked = OpportunityScanner.rank(opportunities)

    assert [item.instrument.symbol for item in ranked] == [
        "BEARISH",
        "BULLISH",
    ]


def test_opportunity_ranker_prioritizes_tradeable_opportunities():
    from core.services.trading.opportunity_ranker import OpportunityRanker
    from core.services.trading.opportunity_scanner import Opportunity

    tradeable = FakeDecision("TRADEABLE")
    tradeable.score = 80.0
    tradeable.tradeable = True

    non_tradeable = FakeDecision("NON_TRADEABLE")
    non_tradeable.score = 80.0
    non_tradeable.tradeable = False

    opportunities = [
        Opportunity(make_instrument("NON_TRADEABLE"), non_tradeable, object()),
        Opportunity(make_instrument("TRADEABLE"), tradeable, object()),
    ]

    ranked = OpportunityRanker().rank(opportunities)

    assert [item.symbol for item in ranked] == [
        "TRADEABLE",
        "NON_TRADEABLE",
    ]


def test_opportunity_ranker_uses_confidence_as_tiebreaker():
    from core.services.trading.opportunity_ranker import OpportunityRanker
    from core.services.trading.opportunity_scanner import Opportunity

    high = FakeDecision("HIGH_CONFIDENCE")
    high.confidence = 90.0

    low = FakeDecision("LOW_CONFIDENCE")
    low.confidence = 70.0

    opportunities = [
        Opportunity(make_instrument("LOW_CONFIDENCE"), low, object()),
        Opportunity(make_instrument("HIGH_CONFIDENCE"), high, object()),
    ]

    ranked = OpportunityRanker().rank(opportunities)

    assert [item.symbol for item in ranked] == [
        "HIGH_CONFIDENCE",
        "LOW_CONFIDENCE",
    ]


def test_opportunity_ranker_uses_risk_reward_as_tiebreaker():
    from core.services.trading.opportunity_ranker import OpportunityRanker
    from core.services.trading.opportunity_scanner import Opportunity

    high = FakeDecision("HIGH_RR")
    high.risk_reward_ratio = 3.0

    low = FakeDecision("LOW_RR")
    low.risk_reward_ratio = 2.0

    opportunities = [
        Opportunity(make_instrument("LOW_RR"), low, object()),
        Opportunity(make_instrument("HIGH_RR"), high, object()),
    ]

    ranked = OpportunityRanker().rank(opportunities)

    assert [item.symbol for item in ranked] == ["HIGH_RR", "LOW_RR"]


def test_opportunity_ranker_tradeable_only_excludes_non_tradeable():
    from core.services.trading.opportunity_ranker import OpportunityRanker
    from core.services.trading.opportunity_scanner import Opportunity

    tradeable = FakeDecision("TRADEABLE")
    non_tradeable = FakeDecision("NON_TRADEABLE")
    non_tradeable.tradeable = False

    opportunities = [
        Opportunity(make_instrument("TRADEABLE"), tradeable, object()),
        Opportunity(make_instrument("NON_TRADEABLE"), non_tradeable, object()),
    ]

    ranked = OpportunityRanker().rank(
        opportunities,
        tradeable_only=True,
    )

    assert [item.symbol for item in ranked] == ["TRADEABLE"]
    assert all(item.tradeable for item in ranked)