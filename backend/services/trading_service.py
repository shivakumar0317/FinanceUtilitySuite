from __future__ import annotations
from dataclasses import replace

import logging
from datetime import datetime, timedelta
from typing import Sequence

from core.services.trading.angelone_market_data_provider import (
    AngelOneMarketDataProvider,
)
from core.services.trading.instrument_feature_engine import (
    InstrumentFeatureEngine,
)
from core.services.trading.instrument_models import Instrument
from core.services.trading.market_data_provider import (
    MarketDataRequest,
    MarketDataProviderError,
)
from core.services.trading.trading_config import TradingConfig
from core.services.trading.trading_decision_engine import (
    TradingDecisionEngine,
)
from core.services.trading.trading_setup_decision import (
    TradingSetupDecision,
)

from core.services.trading.feature_quality_engine import (
    FeatureQualityEngine,
)

from backend.schemas.trading_schema import (
    TradingInstrumentResponse,
    TradingRecommendationResponse,
    TradingRiskResponse,
    TradingScanFailureResponse,
    TradingScanResponse,
    TradingOpportunityResponse,
    TradingSetupResponse,
)

logger = logging.getLogger(__name__)


class TradingServiceError(RuntimeError):
    """Base exception for Trading Service errors."""


class TradingMarketDataUnavailable(TradingServiceError):
    """Raised when required market data is unavailable."""


