"""
Finance Utility Suite
Historical BFO Regime Validation Engine

Validates historical BFO regimes against completed expiry outcomes.

Version: 2.0
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd


@dataclass(frozen=True)
class HistoricalBFORegimeValidationSummary:
    rows: int
    correct: int
    incorrect: int
    accuracy_pct: float
    bullish_regime_rows: int
    bearish_regime_rows: int
    pinning_rows: int
    unreliable_rows: int
    contracting_rows: int


class HistoricalBFORegimeValidationEngine:
    """Validate BFO regimes against historical expiry outcomes."""

    REQUIRED_REGIME_COLUMNS = {
        "trade_date",
        "expiry_date",
        "days_to_expiry",
        "bfo_regime",
        "bfo_regime_score",
        "bfo_regime_confidence",
    }

    REQUIRED_OUTCOME_COLUMNS = {
        "valuation_date",
        "outcome_direction",
        "underlying_change_points",
        "underlying_change_pct",
        "outcome_available",
    }

    REGIME_DIRECTION_MAP = {
        "BULLISH_PRESSURE": "UP",
        "BEARISH_PRESSURE": "DOWN",
        "PINNING_RANGE": "FLAT",
        "CONTRACTING": "FLAT",
        "EXPANSION": "UNKNOWN",
        "UNRELIABLE": "UNKNOWN",
    }

    VALID_OUTCOME_DIRECTIONS = {"UP", "DOWN", "FLAT"}

    def validate(
        self,
        regimes: pd.DataFrame,
        outcomes: pd.DataFrame,
    ) -> pd.DataFrame:
        self._validate_columns(regimes, outcomes)

        regime_df = regimes.copy()
        outcome_df = outcomes.copy()

        regime_df["trade_date"] = pd.to_datetime(
            regime_df["trade_date"],
            errors="coerce",
        ).dt.strftime("%Y-%m-%d")

        outcome_df["valuation_date"] = pd.to_datetime(
            outcome_df["valuation_date"],
            errors="coerce",
        ).dt.strftime("%Y-%m-%d")

        outcome_df = outcome_df[
            outcome_df["outcome_available"].fillna(False).astype(bool)
        ].copy()

        outcome_df["outcome_direction"] = (
            outcome_df["outcome_direction"]
            .astype("string")
            .str.strip()
            .str.upper()
        )
        outcome_df = outcome_df[
            outcome_df["outcome_direction"].isin(
                self.VALID_OUTCOME_DIRECTIONS
            )
        ].copy()

        result = regime_df.merge(
            outcome_df[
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

        result = result[
            result["days_to_expiry"].fillna(-1).astype(float) >= 0
        ].copy()

        result["regime_expected_direction"] = result["bfo_regime"].map(
            self.REGIME_DIRECTION_MAP
        )

        result["prediction_correct"] = (
            result["regime_expected_direction"]
            == result["outcome_direction"]
        )

        result["directional_regime"] = result["bfo_regime"].isin(
            [
                "BULLISH_PRESSURE",
                "BEARISH_PRESSURE",
            ]
        )

        result["large_move"] = (
            result["underlying_change_pct"].abs() >= 0.25
        )

        return result

    def summary(
        self,
        result: pd.DataFrame,
    ) -> HistoricalBFORegimeValidationSummary:
        rows = len(result)

        directional_rows = result[
            result["regime_expected_direction"].isin(
                self.VALID_OUTCOME_DIRECTIONS
            )
        ]

        correct = int(
            directional_rows["prediction_correct"]
            .fillna(False)
            .sum()
        )

        directional_total = len(directional_rows)
        incorrect = directional_total - correct

        accuracy_pct = (
            round((correct / directional_total) * 100, 2)
            if directional_total
            else 0.0
        )

        regime_counts = (
            result["bfo_regime"]
            .value_counts()
            .to_dict()
        )

        return HistoricalBFORegimeValidationSummary(
            rows=rows,
            correct=correct,
            incorrect=incorrect,
            accuracy_pct=accuracy_pct,
            bullish_regime_rows=int(
                regime_counts.get("BULLISH_PRESSURE", 0)
            ),
            bearish_regime_rows=int(
                regime_counts.get("BEARISH_PRESSURE", 0)
            ),
            pinning_rows=int(
                regime_counts.get("PINNING_RANGE", 0)
            ),
            unreliable_rows=int(
                regime_counts.get("UNRELIABLE", 0)
            ),
            contracting_rows=int(
                regime_counts.get("CONTRACTING", 0)
            ),
        )

    @staticmethod
    def regime_outcome_matrix(
        result: pd.DataFrame,
    ) -> pd.DataFrame:
        return pd.crosstab(
            result["bfo_regime"],
            result["outcome_direction"],
        )

    @staticmethod
    def regime_performance(
        result: pd.DataFrame,
    ) -> pd.DataFrame:
        if result.empty:
            return pd.DataFrame()

        result = result.copy()

        directional_eligible = result[
            "regime_expected_direction"
        ].isin({"UP", "DOWN", "FLAT"})

        result["directional_eligible"] = directional_eligible
        result["directional_correct"] = (
            result["prediction_correct"].fillna(False)
            & directional_eligible
        )

        return (
            result.groupby("bfo_regime")
            .agg(
                rows=("bfo_regime", "size"),
                directional_rows=("directional_eligible", "sum"),
                avg_change_pct=(
                    "underlying_change_pct",
                    "mean",
                ),
                median_change_pct=(
                    "underlying_change_pct",
                    "median",
                ),
                avg_change_points=(
                    "underlying_change_points",
                    "mean",
                ),
                correct=("directional_correct", "sum"),
            )
            .assign(
                accuracy_pct=lambda x: (
                    x["correct"]
                    / x["directional_rows"].replace(0, float("nan"))
                    * 100
                ).round(2)
            )
            .reset_index()
        )

    @staticmethod
    def _validate_columns(
        regimes: pd.DataFrame,
        outcomes: pd.DataFrame,
    ) -> None:
        missing_regime = (
            HistoricalBFORegimeValidationEngine.REQUIRED_REGIME_COLUMNS
            - set(regimes.columns)
        )

        missing_outcome = (
            HistoricalBFORegimeValidationEngine.REQUIRED_OUTCOME_COLUMNS
            - set(outcomes.columns)
        )

        if missing_regime:
            raise ValueError(
                "Missing regime columns: "
                + ", ".join(sorted(missing_regime))
            )

        if missing_outcome:
            raise ValueError(
                "Missing outcome columns: "
                + ", ".join(sorted(missing_outcome))
            )