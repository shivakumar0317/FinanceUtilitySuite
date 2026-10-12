"""
Finance Utility Suite
Instrument Feature Engine

Routes market data through the appropriate feature engines based on
instrument type.

Supported instruments:
- EQUITY
- INDEX
- INDEX_OPTION
- EQUITY_OPTION

Version: 1.0
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import pandas as pd

from .feature_models import FeatureSnapshot, OptionFeatures
from .instrument_models import Instrument, InstrumentType
from .market_feature_engine import MarketFeatureEngine


@dataclass(frozen=True)
class OptionMarketData:
    """
    Derivatives-specific market data required to build option features.
    """

    open_interest: Optional[float] = None
    oi_change: Optional[float] = None
    implied_volatility: Optional[float] = None
    call_put_ratio: Optional[float] = None
    option_volume: Optional[float] = None
    option_volume_ratio: Optional[float] = None


class InstrumentFeatureEngine:
    """
    Unified feature engine for all supported trading instruments.

    Equity and index instruments use market features.

    Option instruments use market features plus option-specific features.
    """

    OPTION_TYPES = {
        InstrumentType.INDEX_OPTION,
        InstrumentType.EQUITY_OPTION,
    }

    def __init__(
        self,
        market_engine: Optional[MarketFeatureEngine] = None,
    ) -> None:
        self.market_engine = market_engine or MarketFeatureEngine()

    def calculate(
        self,
        instrument: Instrument,
        market_data: pd.DataFrame,
        *,
        option_data: Optional[OptionMarketData] = None,
        underlying_price: Optional[float] = None,
        feature_quality_score: float = 0.0,
    ) -> FeatureSnapshot:
        """
        Calculate a unified FeatureSnapshot.

        Parameters
        ----------
        instrument:
            Instrument being analysed.

        market_data:
            OHLCV dataframe.

        option_data:
            Option-specific market information. Required for meaningful
            option analysis, but the engine can still create a snapshot
            when some values are unavailable.

        underlying_price:
            Current underlying price used for strike-distance calculations.

        feature_quality_score:
            Overall quality score assigned to the resulting snapshot.
        """

        technical = self.market_engine.calculate(market_data)

        if not self.is_option(instrument):
            return FeatureSnapshot(
                technical=technical,
                option=None,
                feature_quality_score=feature_quality_score,
            )

        option_features = self._build_option_features(
            instrument=instrument,
            option_data=option_data,
            underlying_price=underlying_price,
        )

        return FeatureSnapshot(
            technical=technical,
            option=option_features,
            feature_quality_score=feature_quality_score,
        )

    @classmethod
    def is_option(cls, instrument: Instrument) -> bool:
        """Return True when the instrument is an option."""

        return instrument.instrument_type in cls.OPTION_TYPES

    def _build_option_features(
        self,
        *,
        instrument: Instrument,
        option_data: Optional[OptionMarketData],
        underlying_price: Optional[float],
    ) -> OptionFeatures:
        """
        Build derivative-specific features from instrument metadata
        and current option market data.
        """

        if not self.is_option(instrument):
            raise ValueError(
                "Option features requested for a non-option instrument"
            )

        if instrument.expiry is None:
            raise ValueError(
                f"Option instrument {instrument.symbol} is missing expiry"
            )

        if instrument.strike is None:
            raise ValueError(
                f"Option instrument {instrument.symbol} is missing strike"
            )

        option_data = option_data or OptionMarketData()

        days_to_expiry = instrument.days_to_expiry()

        strike_distance_points: Optional[float] = None
        strike_distance_pct: Optional[float] = None

        if underlying_price is not None:
            strike_distance_points = round(
                float(instrument.strike) - float(underlying_price),
                4,
            )

            if underlying_price != 0:
                strike_distance_pct = round(
                    (
                        abs(
                            float(instrument.strike)
                            - float(underlying_price)
                        )
                        / abs(float(underlying_price))
                    )
                    * 100,
                    4,
                )

        oi_change_pct: Optional[float] = None

        if (
            option_data.open_interest is not None
            and option_data.oi_change is not None
            and option_data.open_interest != 0
        ):
            previous_oi = (
                float(option_data.open_interest)
                - float(option_data.oi_change)
            )

            if previous_oi != 0:
                oi_change_pct = round(
                    (float(option_data.oi_change) / abs(previous_oi))
                    * 100,
                    4,
                )

        return OptionFeatures(
            days_to_expiry=days_to_expiry,
            strike=float(instrument.strike),
            underlying_price=underlying_price,
            strike_distance_points=strike_distance_points,
            strike_distance_pct=strike_distance_pct,
            open_interest=option_data.open_interest,
            oi_change=option_data.oi_change,
            oi_change_pct=oi_change_pct,
            implied_volatility=option_data.implied_volatility,
            call_put_ratio=option_data.call_put_ratio,
            option_volume=option_data.option_volume,
            option_volume_ratio=option_data.option_volume_ratio,
        )