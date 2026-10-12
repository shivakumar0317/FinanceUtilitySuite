"""
Finance Utility Suite
Trading Recommendation Engine - Feature Models

Defines standardized analytical features used by:
- Equity recommendation engine
- Index recommendation engine
- Index option recommendation engine
- Equity option recommendation engine

Version: 1.0
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Optional


class TrendDirection(StrEnum):
    """General price-trend classification."""

    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    SIDEWAYS = "SIDEWAYS"
    UNKNOWN = "UNKNOWN"


class MomentumState(StrEnum):
    """General momentum classification."""

    STRONG_POSITIVE = "STRONG_POSITIVE"
    POSITIVE = "POSITIVE"
    NEUTRAL = "NEUTRAL"
    NEGATIVE = "NEGATIVE"
    STRONG_NEGATIVE = "STRONG_NEGATIVE"
    UNKNOWN = "UNKNOWN"


class VolatilityState(StrEnum):
    """General volatility classification."""

    LOW = "LOW"
    NORMAL = "NORMAL"
    HIGH = "HIGH"
    EXTREME = "EXTREME"
    UNKNOWN = "UNKNOWN"


class MarketRegime(StrEnum):
    """Broad market regime."""

    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    RANGE_BOUND = "RANGE_BOUND"
    HIGH_VOLATILITY = "HIGH_VOLATILITY"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class TechnicalFeatures:
    """
    Common technical features shared by equities and indices.

    Values are normalized where appropriate so the signal engine can
    consume them without depending on a particular data provider.
    """

    trend: TrendDirection = TrendDirection.UNKNOWN
    momentum: MomentumState = MomentumState.UNKNOWN
    volatility: VolatilityState = VolatilityState.UNKNOWN

    relative_strength: Optional[float] = None

    support: Optional[float] = None
    resistance: Optional[float] = None

    distance_from_support_pct: Optional[float] = None
    distance_from_resistance_pct: Optional[float] = None

    volume_ratio: Optional[float] = None

    market_regime: MarketRegime = MarketRegime.UNKNOWN


@dataclass(frozen=True)
class OptionFeatures:
    """
    Derivatives-specific features.

    These fields are intentionally separate from TechnicalFeatures because
    equities do not have option-chain properties such as OI or IV.
    """

    days_to_expiry: Optional[int] = None

    strike: Optional[float] = None
    underlying_price: Optional[float] = None

    strike_distance_points: Optional[float] = None
    strike_distance_pct: Optional[float] = None

    open_interest: Optional[float] = None
    oi_change: Optional[float] = None
    oi_change_pct: Optional[float] = None

    implied_volatility: Optional[float] = None

    call_put_ratio: Optional[float] = None

    option_volume: Optional[float] = None
    option_volume_ratio: Optional[float] = None


@dataclass(frozen=True)
class FeatureSnapshot:
    """
    Complete feature snapshot for one instrument at one point in time.

    Technical features are available for all supported instruments.

    Option features are populated only for option instruments.
    """

    technical: TechnicalFeatures

    option: Optional[OptionFeatures] = None

    feature_quality_score: float = 0.0

    def __post_init__(self) -> None:
        """Validate feature quality."""

        if not 0 <= self.feature_quality_score <= 100:
            raise ValueError("feature_quality_score must be between 0 and 100")

    @property
    def is_option(self) -> bool:
        """Return True when option features are available."""

        return self.option is not None

    @property
    def trend(self) -> TrendDirection:
        """Shortcut for technical trend."""

        return self.technical.trend

    @property
    def momentum(self) -> MomentumState:
        """Shortcut for technical momentum."""

        return self.technical.momentum

    @property
    def volatility(self) -> VolatilityState:
        """Shortcut for technical volatility."""

        return self.technical.volatility

    @property
    def market_regime(self) -> MarketRegime:
        """Shortcut for market regime."""

        return self.technical.market_regime

    @property
    def days_to_expiry(self) -> Optional[int]:
        """Return days to expiry for options."""

        if self.option is None:
            return None

        return self.option.days_to_expiry