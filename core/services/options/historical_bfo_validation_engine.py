"""
Finance Utility Suite
Historical BFO Validation Engine

Matches historical BFO signals against completed historical outcomes
using the nearest relevant SENSEX expiry.

Version: 1.0
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd


@dataclass(frozen=True)
class HistoricalBFOValidationSummary:
    rows: int
    correct: int
    incorrect: int
    accuracy_pct: float
    bullish_rows: int
    bearish_rows: int
    neutral_rows: int


class HistoricalBFOValidationEngine:
    """Validate BFO signals against historical underlying outcomes."""

    REQUIRED_BFO_COLUMNS = {
        "trade_date",
        "expiry_date",
        "days_to_expiry",
        "bfo_signal",
        "bfo_signal_score",
        "bfo_confidence",
    }

    REQUIRED_OUTCOME_COLUMNS = {
        "valuation_date",
        "outcome_available",
        "outcome_direction",
        "underlying_change_points",
        "underlying_change_pct",
    }

    SIGNAL_DIRECTION_MAP = {
        "BULLISH": "UP",
        "BEARISH": "DOWN",
        "NEUTRAL": "FLAT",
    }

    VALID_OUTCOME_DIRECTIONS = {"UP", "DOWN", "FLAT"}

    def select_nearest_expiry(
        self,
        bfo: pd.DataFrame,
    ) -> pd.DataFrame:
        """Select the nearest valid SENSEX expiry for each trade date."""

        self._validate_columns(
            bfo,
            self.REQUIRED_BFO_COLUMNS,
            "BFO",
        )

        df = bfo.copy()

        df["trade_date"] = pd.to_datetime(
            df["trade_date"],
            errors="coerce",
        )

        df["expiry_date"] = pd.to_datetime(
            df["expiry_date"],
            errors="coerce",
        )

        df["days_to_expiry"] = pd.to_numeric(
            df["days_to_expiry"],
            errors="coerce",
        )

        df = df.dropna(
            subset=[
                "trade_date",
                "expiry_date",
                "days_to_expiry",
            ]
        )

        # Only current/future expiries.
        df = df[df["days_to_expiry"] >= 0].copy()

        if df.empty:
            return df

        # Prefer the nearest expiry.
        df = df.sort_values(
            [
                "trade_date",
                "days_to_expiry",
                "expiry_date",
            ],
            kind="mergesort",
        )

        # Keep the complete original row for the nearest expiry.
        selected = df.drop_duplicates(
            subset=["trade_date"],
            keep="first",
        )

        return selected.reset_index(drop=True)

    def validate(
        self,
        bfo: pd.DataFrame,
        outcomes: pd.DataFrame,
    ) -> pd.DataFrame:
        """Match nearest-expiry BFO signals against completed outcomes."""

        self._validate_columns(
            bfo,
            self.REQUIRED_BFO_COLUMNS,
            "BFO",
        )

        self._validate_columns(
            outcomes,
            self.REQUIRED_OUTCOME_COLUMNS,
            "outcomes",
        )

        selected = self.select_nearest_expiry(bfo)

        if selected.empty:
            return pd.DataFrame()

        completed = outcomes[
            outcomes["outcome_available"].fillna(False).astype(bool)
        ].copy()

        if completed.empty:
            return pd.DataFrame()

        completed["outcome_direction"] = (
            completed["outcome_direction"]
            .astype("string")
            .str.strip()
            .str.upper()
        )
        completed = completed[
            completed["outcome_direction"].isin(
                self.VALID_OUTCOME_DIRECTIONS
            )
        ].copy()

        if completed.empty:
            return pd.DataFrame()

        selected["trade_date"] = pd.to_datetime(
            selected["trade_date"],
            errors="coerce",
        )

        completed["valuation_date"] = pd.to_datetime(
            completed["valuation_date"],
            errors="coerce",
        )

        completed = completed.dropna(
            subset=["valuation_date"]
        )

        result = selected.merge(
            completed[
                [
                    "valuation_date",
                    "outcome_direction",
                    "underlying_change_points",
                    "underlying_change_pct",
                ]
            ],
            left_on="trade_date",
            right_on="valuation_date",
            how="inner",
        )

        if result.empty:
            return result

        result["bfo_expected_direction"] = (
            result["bfo_signal"]
            .astype("string")
            .str.strip()
            .str.upper()
            .map(self.SIGNAL_DIRECTION_MAP)
        )

        result["prediction_correct"] = (
            result["bfo_expected_direction"]
            == result["outcome_direction"]
        )

        result["signal_error"] = (
            result["bfo_expected_direction"]
            != result["outcome_direction"]
        )

        result["abs_underlying_change_pct"] = (
            pd.to_numeric(
                result["underlying_change_pct"],
                errors="coerce",
            )
            .abs()
        )

        result["trade_date"] = (
            result["trade_date"]
            .dt.strftime("%Y-%m-%d")
        )

        result["expiry_date"] = (
            result["expiry_date"]
            .dt.strftime("%Y-%m-%d")
        )

        return result.reset_index(drop=True)

    def summary(
        self,
        validation: pd.DataFrame,
    ) -> HistoricalBFOValidationSummary:
        """Return high-level validation statistics."""

        if validation.empty:
            return HistoricalBFOValidationSummary(
                rows=0,
                correct=0,
                incorrect=0,
                accuracy_pct=0.0,
                bullish_rows=0,
                bearish_rows=0,
                neutral_rows=0,
            )

        correct = int(
            validation["prediction_correct"].sum()
        )

        rows = len(validation)

        accuracy = (
            (correct / rows) * 100
            if rows
            else 0.0
        )

        return HistoricalBFOValidationSummary(
            rows=rows,
            correct=correct,
            incorrect=rows - correct,
            accuracy_pct=round(accuracy, 2),
            bullish_rows=int(
                (validation["bfo_signal"] == "BULLISH").sum()
            ),
            bearish_rows=int(
                (validation["bfo_signal"] == "BEARISH").sum()
            ),
            neutral_rows=int(
                (validation["bfo_signal"] == "NEUTRAL").sum()
            ),
        )

    @staticmethod
    def _validate_columns(
        df: pd.DataFrame,
        required: set[str],
        name: str,
    ) -> None:
        missing = sorted(required - set(df.columns))

        if missing:
            raise ValueError(
                f"{name} DataFrame is missing required "
                f"columns: {missing}"
            )