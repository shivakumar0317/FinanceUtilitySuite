"""
Finance Utility Suite
SENSEX Option Chain Snapshot

Immutable chain-level research snapshot. Groups SENSEX spot, ATM,
expiry, and the individual CE/PE MarketSnapshot observations.

Data-only: no trading recommendation or order logic.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from core.services.options.market_snapshot import MarketSnapshot


@dataclass(frozen=True, slots=True)
class SensexOptionChainSnapshot:
    """Immutable point-in-time SENSEX option-chain observation."""

    captured_at: datetime
    expiry: str
    spot: float
    atm_strike: float
    strike_step: float
    below_atm: int
    above_atm: int
    snapshots: tuple[MarketSnapshot, ...]


    def __post_init__(self) -> None:
        """Validate the chain capture timestamp."""
        if not isinstance(self.captured_at, datetime):
            raise ValueError("captured_at must be a datetime.")

        if (
            self.captured_at.tzinfo is None
            or self.captured_at.utcoffset() is None
        ):
            raise ValueError(
                "captured_at must be timezone-aware."
            )

    @property
    def capture_id(self) -> str:
        """Return a stable chain snapshot identifier."""
        return (
            f"SENSEX:{self.expiry}:"
            f"{self.captured_at.isoformat()}"
        )

    @property
    def strike_count(self) -> int:
        """Return the number of unique strikes captured."""
        return len(
            {
                snapshot.strike
                for snapshot in self.snapshots
                if snapshot.strike is not None
            }
        )

    @property
    def contract_count(self) -> int:
        """Return the number of option observations."""
        return len(self.snapshots)

    @property
    def ce_snapshots(self) -> tuple[MarketSnapshot, ...]:
        """Return CE observations."""
        return tuple(
            snapshot
            for snapshot in self.snapshots
            if snapshot.option_type == "CE"
        )

    @property
    def pe_snapshots(self) -> tuple[MarketSnapshot, ...]:
        """Return PE observations."""
        return tuple(
            snapshot
            for snapshot in self.snapshots
            if snapshot.option_type == "PE"
        )

    @property
    def atm_ce(self) -> MarketSnapshot | None:
        """Return the ATM CE observation, if captured."""
        return next(
            (
                snapshot
                for snapshot in self.ce_snapshots
                if snapshot.strike == self.atm_strike
            ),
            None,
        )

    @property
    def atm_pe(self) -> MarketSnapshot | None:
        """Return the ATM PE observation, if captured."""
        return next(
            (
                snapshot
                for snapshot in self.pe_snapshots
                if snapshot.strike == self.atm_strike
            ),
            None,
        )

    @property
    def atm_straddle_ltp(self) -> float | None:
        """Return ATM CE + PE LTP when both are available."""
        ce = self.atm_ce
        pe = self.atm_pe

        if ce is None or pe is None:
            return None

        if ce.ltp is None or pe.ltp is None:
            return None

        return float(ce.ltp + pe.ltp)

    def to_dict(self) -> dict[str, Any]:
        """Return chain metadata and serialized option observations."""
        return {
            "capture_id": self.capture_id,
            "captured_at": self.captured_at.isoformat(),
            "expiry": self.expiry,
            "spot": self.spot,
            "atm_strike": self.atm_strike,
            "strike_step": self.strike_step,
            "below_atm": self.below_atm,
            "above_atm": self.above_atm,
            "strike_count": self.strike_count,
            "contract_count": self.contract_count,
            "atm_straddle_ltp": self.atm_straddle_ltp,
            "snapshots": [
                snapshot.to_dict()
                for snapshot in self.snapshots
            ],
        }

    @classmethod
    def from_capture_result(
        cls,
        *,
        captured_at: datetime,
        expiry: str,
        spot: float,
        atm_strike: float,
        strike_step: float,
        below_atm: int,
        above_atm: int,
        snapshots: tuple[MarketSnapshot, ...],
    ) -> "SensexOptionChainSnapshot":
        """Build a chain snapshot from a completed capture."""
        if not snapshots:
            raise ValueError("At least one option snapshot is required.")

        return cls(
            captured_at=captured_at,
            expiry=expiry,
            spot=float(spot),
            atm_strike=float(atm_strike),
            strike_step=float(strike_step),
            below_atm=int(below_atm),
            above_atm=int(above_atm),
            snapshots=tuple(snapshots),
        )