class TradingService:
    """Coordinates live market data and trading recommendations."""

    def __init__(
        self,
        provider: AngelOneMarketDataProvider | None = None,
        config: TradingConfig | None = None,
        feature_engine: InstrumentFeatureEngine | None = None,
        decision_engine: TradingDecisionEngine | None = None,
        quality_engine: FeatureQualityEngine | None = None,
    ) -> None:
        self.config = config or TradingConfig()
        self.provider = provider or AngelOneMarketDataProvider()
        self.feature_engine = feature_engine or InstrumentFeatureEngine()
        self.decision_engine = decision_engine or TradingDecisionEngine(
            config=self.config
        )
        self.quality_engine = quality_engine or FeatureQualityEngine()

    def health_check(self) -> bool:
        """Check whether the Market Data Gateway is available."""
        return self.provider.health_check()

    def scan(
        self,
        instruments: Sequence[Instrument],
        *,
        interval: str = "5m",
        lookback_days: int = 5,
    ) -> TradingScanResponse:
        """Scan instruments and return setup-aware opportunities."""

        if not instruments:
            raise ValueError("At least one instrument is required.")

        if lookback_days <= 0:
            raise ValueError("lookback_days must be greater than zero.")

        if not self.health_check():
            raise TradingMarketDataUnavailable("Market Data Gateway is unavailable.")

        opportunities: list[TradingOpportunityResponse] = []
        failures: list[TradingScanFailureResponse] = []

        for instrument in instruments:
            try:
                opportunity = self._evaluate_instrument(
                    instrument,
                    interval=interval,
                    lookback_days=lookback_days,
                )
            except Exception as exc:
                logger.exception(
                    "Trading scan failed for instrument %s",
                    instrument.display_name,
                )
                failures.append(
                    TradingScanFailureResponse(
                        symbol=instrument.display_name,
                        error_type=type(exc).__name__,
                        message=(
                            str(exc)
                            if isinstance(exc, TradingMarketDataUnavailable)
                            else "Instrument could not be evaluated."
                        ),
                    )
                )
                continue

            opportunities.append(opportunity)

        opportunities.sort(
            key=lambda item: (
                item.tradeable,
                abs(item.recommendation.score),
                item.recommendation.confidence,
                item.setup.risk_reward_ratio or 0.0,
            ),
            reverse=True,
        )

        return TradingScanResponse(
            capital=self.config.capital,
            requested_count=len(instruments),
            successful_count=len(opportunities),
            failure_count=len(failures),
            opportunities=opportunities,
            failures=failures,
        )

    def _evaluate_instrument(
        self,
        instrument: Instrument,
        *,
        interval: str,
        lookback_days: int,
    ) -> TradingOpportunityResponse:
        """Fetch data and evaluate one instrument."""

        if instrument.is_option:
            raise MarketDataProviderError(
                "Live option recommendations are disabled until validated "
                "option metrics and premium candle history are supported."
            )

        if not instrument.symbol_token:
            raise MarketDataProviderError(
                f"Missing Angel One symbol token for {instrument.symbol}."
            )

        end = datetime.now().astimezone()
        start = end - timedelta(days=lookback_days)

        market_result = self.provider.get_history(
            MarketDataRequest(
                instrument=instrument,
                start=start,
                end=end,
                interval=interval,
            )
        )

        if market_result.empty:
            raise TradingMarketDataUnavailable(
                f"No market history available for {instrument.symbol}."
            )

        current_price = self.provider.get_latest_price(instrument)

        if current_price is None:
            raise TradingMarketDataUnavailable(
                f"Live price unavailable for {instrument.symbol}."
            )

        features = self.feature_engine.calculate(
            instrument=instrument,
            market_data=market_result.data,
        )

        quality_result = self.quality_engine.evaluate(
            market_data=market_result.data,
            technical_features=features.technical,
            interval=interval,
            retrieved_at=market_result.retrieved_at,
        )

        if not quality_result.is_fresh:
            raise TradingMarketDataUnavailable(
                "Market data freshness validation failed: "
                f"{quality_result.freshness_status}."
            )

        features = replace(
            features,
            feature_quality_score=quality_result.score,
        )

        decision: TradingSetupDecision = self.decision_engine.evaluate_with_setup(
            features,
            symbol=instrument.symbol,
            instrument_type=instrument.instrument_type.value,
            capital=self.config.capital,
            current_price=current_price,
        )

        return self._to_response(instrument, decision)

    @staticmethod
    def _to_response(
        instrument: Instrument,
        decision: TradingSetupDecision,
    ) -> TradingOpportunityResponse:
        """Convert domain models into API response models."""

        recommendation = decision.recommendation
        risk = decision.risk

        instrument_response = TradingInstrumentResponse(
            symbol=instrument.symbol,
            instrument_type=instrument.instrument_type.value,
            exchange=instrument.exchange.value,
            expiry=instrument.expiry.isoformat() if instrument.expiry else None,
            strike=instrument.strike,
            option_type=instrument.option_type.value
            if instrument.option_type
            else None,
        )

        recommendation_response = TradingRecommendationResponse(
            action=recommendation.action.value,
            direction=recommendation.direction.value,
            score=recommendation.score,
            confidence=recommendation.confidence,
            option_recommendation=(
                recommendation.option_recommendation.value
                if recommendation.option_recommendation
                else None
            ),
            is_tradeable=recommendation.is_tradeable,
            reasons=list(recommendation.reasons),
            warnings=list(recommendation.warnings),
        )

        setup_response = TradingSetupResponse(
            ready=decision.ready,
            entry_price=decision.entry_price,
            stop_loss=decision.stop_loss,
            target_price=decision.target_price,
            risk_reward_ratio=decision.risk_reward_ratio,
        )

        risk_response = None

        if risk is not None:
            risk_response = TradingRiskResponse(
                capital=risk.capital,
                instrument_type=risk.instrument_type.value,
                lot_size=risk.lot_size,
                risk_per_unit=risk.risk_per_unit,
                reward_per_unit=risk.reward_per_unit,
                risk_per_lot=risk.risk_per_lot,
                reward_per_lot=risk.reward_per_lot,
                risk_reward_ratio=risk.risk_reward_ratio,
                max_risk_amount=risk.max_risk_amount,
                actual_risk_amount=risk.actual_risk_amount,
                risk_pct=risk.risk_pct,
                suggested_quantity=risk.suggested_quantity,
                suggested_lots=risk.suggested_lots,
                position_value=risk.position_value,
                position_pct=risk.position_pct,
                premium_required=risk.premium_required,
                maximum_loss=risk.maximum_loss,
                potential_profit=risk.potential_profit,
                passes_risk_limit=risk.passes_risk_limit,
                passes_reward_limit=risk.passes_reward_limit,
                capital_affordable=risk.capital_affordable,
                tradeable=risk.tradeable,
                warnings=list(risk.warnings),
            )

        return TradingOpportunityResponse(
            instrument=instrument_response,
            recommendation=recommendation_response,
            setup=setup_response,
            risk=risk_response,
            tradeable=decision.tradeable,
            reasons=list(decision.reasons),
            warnings=list(decision.warnings),
        )
