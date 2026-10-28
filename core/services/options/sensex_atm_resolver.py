"""
Finance Utility Suite
SENSEX ATM Resolver

Resolves the nearest SENSEX strike and a configurable strike window
around the ATM spot. This module is data/contract selection only.
It does not make trading decisions.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import floor, isfinite
from typing import Any

import pandas as pd

from core.services.options.angelone_scrip_master import AngelOneScripMaster
from core.services.options.sensex_spot_snapshot import SensexSpotSnapshot


@dataclass(frozen=True, slots=True)
class SensexStrikeWindow:
    """Immutable SENSEX strike selection result."""

    spot: float
    atm_strike: float
    strike_step: float
    strikes: tuple[float, ...]
    expiry: str
    below_atm: int
    above_atm: int

    @property
    def strike_count(self) -> int:
        return len(self.strikes)

    def to_dict(self) -> dict[str, Any]:
        return {
            "spot": self.spot,
            "atm_strike": self.atm_strike,
            "strike_step": self.strike_step,
            "strikes": list(self.strikes),
            "expiry": self.expiry,
            "below_atm": self.below_atm,
            "above_atm": self.above_atm,
            "strike_count": self.strike_count,
        }


class SensexATMResolver:
    """Resolve SENSEX ATM and nearby CE/PE contracts."""

    DEFAULT_STRIKE_STEP = 100.0

    def __init__(
        self,
        scrip_master: AngelOneScripMaster | None = None,
        *,
        strike_step: float = DEFAULT_STRIKE_STEP,
    ) -> None:
        try:
            normalized_step = float(strike_step)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                "strike_step must be a finite number greater than zero."
            ) from exc

        if not isfinite(normalized_step) or normalized_step <= 0:
            raise ValueError(
                "strike_step must be a finite number greater than zero."
            )

        self._scrip_master = (
            scrip_master if scrip_master is not None else AngelOneScripMaster()
        )

        if scrip_master is None:
            self._scrip_master.load_cached()

        self._strike_step = normalized_step

    @property
    def strike_step(self) -> float:
        return self._strike_step

    def calculate_atm(self, spot: float) -> float:
        """Return the nearest valid strike to the supplied SENSEX spot."""
        try:
            normalized_spot = float(spot)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                "SENSEX spot must be a finite number greater than zero."
            ) from exc

        if not isfinite(normalized_spot) or normalized_spot <= 0:
            raise ValueError(
                "SENSEX spot must be a finite number greater than zero."
            )

        lower = floor(normalized_spot / self._strike_step) * self._strike_step
        upper = lower + self._strike_step

        if (normalized_spot - lower) < (upper - normalized_spot):
            return float(lower)

        return float(upper)

    def build_strike_window(
        self,
        spot_snapshot: SensexSpotSnapshot,
        *,
        expiry: str,
        below_atm: int = 5,
        above_atm: int = 5,
    ) -> SensexStrikeWindow:
        """Build a configurable strike window around the calculated ATM."""
        if below_atm < 0 or above_atm < 0:
            raise ValueError("below_atm and above_atm cannot be negative.")

        if not expiry:
            raise ValueError("expiry is required.")

        atm = self.calculate_atm(spot_snapshot.spot)

        strikes = tuple(
            float(atm + offset * self._strike_step)
            for offset in range(-below_atm, above_atm + 1)
        )

        return SensexStrikeWindow(
            spot=spot_snapshot.spot,
            atm_strike=atm,
            strike_step=self._strike_step,
            strikes=strikes,
            expiry=expiry,
            below_atm=below_atm,
            above_atm=above_atm,
        )

    def resolve_option_contracts(
        self,
        window: SensexStrikeWindow,
    ) -> pd.DataFrame:
        """Resolve CE and PE contracts for every selected strike."""
        contracts = self._scrip_master.index_options(
            index_name="SENSEX",
            exchange_segment="BFO",
            expiry=window.expiry,
        )

        if contracts.empty:
            raise ValueError(
                f"No SENSEX BFO option contracts found for expiry {window.expiry}."
            )

        selected = contracts[
            contracts["strike"].isin(window.strikes)
            & contracts["option_type"].isin(["CE", "PE"])
        ].copy()

        if selected.empty:
            raise ValueError(
                f"No CE/PE contracts found for selected SENSEX strikes: "
                f"{list(window.strikes)}"
            )

        selected = selected.sort_values(
            ["strike", "option_type"],
            ascending=[True, True],
        ).reset_index(drop=True)

        expected_pairs = {
            (float(strike), option_type)
            for strike in window.strikes
            for option_type in ("CE", "PE")
        }

        actual_counts = (
            selected.groupby(["strike", "option_type"], dropna=False)
            .size()
            .to_dict()
        )

        invalid_pairs = {
            pair: actual_counts.get(pair, 0)
            for pair in expected_pairs
            if actual_counts.get(pair, 0) != 1
        }

        if invalid_pairs:
            raise ValueError(
                "Incomplete or duplicate SENSEX CE/PE contracts. "
                f"Each expected strike/type pair must occur exactly once. "
                f"Invalid pairs (strike, option_type): {invalid_pairs}"
            )

        return selected

    def resolve(
        self,
        spot_snapshot: SensexSpotSnapshot,
        *,
        expiry: str,
        below_atm: int = 5,
        above_atm: int = 5,
    ) -> tuple[SensexStrikeWindow, pd.DataFrame]:
        """Resolve the ATM window and its CE/PE contracts."""
        window = self.build_strike_window(
            spot_snapshot,
            expiry=expiry,
            below_atm=below_atm,
            above_atm=above_atm,
        )
        contracts = self.resolve_option_contracts(window)
        return window, contracts
