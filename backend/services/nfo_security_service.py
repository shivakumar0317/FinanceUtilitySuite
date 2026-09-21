"""
Finance Utility Suite
NFO Security Service

Phase 4B
--------

Daily NSE F&O security classification.

Source:
    NSE F&O traded-stock/security file

Rules:
    Symbol present in the supplied NFO file
        -> YES

    Symbol absent from the supplied NFO file
        -> NO

The service is intentionally independent from the
ExchangeSecurity master and Funded Stocks.csv.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pandas as pd


class NFOSecurityService:
    """Load and query the daily NSE F&O security file."""

    SYMBOL_CANDIDATES = (
        "SYMBOL",
        "Symbol",
        "symbol",
        "TckrSymb",
        "TICKER",
        "Ticker",
        "SECURITY",
        "Security",
        "Security Name",
        "SECURITY NAME",
        "Underlying",
        "UNDERLYING",
        "UnderlyingSymbol",
        "UNDERLYING_SYMBOL",
    )

    def __init__(
        self,
        dataframe: pd.DataFrame | None = None,
        source_file: str | Path | None = None,
    ) -> None:
        self.source_file = (
            Path(source_file)
            if source_file is not None
            else None
        )

        self.dataframe = (
            dataframe.copy()
            if dataframe is not None
            else pd.DataFrame()
        )

        self._symbols: set[str] = set()

        if not self.dataframe.empty:
            self._build_lookup()

    # ------------------------------------------------------------------
    # Factory
    # ------------------------------------------------------------------

    @classmethod
    def from_file(
        cls,
        file_path: str | Path,
    ) -> "NFOSecurityService":
        """Load an NFO CSV/XLS/XLSX file."""

        path = Path(file_path)

        if not path.exists():
            raise FileNotFoundError(
                f"NFO file not found: {path}"
            )

        dataframe = cls._read_file(path)

        return cls(
            dataframe=dataframe,
            source_file=path,
        )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def contains(
        self,
        symbol: str,
    ) -> bool:
        """Return True when a symbol exists in the NFO file."""

        normalized = self.normalize_symbol(symbol)

        if not normalized:
            return False

        return normalized in self._symbols

    def status(
        self,
        symbol: str,
    ) -> str:
        """
        Return the normalized NFO status.

        YES:
            Symbol exists in NFO file.

        NO:
            Symbol does not exist in NFO file.
        """

        return "YES" if self.contains(symbol) else "NO"

    def symbols(self) -> set[str]:
        """Return all normalized NFO symbols."""

        return set(self._symbols)

    def count(self) -> int:
        """Return unique NFO symbol count."""

        return len(self._symbols)

    def metadata(self) -> dict[str, Any]:
        """Return source metadata."""

        return {
            "source_file": (
                str(self.source_file)
                if self.source_file is not None
                else None
            ),
            "symbol_count": self.count(),
        }

    # ------------------------------------------------------------------
    # File loading
    # ------------------------------------------------------------------

    @classmethod
    def _read_file(
        cls,
        path: Path,
    ) -> pd.DataFrame:
        """Read CSV/XLS/XLSX input."""

        suffix = path.suffix.lower()

        if suffix == ".csv":
            return pd.read_csv(
                path,
                dtype=str,
                encoding="utf-8-sig",
            )

        if suffix in {".xlsx", ".xls"}:
            return pd.read_excel(
                path,
                dtype=str,
            )

        raise ValueError(
            "Unsupported NFO file format: "
            f"{path.suffix}"
        )

    def _build_lookup(self) -> None:
        """Build the normalized NFO symbol set."""

        symbol_column = self._find_symbol_column(
            self.dataframe
        )

        if symbol_column is None:
            raise ValueError(
                "Could not identify the symbol column "
                f"in NFO file: {self.source_file}"
            )

        symbols = (
            self.dataframe[symbol_column]
            .dropna()
            .astype(str)
            .map(self.normalize_symbol)
        )

        self._symbols = {
            symbol
            for symbol in symbols
            if symbol
        }

    # ------------------------------------------------------------------
    # Column detection
    # ------------------------------------------------------------------

    @classmethod
    def _find_symbol_column(
        cls,
        dataframe: pd.DataFrame,
    ) -> str | None:
        """Find the NFO symbol column."""

        columns = {
            cls._normalize_column_name(column): column
            for column in dataframe.columns
        }

        for candidate in cls.SYMBOL_CANDIDATES:
            normalized = cls._normalize_column_name(
                candidate
            )

            if normalized in columns:
                return columns[normalized]

        return None

    @staticmethod
    def _normalize_column_name(
        value: Any,
    ) -> str:
        if value is None:
            return ""

        return re.sub(
            r"[^A-Z0-9]",
            "",
            str(value).strip().upper(),
        )

    # ------------------------------------------------------------------
    # Symbol normalization
    # ------------------------------------------------------------------

    @staticmethod
    def normalize_symbol(
        value: Any,
    ) -> str:
        """Normalize an equity symbol."""

        if value is None:
            return ""

        try:
            if pd.isna(value):
                return ""
        except (
            TypeError,
            ValueError,
        ):
            pass

        symbol = (
            str(value)
            .strip()
            .upper()
            .replace("#", "")
        )

        for suffix in (
            ".NS",
            ".BO",
        ):
            if symbol.endswith(suffix):
                symbol = symbol[
                    : -len(suffix)
                ]

        return symbol.strip()