"""
Descriptive comparison of two frozen SENSEX option-chain snapshots.

This module intentionally contains no BUY/SELL/WATCH/NO-TRADE logic.
It reports only observed changes between two chain snapshots.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from core.services.options.market_snapshot import MarketSnapshot
from core.services.options.sensex_option_chain_snapshot import (
    SensexOptionChainSnapshot,
)


@dataclass(frozen=True, slots=True)
class StrikeChange:
    """Observed CE/PE changes for one strike."""

    strike: float
    ce_ltp_before: float | None
    ce_ltp_after: float | None
    ce_ltp_change: float | None
    pe_ltp_before: float | None
    pe_ltp_after: float | None
    pe_ltp_change: float | None
    ce_oi_before: float | None
    ce_oi_after: float | None
    ce_oi_change: float | None
    pe_oi_before: float | None
    pe_oi_after: float | None
    pe_oi_change: float | None
    ce_volume_before: float | None
    ce_volume_after: float | None
    ce_volume_change: float | None
    pe_volume_before: float | None
    pe_volume_after: float | None
    pe_volume_change: float | None

    def to_dict(self) -> dict[str, Any]:
        """Return a serializable representation."""
        return {
            "strike": self.strike,
            "ce_ltp_before": self.ce_ltp_before,
            "ce_ltp_after": self.ce_ltp_after,
            "ce_ltp_change": self.ce_ltp_change,
            "pe_ltp_before": self.pe_ltp_before,
            "pe_ltp_after": self.pe_ltp_after,
            "pe_ltp_change": self.pe_ltp_change,
            "ce_oi_before": self.ce_oi_before,
            "ce_oi_after": self.ce_oi_after,
            "ce_oi_change": self.ce_oi_change,
            "pe_oi_before": self.pe_oi_before,
            "pe_oi_after": self.pe_oi_after,
            "pe_oi_change": self.pe_oi_change,
            "ce_volume_before": self.ce_volume_before,
            "ce_volume_after": self.ce_volume_after,
            "ce_volume_change": self.ce_volume_change,
            "pe_volume_before": self.pe_volume_before,
            "pe_volume_after": self.pe_volume_after,
            "pe_volume_change": self.pe_volume_change,
        }


@dataclass(frozen=True, slots=True)
class SensexOptionChainComparison:
    """Descriptive changes between two frozen chain snapshots."""

    earlier: SensexOptionChainSnapshot
    later: SensexOptionChainSnapshot
    spot_change: float
    atm_change: float
    atm_ce_ltp_before: float | None
    atm_ce_ltp_after: float | None
    atm_ce_ltp_change: float | None
    atm_pe_ltp_before: float | None
    atm_pe_ltp_after: float | None
    atm_pe_ltp_change: float | None
    atm_straddle_before: float | None
    atm_straddle_after: float | None
    atm_straddle_change: float | None
    strike_changes: tuple[StrikeChange, ...]

    @property
    def elapsed_seconds(self) -> float:
        """Elapsed time between the two captures."""
        return (
            self.later.captured_at - self.earlier.captured_at
        ).total_seconds()

    @property
    def common_strikes(self) -> tuple[float, ...]:
        """Strikes present in both snapshots."""
        return tuple(
            change.strike
            for change in self.strike_changes
        )

    def to_dict(self) -> dict[str, Any]:
        """Return a serializable comparison summary."""
        return {
            "earlier_capture_id": self.earlier.capture_id,
            "later_capture_id": self.later.capture_id,
            "earlier_captured_at": (
                self.earlier.captured_at.isoformat()
            ),
            "later_captured_at": (
                self.later.captured_at.isoformat()
            ),
            "elapsed_seconds": self.elapsed_seconds,
            "expiry": self.later.expiry,
            "spot_before": self.earlier.spot,
            "spot_after": self.later.spot,
            "spot_change": self.spot_change,
            "atm_before": self.earlier.atm_strike,
            "atm_after": self.later.atm_strike,
            "atm_change": self.atm_change,
            "atm_ce_ltp_before": self.atm_ce_ltp_before,
            "atm_ce_ltp_after": self.atm_ce_ltp_after,
            "atm_ce_ltp_change": self.atm_ce_ltp_change,
            "atm_pe_ltp_before": self.atm_pe_ltp_before,
            "atm_pe_ltp_after": self.atm_pe_ltp_after,
            "atm_pe_ltp_change": self.atm_pe_ltp_change,
            "atm_straddle_before": self.atm_straddle_before,
            "atm_straddle_after": self.atm_straddle_after,
            "atm_straddle_change": self.atm_straddle_change,
            "strike_changes": [
                change.to_dict()
                for change in self.strike_changes
            ],
        }


class SensexOptionChainComparator:
    """Build descriptive comparisons between two chain snapshots."""

    @classmethod
    def compare(
        cls,
        earlier: SensexOptionChainSnapshot,
        later: SensexOptionChainSnapshot,
    ) -> SensexOptionChainComparison:
        """Compare two chain snapshots without producing a trade signal."""
        cls._validate_pair(earlier, later)

        earlier_ce = cls._by_strike(
            earlier.ce_snapshots
        )
        later_ce = cls._by_strike(
            later.ce_snapshots
        )
        earlier_pe = cls._by_strike(
            earlier.pe_snapshots
        )
        later_pe = cls._by_strike(
            later.pe_snapshots
        )

        common_strikes = sorted(
            set(earlier_ce)
            & set(later_ce)
            & set(earlier_pe)
            & set(later_pe)
        )

        strike_changes = tuple(
            cls._strike_change(
                strike,
                earlier_ce[strike],
                later_ce[strike],
                earlier_pe[strike],
                later_pe[strike],
            )
            for strike in common_strikes
        )

        earlier_atm_ce = earlier.atm_ce
        later_atm_ce = later.atm_ce
        earlier_atm_pe = earlier.atm_pe
        later_atm_pe = later.atm_pe

        earlier_straddle = earlier.atm_straddle_ltp
        later_straddle = later.atm_straddle_ltp

        return SensexOptionChainComparison(
            earlier=earlier,
            later=later,
            spot_change=later.spot - earlier.spot,
            atm_change=(
                later.atm_strike
                - earlier.atm_strike
            ),
            atm_ce_ltp_before=cls._ltp(earlier_atm_ce),
            atm_ce_ltp_after=cls._ltp(later_atm_ce),
            atm_ce_ltp_change=cls._change(
                cls._ltp(earlier_atm_ce),
                cls._ltp(later_atm_ce),
            ),
            atm_pe_ltp_before=cls._ltp(earlier_atm_pe),
            atm_pe_ltp_after=cls._ltp(later_atm_pe),
            atm_pe_ltp_change=cls._change(
                cls._ltp(earlier_atm_pe),
                cls._ltp(later_atm_pe),
            ),
            atm_straddle_before=earlier_straddle,
            atm_straddle_after=later_straddle,
            atm_straddle_change=cls._change(
                earlier_straddle,
                later_straddle,
            ),
            strike_changes=strike_changes,
        )

    @staticmethod
    def _validate_pair(
        earlier: SensexOptionChainSnapshot,
        later: SensexOptionChainSnapshot,
    ) -> None:
        if earlier.expiry != later.expiry:
            raise ValueError(
                "Cannot compare different expiries: "
                f"{earlier.expiry} vs {later.expiry}"
            )

        if later.captured_at <= earlier.captured_at:
            raise ValueError(
                "Later snapshot must be captured after "
                "the earlier snapshot."
            )

        if earlier.strike_step != later.strike_step:
            raise ValueError(
                "Cannot compare snapshots with different "
                "strike steps."
            )

    @staticmethod
    def _by_strike(
        snapshots: tuple[MarketSnapshot, ...],
    ) -> dict[float, MarketSnapshot]:
        result: dict[float, MarketSnapshot] = {}

        for snapshot in snapshots:
            if snapshot.strike is not None:
                result[float(snapshot.strike)] = snapshot

        return result

    @classmethod
    def _strike_change(
        cls,
        strike: float,
        ce_before: MarketSnapshot,
        ce_after: MarketSnapshot,
        pe_before: MarketSnapshot,
        pe_after: MarketSnapshot,
    ) -> StrikeChange:
        ce_before_ltp = cls._ltp(ce_before)
        ce_after_ltp = cls._ltp(ce_after)
        pe_before_ltp = cls._ltp(pe_before)
        pe_after_ltp = cls._ltp(pe_after)

        ce_before_oi = cls._numeric_attr(
            ce_before,
            "open_interest",
        )
        ce_after_oi = cls._numeric_attr(
            ce_after,
            "open_interest",
        )
        pe_before_oi = cls._numeric_attr(
            pe_before,
            "open_interest",
        )
        pe_after_oi = cls._numeric_attr(
            pe_after,
            "open_interest",
        )

        ce_before_volume = cls._numeric_attr(
            ce_before,
            "volume",
        )
        ce_after_volume = cls._numeric_attr(
            ce_after,
            "volume",
        )
        pe_before_volume = cls._numeric_attr(
            pe_before,
            "volume",
        )
        pe_after_volume = cls._numeric_attr(
            pe_after,
            "volume",
        )

        return StrikeChange(
            strike=strike,
            ce_ltp_before=ce_before_ltp,
            ce_ltp_after=ce_after_ltp,
            ce_ltp_change=cls._change(
                ce_before_ltp,
                ce_after_ltp,
            ),
            pe_ltp_before=pe_before_ltp,
            pe_ltp_after=pe_after_ltp,
            pe_ltp_change=cls._change(
                pe_before_ltp,
                pe_after_ltp,
            ),
            ce_oi_before=ce_before_oi,
            ce_oi_after=ce_after_oi,
            ce_oi_change=cls._change(
                ce_before_oi,
                ce_after_oi,
            ),
            pe_oi_before=pe_before_oi,
            pe_oi_after=pe_after_oi,
            pe_oi_change=cls._change(
                pe_before_oi,
                pe_after_oi,
            ),
            ce_volume_before=ce_before_volume,
            ce_volume_after=ce_after_volume,
            ce_volume_change=cls._change(
                ce_before_volume,
                ce_after_volume,
            ),
            pe_volume_before=pe_before_volume,
            pe_volume_after=pe_after_volume,
            pe_volume_change=cls._change(
                pe_before_volume,
                pe_after_volume,
            ),
        )

    @staticmethod
    def _ltp(
        snapshot: MarketSnapshot | None,
    ) -> float | None:
        return None if snapshot is None else snapshot.ltp

    @staticmethod
    def _numeric_attr(
        snapshot: MarketSnapshot,
        name: str,
    ) -> float | None:
        value = getattr(snapshot, name, None)

        if value is None:
            return None

        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _change(
        before: float | None,
        after: float | None,
    ) -> float | None:
        if before is None or after is None:
            return None

        return after - before
