"""
Finance Utility Suite
NIFTY Index Constituent Importer

Imports NIFTY 50 and NIFTY Next 100 constituent CSV files
into the RMS JSON reference file.

Author : Shiva Kumar
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]

NIFTY_50_CSV = PROJECT_ROOT / "data" / "ind_nifty50list.csv"
NIFTY_NEXT_100_CSV = PROJECT_ROOT / "data" / "ind_niftyNext100_list.csv"
OUTPUT_JSON = PROJECT_ROOT / "data" / "index_constituents.json"


def load_symbols(csv_path: Path, index_name: str, expected_count: int) -> list[str]:
    """Load and validate symbols from an index constituent CSV."""

    if not csv_path.exists():
        raise FileNotFoundError(f"{index_name} file not found: {csv_path}")

    dataframe = pd.read_csv(csv_path)

    if "Symbol" not in dataframe.columns:
        raise ValueError(
            f"{index_name} CSV does not contain the required 'Symbol' column."
        )

    symbols = (
        dataframe["Symbol"]
        .dropna()
        .astype(str)
        .str.strip()
        .str.upper()
    )

    symbols = symbols[symbols.ne("")].tolist()

    if len(symbols) != expected_count:
        raise ValueError(
            f"{index_name} expected {expected_count} symbols, "
            f"but found {len(symbols)}."
        )

    if len(symbols) != len(set(symbols)):
        duplicates = sorted(
            symbol for symbol in set(symbols) if symbols.count(symbol) > 1
        )
        raise ValueError(
            f"Duplicate symbols found in {index_name}: {duplicates}"
        )

    return symbols


def main() -> None:
    """Build the RMS index constituent reference file."""

    nifty_50 = load_symbols(
        NIFTY_50_CSV,
        "NIFTY 50",
        50,
    )

    nifty_next_100 = load_symbols(
        NIFTY_NEXT_100_CSV,
        "NIFTY NEXT 100",
        100,
    )

    reference_data = {
        "effective_date": str(date.today()),
        "nifty_50": nifty_50,
        "nifty_next_100": nifty_next_100,
    }

    with OUTPUT_JSON.open("w", encoding="utf-8") as file:
        json.dump(
            reference_data,
            file,
            indent=4,
        )
        file.write("\n")

    print(f"Updated: {OUTPUT_JSON}")
    print(f"NIFTY 50: {len(nifty_50)} symbols")
    print(f"NIFTY NEXT 100: {len(nifty_next_100)} symbols")


if __name__ == "__main__":
    main()