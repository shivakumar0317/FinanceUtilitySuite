"""SENSEX options decision-layer models.

These models describe a decision; they do not place orders or predict
profits. A NO_TRADE outcome is always permitted.
"""

from dataclasses import dataclass
from enum import Enum
from typing import Optional


class SensexDirection(str, Enum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    SIDEWAYS = "SIDEWAYS"
    UNKNOWN = "UNKNOWN"


class SensexDecisionAction(str, Enum):
    BUY_CE = "BUY_CE"
    BUY_PE = "BUY_PE"
    NO_TRADE = "NO_TRADE"


class DecisionGateStatus(str, Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    NOT_EVALUATED = "NOT_EVALUATED"


@dataclass(frozen=True)
class DecisionGate:
    """Result of one independently evaluated decision gate."""

    name: str
    status: DecisionGateStatus
    reasons: tuple[str, ...] = ()


@dataclass(frozen=True)
class SensexDecision:
    """Final SENSEX options decision with explicit gate outcomes."""

    symbol: str
    action: SensexDecisionAction
    underlying_direction: SensexDirection
    gates: tuple[DecisionGate, ...]
    reasons: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    selected_strike: Optional[float] = None
    option_type: Optional[str] = None
    entry_premium: Optional[float] = None
    stop_loss_premium: Optional[float] = None
    target_premium: Optional[float] = None

    @property
    def approved(self) -> bool:
        """True only when a trade action has passed every required gate."""
        return (
            self.action != SensexDecisionAction.NO_TRADE
            and bool(self.gates)
            and all(
                gate.status == DecisionGateStatus.PASS
                for gate in self.gates
            )
        )