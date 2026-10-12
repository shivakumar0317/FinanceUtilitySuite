"""
Finance Utility Suite
Trading Recommendation System - Market Universe

Defines the supported trading universe for:
- Equities
- Indices
- Index options
- Equity options

This module defines instruments only.
It does NOT load market prices or option-chain data.

Version: 1.0
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Iterable

from .instrument_models import (
    Exchange,
    Instrument,
    InstrumentType,
    OptionType,
)


@dataclass(frozen=True)
class UniverseConfig:
    """Configuration for the trading universe."""

    equities: tuple[str, ...] = ()
    indices: tuple[str, ...] = ()

    include_index_options: bool = True
    include_equity_options: bool = False

    exchange: Exchange = Exchange.NSE


class MarketUniverse:
    """
    Builds standardized Instrument objects.

    The universe is intentionally independent of market-data providers.
    """

    DEFAULT_INDICES: tuple[str, ...] = (
        "NIFTY",
        "BANKNIFTY",
        "FINNIFTY",
    )

    DEFAULT_BSE_INDICES: tuple[str, ...] = (
        "SENSEX",
    )

    def __init__(
        self,
        config: UniverseConfig | None = None,
    ) -> None:
        self.config = config or UniverseConfig(
            indices=self.DEFAULT_INDICES,
        )

    def equities(self) -> list[Instrument]:
        """Return configured equity instruments."""

        return [
            Instrument(
                symbol=symbol,
                instrument_type=InstrumentType.EQUITY,
                exchange=self.config.exchange,
            )
            for symbol in self.config.equities
        ]

    def indices(self) -> list[Instrument]:
        """Return configured index instruments."""

        return [
            Instrument(
                symbol=symbol,
                instrument_type=InstrumentType.INDEX,
                exchange=self.config.exchange,
            )
            for symbol in self.config.indices
        ]

    def index_options(
        self,
        symbol: str,
        expiry: date,
        strikes: Iterable[float],
    ) -> list[Instrument]:
        """
        Build CE and PE contracts for an index.

        Both option sides are generated for every strike.
        """

        instruments: list[Instrument] = []

        for strike in strikes:
            instruments.append(
                Instrument(
                    symbol=symbol,
                    instrument_type=InstrumentType.INDEX_OPTION,
                    exchange=self.config.exchange,
                    expiry=expiry,
                    strike=float(strike),
                    option_type=OptionType.CE,
                )
            )

            instruments.append(
                Instrument(
                    symbol=symbol,
                    instrument_type=InstrumentType.INDEX_OPTION,
                    exchange=self.config.exchange,
                    expiry=expiry,
                    strike=float(strike),
                    option_type=OptionType.PE,
                )
            )

        return instruments

    def equity_options(
        self,
        symbol: str,
        expiry: date,
        strikes: Iterable[float],
    ) -> list[Instrument]:
        """
        Build CE and PE contracts for an equity.
        """

        instruments: list[Instrument] = []

        for strike in strikes:
            instruments.append(
                Instrument(
                    symbol=symbol,
                    instrument_type=InstrumentType.EQUITY_OPTION,
                    exchange=self.config.exchange,
                    expiry=expiry,
                    strike=float(strike),
                    option_type=OptionType.CE,
                )
            )

            instruments.append(
                Instrument(
                    symbol=symbol,
                    instrument_type=InstrumentType.EQUITY_OPTION,
                    exchange=self.config.exchange,
                    expiry=expiry,
                    strike=float(strike),
                    option_type=OptionType.PE,
                )
            )

        return instruments

    def all_cash_instruments(self) -> list[Instrument]:
        """Return equities and indices."""

        return self.equities() + self.indices()

    def count(self) -> int:
        """Return number of configured cash instruments."""

        return len(self.config.equities) + len(self.config.indices)


def create_default_universe(
    equities: Iterable[str] = (),
) -> MarketUniverse:
    """
    Create the default NSE trading universe.

    Default indices:
    - NIFTY
    - BANKNIFTY
    - FINNIFTY
    """

    config = UniverseConfig(
        equities=tuple(equities),
        indices=MarketUniverse.DEFAULT_INDICES,
        include_index_options=True,
        include_equity_options=False,
        exchange=Exchange.NSE,
    )

    return MarketUniverse(config)


def create_bse_index_universe() -> MarketUniverse:
    """Create the default BSE index universe."""

    config = UniverseConfig(
        equities=(),
        indices=MarketUniverse.DEFAULT_BSE_INDICES,
        include_index_options=True,
        include_equity_options=False,
        exchange=Exchange.BSE,
    )

    return MarketUniverse(config)