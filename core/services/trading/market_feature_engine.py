"""
Finance Utility Suite
Trading Recommendation Engine - Market Feature Engine

Converts OHLCV market data into standardized TechnicalFeatures.

Supported instruments:
- Equity
- Index
- Any OHLCV-compatible market instrument

No exchange-specific or symbol-specific logic belongs here.

Version: 1.0
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import pandas as pd

from core.services.trading.feature_models import (
    MarketRegime,
    MomentumState,
    TechnicalFeatures,
    TrendDirection,
    VolatilityState,
)


@dataclass(frozen=True)
class MarketFeatureConfig:
    """Configuration for technical feature calculations."""

    trend_fast_period: int = 20
    trend_slow_period: int = 50

    momentum_period: int = 14

    volatility_period: int = 20

    support_period: int = 20
    resistance_period: int = 20

    volume_period: int = 20

    relative_strength_period: int = 14

    high_volatility_threshold: float = 1.5
    extreme_volatility_threshold: float = 2.0

    strong_volume_threshold: float = 1.5
    weak_volume_threshold: float = 0.75

    bullish_rsi_threshold: float = 60.0
    bearish_rsi_threshold: float = 40.0

    def __post_init__(self) -> None:
        """Validate configuration."""

        periods = {
            "trend_fast_period": self.trend_fast_period,
            "trend_slow_period": self.trend_slow_period,
            "momentum_period": self.momentum_period,
            "volatility_period": self.volatility_period,
            "support_period": self.support_period,
            "resistance_period": self.resistance_period,
            "volume_period": self.volume_period,
            "relative_strength_period": self.relative_strength_period,
        }

        for name, value in periods.items():
            if value <= 0:
                raise ValueError(f"{name} must be greater than zero")

        if self.trend_fast_period >= self.trend_slow_period:
            raise ValueError(
                "trend_fast_period must be smaller than trend_slow_period"
            )

        if self.high_volatility_threshold <= 1:
            raise ValueError(
                "high_volatility_threshold must be greater than 1"
            )

        if self.extreme_volatility_threshold <= (
            self.high_volatility_threshold
        ):
            raise ValueError(
                "extreme_volatility_threshold must be greater "
                "than high_volatility_threshold"
            )


class MarketFeatureEngine:
    """
    Calculate standardized technical features from OHLCV data.

    Expected columns:
        open
        high
        low
        close
        volume

    Column matching is case-insensitive.
    """

    REQUIRED_COLUMNS = (
        "open",
        "high",
        "low",
        "close",
        "volume",
    )

    def __init__(
        self,
        config: Optional[MarketFeatureConfig] = None,
    ) -> None:
        self.config = config or MarketFeatureConfig()

    def calculate(
        self,
        data: pd.DataFrame,
    ) -> TechnicalFeatures:
        """
        Calculate technical features from OHLCV data.

        The latest row is used as the current market state.
        """

        frame = self._prepare_data(data)

        if frame.empty:
            return TechnicalFeatures()

        trend = self._calculate_trend(frame)
        momentum, relative_strength = self._calculate_momentum(frame)
        volatility = self._calculate_volatility(frame)

        support = self._calculate_support(frame)
        resistance = self._calculate_resistance(frame)

        volume_ratio = self._calculate_volume_ratio(frame)

        market_regime = self._calculate_market_regime(
            trend=trend,
            momentum=momentum,
            volatility=volatility,
            relative_strength=relative_strength,
        )

        current_price = self._latest_close(frame)

        distance_from_support_pct = self._distance_pct(
            current_price,
            support,
        )

        distance_from_resistance_pct = self._distance_pct(
            resistance,
            current_price,
        )

        return TechnicalFeatures(
            trend=trend,
            momentum=momentum,
            volatility=volatility,
            relative_strength=relative_strength,
            support=support,
            resistance=resistance,
            distance_from_support_pct=distance_from_support_pct,
            distance_from_resistance_pct=distance_from_resistance_pct,
            volume_ratio=volume_ratio,
            market_regime=market_regime,
        )

    def _prepare_data(self, data: pd.DataFrame) -> pd.DataFrame:
        """Validate and normalize OHLCV data."""

        if not isinstance(data, pd.DataFrame):
            raise TypeError("data must be a pandas DataFrame")

        if data.empty:
            return pd.DataFrame(
                columns=list(self.REQUIRED_COLUMNS)
            )

        frame = data.copy()

        normalized = {
            str(column).strip().lower(): column
            for column in frame.columns
        }

        missing = [
            column
            for column in self.REQUIRED_COLUMNS
            if column not in normalized
        ]

        if missing:
            raise ValueError(
                f"Missing required OHLCV columns: {missing}"
            )

        frame = frame.rename(
            columns={
                original: normalized_name
                for normalized_name, original in normalized.items()
            }
        )

        frame = frame[list(self.REQUIRED_COLUMNS)].copy()

        for column in self.REQUIRED_COLUMNS:
            frame[column] = pd.to_numeric(
                frame[column],
                errors="coerce",
            )

        frame = frame.dropna(
            subset=["open", "high", "low", "close"]
        )

        frame = frame[
            (frame["high"] >= frame["low"])
            & (frame["high"] >= frame["close"])
            & (frame["high"] >= frame["open"])
            & (frame["low"] <= frame["close"])
            & (frame["low"] <= frame["open"])
        ]

        return frame.reset_index(drop=True)

    def _calculate_trend(
        self,
        frame: pd.DataFrame,
    ) -> TrendDirection:
        """Determine trend using fast/slow moving averages."""

        fast = (
            frame["close"]
            .rolling(self.config.trend_fast_period)
            .mean()
        )

        slow = (
            frame["close"]
            .rolling(self.config.trend_slow_period)
            .mean()
        )

        if fast.dropna().empty or slow.dropna().empty:
            return TrendDirection.UNKNOWN

        fast_value = fast.iloc[-1]
        slow_value = slow.iloc[-1]
        price = frame["close"].iloc[-1]

        if pd.isna(fast_value) or pd.isna(slow_value):
            return TrendDirection.UNKNOWN

        if fast_value > slow_value and price > fast_value:
            return TrendDirection.BULLISH

        if fast_value < slow_value and price < fast_value:
            return TrendDirection.BEARISH

        return TrendDirection.SIDEWAYS

    def _calculate_momentum(
        self,
        frame: pd.DataFrame,
    ) -> tuple[MomentumState, Optional[float]]:
        """Calculate RSI-based momentum and relative strength."""

        rsi = self._calculate_rsi(
            frame["close"],
            self.config.relative_strength_period,
        )

        if rsi is None:
            return MomentumState.UNKNOWN, None

        if rsi >= 70:
            return MomentumState.STRONG_POSITIVE, rsi

        if rsi >= self.config.bullish_rsi_threshold:
            return MomentumState.POSITIVE, rsi

        if rsi <= 30:
            return MomentumState.STRONG_NEGATIVE, rsi

        if rsi <= self.config.bearish_rsi_threshold:
            return MomentumState.NEGATIVE, rsi

        return MomentumState.NEUTRAL, rsi

    @staticmethod
    def _calculate_rsi(
        close: pd.Series,
        period: int,
    ) -> Optional[float]:
        """Calculate Wilder-style RSI."""

        delta = close.diff()

        gain = delta.clip(lower=0)
        loss = -delta.clip(upper=0)

        average_gain = gain.ewm(
            alpha=1 / period,
            min_periods=period,
            adjust=False,
        ).mean()

        average_loss = loss.ewm(
            alpha=1 / period,
            min_periods=period,
            adjust=False,
        ).mean()

        if average_gain.empty or average_loss.empty:
            return None

        latest_gain = average_gain.iloc[-1]
        latest_loss = average_loss.iloc[-1]

        if pd.isna(latest_gain) or pd.isna(latest_loss):
            return None

        if latest_loss == 0:
            if latest_gain > 0:
                return 100.0

            return 50.0

        rs = latest_gain / latest_loss

        rsi = 100 - (100 / (1 + rs))

        return round(float(rsi), 2)

    def _calculate_volatility(
        self,
        frame: pd.DataFrame,
    ) -> VolatilityState:
        """Classify volatility using ATR relative to price."""

        if len(frame) < 2:
            return VolatilityState.UNKNOWN

        high = frame["high"]
        low = frame["low"]
        close = frame["close"]

        previous_close = close.shift(1)

        true_range = pd.concat(
            [
                high - low,
                (high - previous_close).abs(),
                (low - previous_close).abs(),
            ],
            axis=1,
        ).max(axis=1)

        atr = (
            true_range
            .rolling(self.config.volatility_period)
            .mean()
        )

        latest_atr = atr.iloc[-1]
        latest_close = close.iloc[-1]

        if pd.isna(latest_atr) or latest_close <= 0:
            return VolatilityState.UNKNOWN

        atr_pct = latest_atr / latest_close

        rolling_atr_pct = (
            atr / close
        ).dropna()

        if rolling_atr_pct.empty:
            return VolatilityState.UNKNOWN

        baseline = rolling_atr_pct.mean()

        if baseline <= 0:
            return VolatilityState.UNKNOWN

        ratio = atr_pct / baseline

        if ratio >= self.config.extreme_volatility_threshold:
            return VolatilityState.EXTREME

        if ratio >= self.config.high_volatility_threshold:
            return VolatilityState.HIGH

        if ratio <= 0.75:
            return VolatilityState.LOW

        return VolatilityState.NORMAL

    def _calculate_support(
        self,
        frame: pd.DataFrame,
    ) -> Optional[float]:
        """Calculate recent support."""

        if frame.empty:
            return None

        values = frame["low"].tail(
            self.config.support_period
        )

        if values.empty:
            return None

        return round(float(values.min()), 4)

    def _calculate_resistance(
        self,
        frame: pd.DataFrame,
    ) -> Optional[float]:
        """Calculate recent resistance."""

        if frame.empty:
            return None

        values = frame["high"].tail(
            self.config.resistance_period
        )

        if values.empty:
            return None

        return round(float(values.max()), 4)

    def _calculate_volume_ratio(
        self,
        frame: pd.DataFrame,
    ) -> Optional[float]:
        """Compare latest volume with average volume."""

        if frame.empty:
            return None

        latest_volume = frame["volume"].iloc[-1]

        if pd.isna(latest_volume) or latest_volume <= 0:
            return None

        average_volume = (
            frame["volume"]
            .rolling(self.config.volume_period)
            .mean()
            .iloc[-1]
        )

        if pd.isna(average_volume) or average_volume <= 0:
            return None

        return round(
            float(latest_volume / average_volume),
            4,
        )

    def _calculate_market_regime(
        self,
        *,
        trend: TrendDirection,
        momentum: MomentumState,
        volatility: VolatilityState,
        relative_strength: Optional[float],
    ) -> MarketRegime:
        """Determine broad market regime."""

        if volatility == VolatilityState.EXTREME:
            return MarketRegime.HIGH_VOLATILITY

        bullish_conditions = 0
        bearish_conditions = 0

        if trend == TrendDirection.BULLISH:
            bullish_conditions += 1
        elif trend == TrendDirection.BEARISH:
            bearish_conditions += 1

        if momentum in {
            MomentumState.POSITIVE,
            MomentumState.STRONG_POSITIVE,
        }:
            bullish_conditions += 1
        elif momentum in {
            MomentumState.NEGATIVE,
            MomentumState.STRONG_NEGATIVE,
        }:
            bearish_conditions += 1

        if relative_strength is not None:
            if relative_strength >= 55:
                bullish_conditions += 1
            elif relative_strength <= 45:
                bearish_conditions += 1

        if bullish_conditions >= 2:
            return MarketRegime.BULLISH

        if bearish_conditions >= 2:
            return MarketRegime.BEARISH

        return MarketRegime.RANGE_BOUND

    @staticmethod
    def _latest_close(
        frame: pd.DataFrame,
    ) -> Optional[float]:
        """Return latest close."""

        if frame.empty:
            return None

        value = frame["close"].iloc[-1]

        if pd.isna(value):
            return None

        return float(value)

    @staticmethod
    def _distance_pct(
        numerator_price: Optional[float],
        denominator_price: Optional[float],
    ) -> Optional[float]:
        """Calculate percentage distance between two prices."""

        if (
            numerator_price is None
            or denominator_price is None
            or denominator_price == 0
        ):
            return None

        return round(
            abs(numerator_price - denominator_price)
            / denominator_price
            * 100,
            4,
        )


__all__ = [
    "MarketFeatureConfig",
    "MarketFeatureEngine",
]