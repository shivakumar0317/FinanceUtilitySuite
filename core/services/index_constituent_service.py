"""
Finance Utility Suite
Index Constituent Service

Loads and validates NIFTY 50 / NIFTY NEXT 100 reference data.

Author : Shiva Kumar
"""

from __future__ import annotations

import json
from pathlib import Path


class IndexConstituentService:
    """Load and validate index constituent reference data."""

    def __init__(self, reference_path: str | Path | None = None) -> None:
        if reference_path is None:
            reference_path = (
                Path(__file__).resolve().parents[2]
                / "data"
                / "index_constituents.json"
            )

        self.reference_path = Path(reference_path)

    def load(self) -> dict[str, list[str]]:
        """Load and validate the index constituent reference file."""

        if not self.reference_path.exists():
            raise FileNotFoundError(
                f"Index constituent file not found: {self.reference_path}"
            )

        try:
            with self.reference_path.open("r", encoding="utf-8") as file:
                data = json.load(file)
        except json.JSONDecodeError as exc:
            raise ValueError(
                f"Invalid JSON in index constituent file: "
                f"{self.reference_path}"
            ) from exc

        if not isinstance(data, dict):
            raise ValueError("Index constituent data must be a JSON object.")

        nifty_50 = self._normalize_symbols(data.get("nifty_50"))
        nifty_next_100 = self._normalize_symbols(data.get("nifty_next_100"))

        self._validate_no_duplicates(
            nifty_50,
            "NIFTY 50",
        )

        self._validate_no_duplicates(
            nifty_next_100,
            "NIFTY NEXT 100",
        )

        return {
            "nifty_50": nifty_50,
            "nifty_next_100": nifty_next_100,
        }

    @staticmethod
    def _normalize_symbols(value: object) -> list[str]:
        """Normalize a symbol collection into uppercase unique symbols."""

        if value is None:
            return []

        if not isinstance(value, list):
            raise ValueError("Index constituent symbols must be stored as lists.")

        symbols: list[str] = []

        for symbol in value:
            if not isinstance(symbol, str):
                raise ValueError("Every index constituent symbol must be a string.")

            normalized = symbol.strip().upper()

            if normalized:
                symbols.append(normalized)

        return list(dict.fromkeys(symbols))

    @staticmethod
    def _validate_no_duplicates(
        symbols: list[str],
        index_name: str,
    ) -> None:
        """Validate that an index does not contain duplicate symbols."""

        if len(symbols) != len(set(symbols)):
            raise ValueError(
                f"Duplicate symbols found in {index_name} constituent data."
            )

    def nifty_50_symbols(self) -> set[str]:
        """Return NIFTY 50 symbols."""

        return set(self.load()["nifty_50"])

    def nifty_next_100_symbols(self) -> set[str]:
        """Return NIFTY NEXT 100 symbols."""

        return set(self.load()["nifty_next_100"])

    def classify_symbol(self, symbol: str) -> str:
        """
        Classify a symbol as NIFTY 50, NIFTY NEXT 100, or OTHER.

        NIFTY 50 takes priority if a symbol appears in both lists.
        """

        normalized = symbol.strip().upper()

        nifty_50 = self.nifty_50_symbols()

        if normalized in nifty_50:
            return "NIFTY 50"

        if normalized in self.nifty_next_100_symbols():
            return "NIFTY NEXT 100"

        return "OTHER"