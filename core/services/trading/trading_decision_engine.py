"""
Finance Utility Suite
Trading Decision Engine

Final orchestration layer for:
- Equity
- Index
- Index Option
- Equity Option

Pipeline:
    FeatureSnapshot
        ↓
    RecommendationEngine
        ↓
    RiskEngine
        ↓
    TradingDecision

Version: 1.0
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Optional

from core.services.trading.feature_models import FeatureSnapshot
from core.services.trading.recommendation_engine import RecommendationEngine
from core.services.trading.recommendation_models import (
    Recommendation,
    RecommendationAction,
    RecommendationDirection,
    RiskLevels,
)
from core.services.trading.trading_config import TradingConfig
from core.services.trading.trade_setup_engine import TradeSetupEngine
from core.services.trading.trading_setup_decision import TradingSetupDecision
from core.services.trading.risk_engine import (
    RiskAssessment,
    RiskEngine,
    RiskInput,
    RiskInstrumentType,
)


class TradingDecisionStatus(StrEnum):
    """Final executable decision status."""

    BUY = "BUY"
    SELL = "SELL"
    HOLD = "HOLD"
    NO_TRADE = "NO_TRADE"


class TradingDecisionDirection(StrEnum):
    """Final market direction."""

    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    NEUTRAL = "NEUTRAL"


@dataclass(frozen=True)
class TradingDecision:
    """
    Final decision produced by the trading decision engine.

    This object combines:
    - recommendation
    - risk assessment
    - execution eligibility
    """

    symbol: str

    instrument_type: str

    status: TradingDecisionStatus

    direction: TradingDecisionDirection

    score: float

    confidence: float

    recommendation: Recommendation

    risk: RiskAssessment

    reasons: tuple[str, ...] = ()

    warnings: tuple[str, ...] = ()

    @property
    def tradeable(self) -> bool:
        """Return whether the final decision can be traded."""

        return (
            self.status in {
                TradingDecisionStatus.BUY,
                TradingDecisionStatus.SELL,
            }
            and self.risk.tradeable
            and self.recommendation.is_tradeable
        )

    @property
    def is_option(self) -> bool:
        """Return whether this is an option decision."""

        return self.recommendation.is_option

    @property
    def option_side(self) -> Optional[str]:
        """Return CE/PE when applicable."""

        if self.recommendation.option_recommendation is None:
            return None

        return self.recommendation.option_recommendation.value

    @property
    def entry_price(self) -> float:
        """Return suggested entry price."""

        return self.risk.entry_price

    @property
    def stop_loss(self) -> float:
        """Return suggested stop loss."""

        return self.risk.stop_loss

    @property
    def target_price(self) -> float:
        """Return suggested target."""

        return self.risk.target_price

    @property
    def risk_reward_ratio(self) -> float:
        """Return risk/reward ratio."""

        return self.risk.risk_reward_ratio

    @property
    def quantity(self) -> int:
        """Return suggested quantity."""

        return self.risk.suggested_quantity

    @property
    def lots(self) -> int:
        """Return suggested lots."""

        return self.risk.suggested_lots

    @property
    def maximum_loss(self) -> float:
        """Return maximum calculated loss."""

        return self.risk.maximum_loss

    @property
    def potential_profit(self) -> float:
        """Return potential calculated profit."""

        return self.risk.potential_profit


class TradingDecisionEngine:
    """
    Orchestrates recommendation and risk engines.

    This class deliberately contains no exchange-specific logic.

    It can therefore be used for:
        NSE Equity
        NSE Index
        NSE Index Options
        NSE Equity Options
        BSE Index
        BSE Index Options
    """

    def __init__(
        self,
        recommendation_engine: Optional[RecommendationEngine] = None,
        risk_engine: Optional[RiskEngine] = None,
        config: Optional[TradingConfig] = None,
    ) -> None:
        self.config = config or TradingConfig()

        self.recommendation_engine = (
            recommendation_engine or RecommendationEngine()
        )

        self.risk_engine = risk_engine or RiskEngine(
            limits=self.config.risk_limits
        )

    def evaluate(
        self,
        features: FeatureSnapshot,
        *,
        symbol: str,
        instrument_type: str,
        capital: Optional[float] = None,
        entry_price: float,
        stop_loss: float,
        target_price: float,
        lot_size: int = 1,
        risk_instrument_type: Optional[RiskInstrumentType] = None,
    ) -> TradingDecision:
        """
        Produce a final trading decision.

        Parameters
        ----------
        features:
            Calculated market/option features.

        symbol:
            Instrument symbol.

        instrument_type:
            Generic instrument identifier such as:
            EQUITY, INDEX, INDEX_OPTION, EQUITY_OPTION.

        capital:
            Available trading capital.

        entry_price:
            Planned entry price.

        stop_loss:
            Planned stop-loss price.

        target_price:
            Planned target price.

        lot_size:
            Contract lot size. Defaults to 1 for equities.

        risk_instrument_type:
            Optional explicit risk classification.
        """
        capital = self.config.capital if capital is None else capital

        risk_type = self._resolve_risk_instrument_type(
            instrument_type,
            risk_instrument_type,
        )

        risk_levels = RiskLevels(
            entry_price=entry_price,
            target_price=target_price,
            stop_loss=stop_loss,
            risk_reward=self._calculate_risk_reward(
                entry_price,
                stop_loss,
                target_price,
            ),
        )

        recommendation = self.recommendation_engine.evaluate(
            features,
            symbol=symbol,
            instrument_type=instrument_type,
            risk=risk_levels,
        )

        risk = self.risk_engine.assess(
            RiskInput(
                capital=capital,
                entry_price=entry_price,
                stop_loss=stop_loss,
                target_price=target_price,
                lot_size=lot_size,
                instrument_type=risk_type,
            )
        )

        status = self._resolve_status(
            recommendation,
            risk,
        )

        direction = self._resolve_direction(recommendation)

        reasons = self._merge_reasons(
            recommendation.reasons,
            risk,
        )

        warnings = self._merge_warnings(
            recommendation.warnings,
            risk.warnings,
        )

        return TradingDecision(
            symbol=symbol,
            instrument_type=instrument_type,
            status=status,
            direction=direction,
            score=recommendation.score,
            confidence=recommendation.confidence,
            recommendation=recommendation,
            risk=risk,
            reasons=reasons,
            warnings=warnings,
        )

    def evaluate_with_setup(
        self,
        features: FeatureSnapshot,
        *,
        symbol: str,
        instrument_type: str,
        capital: Optional[float] = None,
        current_price: float,
        lot_size: int = 1,
        risk_instrument_type: Optional[RiskInstrumentType] = None,
    ) -> TradingSetupDecision:
        """Evaluate recommendation, trade setup and risk together."""

        capital = self.config.capital if capital is None else capital

        risk_type = self._resolve_risk_instrument_type(
            instrument_type,
            risk_instrument_type,
        )

        recommendation = self.recommendation_engine.evaluate(
            features,
            symbol=symbol,
            instrument_type=instrument_type,
        )

        setup = TradeSetupEngine().build(
            features,
            recommendation,
            current_price=current_price,
        )

        if not setup.ready:
            return TradingSetupDecision(
                recommendation=recommendation,
                trade_setup=setup,
                risk=None,
                reasons=setup.reasons,
                warnings=setup.warnings,
            )

        setup_risk = RiskLevels(
            entry_price=setup.entry_price,
            target_price=setup.target_price,
            stop_loss=setup.stop_loss,
            risk_reward=setup.risk_reward,
        )

        recommendation = Recommendation(
            symbol=recommendation.symbol,
            instrument_type=recommendation.instrument_type,
            action=recommendation.action,
            direction=recommendation.direction,
            score=recommendation.score,
            confidence=recommendation.confidence,
            risk=setup_risk,
            option_recommendation=recommendation.option_recommendation,
            reasons=recommendation.reasons,
            warnings=recommendation.warnings,
        )

        risk = self.risk_engine.assess(
            RiskInput(
                capital=capital,
                entry_price=setup.entry_price,
                stop_loss=setup.stop_loss,
                target_price=setup.target_price,
                lot_size=lot_size,
                instrument_type=risk_type,
            )
        )

        reasons = tuple(
            dict.fromkeys(
                list(setup.reasons)
                + list(recommendation.reasons)
            )
        )

        warnings = tuple(
            dict.fromkeys(
                list(setup.warnings)
                + list(recommendation.warnings)
                + list(risk.warnings)
            )
        )

        return TradingSetupDecision(
            recommendation=recommendation,
            trade_setup=setup,
            risk=risk,
            reasons=reasons,
            warnings=warnings,
        )

    @staticmethod
    def _resolve_risk_instrument_type(
        instrument_type: str,
        explicit_type: Optional[RiskInstrumentType],
    ) -> RiskInstrumentType:
        """Resolve generic instrument type to risk engine type."""

        if explicit_type is not None:
            return explicit_type

        normalized = instrument_type.upper().strip()

        if normalized == "EQUITY":
            return RiskInstrumentType.EQUITY

        if normalized == "INDEX":
            return RiskInstrumentType.INDEX

        if normalized in {
            "INDEX_OPTION",
            "EQUITY_OPTION",
            "OPTION",
        }:
            return RiskInstrumentType.OPTION

        return RiskInstrumentType.EQUITY

    @staticmethod
    def _calculate_risk_reward(
        entry_price: float,
        stop_loss: float,
        target_price: float,
    ) -> float:
        """Calculate reward/risk ratio."""

        risk = abs(entry_price - stop_loss)

        if risk <= 0:
            return 0.0

        reward = abs(target_price - entry_price)

        return round(reward / risk, 4)

    @staticmethod
    def _resolve_status(
        recommendation: Recommendation,
        risk: RiskAssessment,
    ) -> TradingDecisionStatus:
        """Resolve final executable status."""

        if not recommendation.is_tradeable:
            return TradingDecisionStatus.HOLD

        if not risk.tradeable:
            return TradingDecisionStatus.NO_TRADE

        if recommendation.action == RecommendationAction.BUY:
            return TradingDecisionStatus.BUY

        if recommendation.action == RecommendationAction.SELL:
            return TradingDecisionStatus.SELL

        return TradingDecisionStatus.HOLD

    @staticmethod
    def _resolve_direction(
        recommendation: Recommendation,
    ) -> TradingDecisionDirection:
        """Convert recommendation direction."""

        if recommendation.direction == RecommendationDirection.BULLISH:
            return TradingDecisionDirection.BULLISH

        if recommendation.direction == RecommendationDirection.BEARISH:
            return TradingDecisionDirection.BEARISH

        return TradingDecisionDirection.NEUTRAL

    @staticmethod
    def _merge_reasons(
        recommendation_reasons: tuple[str, ...],
        risk: RiskAssessment,
    ) -> tuple[str, ...]:
        """Combine recommendation and risk reasons."""

        reasons = list(recommendation_reasons)

        if risk.passes_risk_limit:
            reasons.append("Position passes risk limit")

        if risk.passes_reward_limit:
            reasons.append("Risk/reward passes minimum requirement")

        if risk.capital_affordable:
            reasons.append("Position is affordable")

        return tuple(dict.fromkeys(reasons))

    @staticmethod
    def _merge_warnings(
        recommendation_warnings: tuple[str, ...],
        risk_warnings: tuple[str, ...],
    ) -> tuple[str, ...]:
        """Combine warnings without duplicates."""

        return tuple(
            dict.fromkeys(
                list(recommendation_warnings)
                + list(risk_warnings)
            )
        )


__all__ = [
    "TradingDecision",
    "TradingDecisionDirection",
    "TradingDecisionEngine",
    "TradingDecisionStatus",
]