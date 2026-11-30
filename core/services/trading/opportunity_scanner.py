"""
Finance Utility Suite
Opportunity Scanner

Scans supported trading instruments and produces unified
trading decisions.

Supported:
- EQUITY
- INDEX
- INDEX_OPTION
- EQUITY_OPTION

Version: 1.1
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Sequence

import pandas as pd

from .feature_models import FeatureSnapshot
from .instrument_feature_engine import InstrumentFeatureEngine, OptionMarketData
from .instrument_models import Instrument
from .trading_decision_engine import TradingDecision, TradingDecisionEngine
from .opportunity_ranker import OpportunityRanker


@dataclass(frozen=True)
class ScanInput:
    """Input required to evaluate one instrument."""

    instrument: Instrument
    market_data: pd.DataFrame

    capital: float
    entry_price: float
    stop_loss: float
    target_price: float

    lot_size: int = 1

    option_data: Optional[OptionMarketData] = None
    underlying_price: Optional[float] = None

    feature_quality_score: float = 0.0


@dataclass(frozen=True)
class Opportunity:
    """One successful scanner result."""

    instrument: Instrument
    decision: TradingDecision
    features: FeatureSnapshot


@dataclass(frozen=True)
class ScanFailure:
    """Failure recorded for one instrument."""

    symbol: str
    error_type: str
    message: str


@dataclass(frozen=True)
class OpportunityScanBatch:
    """Successful opportunities and failures from a batch scan."""

    opportunities: tuple[Opportunity, ...]
    failures: tuple[ScanFailure, ...]

    @property
    def count(self) -> int:
        """Number of successfully evaluated instruments."""
        return len(self.opportunities)

    @property
    def failure_count(self) -> int:
        """Number of instruments that failed evaluation."""
        return len(self.failures)

    @property
    def requested_count(self) -> int:
        """Total number of instruments requested."""
        return self.count + self.failure_count


class OpportunityScanner:
    """
    Unified scanner for equities, indices and options.

    The scanner deliberately contains no exchange-specific or
    instrument-specific trading rules.
    """

    def __init__(
        self,
        feature_engine: Optional[InstrumentFeatureEngine] = None,
        decision_engine: Optional[TradingDecisionEngine] = None,
    ) -> None:
        self.feature_engine = feature_engine or InstrumentFeatureEngine()
        self.decision_engine = decision_engine or TradingDecisionEngine()

    def scan(self, request: ScanInput) -> Opportunity:
        """Evaluate one instrument.

        Exceptions are intentionally allowed to propagate for a
        single-instrument scan. Batch scans capture them individually.
        """

        features = self.feature_engine.calculate(
            instrument=request.instrument,
            market_data=request.market_data,
            option_data=request.option_data,
            underlying_price=request.underlying_price,
            feature_quality_score=request.feature_quality_score,
        )

        decision = self.decision_engine.evaluate(
            features,
            symbol=request.instrument.symbol,
            instrument_type=request.instrument.instrument_type.value,
            capital=request.capital,
            entry_price=request.entry_price,
            stop_loss=request.stop_loss,
            target_price=request.target_price,
            lot_size=request.lot_size,
        )

        return Opportunity(
            instrument=request.instrument,
            decision=decision,
            features=features,
        )

    def scan_many(
        self,
        requests: Sequence[ScanInput],
    ) -> OpportunityScanBatch:
        """Scan all requests, recording failures without stopping the batch."""

        opportunities: list[Opportunity] = []
        failures: list[ScanFailure] = []

        for request in requests:
            try:
                opportunity = self.scan(request)
            except Exception as exc:
                failures.append(
                    ScanFailure(
                        symbol=request.instrument.symbol,
                        error_type=type(exc).__name__,
                        message=str(exc) or "No error message provided.",
                    )
                )
                continue

            opportunities.append(opportunity)

        return OpportunityScanBatch(
            opportunities=tuple(opportunities),
            failures=tuple(failures),
        )

    @staticmethod
    def rank(
        opportunities: Sequence[Opportunity],
        *,
        tradeable_only: bool = False,
    ) -> list[Opportunity]:
        """Rank opportunities using the authoritative ranker."""

        ranked = OpportunityRanker().rank(
            opportunities,
            tradeable_only=tradeable_only,
        )
        return [item.opportunity for item in ranked]