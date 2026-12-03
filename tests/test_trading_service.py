from datetime import datetime

import pandas as pd

from core.services.trading.feature_models import (
    FeatureSnapshot,
    TechnicalFeatures,
)
from core.services.trading.feature_quality_engine import (
    FeatureQualityResult,
)
from core.services.trading.market_data_provider import (
    MarketDataResult,
)

from datetime import date
from unittest.mock import Mock

import pytest

from backend.services.trading_service import (
    TradingMarketDataUnavailable,
    TradingService,
)
from backend.schemas.trading_schema import (
    TradingInstrumentResponse,
    TradingOpportunityResponse,
    TradingRecommendationResponse,
    TradingSetupResponse,
)
from core.services.trading.instrument_models import (
    Exchange,
    Instrument,
    InstrumentType,
    OptionType,
)
from core.services.trading.market_data_provider import MarketDataProviderError


def make_equity(symbol="RELIANCE", token="2885"):
    return Instrument(
        symbol=symbol,
        instrument_type=InstrumentType.EQUITY,
        exchange=Exchange.NSE,
        symbol_token=token,
    )


def make_opportunity(
    symbol,
    *,
    tradeable,
    score,
    confidence,
    risk_reward,
):
    return TradingOpportunityResponse(
        instrument=TradingInstrumentResponse(
            symbol=symbol,
            instrument_type="EQUITY",
            exchange="NSE",
        ),
        recommendation=TradingRecommendationResponse(
            action="BUY" if tradeable else "HOLD",
            direction="BULLISH",
            score=score,
            confidence=confidence,
            is_tradeable=tradeable,
        ),
        setup=TradingSetupResponse(
            ready=tradeable,
            risk_reward_ratio=risk_reward,
        ),
        tradeable=tradeable,
    )


def test_trading_service_uses_default_capital():
    service = TradingService()

    assert service.config.capital == 3000.0


def test_scan_rejects_empty_instrument_list():
    service = TradingService()

    with pytest.raises(ValueError, match="At least one instrument"):
        service.scan([])


def test_scan_rejects_unavailable_gateway():
    provider = Mock()
    provider.health_check.return_value = False

    service = TradingService(provider=provider)

    with pytest.raises(
        TradingMarketDataUnavailable,
        match="Gateway is unavailable",
    ):
        service.scan([make_equity()])

    provider.health_check.assert_called_once()


def test_scan_rejects_invalid_lookback_days():
    service = TradingService()

    with pytest.raises(ValueError, match="lookback_days"):
        service.scan(
            [make_equity()],
            lookback_days=0,
        )


def test_evaluate_rejects_missing_symbol_token():
    service = TradingService()

    instrument = make_equity(token=None)

    with pytest.raises(
        MarketDataProviderError,
        match="Missing Angel One symbol token",
    ):
        service._evaluate_instrument(
            instrument,
            interval="5m",
            lookback_days=5,
        )


def test_evaluate_rejects_live_option_recommendations():
    service = TradingService()

    instrument = Instrument(
        symbol="NIFTY",
        instrument_type=InstrumentType.INDEX_OPTION,
        exchange=Exchange.NSE,
        symbol_token="12345",
        expiry=date(2027, 1, 28),
        strike=26000,
        option_type=OptionType.CE,
    )

    with pytest.raises(
        MarketDataProviderError,
        match="Live option recommendations are disabled",
    ):
        service._evaluate_instrument(
            instrument,
            interval="5m",
            lookback_days=5,
        )


def test_scan_returns_ranked_opportunities():
    provider = Mock()
    provider.health_check.return_value = True

    service = TradingService(provider=provider)

    high_score = make_opportunity(
        "TCS",
        tradeable=True,
        score=85,
        confidence=90,
        risk_reward=2.0,
    )

    low_score = make_opportunity(
        "INFY",
        tradeable=True,
        score=60,
        confidence=75,
        risk_reward=1.8,
    )

    hold = make_opportunity(
        "RELIANCE",
        tradeable=False,
        score=40,
        confidence=60,
        risk_reward=1.2,
    )

    service._evaluate_instrument = Mock(side_effect=[low_score, hold, high_score])

    result = service.scan(
        [
            make_equity("INFY"),
            make_equity("RELIANCE"),
            make_equity("TCS"),
        ]
    )

    assert result.capital == 3000.0
    assert result.requested_count == 3
    assert result.successful_count == 3
    assert result.failure_count == 0

    assert [item.instrument.symbol for item in result.opportunities] == [
        "TCS",
        "INFY",
        "RELIANCE",
    ]


def test_scan_continues_after_individual_instrument_failure():
    provider = Mock()
    provider.health_check.return_value = True

    service = TradingService(provider=provider)

    successful_opportunity = make_opportunity(
        "TCS",
        tradeable=True,
        score=80,
        confidence=85,
        risk_reward=2.0,
    )

    service._evaluate_instrument = Mock(
        side_effect=[
            RuntimeError("Internal test failure"),
            successful_opportunity,
        ]
    )

    result = service.scan(
        [
            make_equity("RELIANCE"),
            make_equity("TCS"),
        ]
    )

    assert result.requested_count == 2
    assert result.successful_count == 1
    assert result.failure_count == 1

    assert result.opportunities[0].instrument.symbol == "TCS"
    assert result.failures[0].symbol == "RELIANCE"
    assert result.failures[0].message == ("Instrument could not be evaluated.")


