
"""
Finance Utility Suite
Option Chain History Repository

Purpose:
    Discover and load BFO EOD option-chain files by trading date.
    Compare two historical snapshots through OptionChainHistory.

Important:
    - Original BFO files are read-only.
    - Trading dates are extracted from filenames.
    - No dependency on MarketSnapshotRepository.
    - Current comparison service supports SENSEX only.

Author : Shiva Kumar
Version: RMS v2
"""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

from core.services.options.option_chain_history import (
    OptionChainHistory,
    OptionChainHistoryConfig,
)


class OptionChainHistoryRepository:
    """Repository for BFO EOD option-chain history files."""

    FILE_PATTERN = re.compile(
        r"^MS_(\d{8})-01\.CSV$",
        re.IGNORECASE,
    )

    def __init__(
        self,
        root_dir: str | Path = "exchange_data/bfo",
        symbol: str = "SENSEX",
    ) -> None:
        self.root_dir = Path(root_dir)
        self.symbol = symbol.upper().strip()

        if self.symbol != "SENSEX":
            raise ValueError(
                "Current OptionChainHistory comparison "
                "supports SENSEX only."
            )

    # ---------------------------------------------------------
    # File discovery
    # ---------------------------------------------------------

    def _discover_files(self) -> dict[str, Path]:
        """Return available files indexed by trading date."""

        if not self.root_dir.exists():
            raise FileNotFoundError(
                f"BFO data directory not found: {self.root_dir}"
            )

        if not self.root_dir.is_dir():
            raise NotADirectoryError(
                f"BFO data path is not a directory: {self.root_dir}"
            )

        discovered: dict[str, Path] = {}

        for path in self.root_dir.iterdir():
            if not path.is_file():
                continue

            match = self.FILE_PATTERN.fullmatch(path.name)

            if not match:
                continue

            raw_date = match.group(1)

            try:
                trading_date = datetime.strptime(
                    raw_date,
                    "%Y%m%d",
                ).strftime("%Y-%m-%d")
            except ValueError:
                continue

            if trading_date in discovered:
                raise ValueError(
                    "Multiple BFO files found for trading date "
                    f"{trading_date}."
                )

            discovered[trading_date] = path

        return discovered

    # ---------------------------------------------------------
    # Available trading dates
    # ---------------------------------------------------------

    def list_trading_dates(self) -> list[str]:
        """Return available trading dates in ascending order."""

        files = self._discover_files()

        return sorted(files.keys())

    # ---------------------------------------------------------
    # File lookup
    # ---------------------------------------------------------

    def get_file_path(
        self,
        trading_date: str,
    ) -> Path:
        """Resolve a trading date to its BFO CSV file."""

        normalized_date = self._normalize_date(trading_date)

        files = self._discover_files()

        path = files.get(normalized_date)

        if path is None:
            raise FileNotFoundError(
                f"No BFO EOD file found for {normalized_date}."
            )

        return path

    # ---------------------------------------------------------
    # Date normalization
    # ---------------------------------------------------------

    @staticmethod
    def _normalize_date(trading_date: str) -> str:
        """Validate and normalize a trading date."""

        try:
            return datetime.strptime(
                trading_date,
                "%Y-%m-%d",
            ).strftime("%Y-%m-%d")
        except (TypeError, ValueError) as exc:
            raise ValueError(
                "Trading date must use YYYY-MM-DD format."
            ) from exc

    # ---------------------------------------------------------
    # Snapshot loading
    # ---------------------------------------------------------

    def load_snapshot(
        self,
        trading_date: str,
        expiry_date: str | None = None,
    ) -> pd.DataFrame:
        """Load one prepared option-chain snapshot."""

        path = self.get_file_path(trading_date)

        history = OptionChainHistory(
            OptionChainHistoryConfig(
                symbol=self.symbol,
                expiry_date=expiry_date,
            )
        )

        return history.load_snapshot(path)

    # ---------------------------------------------------------
    # Historical comparison
    # ---------------------------------------------------------

    def compare_dates(
        self,
        previous_date: str,
        current_date: str,
        expiry_date: str | None = None,
    ) -> tuple[pd.DataFrame, dict[str, Any]]:
        """
        Compare two BFO trading dates.

        Returns:
            comparison_dataframe
            summary_dictionary
        """

        previous_key = self._normalize_date(previous_date)
        current_key = self._normalize_date(current_date)

        if previous_key == current_key:
            raise ValueError(
                "Previous and current trading dates must differ."
            )

        previous_path = self.get_file_path(previous_key)
        current_path = self.get_file_path(current_key)

        history = OptionChainHistory(
            OptionChainHistoryConfig(
                symbol=self.symbol,
                expiry_date=expiry_date,
            )
        )

        comparison, summary = history.compare_files(
            previous_path,
            current_path,
        )

        return comparison, summary
