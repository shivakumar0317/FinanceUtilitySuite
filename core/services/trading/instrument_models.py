"""
Finance Utility Suite
Trading Recommendation Engine - Instrument Models

Defines the common instrument model used by:
- Equity shares
- Indices
- Index options
- Equity options

Version: 1.0
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from typing import Optional


class InstrumentType(StrEnum):
    """Supported financial instrument categories."""

    EQUITY = "EQUITY"
    INDEX = "INDEX"
    INDEX_OPTION = "INDEX_OPTION"
    EQUITY_OPTION = "EQUITY_OPTION"


class OptionType(StrEnum):
    """Option contract side."""

    CE = "CE"
    PE = "PE"


class Exchange(StrEnum):
    """Supported exchanges."""

    NSE = "NSE"
    BSE = "BSE"


@dataclass(frozen=True)
class Instrument:
    """
    Common representation of a tradable instrument.

    Examples
    --------
    Equity:
        Instrument(
            symbol="RELIANCE",
            instrument_type=InstrumentType.EQUITY,
            exchange=Exchange.NSE,
        )

    Index:
        Instrument(
            symbol="NIFTY",
            instrument_type=InstrumentType.INDEX,
            exchange=Exchange.NSE,
        )

    Index option:
        Instrument(
            symbol="NIFTY",
            instrument_type=InstrumentType.INDEX_OPTION,
            exchange=Exchange.NSE,
            expiry=date(2026, 10, 8),
            strike=26000,
            option_type=OptionType.CE,
        )
    """

    symbol: str
    instrument_type: InstrumentType
    exchange: Exchange
    symbol_token: str | None = None

    # Option-specific fields.
    expiry: Optional[date] = None
    strike: Optional[float] = None
    option_type: Optional[OptionType] = None

    def __post_init__(self) -> None:
        """Validate the instrument definition."""

        if not self.symbol or not self.symbol.strip():
            raise ValueError("symbol must not be empty")

        if self.instrument_type in (
            InstrumentType.INDEX_OPTION,
            InstrumentType.EQUITY_OPTION,
        ):
            if self.expiry is None:
                raise ValueError("option instruments require expiry")

            if self.strike is None:
                raise ValueError("option instruments require strike")

            if self.option_type is None:
                raise ValueError("option instruments require option_type")

        else:
            if any(
                value is not None
                for value in (self.expiry, self.strike, self.option_type)
            ):
                raise ValueError(
                    "expiry, strike and option_type are only valid "
                    "for option instruments"
                )

    @property
    def is_equity(self) -> bool:
        """Return True for equity instruments."""

        return self.instrument_type == InstrumentType.EQUITY

    @property
    def is_index(self) -> bool:
        """Return True for index instruments."""

        return self.instrument_type == InstrumentType.INDEX

    @property
    def is_option(self) -> bool:
        """Return True for option instruments."""

        return self.instrument_type in (
            InstrumentType.INDEX_OPTION,
            InstrumentType.EQUITY_OPTION,
        )

    @property
    def is_index_option(self) -> bool:
        """Return True for index options."""

        return self.instrument_type == InstrumentType.INDEX_OPTION

    @property
    def is_equity_option(self) -> bool:
        """Return True for equity options."""

        return self.instrument_type == InstrumentType.EQUITY_OPTION

    @property
    def display_name(self) -> str:
        """Return a human-readable instrument name."""

        if not self.is_option:
            return self.symbol

        expiry_text = self.expiry.strftime("%Y-%m-%d") if self.expiry else ""
        strike_text = f"{self.strike:g}" if self.strike is not None else ""
        option_text = self.option_type.value if self.option_type else ""

        return f"{self.symbol} {expiry_text} {strike_text} {option_text}"

    def days_to_expiry(self, as_of: date | None = None) -> int | None:
        """
        Calculate calendar days remaining until expiry.

        Returns None for non-option instruments.
        """

        if not self.is_option or self.expiry is None:
            return None

        reference_date = as_of or date.today()
        return (self.expiry - reference_date).days