"""
Finance Utility Suite
Trading Recommendation System - Trade Setup Models

Defines the standardized trade setup produced after a directional
recommendation and before risk assessment.

Version: 1.0
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Optional

from .recommendation_models import RecommendationDirection


class TradeSetupStatus(StrEnum):
    """Status of a calculated trade setup."""

    READY = "READY"
    NO_SETUP = "NO_SETUP"


@dataclass(frozen=True)
class TradeSetup:
    """
    Standardized trade setup.

    The model contains setup results only.
    Setup calculation belongs to TradeSetupEngine.
    """

    status: TradeSetupStatus

    direction: RecommendationDirection

    entry_price: Optional[float] = None
    stop_loss: Optional[float] = None
    target_price: Optional[float] = None

    risk_reward: Optional[float] = None

    reasons: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()

    @property
    def ready(self) -> bool:
        """Return True when a complete trade setup is available."""

        return (
            self.status == TradeSetupStatus.READY
            and self.entry_price is not None
            and self.stop_loss is not None
            and self.target_price is not None
        )

    @property
    def is_long(self) -> bool:
        """Return True when the setup is bullish."""

        return (
            self.direction
            == RecommendationDirection.BULLISH
        )

    @property
    def is_short(self) -> bool:
        """Return True when the setup is bearish."""

        return (
            self.direction
            == RecommendationDirection.BEARISH
        )
