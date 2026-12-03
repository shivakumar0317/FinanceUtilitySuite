"""
Finance Utility Suite
Trading Recommendation System - Trade Setup Engine

Builds conservative trade setups from an existing recommendation
and technical support/resistance levels.

Version: 1.0
"""

from __future__ import annotations

from dataclasses import dataclass

from .feature_models import FeatureSnapshot
from .recommendation_models import (
    Recommendation,
    RecommendationAction,
    RecommendationDirection,
)
from .trade_setup_models import TradeSetup, TradeSetupStatus


@dataclass(frozen=True)
class TradeSetupConfig:
    """Configuration for trade setup validation."""

    minimum_risk_reward: float = 1.5

    def __post_init__(self) -> None:
        if self.minimum_risk_reward <= 0:
            raise ValueError(
                "minimum_risk_reward must be greater than 0"
            )


class TradeSetupEngine:
    """Build conservative trade setups from market structure."""

    def __init__(
        self,
        config: TradeSetupConfig | None = None,
    ) -> None:
        self.config = config or TradeSetupConfig()

    def build(
        self,
        features: FeatureSnapshot,
        recommendation: Recommendation,
        *,
        current_price: float,
    ) -> TradeSetup:
        """Build a validated trade setup."""

        if current_price <= 0:
            return self._no_setup(
                recommendation.direction,
                "Current market price is invalid",
            )

        if recommendation.action not in {
            RecommendationAction.BUY,
            RecommendationAction.SELL,
        }:
            return self._no_setup(
                recommendation.direction,
                "Recommendation is not actionable",
            )

        if recommendation.option_recommendation is not None:
            return self._no_setup(
                recommendation.direction,
                "Option-premium structure is required; "
                "underlying support/resistance cannot validate an option setup",
            )

        if recommendation.direction == RecommendationDirection.BULLISH:
            return self._build_long(
                features,
                current_price,
            )

        if recommendation.direction == RecommendationDirection.BEARISH:
            return self._build_short(
                features,
                current_price,
            )

        return self._no_setup(
            recommendation.direction,
            "Market direction is neutral",
        )

    def _build_long(
        self,
        features: FeatureSnapshot,
        entry: float,
    ) -> TradeSetup:
        support = features.technical.support
        resistance = features.technical.resistance

        if support is None or resistance is None:
            return self._no_setup(
                RecommendationDirection.BULLISH,
                "Support or resistance is unavailable",
            )

        risk = entry - support
        reward = resistance - entry

        if risk <= 0 or reward <= 0:
            return self._no_setup(
                RecommendationDirection.BULLISH,
                "Invalid LONG price structure",
            )

        risk_reward = reward / risk

        if risk_reward < self.config.minimum_risk_reward:
            return self._no_setup(
                RecommendationDirection.BULLISH,
                "Risk/reward is below the configured minimum",
            )

        return TradeSetup(
            status=TradeSetupStatus.READY,
            direction=RecommendationDirection.BULLISH,
            entry_price=round(entry, 4),
            stop_loss=round(support, 4),
            target_price=round(resistance, 4),
            risk_reward=round(risk_reward, 4),
            reasons=("Support-based stop and resistance-based target",),
        )

    def _build_short(
        self,
        features: FeatureSnapshot,
        entry: float,
    ) -> TradeSetup:
        support = features.technical.support
        resistance = features.technical.resistance

        if support is None or resistance is None:
            return self._no_setup(
                RecommendationDirection.BEARISH,
                "Support or resistance is unavailable",
            )

        risk = resistance - entry
        reward = entry - support

        if risk <= 0 or reward <= 0:
            return self._no_setup(
                RecommendationDirection.BEARISH,
                "Invalid SHORT price structure",
            )

        risk_reward = reward / risk

        if risk_reward < self.config.minimum_risk_reward:
            return self._no_setup(
                RecommendationDirection.BEARISH,
                "Risk/reward is below the configured minimum",
            )

        return TradeSetup(
            status=TradeSetupStatus.READY,
            direction=RecommendationDirection.BEARISH,
            entry_price=round(entry, 4),
            stop_loss=round(resistance, 4),
            target_price=round(support, 4),
            risk_reward=round(risk_reward, 4),
            reasons=("Resistance-based stop and support-based target",),
        )

    @staticmethod
    def _no_setup(
        direction: RecommendationDirection,
        warning: str,
    ) -> TradeSetup:
        return TradeSetup(
            status=TradeSetupStatus.NO_SETUP,
            direction=direction,
            warnings=(warning,),
        )
