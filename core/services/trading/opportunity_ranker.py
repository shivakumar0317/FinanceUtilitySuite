"""
Finance Utility Suite
Trading Recommendation System - Opportunity Ranker

Ranks opportunities produced by OpportunityScanner.

Supported:
- EQUITY
- INDEX
- INDEX_OPTION
- EQUITY_OPTION

Version: 1.0
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, TYPE_CHECKING

if TYPE_CHECKING:
    from .opportunity_scanner import Opportunity


@dataclass(frozen=True)
class RankedOpportunity:
    """An opportunity with its ranking position."""

    rank: int
    opportunity: Opportunity

    @property
    def instrument(self):
        """Return the underlying instrument."""
        return self.opportunity.instrument

    @property
    def symbol(self) -> str:
        """Return instrument symbol."""
        return self.opportunity.instrument.symbol

    @property
    def decision(self):
        """Return trading decision."""
        return self.opportunity.decision

    @property
    def features(self):
        """Return calculated features."""
        return self.opportunity.features

    @property
    def score(self) -> float:
        """Return the signed recommendation score."""
        return float(self.opportunity.decision.score)

    @property
    def confidence(self) -> float:
        """Return recommendation confidence."""
        return float(self.opportunity.decision.confidence)

    @property
    def tradeable(self) -> bool:
        """Return whether the opportunity is tradeable."""
        return bool(self.opportunity.decision.tradeable)

    @property
    def risk_reward_ratio(self) -> float:
        """Return risk/reward ratio."""
        return float(self.opportunity.decision.risk_reward_ratio)


class OpportunityRanker:
    """
    Rank opportunities using trading quality.

    Ranking priority:

    1. Tradeable opportunities
    2. Recommendation score magnitude (absolute value)
    3. Confidence
    4. Risk/reward ratio
    """

    def rank(
        self,
        opportunities: Iterable[Opportunity],
        *,
        tradeable_only: bool = False,
        limit: int | None = None,
    ) -> list[RankedOpportunity]:
        """Return ranked opportunities."""

        candidates = list(opportunities)

        if tradeable_only:
            candidates = [
                opportunity
                for opportunity in candidates
                if opportunity.decision.tradeable
            ]

        candidates.sort(
            key=self._ranking_key,
            reverse=True,
        )

        if limit is not None:
            candidates = candidates[:limit]

        return [
            RankedOpportunity(
                rank=index,
                opportunity=opportunity,
            )
            for index, opportunity in enumerate(candidates, start=1)
        ]

    @staticmethod
    def _ranking_key(
        opportunity: Opportunity,
    ) -> tuple[float, float, float, float]:
        """Build ranking key without bias toward bullish scores."""

        decision = opportunity.decision

        tradeable = 1.0 if decision.tradeable else 0.0
        score_magnitude = abs(float(decision.score))
        confidence = float(decision.confidence)
        risk_reward = float(decision.risk_reward_ratio)

        return (
            tradeable,
            score_magnitude,
            confidence,
            risk_reward,
        )