def test_evaluate_passes_calculated_quality_score_to_decision_engine():
    provider = Mock()
    provider.health_check.return_value = True

    market_result = MarketDataResult(
        instrument=make_equity(),
        data=pd.DataFrame(
            {
                "open": [100.0] * 60,
                "high": [102.0] * 60,
                "low": [99.0] * 60,
                "close": [101.0] * 60,
                "volume": [1000] * 60,
            }
        ),
        source="TEST",
        retrieved_at=datetime.now().astimezone(),
    )
    provider.get_history.return_value = market_result
    provider.get_latest_price.return_value = 101.0

    snapshot = FeatureSnapshot(
        technical=TechnicalFeatures(),
        feature_quality_score=0.0,
    )

    feature_engine = Mock()
    feature_engine.calculate.return_value = snapshot

    quality_engine = Mock()
    quality_engine.evaluate.return_value = FeatureQualityResult(
        score=85.0,
        candle_count=60,
        reasons=(),
    )

    decision_engine = Mock()

    service = TradingService(
        provider=provider,
        feature_engine=feature_engine,
        quality_engine=quality_engine,
        decision_engine=decision_engine,
    )

    service._to_response = Mock(return_value="test-result")

    result = service._evaluate_instrument(
        make_equity(),
        interval="5m",
        lookback_days=5,
    )

    assert result == "test-result"

    feature_engine.calculate.assert_called_once()

    quality_engine.evaluate.assert_called_once()
    assert (
        quality_engine.evaluate.call_args.kwargs["technical_features"]
        is snapshot.technical
    )

    decision_features = decision_engine.evaluate_with_setup.call_args.args[0]

    assert decision_features.feature_quality_score == 85.0
    assert decision_features.technical is snapshot.technical


def test_evaluate_calculates_quality_only_once_per_instrument():
    provider = Mock()

    provider.get_history.return_value = MarketDataResult(
        instrument=make_equity(),
        data=pd.DataFrame(
            {
                "open": [100.0] * 60,
                "high": [102.0] * 60,
                "low": [99.0] * 60,
                "close": [101.0] * 60,
                "volume": [1000] * 60,
            }
        ),
        source="TEST",
        retrieved_at=datetime.now().astimezone(),
    )
    provider.get_latest_price.return_value = 101.0

    feature_engine = Mock()
    feature_engine.calculate.return_value = FeatureSnapshot(
        technical=TechnicalFeatures(),
        feature_quality_score=0.0,
    )

    quality_engine = Mock()
    quality_engine.evaluate.return_value = FeatureQualityResult(
        score=75.0,
        candle_count=60,
        reasons=(),
    )

    decision_engine = Mock()

    service = TradingService(
        provider=provider,
        feature_engine=feature_engine,
        quality_engine=quality_engine,
        decision_engine=decision_engine,
    )
    service._to_response = Mock(return_value="test-result")

    service._evaluate_instrument(
        make_equity(),
        interval="5m",
        lookback_days=5,
    )

    assert feature_engine.calculate.call_count == 1
    assert quality_engine.evaluate.call_count == 1


def test_stale_market_data_blocks_trading_decision_engine():
    provider = Mock()

    provider.get_history.return_value = MarketDataResult(
        instrument=make_equity(),
        data=pd.DataFrame(
            {
                "open": [100.0] * 60,
                "high": [102.0] * 60,
                "low": [99.0] * 60,
                "close": [101.0] * 60,
                "volume": [1000] * 60,
            }
        ),
        source="TEST",
        retrieved_at=datetime.now().astimezone(),
    )
    provider.get_latest_price.return_value = 101.0

    feature_engine = Mock()
    feature_engine.calculate.return_value = FeatureSnapshot(
        technical=TechnicalFeatures(),
        feature_quality_score=0.0,
    )

    quality_engine = Mock()
    quality_engine.evaluate.return_value = FeatureQualityResult(
        score=85.0,
        candle_count=60,
        reasons=("Stale candle data",),
        is_fresh=False,
        freshness_status="stale_candle_during_market_hours",
    )

    decision_engine = Mock()

    service = TradingService(
        provider=provider,
        feature_engine=feature_engine,
        quality_engine=quality_engine,
        decision_engine=decision_engine,
    )

    with pytest.raises(
        TradingMarketDataUnavailable,
        match="stale_candle_during_market_hours",
    ):
        service._evaluate_instrument(
            make_equity(),
            interval="5m",
            lookback_days=5,
        )

    feature_engine.calculate.assert_called_once()
    quality_engine.evaluate.assert_called_once()

    decision_engine.evaluate_with_setup.assert_not_called()