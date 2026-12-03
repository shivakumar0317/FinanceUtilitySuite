"""
Finance Utility Suite
Dedicated Trading Recommendation Configuration.

Trading configuration is independent of MTF and RMS data.
"""

from dataclasses import dataclass, field
from math import isfinite

from core.services.trading.risk_engine import RiskLimits


@dataclass(frozen=True)
class TradingConfig:
    """Configuration for the independent trading recommendation system."""

    capital: float = 3000.0
    risk_limits: RiskLimits = field(default_factory=RiskLimits)

    def __post_init__(self) -> None:
        """Validate dedicated trading capital."""

        if not isfinite(self.capital):
            raise ValueError("Trading capital must be finite")

        if self.capital <= 0:
            raise ValueError("Trading capital must be greater than 0")