"""
Finance Utility Suite
Trading Recommendation Models

Common recommendation models for:
- Equity shares
- Index instruments
- Index options

These models contain recommendation data only.
Scoring and recommendation logic belong in the
Recommendation Engine.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class RecommendationAction(str, Enum):
    """Primary action for an instrument."""

    BUY = "BUY"
    SELL = "SELL"
    HOLD = "HOLD"
    AVOID = "AVOID"


class RecommendationDirection(str, Enum):
    """Directional bias of the recommendation."""

    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    NEUTRAL = "NEUTRAL"


class OptionRecommendation(str, Enum):
    """Specific recommendation for an option instrument."""

    CE = "CE"
    PE = "PE"
    AVOID = "AVOID"


@dataclass(frozen=True)
class RiskLevels:
    """Trade risk and reward levels."""

    entry_price: Optional[float] = None
    target_price: Optional[float] = None
    stop_loss: Optional[float] = None
    risk_reward: Optional[float] = None


@dataclass(frozen=True)
class Recommendation:
    """
    Final recommendation generated for an instrument.

    This model is intentionally instrument-agnostic so the same
    structure can be used for equities, indices and options.
    """

    symbol: str

    instrument_type: str

    action: RecommendationAction

    direction: RecommendationDirection

    score: float

    confidence: float

    risk: RiskLevels = field(default_factory=RiskLevels)

    option_recommendation: Optional[OptionRecommendation] = None

    reasons: tuple[str, ...] = ()

    warnings: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        """Validate recommendation values."""

        if not self.symbol:
            raise ValueError("symbol cannot be empty")

        if not 0 <= self.confidence <= 100:
            raise ValueError("confidence must be between 0 and 100")

        if not -100 <= self.score <= 100:
            raise ValueError("score must be between -100 and 100")

    @property
    def is_tradeable(self) -> bool:
        """Return whether the recommendation represents an actionable trade."""

        return self.action in {
            RecommendationAction.BUY,
            RecommendationAction.SELL,
        }

    @property
    def is_option(self) -> bool:
        """Return whether this recommendation is for an option."""

        return self.option_recommendation is not None

    @property
    def risk_reward_ratio(self) -> Optional[float]:
        """Return the risk/reward ratio."""

        return self.risk.risk_reward

    @property
    def primary_reason(self) -> Optional[str]:
        """Return the first recommendation reason."""

        return self.reasons[0] if self.reasons else None