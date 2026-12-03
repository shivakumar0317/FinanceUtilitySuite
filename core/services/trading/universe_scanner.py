"""
Finance Utility Suite
Universe Scanner

Scans a complete trading universe and produces ranked
trading opportunities.

Supported:
- EQUITY
- INDEX
- INDEX_OPTION
- EQUITY_OPTION

Architecture:
Market Universe
    ↓
Market Data
    ↓
Opportunity Scanner
    ↓
Opportunity Ranker
    ↓
Ranked Opportunities

Version: 1.1
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Sequence

import pandas as pd

from .instrument_feature_engine import OptionMarketData
from .instrument_models import Instrument
from .market_universe import MarketUniverse
from .opportunity_ranker import OpportunityRanker, RankedOpportunity
from .opportunity_scanner import (
    Opportunity,
    OpportunityScanner,
    ScanFailure,
    ScanInput,
)


@dataclass(frozen=True)
class UniverseScanRequest:
    """Market data and trading parameters for one instrument."""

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
class UniverseScanResult:
    """Complete result of scanning a trading universe."""

    universe: MarketUniverse
    opportunities: tuple[Opportunity, ...]
    ranked: tuple[RankedOpportunity, ...]
    failures: tuple[ScanFailure, ...] = ()
    expected_count: Optional[int] = None
    universe_coverage_verified: bool = False

    @property
    def count(self) -> int:
        """Return number of successfully evaluated instruments."""
        return len(self.opportunities)

    @property
    def failure_count(self) -> int:
        """Return number of instruments that failed evaluation."""
        return len(self.failures)

    @property
    def requested_count(self) -> int:
        """Return total number of requested instruments."""
        return self.count + self.failure_count

    @property
    def unresolved_count(self) -> int:
        """Return the number of requested instruments that failed evaluation."""
        return self.failure_count

    @property
    def request_batch_complete(self) -> bool:
        """Return whether every supplied request was evaluated successfully."""
        return (
            self.failure_count == 0
            and self.expected_count is not None
            and self.requested_count == self.expected_count
        )

    @property
    def complete(self) -> bool:
        """Return whether the configured universe scan is verified complete."""
        return self.request_batch_complete and self.universe_coverage_verified

    @property
    def tradeable(self) -> tuple[RankedOpportunity, ...]:
        """Return only tradeable opportunities."""

        return tuple(
            opportunity
            for opportunity in self.ranked
            if opportunity.tradeable
        )


class UniverseScanner:
    """
    Scan multiple instruments and rank the best opportunities.

    This class intentionally contains no SENSEX/NIFTY-specific logic.
    """

    def __init__(
        self,
        scanner: Optional[OpportunityScanner] = None,
        ranker: Optional[OpportunityRanker] = None,
    ) -> None:
        self.scanner = scanner or OpportunityScanner()
        self.ranker = ranker or OpportunityRanker()

    def scan(
        self,
        universe: MarketUniverse,
        requests: Sequence[UniverseScanRequest],
        *,
        tradeable_only: bool = False,
    ) -> UniverseScanResult:
        """Scan all supplied instruments, retain failures, and rank successes."""

        scan_inputs = [
            ScanInput(
                instrument=request.instrument,
                market_data=request.market_data,
                capital=request.capital,
                entry_price=request.entry_price,
                stop_loss=request.stop_loss,
                target_price=request.target_price,
                lot_size=request.lot_size,
                option_data=request.option_data,
                underlying_price=request.underlying_price,
                feature_quality_score=request.feature_quality_score,
            )
            for request in requests
        ]

        batch = self.scanner.scan_many(scan_inputs)
        opportunities = batch.opportunities

        ranked = self.ranker.rank(
            opportunities,
            tradeable_only=tradeable_only,
        )

        return UniverseScanResult(
            universe=universe,
            opportunities=opportunities,
            ranked=tuple(ranked),
            failures=batch.failures,
            expected_count=len(requests),
            universe_coverage_verified=False,
        )

    def scan_many(
        self,
        universe: MarketUniverse,
        requests: Sequence[UniverseScanRequest],
        *,
        tradeable_only: bool = False,
    ) -> UniverseScanResult:
        """Alias for scan(), including per-instrument failure reporting."""

        return self.scan(
            universe,
            requests,
            tradeable_only=tradeable_only,
        )

    @staticmethod
    def top(
        result: UniverseScanResult,
        limit: int = 10,
    ) -> tuple[RankedOpportunity, ...]:
        """Return the top N ranked opportunities."""

        if limit <= 0:
            return ()

        return result.ranked[:limit]