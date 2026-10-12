"""
Finance Utility Suite
Trading Setup Decision Model

Combines:
- Recommendation
- Trade setup
- Risk assessment

This model is used by the setup-aware trading flow and does
not replace the existing TradingDecision model.

Version: 1.0
"""

from __future__ import annotations

from dataclasses import dataclass

from .recommendation_models import Recommendation
from .risk_engine import RiskAssessment
from .trade_setup_models import TradeSetup


@dataclass(frozen=True)
class TradingSetupDecision:
    """Combined recommendation, setup and risk result."""

    recommendation: Recommendation
    trade_setup: TradeSetup
    risk: RiskAssessment | None = None

    reasons: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()

    @property
    def ready(self) -> bool:
        """Return whether a complete trade decision is ready."""

        return self.trade_setup.ready and self.risk is not None and self.risk.tradeable

    @property
    def tradeable(self) -> bool:
        """Return whether the final setup passes all checks."""

        return self.ready

    @property
    def entry_price(self) -> float | None:
        """Return setup entry price."""

        return self.trade_setup.entry_price

    @property
    def stop_loss(self) -> float | None:
        """Return setup stop loss."""

        return self.trade_setup.stop_loss

    @property
    def target_price(self) -> float | None:
        """Return setup target."""

        return self.trade_setup.target_price

    @property
    def risk_reward_ratio(self) -> float | None:
        """Return setup risk/reward ratio."""

        return self.trade_setup.risk_reward


__all__ = ["TradingSetupDecision"]
