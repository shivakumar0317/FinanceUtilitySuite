"""
SENSEX Option Chain Snapshot Repository.

Parquet-backed persistence for complete immutable
SensexOptionChainSnapshot objects.

This repository is intentionally separate from:
- MarketSnapshotRepository: individual option observations
- portfolio/RMS SnapshotRepository: portfolio-level snapshots

One file represents one complete frozen SENSEX option-chain capture.
"""

from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

from core.services.options.market_snapshot import MarketSnapshot
from core.services.options.sensex_option_chain_snapshot import (
    SensexOptionChainSnapshot,
)


class SensexOptionChainSnapshotRepository:
    """Persist complete SENSEX option-chain snapshots as Parquet."""

    DEFAULT_ROOT = Path("data") / "sensex_option_chain_snapshots"

    def __init__(self, root: str | Path | None = None) -> None:
        self._root = Path(root) if root is not None else self.DEFAULT_ROOT
        self._root.mkdir(parents=True, exist_ok=True)

    @property
    def root(self) -> Path:
        """Return the repository root."""
        return self._root

    def save(self, snapshot: SensexOptionChainSnapshot) -> Path:
        """
        Save one complete chain snapshot.

        A deterministic filename based on capture_id is used so that
        the same logical capture is not silently duplicated.
        """
        capture_id = snapshot.capture_id
        safe_id = self._safe_filename(capture_id)

        date_folder = self._root / snapshot.captured_at.strftime(
            "%Y-%m-%d"
        )
        date_folder.mkdir(parents=True, exist_ok=True)

        path = date_folder / f"{safe_id}.parquet"

        dataframe = self._to_dataframe(snapshot)
        dataframe.to_parquet(path, index=False)

        return path

    def load(
        self,
        capture_id: str,
    ) -> SensexOptionChainSnapshot:
        """Load one complete chain snapshot by capture_id."""
        path = self._find_path(capture_id)

        if path is None:
            raise FileNotFoundError(
                f"Chain snapshot not found: {capture_id}"
            )

        dataframe = pd.read_parquet(path)

        if dataframe.empty:
            raise ValueError(
                f"Chain snapshot file is empty: {path}"
            )

        return self._from_dataframe(dataframe)

    def list_snapshots(
        self,
    ) -> list[SensexOptionChainSnapshot]:
        """Load all complete chain snapshots."""
        paths = sorted(
            self._root.rglob("*.parquet"),
            key=lambda item: item.stat().st_mtime,
            reverse=True,
        )

        snapshots: list[SensexOptionChainSnapshot] = []

        for path in paths:
            try:
                dataframe = pd.read_parquet(path)

                if dataframe.empty:
                    continue

                snapshots.append(
                    self._from_dataframe(dataframe)
                )
            except (OSError, ValueError, KeyError, TypeError):
                # A malformed file should not prevent discovery of
                # otherwise valid historical captures.
                continue

        return snapshots

    def latest(self) -> SensexOptionChainSnapshot | None:
        """Return the most recently modified complete chain."""
        snapshots = self.list_snapshots()

        if not snapshots:
            return None

        return max(
            snapshots,
            key=lambda snapshot: snapshot.captured_at,
        )

    def count(self) -> int:
        """Return the number of stored chain snapshot files."""
        return sum(
            1
            for path in self._root.rglob("*.parquet")
            if path.is_file()
        )

    def delete(self, capture_id: str) -> bool:
        """Delete one chain snapshot by capture_id."""
        path = self._find_path(capture_id)

        if path is None:
            return False

        path.unlink()
        return True

    def _find_path(self, capture_id: str) -> Path | None:
        """Find the parquet file corresponding to a capture ID."""
        safe_id = self._safe_filename(capture_id)

        matches = list(
            self._root.rglob(f"{safe_id}.parquet")
        )

        return matches[0] if matches else None

    @staticmethod
    def _safe_filename(value: str) -> str:
        """Convert capture IDs into Windows-safe filenames."""
        return re.sub(
            r"[^A-Za-z0-9_.-]+",
            "_",
            value,
        )

    @staticmethod
    def _to_dataframe(
        snapshot: SensexOptionChainSnapshot,
    ) -> pd.DataFrame:
        """Flatten one chain snapshot into one row per option."""
        rows: list[dict[str, object]] = []

        for option in snapshot.snapshots:
            row = option.to_dict()
            row.update(
                {
                    "chain_capture_id": snapshot.capture_id,
                    "chain_captured_at": (
                        snapshot.captured_at.isoformat()
                    ),
                    "chain_expiry": snapshot.expiry,
                    "chain_spot": snapshot.spot,
                    "chain_atm_strike": snapshot.atm_strike,
                    "chain_strike_step": snapshot.strike_step,
                    "chain_below_atm": snapshot.below_atm,
                    "chain_above_atm": snapshot.above_atm,
                }
            )
            rows.append(row)

        if not rows:
            raise ValueError(
                "Cannot persist an empty chain snapshot."
            )

        return pd.DataFrame(rows)

    @staticmethod
    def _from_dataframe(
        dataframe: pd.DataFrame,
    ) -> SensexOptionChainSnapshot:
        """Reconstruct a chain snapshot from its flattened rows."""
        required = {
            "chain_capture_id",
            "chain_captured_at",
            "chain_expiry",
            "chain_spot",
            "chain_atm_strike",
            "chain_strike_step",
            "chain_below_atm",
            "chain_above_atm",
        }

        missing = required.difference(dataframe.columns)

        if missing:
            raise ValueError(
                "Invalid chain snapshot schema; missing: "
                + ", ".join(sorted(missing))
            )

        first = dataframe.iloc[0]

        snapshots: list[MarketSnapshot] = []

        for row in dataframe.to_dict("records"):
            snapshots.append(
                MarketSnapshot(
                    snapshot_time=pd.Timestamp(
                        row["snapshot_time"]
                    ).to_pydatetime(),
                    exchange=str(row["exchange"]),
                    trading_symbol=str(row["trading_symbol"]),
                    symbol_token=str(row["symbol_token"]),
                    instrument_type=str(row["instrument_type"]),
                    underlying=_none_if_nan(
                        row.get("underlying")
                    ),
                    expiry=_none_if_nan(
                        row.get("expiry")
                    ),
                    strike=_float_or_none(
                        row.get("strike")
                    ),
                    option_type=_none_if_nan(
                        row.get("option_type")
                    ),
                    ltp=_float_or_none(row.get("ltp")),
                    open=_float_or_none(row.get("open")),
                    high=_float_or_none(row.get("high")),
                    low=_float_or_none(row.get("low")),
                    close=_float_or_none(row.get("close")),
                    lot_size=_int_or_none(
                        row.get("lot_size")
                    ),
                    tick_size=_float_or_none(
                        row.get("tick_size")
                    ),
                    data_source=str(
                        row.get(
                            "data_source",
                            "Angel One SmartAPI",
                        )
                    ),
                )
            )

        return SensexOptionChainSnapshot.from_capture_result(
            captured_at=pd.Timestamp(
                first["chain_captured_at"]
            ).to_pydatetime(),
            expiry=str(first["chain_expiry"]),
            spot=float(first["chain_spot"]),
            atm_strike=float(first["chain_atm_strike"]),
            strike_step=float(first["chain_strike_step"]),
            below_atm=int(first["chain_below_atm"]),
            above_atm=int(first["chain_above_atm"]),
            snapshots=tuple(snapshots),
        )


def _none_if_nan(value: object) -> object:
    """Convert pandas NaN/NA values to None."""
    return None if pd.isna(value) else value


def _float_or_none(value: object) -> float | None:
    """Convert a value to float while preserving missing values."""
    value = _none_if_nan(value)

    if value is None:
        return None

    return float(value)


def _int_or_none(value: object) -> int | None:
    """Convert a value to int while preserving missing values."""
    value = _none_if_nan(value)

    if value is None:
        return None

    return int(value)
