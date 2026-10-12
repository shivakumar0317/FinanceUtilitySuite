"""
Finance Utility Suite
Trading Recommendation Engine - Risk Engine

Calculates position sizing, risk, reward and trade-risk validation
for:
- Equity
- Index
- Index options
- Equity options

Version: 1.1
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from math import floor, isfinite
from typing import Optional


class RiskInstrumentType(StrEnum):
    """Instrument category used for risk calculations."""

    EQUITY = "EQUITY"
    INDEX = "INDEX"
    OPTION = "OPTION"


@dataclass(frozen=True)
class RiskLimits:
    """
    Configurable risk limits.

    max_risk_pct:
        Preferred maximum percentage of capital to risk.

    min_risk_reward:
        Minimum acceptable reward-to-risk ratio.

    max_position_pct:
        Maximum percentage of capital that may be deployed.

    option_max_risk_pct:
        Maximum preferred risk percentage for option trades.

    option_max_position_pct:
        Maximum percentage of capital that may be used for
        option premium.
    """

    max_risk_pct: float = 2.0
    min_risk_reward: float = 1.5
    max_position_pct: float = 100.0

    option_max_risk_pct: float = 5.0
    option_max_position_pct: float = 100.0


    def __post_init__(self) -> None:
        """Validate that all risk limits are finite and valid."""

        values = {
            "max_risk_pct": self.max_risk_pct,
            "min_risk_reward": self.min_risk_reward,
            "max_position_pct": self.max_position_pct,
            "option_max_risk_pct": self.option_max_risk_pct,
            "option_max_position_pct": self.option_max_position_pct,
        }

        for name, value in values.items():
            if not isfinite(value):
                raise ValueError(f"{name} must be a finite number")

        if self.max_risk_pct <= 0:
            raise ValueError("max_risk_pct must be greater than 0")

        if self.min_risk_reward <= 0:
            raise ValueError("min_risk_reward must be greater than 0")

        if not 0 < self.max_position_pct <= 100:
            raise ValueError(
                "max_position_pct must be between 0 and 100"
            )

        if self.option_max_risk_pct <= 0:
            raise ValueError(
                "option_max_risk_pct must be greater than 0"
            )

        if not 0 < self.option_max_position_pct <= 100:
            raise ValueError(
                "option_max_position_pct must be between 0 and 100"
            )

@dataclass(frozen=True)
class RiskInput:
    """Input required for trade-risk calculation."""

    capital: float
    entry_price: float
    stop_loss: float
    target_price: float

    lot_size: int = 1

    instrument_type: RiskInstrumentType = RiskInstrumentType.EQUITY


    def __post_init__(self) -> None:
        """Validate finite and positive trade-risk inputs."""

        values = {
            "capital": self.capital,
            "entry_price": self.entry_price,
            "stop_loss": self.stop_loss,
            "target_price": self.target_price,
            "lot_size": self.lot_size,
        }

        for name, value in values.items():
            if not isfinite(value):
                raise ValueError(f"{name} must be a finite number")

        if self.capital <= 0:
            raise ValueError("capital must be greater than 0")

        if self.entry_price <= 0:
            raise ValueError("entry_price must be greater than 0")

        if self.stop_loss <= 0:
            raise ValueError("stop_loss must be greater than 0")

        if self.target_price <= 0:
            raise ValueError("target_price must be greater than 0")

        if self.lot_size <= 0:
            raise ValueError("lot_size must be greater than 0")

@dataclass(frozen=True)
class RiskAssessment:
    """Calculated risk/reward assessment."""

    capital: float

    entry_price: float
    stop_loss: float
    target_price: float

    lot_size: int

    instrument_type: RiskInstrumentType

    risk_per_unit: float
    reward_per_unit: float

    risk_per_lot: float
    reward_per_lot: float

    risk_reward_ratio: float

    max_risk_amount: float
    actual_risk_amount: float

    risk_pct: float

    suggested_quantity: int
    suggested_lots: int

    position_value: float
    position_pct: float

    passes_risk_limit: bool
    passes_reward_limit: bool

    capital_affordable: bool
    tradeable: bool

    warnings: tuple[str, ...] = ()

    @property
    def maximum_loss(self) -> float:
        """Maximum expected loss at the configured stop."""

        return self.actual_risk_amount

    @property
    def potential_profit(self) -> float:
        """Potential profit at the configured target."""

        return self.reward_per_unit * self.suggested_quantity

    @property
    def premium_required(self) -> float:
        """Capital required to enter the suggested position."""

        return self.position_value


class RiskEngine:
    """
    Instrument-aware risk and position-sizing engine.

    Equity/index:
        Position size is constrained by risk budget and capital.

    Options:
        Position size is constrained by both:
        - premium affordability
        - option risk budget

    The engine does not decide market direction.
    """

    def __init__(
        self,
        limits: Optional[RiskLimits] = None,
    ) -> None:
        self.limits = limits or RiskLimits()

    def assess(self, risk: RiskInput) -> RiskAssessment:
        """Calculate a complete risk assessment."""

        direction = self._detect_direction(risk)

        risk_per_unit = abs(
            risk.entry_price - risk.stop_loss
        )

        reward_per_unit = abs(
            risk.target_price - risk.entry_price
        )

        if risk_per_unit <= 0:
            raise ValueError(
                "stop_loss must be different from entry_price"
            )

        if reward_per_unit <= 0:
            raise ValueError(
                "target_price must be different from entry_price"
            )

        self._validate_price_structure(
            risk,
            direction,
        )

        risk_reward_ratio = (
            reward_per_unit / risk_per_unit
        )

        if risk.instrument_type == RiskInstrumentType.OPTION:
            max_risk_pct = self.limits.option_max_risk_pct
            max_position_pct = (
                self.limits.option_max_position_pct
            )
        else:
            max_risk_pct = self.limits.max_risk_pct
            max_position_pct = self.limits.max_position_pct

        max_risk_amount = (
            risk.capital * max_risk_pct / 100.0
        )

        max_position_value = (
            risk.capital * max_position_pct / 100.0
        )

        risk_per_lot = (
            risk_per_unit * risk.lot_size
        )

        reward_per_lot = (
            reward_per_unit * risk.lot_size
        )

        # Risk-based lot capacity.
        risk_lots = floor(
            max_risk_amount / risk_per_lot
        )

        # Capital-based lot capacity.
        premium_per_lot = (
            risk.entry_price * risk.lot_size
        )

        capital_lots = floor(
            max_position_value / premium_per_lot
        )

        suggested_lots = min(
            risk_lots,
            capital_lots,
        )

        suggested_quantity = (
            suggested_lots * risk.lot_size
        )

        actual_risk_amount = (
            risk_per_unit * suggested_quantity
        )

        position_value = (
            risk.entry_price * suggested_quantity
        )

        risk_pct = (
            actual_risk_amount
            / risk.capital
            * 100.0
        )

        position_pct = (
            position_value
            / risk.capital
            * 100.0
        )

        capital_affordable = (
            capital_lots > 0
        )

        passes_risk_limit = (
            actual_risk_amount
            <= max_risk_amount
        )

        passes_reward_limit = (
            risk_reward_ratio
            >= self.limits.min_risk_reward
        )

        warnings: list[str] = []

        if not capital_affordable:
            warnings.append(
                "Insufficient capital for one complete lot"
            )

        if risk_lots <= 0:
            warnings.append(
                "One lot exceeds the configured risk budget"
            )

        if not passes_reward_limit:
            warnings.append(
                "Risk/reward ratio is below the configured minimum"
            )

        if (
            risk.instrument_type
            == RiskInstrumentType.OPTION
            and capital_affordable
            and risk_lots <= 0
        ):
            warnings.append(
                "Option is affordable but exceeds preferred risk limit"
            )

        tradeable = (
            suggested_quantity > 0
            and passes_risk_limit
            and passes_reward_limit
        )

        return RiskAssessment(
            capital=risk.capital,
            entry_price=risk.entry_price,
            stop_loss=risk.stop_loss,
            target_price=risk.target_price,
            lot_size=risk.lot_size,
            instrument_type=risk.instrument_type,
            risk_per_unit=round(risk_per_unit, 4),
            reward_per_unit=round(reward_per_unit, 4),
            risk_per_lot=round(risk_per_lot, 4),
            reward_per_lot=round(reward_per_lot, 4),
            risk_reward_ratio=round(
                risk_reward_ratio,
                4,
            ),
            max_risk_amount=round(
                max_risk_amount,
                2,
            ),
            actual_risk_amount=round(
                actual_risk_amount,
                2,
            ),
            risk_pct=round(
                risk_pct,
                4,
            ),
            suggested_quantity=suggested_quantity,
            suggested_lots=suggested_lots,
            position_value=round(
                position_value,
                2,
            ),
            position_pct=round(
                position_pct,
                4,
            ),
            passes_risk_limit=passes_risk_limit,
            passes_reward_limit=passes_reward_limit,
            capital_affordable=capital_affordable,
            tradeable=tradeable,
            warnings=tuple(dict.fromkeys(warnings)),
        )

    @staticmethod
    def _detect_direction(
        risk: RiskInput,
    ) -> str:
        """Determine LONG or SHORT from stop placement."""

        if risk.stop_loss < risk.entry_price:
            return "LONG"

        if risk.stop_loss > risk.entry_price:
            return "SHORT"

        raise ValueError(
            "stop_loss cannot be equal to entry_price"
        )

    @staticmethod
    def _validate_price_structure(
        risk: RiskInput,
        direction: str,
    ) -> None:
        """Validate entry, stop and target relationship."""

        if direction == "LONG":
            if risk.stop_loss >= risk.entry_price:
                raise ValueError(
                    "For LONG trades, stop_loss must be "
                    "below entry_price"
                )

            if risk.target_price <= risk.entry_price:
                raise ValueError(
                    "For LONG trades, target_price must be "
                    "above entry_price"
                )

        else:
            if risk.stop_loss <= risk.entry_price:
                raise ValueError(
                    "For SHORT trades, stop_loss must be "
                    "above entry_price"
                )

            if risk.target_price >= risk.entry_price:
                raise ValueError(
                    "For SHORT trades, target_price must be "
                    "below entry_price"
                )