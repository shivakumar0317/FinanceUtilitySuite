"""
Finance Utility Suite
Trading Recommendation Engine - Market Models

Standardized market snapshots for:
- Equity shares
- Indices
- Index options
- Equity options

The model is intentionally independent of any market-data provider.

Version: 1.0
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Optional


@dataclass(frozen=True)
class OHLCV:
    """
    Standard OHLCV market data.

    All price fields are expressed in the instrument's native currency.
    Volume is the traded quantity when available.
    """

    open: float
    high: float
    low: float
    close: float
    volume: Optional[float] = None

    def __post_init__(self) -> None:
        """Validate OHLCV values."""

        values = {
            "open": self.open,
            "high": self.high,
            "low": self.low,
            "close": self.close,
        }

        for name, value in values.items():
            if value < 0:
                raise ValueError(f"{name} cannot be negative")

        if self.high < self.low:
            raise ValueError("high cannot be lower than low")

        if self.high < self.open or self.high < self.close:
            raise ValueError("high must be >= open and close")

        if self.low > self.open or self.low > self.close:
            raise ValueError("low must be <= open and close")

        if self.volume is not None and self.volume < 0:
            raise ValueError("volume cannot be negative")


@dataclass(frozen=True)
class MarketSnapshot:
    """
    Current or historical market snapshot for an instrument.

    This is the common market-data object consumed by the feature engine.
    """

    timestamp: datetime
    price: float
    previous_close: Optional[float] = None
    ohlcv: Optional[OHLCV] = None

    def __post_init__(self) -> None:
        """Validate snapshot values."""

        if self.price < 0:
            raise ValueError("price cannot be negative")

        if self.previous_close is not None and self.previous_close < 0:
            raise ValueError("previous_close cannot be negative")

    @property
    def change(self) -> Optional[float]:
        """Return absolute price change from previous close."""

        if self.previous_close is None:
            return None

        return self.price - self.previous_close

    @property
    def change_pct(self) -> Optional[float]:
        """Return percentage price change from previous close."""

        if self.previous_close is None or self.previous_close == 0:
            return None

        return (self.change / self.previous_close) * 100

    @property
    def volume(self) -> Optional[float]:
        """Return traded volume when available."""

        if self.ohlcv is None:
            return None

        return self.ohlcv.volume

    @property
    def high(self) -> Optional[float]:
        """Return session high when available."""

        if self.ohlcv is None:
            return None

        return self.ohlcv.high

    @property
    def low(self) -> Optional[float]:
        """Return session low when available."""

        if self.ohlcv is None:
            return None

        return self.ohlcv.low

    @property
    def open(self) -> Optional[float]:
        """Return session open when available."""

        if self.ohlcv is None:
            return None

        return self.ohlcv.open


@dataclass(frozen=True)
class OptionMarketSnapshot:
    """
    Option-specific market information.

    This extends the standardized market snapshot with derivatives data.
    """

    market: MarketSnapshot

    open_interest: Optional[float] = None
    oi_change: Optional[float] = None
    implied_volatility: Optional[float] = None

    def __post_init__(self) -> None:
        """Validate option market fields."""

        if self.open_interest is not None and self.open_interest < 0:
            raise ValueError("open_interest cannot be negative")

        if self.implied_volatility is not None and self.implied_volatility < 0:
            raise ValueError("implied_volatility cannot be negative")

    @property
    def price(self) -> float:
        """Return option premium."""

        return self.market.price

    @property
    def change(self) -> Optional[float]:
        """Return premium change."""

        return self.market.change

    @property
    def change_pct(self) -> Optional[float]:
        """Return premium percentage change."""

        return self.market.change_pct

    @property
    def volume(self) -> Optional[float]:
        """Return option volume."""

        return self.market.volume