"""
Finance Utility Suite
Trading Recommendation System - Market Data Provider

Defines the standard market-data interface consumed by the trading engine.

Providers can later include:
- Yahoo Finance
- Angel One
- NSE/BSE historical data
- CSV/historical datasets
- Other broker/data feeds

Version: 1.0
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

import pandas as pd

from .instrument_models import Instrument
from .instrument_feature_engine import OptionMarketData

class MarketDataProviderError(RuntimeError):
    """Base exception for market-data provider failures."""


class MarketDataRateLimitError(MarketDataProviderError):
    """Raised when a market-data provider rate-limits a request."""

@dataclass(frozen=True)
class MarketDataRequest:
    """Request for historical market data."""

    instrument: Instrument
    start: Optional[datetime] = None
    end: Optional[datetime] = None
    interval: str = "1d"

@dataclass(frozen=True)
class MarketDataResult:
    """Standardized market-data response."""

    instrument: Instrument
    data: pd.DataFrame
    source: str
    retrieved_at: datetime

    @property
    def empty(self) -> bool:
        """Return True when no market data is available."""

        return self.data.empty

    @property
    def rows(self) -> int:
        """Return number of market-data rows."""

        return len(self.data)


@dataclass(frozen=True)
class OptionDataResult:
    """Standardized option market-data response."""

    instrument: Instrument
    option_data: OptionMarketData
    underlying_price: float
    source: str
    retrieved_at: datetime


class MarketDataProvider(ABC):
    """
    Abstract market-data provider.

    Trading services depend on this interface rather than
    directly depending on a particular data vendor.
    """

    @property
    @abstractmethod
    def name(self) -> str:
        """Return provider name."""

        raise NotImplementedError

    @abstractmethod
    def get_history(
        self,
        request: MarketDataRequest,
    ) -> MarketDataResult:
        """
        Return OHLCV history for an instrument.
        """

        raise NotImplementedError

    @abstractmethod
    def get_option_data(
        self,
        instrument: Instrument,
        *,
        underlying_price: float,
    ) -> OptionDataResult:
        """
        Return option-specific market data.

        Providers should populate:
        - OI
        - OI change
        - IV
        - call/put ratio
        - option volume
        - option volume ratio
        """

        raise NotImplementedError

    def get_latest_price(
        self,
        instrument: Instrument,
    ) -> float:
        """
        Return the latest available price.

        Default implementation uses the latest close
        from historical data.
        """

        result = self.get_history(
            MarketDataRequest(
                instrument=instrument,
                interval="1d",
            )
        )

        if result.data.empty:
            raise ValueError(
                f"No market data available for {instrument.display_name}"
            )

        if "close" not in result.data.columns:
            raise ValueError(
                "Market data must contain a 'close' column."
            )

        value = result.data["close"].iloc[-1]

        if pd.isna(value):
            raise ValueError(
                f"Latest close is unavailable for {instrument.display_name}"
            )

        return float(value)

    def health_check(self) -> bool:
        """
        Provider health check.

        Concrete providers can override this when they support
        a real connectivity check.
        """

        return True


class StaticMarketDataProvider(MarketDataProvider):
    """
    Simple in-memory provider for development and testing.

    This provider is deliberately not a live-data provider.
    """

    def __init__(
        self,
        history: dict[str, pd.DataFrame],
        option_data: Optional[
            dict[str, OptionDataResult]
        ] = None,
    ) -> None:
        self._history = history
        self._option_data = option_data or {}

    @property
    def name(self) -> str:
        return "STATIC"

    def get_history(
        self,
        request: MarketDataRequest,
    ) -> MarketDataResult:
        symbol = request.instrument.symbol

        if symbol not in self._history:
            raise ValueError(
                f"No static market data configured for {symbol}"
            )

        data = self._history[symbol].copy()

        return MarketDataResult(
            instrument=request.instrument,
            data=data,
            source=self.name,
            retrieved_at=datetime.now(),
        )

    def get_option_data(
        self,
        instrument: Instrument,
        *,
        underlying_price: float,
    ) -> OptionDataResult:
        key = instrument.display_name

        if key not in self._option_data:
            raise ValueError(
                f"No static option data configured for {key}"
            )

        result = self._option_data[key]

        return OptionDataResult(
            instrument=instrument,
            option_data=result.option_data,
            underlying_price=underlying_price,
            source=self.name,
            retrieved_at=datetime.now(),
        )