"""
Finance Utility Suite
Option Chain History Service

Purpose:
    Compare two BFO option-chain EOD snapshots and calculate
    strike-level changes in OI, volume and premium.

Important methodology:
    - Each snapshot keeps its own underlying spot and ATM strike.
    - Contracts are classified as:
        COMMON  -> present in both snapshots
        NEW     -> present only in current snapshot
        REMOVED -> present only in previous snapshot
    - OI / volume / premium changes are calculated ONLY for COMMON
      contracts.
    - NEW / REMOVED contracts do not receive artificial changes.
    - A single EOD snapshot cannot provide genuine Delta OI.
    - This module is descriptive/research-oriented and does not
      generate CE/PE trading recommendations.

Author : Shiva Kumar
Version: RMS v2
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from core.services.options import bfo_option_parser


@dataclass
class OptionChainHistoryConfig:
    """Configuration for option-chain historical comparison."""

    symbol: str = "SENSEX"
    expiry_date: str | None = None


class OptionChainHistory:
    """
    Compare two normalized BFO option-chain snapshots.

    Expected normalized columns include:

        expiry_date
        strike
        option_type
        last_price
        volume
        open_interest
        underlying_price
    """

    KEY_COLUMNS = [
        "expiry_date",
        "strike",
        "option_type",
    ]

    def __init__(
        self,
        config: OptionChainHistoryConfig | None = None,
    ) -> None:
        self.config = config or OptionChainHistoryConfig()

    # ------------------------------------------------------------------
    # Generic helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _safe_numeric(series: pd.Series) -> pd.Series:
        """Convert numeric values safely, including formatted strings."""
        if series.dtype == "object" or pd.api.types.is_string_dtype(
            series.dtype
        ):
            series = (
                series.astype("string")
                .str.replace(",", "", regex=False)
                .str.replace("₹", "", regex=False)
                .str.strip()
            )

        return pd.to_numeric(series, errors="coerce")

    @staticmethod
    def _premium_column(
        dataframe: pd.DataFrame,
    ) -> str:
        """
        Select the best available premium column.

        Priority:
            last_price
            close
            settlement_price
        """

        for column in (
            "last_price",
            "close",
            "settlement_price",
        ):
            if column in dataframe.columns:
                return column

        raise ValueError(
            "No premium column found. Expected one of: "
            "last_price, close, settlement_price."
        )

    @staticmethod
    def _normalize_key_columns(
        dataframe: pd.DataFrame,
    ) -> pd.DataFrame:
        """Normalize columns used as the contract identity."""

        result = dataframe.copy()

        if "expiry_date" in result.columns:
            result["expiry_date"] = pd.to_datetime(
                result["expiry_date"],
                errors="coerce",
            ).dt.strftime("%Y-%m-%d")

        if "strike" in result.columns:
            result["strike"] = pd.to_numeric(
                result["strike"],
                errors="coerce",
            )

        if "option_type" in result.columns:
            result["option_type"] = (
                result["option_type"]
                .astype(str)
                .str.upper()
                .str.strip()
            )

        return result

    # ------------------------------------------------------------------
    # Validation
    # ------------------------------------------------------------------

    def _validate_dataframe(
        self,
        dataframe: pd.DataFrame,
    ) -> None:
        """Validate a normalized option-chain dataframe."""

        if not isinstance(dataframe, pd.DataFrame):
            raise TypeError(
                "dataframe must be a pandas DataFrame."
            )

        required_columns = {
            "expiry_date",
            "strike",
            "option_type",
            "volume",
            "open_interest",
        }

        missing = sorted(
            required_columns - set(dataframe.columns)
        )

        if missing:
            raise ValueError(
                "Missing required option-chain columns: "
                f"{missing}"
            )

        premium_columns = {
            "last_price",
            "close",
            "settlement_price",
        }

        if not premium_columns.intersection(dataframe.columns):
            raise ValueError(
                "Missing premium column. Expected one of: "
                "last_price, close, settlement_price."
            )

    # ------------------------------------------------------------------
    # Snapshot preparation
    # ------------------------------------------------------------------

    def prepare_snapshot(
        self,
        dataframe: pd.DataFrame,
    ) -> pd.DataFrame:
        """
        Normalize and prepare one option-chain snapshot.

        The result contains one row per contract:
            expiry_date + strike + option_type
        """

        self._validate_dataframe(dataframe)

        result = self._normalize_key_columns(
            dataframe
        )

        # --------------------------------------------------------------
        # Symbol / expiry filtering
        # --------------------------------------------------------------

        result = bfo_option_parser.filter_sensex(
            result
        )

        if self.config.expiry_date:
            configured_expiry = pd.to_datetime(
                self.config.expiry_date,
                errors="coerce",
            )

            if pd.isna(configured_expiry):
                raise ValueError(
                    f"Invalid configured expiry date: "
                    f"{self.config.expiry_date}"
                )

            expiry_key = configured_expiry.strftime("%Y-%m-%d")

            result = result[
                result["expiry_date"] == expiry_key
            ].copy()

        if result.empty:
            return result.reset_index(drop=True)

        # --------------------------------------------------------------
        # Numeric normalization
        # --------------------------------------------------------------

        result["strike"] = self._safe_numeric(
            result["strike"]
        )

        for column in (
            "last_price",
            "close",
            "settlement_price",
        ):
            if column in result.columns:
                result[column] = self._safe_numeric(
                    result[column]
                )

        result["volume"] = self._safe_numeric(
            result["volume"]
        )

        result["open_interest"] = self._safe_numeric(
            result["open_interest"]
        )

        if "underlying_price" in result.columns:
            result["underlying_price"] = self._safe_numeric(
                result["underlying_price"]
            )

        # --------------------------------------------------------------
        # Keep valid contract identifiers
        # --------------------------------------------------------------

        result = result.dropna(
            subset=[
                "expiry_date",
                "strike",
                "option_type",
            ]
        )

        result = result[
            result["option_type"].isin(
                ["CE", "PE"]
            )
        ]

        # --------------------------------------------------------------
        # Remove duplicate contract rows.
        #
        # If duplicate records somehow exist, keep the last one.
        # --------------------------------------------------------------

        result = result.drop_duplicates(
            subset=self.KEY_COLUMNS,
            keep="last",
        )

        # --------------------------------------------------------------
        # Sort
        # --------------------------------------------------------------

        result = result.sort_values(
            by=[
                "expiry_date",
                "strike",
                "option_type",
            ]
        )

        return result.reset_index(drop=True)

    # ------------------------------------------------------------------
    # File loading
    # ------------------------------------------------------------------

    def load_snapshot(
        self,
        path: str | Path,
    ) -> pd.DataFrame:
        """
        Load a BSE Market Summary CSV and prepare it.

        BSE Market Summary files are headerless, so the dedicated
        BFO parser is used.
        """

        path = Path(path)

        if not path.exists():
            raise FileNotFoundError(
                f"Option-chain file not found: {path}"
            )

        dataframe = (
            bfo_option_parser.load_bse_market_summary(
                path
            )
        )

        return self.prepare_snapshot(
            dataframe
        )

    # ------------------------------------------------------------------
    # Snapshot metadata
    # ------------------------------------------------------------------

    @staticmethod
    def snapshot_metadata(
        dataframe: pd.DataFrame,
    ) -> dict[str, Any]:
        """
        Extract snapshot-level information.

        This information is independent of individual contract
        status and therefore remains valid for COMMON, NEW and
        REMOVED rows.
        """

        if dataframe.empty:
            return {
                "rows": 0,
                "spot": None,
                "atm_strike": None,
            }

        result = dataframe.copy()

        # --------------------------------------------------------------
        # Spot
        # --------------------------------------------------------------

        spot = None

        if "underlying_price" in result.columns:
            underlying = pd.to_numeric(
                result["underlying_price"],
                errors="coerce",
            ).dropna()

            if not underlying.empty:
                spot = float(
                    underlying.iloc[0]
                )

        # --------------------------------------------------------------
        # ATM
        # --------------------------------------------------------------

        atm_strike = None

        if spot is not None:
            strikes = pd.to_numeric(
                result["strike"],
                errors="coerce",
            ).dropna()

            if not strikes.empty:
                unique_strikes = sorted(
                    strikes.unique()
                )

                atm_strike = min(
                    unique_strikes,
                    key=lambda strike: abs(
                        strike - spot
                    ),
                )

                atm_strike = float(
                    atm_strike
                )

        return {
            "rows": int(len(result)),
            "spot": spot,
            "atm_strike": atm_strike,
        }

    # ------------------------------------------------------------------
    # Contract aggregation
    # ------------------------------------------------------------------

    def _aggregate_contracts(
        self,
        dataframe: pd.DataFrame,
    ) -> pd.DataFrame:
        """
        Prepare one row per option contract.

        A contract is uniquely identified by:
            expiry_date + strike + option_type

        Premium fallback priority:
            last_price -> close -> settlement_price
        """
        if dataframe.empty:
            return pd.DataFrame(
                columns=[
                    *self.KEY_COLUMNS,
                    "open_interest",
                    "volume",
                    "premium",
                ]
            )

        result = dataframe.copy()

        # Use the first non-missing premium for each row,
        # respecting the documented priority.
        premium_columns = [
            column
            for column in (
                "last_price",
                "close",
                "settlement_price",
            )
            if column in result.columns
        ]

        if not premium_columns:
            raise ValueError(
                "No premium column found. Expected one of: "
                "last_price, close, settlement_price."
            )

        premium_values = pd.DataFrame(
            {
                column: self._safe_numeric(result[column])
                for column in premium_columns
            },
            index=result.index,
        )

        result["premium"] = premium_values.bfill(axis=1).iloc[:, 0]

        result["open_interest"] = self._safe_numeric(
            result["open_interest"]
        )
        result["volume"] = self._safe_numeric(
            result["volume"]
        )

        return (
            result.groupby(
                self.KEY_COLUMNS,
                as_index=False,
            )
            .agg(
                open_interest=("open_interest", "sum"),
                volume=("volume", "sum"),
                premium=("premium", "last"),
            )
        )

    # ------------------------------------------------------------------
    # Percentage change helper
    # ------------------------------------------------------------------

    @staticmethod
    def _calculate_percentage_change(
        previous: pd.Series,
        current: pd.Series,
    ) -> pd.Series:
        """
        Calculate percentage change safely.

        When previous value is zero or unavailable, the result
        remains NA rather than creating infinity or a misleading
        percentage.
        """

        previous_numeric = pd.to_numeric(
            previous,
            errors="coerce",
        )

        current_numeric = pd.to_numeric(
            current,
            errors="coerce",
        )

        result = pd.Series(
            pd.NA,
            index=previous.index,
            dtype="Float64",
        )

        valid = (
            previous_numeric.notna()
            & current_numeric.notna()
            & previous_numeric.ne(0)
        )

        result.loc[valid] = (
            (
                current_numeric.loc[valid]
                - previous_numeric.loc[valid]
            )
            / previous_numeric.loc[valid]
            * 100.0
        )

        return result

    # ------------------------------------------------------------------
    # Main comparison
    # ------------------------------------------------------------------

    def compare(
        self,
        previous: pd.DataFrame,
        current: pd.DataFrame,
    ) -> pd.DataFrame:
        """
        Compare previous and current option-chain snapshots.

        Contract status:

            COMMON
                Contract exists in both snapshots.
                Changes are calculated.

            NEW
                Contract exists only in current snapshot.
                Changes are NOT calculated.

            REMOVED
                Contract exists only in previous snapshot.
                Changes are NOT calculated.
        """

        previous_prepared = self.prepare_snapshot(
            previous
        )

        current_prepared = self.prepare_snapshot(
            current
        )

        previous_agg = self._aggregate_contracts(
            previous_prepared
        )

        current_agg = self._aggregate_contracts(
            current_prepared
        )

        # --------------------------------------------------------------
        # Rename snapshot-specific columns.
        # --------------------------------------------------------------

        previous_agg = previous_agg.rename(
            columns={
                "open_interest": "previous_open_interest",
                "volume": "previous_volume",
                "premium": "previous_premium",
            }
        )

        current_agg = current_agg.rename(
            columns={
                "open_interest": "current_open_interest",
                "volume": "current_volume",
                "premium": "current_premium",
            }
        )

        # --------------------------------------------------------------
        # Outer merge allows us to identify:
        #
        #     COMMON
        #     NEW
        #     REMOVED
        #
        # indicator=True is the cleanest way to classify contracts.
        # --------------------------------------------------------------

        merged = current_agg.merge(
            previous_agg,
            on=self.KEY_COLUMNS,
            how="outer",
            indicator=True,
        )

        status_map = {
            "both": "COMMON",
            "left_only": "NEW",
            "right_only": "REMOVED",
        }

        merged["contract_status"] = (
            merged["_merge"]
            .map(status_map)
            .astype("string")
        )

        merged = merged.drop(
            columns=["_merge"]
        )

        # --------------------------------------------------------------
        # Ensure numeric dtypes.
        # --------------------------------------------------------------

        numeric_columns = [
            "previous_open_interest",
            "current_open_interest",
            "previous_volume",
            "current_volume",
            "previous_premium",
            "current_premium",
        ]

        for column in numeric_columns:
            if column in merged.columns:
                merged[column] = pd.to_numeric(
                    merged[column],
                    errors="coerce",
                )

        # --------------------------------------------------------------
        # Initialize change columns as nullable floats.
        #
        # This is important:
        # NEW / REMOVED contracts remain NA.
        # --------------------------------------------------------------

        change_columns = [
            "oi_change",
            "oi_change_pct",
            "volume_change",
            "volume_change_pct",
            "premium_change",
            "premium_change_pct",
        ]

        for column in change_columns:
            merged[column] = pd.Series(
                pd.NA,
                index=merged.index,
                dtype="Float64",
            )

        # --------------------------------------------------------------
        # COMMON contracts only.
        # --------------------------------------------------------------

        common_mask = (
            merged["contract_status"]
            .eq("COMMON")
        )

        # --------------------------------------------------------------
        # OI change
        # --------------------------------------------------------------

        merged.loc[
            common_mask,
            "oi_change",
        ] = (
            merged.loc[
                common_mask,
                "current_open_interest",
            ]
            - merged.loc[
                common_mask,
                "previous_open_interest",
            ]
        )

        merged.loc[
            common_mask,
            "oi_change_pct",
        ] = self._calculate_percentage_change(
            merged.loc[
                common_mask,
                "previous_open_interest",
            ],
            merged.loc[
                common_mask,
                "current_open_interest",
            ],
        ).to_numpy()

        # --------------------------------------------------------------
        # Volume change
        # --------------------------------------------------------------

        merged.loc[
            common_mask,
            "volume_change",
        ] = (
            merged.loc[
                common_mask,
                "current_volume",
            ]
            - merged.loc[
                common_mask,
                "previous_volume",
            ]
        )

        merged.loc[
            common_mask,
            "volume_change_pct",
        ] = self._calculate_percentage_change(
            merged.loc[
                common_mask,
                "previous_volume",
            ],
            merged.loc[
                common_mask,
                "current_volume",
            ],
        ).to_numpy()

        # --------------------------------------------------------------
        # Premium change
        # --------------------------------------------------------------

        merged.loc[
            common_mask,
            "premium_change",
        ] = (
            merged.loc[
                common_mask,
                "current_premium",
            ]
            - merged.loc[
                common_mask,
                "previous_premium",
            ]
        )

        merged.loc[
            common_mask,
            "premium_change_pct",
        ] = self._calculate_percentage_change(
            merged.loc[
                common_mask,
                "previous_premium",
            ],
            merged.loc[
                common_mask,
                "current_premium",
            ],
        ).to_numpy()

        # --------------------------------------------------------------
        # Snapshot-level underlying values.
        # --------------------------------------------------------------

        previous_metadata = (
            self.snapshot_metadata(
                previous_prepared
            )
        )

        current_metadata = (
            self.snapshot_metadata(
                current_prepared
            )
        )

        previous_spot = (
            previous_metadata["spot"]
        )

        current_spot = (
            current_metadata["spot"]
        )

        underlying_change = None
        underlying_change_pct = None

        if (
            previous_spot is not None
            and current_spot is not None
        ):
            underlying_change = (
                current_spot
                - previous_spot
            )

            if previous_spot != 0:
                underlying_change_pct = (
                    underlying_change
                    / previous_spot
                    * 100.0
                )

        # --------------------------------------------------------------
        # Add snapshot-level fields to every row.
        #
        # These describe the snapshot comparison itself, not an
        # individual contract.
        # --------------------------------------------------------------

        merged["previous_spot"] = (
            previous_spot
        )

        merged["current_spot"] = (
            current_spot
        )

        merged["underlying_change"] = (
            underlying_change
        )

        merged["underlying_change_pct"] = (
            underlying_change_pct
        )

        merged["previous_atm_strike"] = (
            previous_metadata[
                "atm_strike"
            ]
        )

        merged["current_atm_strike"] = (
            current_metadata[
                "atm_strike"
            ]
        )

        # --------------------------------------------------------------
        # Distance from each day's own ATM.
        # --------------------------------------------------------------

        merged["previous_atm_distance_units"] = (
            pd.NA
        )

        merged["current_atm_distance_units"] = (
            pd.NA
        )

        previous_atm = previous_metadata[
            "atm_strike"
        ]

        current_atm = current_metadata[
            "atm_strike"
        ]

        if previous_atm is not None:
            merged[
                "previous_atm_distance_units"
            ] = (
                pd.to_numeric(
                    merged["strike"],
                    errors="coerce",
                )
                - previous_atm
            )

        if current_atm is not None:
            merged[
                "current_atm_distance_units"
            ] = (
                pd.to_numeric(
                    merged["strike"],
                    errors="coerce",
                )
                - current_atm
            )

        # --------------------------------------------------------------
        # Final ordering.
        # --------------------------------------------------------------

        merged = merged.sort_values(
            by=[
                "expiry_date",
                "strike",
                "option_type",
            ]
        )

        return merged.reset_index(
            drop=True
        )

    # ------------------------------------------------------------------
    # Summary
    # ------------------------------------------------------------------

    def summary(
        self,
        comparison: pd.DataFrame,
    ) -> dict[str, Any]:
        """
        Create a snapshot-level summary.

        Change totals are calculated only from COMMON contracts.
        """

        if comparison.empty:
            return {
                "rows": 0,
                "common_contracts": 0,
                "new_contracts": 0,
                "removed_contracts": 0,
                "previous_spot": None,
                "current_spot": None,
                "underlying_change": None,
                "underlying_change_pct": None,
                "previous_atm_strike": None,
                "current_atm_strike": None,
                "ce_oi_change": None,
                "pe_oi_change": None,
                "ce_volume_change": None,
                "pe_volume_change": None,
                "ce_premium_change": None,
                "pe_premium_change": None,
            }

        result = comparison.copy()

        status = result[
            "contract_status"
        ].astype(str)

        common = result[
            status.eq("COMMON")
        ]

        new_contracts = int(
            status.eq("NEW").sum()
        )

        removed_contracts = int(
            status.eq("REMOVED").sum()
        )

        common_contracts = int(
            status.eq("COMMON").sum()
        )

        # --------------------------------------------------------------
        # Helper for safely summing COMMON changes.
        # --------------------------------------------------------------

        def safe_sum(
            dataframe: pd.DataFrame,
            column: str,
        ) -> float | None:
            if dataframe.empty:
                return None

            values = pd.to_numeric(
                dataframe[column],
                errors="coerce",
            )

            if values.notna().sum() == 0:
                return None

            return float(
                values.sum()
            )

        # --------------------------------------------------------------
        # CE / PE common contracts
        # --------------------------------------------------------------

        common_ce = common[
            common["option_type"].eq("CE")
        ]

        common_pe = common[
            common["option_type"].eq("PE")
        ]

        first_row = result.iloc[0]

        return {
            "rows": int(len(result)),
            "common_contracts": common_contracts,
            "new_contracts": new_contracts,
            "removed_contracts": removed_contracts,
            "previous_spot": first_row.get(
                "previous_spot"
            ),
            "current_spot": first_row.get(
                "current_spot"
            ),
            "underlying_change": first_row.get(
                "underlying_change"
            ),
            "underlying_change_pct": first_row.get(
                "underlying_change_pct"
            ),
            "previous_atm_strike": first_row.get(
                "previous_atm_strike"
            ),
            "current_atm_strike": first_row.get(
                "current_atm_strike"
            ),
            "ce_oi_change": safe_sum(
                common_ce,
                "oi_change",
            ),
            "pe_oi_change": safe_sum(
                common_pe,
                "oi_change",
            ),
            "ce_volume_change": safe_sum(
                common_ce,
                "volume_change",
            ),
            "pe_volume_change": safe_sum(
                common_pe,
                "volume_change",
            ),
            "ce_premium_change": (
                float(
                    pd.to_numeric(
                        common_ce[
                            "premium_change"
                        ],
                        errors="coerce",
                    ).mean()
                )
                if (
                    not common_ce.empty
                    and pd.to_numeric(
                        common_ce[
                            "premium_change"
                        ],
                        errors="coerce",
                    ).notna().any()
                )
                else None
            ),
            "pe_premium_change": (
                float(
                    pd.to_numeric(
                        common_pe[
                            "premium_change"
                        ],
                        errors="coerce",
                    ).mean()
                )
                if (
                    not common_pe.empty
                    and pd.to_numeric(
                        common_pe[
                            "premium_change"
                        ],
                        errors="coerce",
                    ).notna().any()
                )
                else None
            ),
        }

    # ------------------------------------------------------------------
    # Convenience method
    # ------------------------------------------------------------------

    def compare_files(
        self,
        previous_path: str | Path,
        current_path: str | Path,
    ) -> tuple[pd.DataFrame, dict[str, Any]]:
        """
        Load two BFO files, compare them and return:

            comparison_dataframe
            summary_dictionary
        """

        previous = self.load_snapshot(
            previous_path
        )

        current = self.load_snapshot(
            current_path
        )

        comparison = self.compare(
            previous,
            current,
        )

        summary = self.summary(
            comparison
        )

        return comparison, summary