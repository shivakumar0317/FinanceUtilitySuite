"""
Finance Utility Suite
Multi-Day Option Chain Analyzer

Purpose:
    Analyse contract-level BFO SENSEX option-chain history
    across multiple available EOD trading sessions.

Important methodology:
    - Uses OptionChainHistoryRepository for snapshot discovery/loading.
    - Tracks contracts by expiry_date + strike + option_type.
    - Missing contracts remain explicitly marked as absent.
    - OI changes are calculated only across consecutive
      available trading sessions where the contract is present.
    - A missing contract breaks its OI change and streak sequence.
    - Zero OI is treated as a genuine reported value.
    - This module is descriptive/research-oriented.
    - No trading recommendations are generated.
    - No RMS / MTF data is used.

Author : Shiva Kumar
Version: RMS v2
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import pandas as pd

from core.services.options.option_chain_history import (
    OptionChainHistory,
    OptionChainHistoryConfig,
)
from core.services.options.option_chain_history_repository import (
    OptionChainHistoryRepository,
)


class MultiDayOptionChainAnalyzer:
    """Analyse SENSEX option-chain history across trading sessions."""

    KEY_COLUMNS = [
        "expiry_date",
        "strike",
        "option_type",
    ]

    NUMERIC_COLUMNS = [
        "open_interest",
        "volume",
        "premium",
    ]

    def __init__(
        self,
        repository: OptionChainHistoryRepository | None = None,
        root_dir: str = "exchange_data/bfo",
        symbol: str = "SENSEX",
    ) -> None:
        self.repository = repository or OptionChainHistoryRepository(
            root_dir=root_dir,
            symbol=symbol,
        )

        self.history_service = OptionChainHistory(
            OptionChainHistoryConfig(
                symbol=self.repository.symbol,
            )
        )

        self.last_history: pd.DataFrame | None = None
        self.last_summary: pd.DataFrame | None = None

    # ---------------------------------------------------------
    # Available dates
    # ---------------------------------------------------------

    def get_available_dates(self) -> list[str]:
        """Return available BFO trading dates in ascending order."""

        return self.repository.list_trading_dates()

    # ---------------------------------------------------------
    # Date validation
    # ---------------------------------------------------------

    @staticmethod
    def _normalize_date(value: str) -> str:
        """Validate and normalize YYYY-MM-DD dates."""

        try:
            return datetime.strptime(
                value,
                "%Y-%m-%d",
            ).strftime("%Y-%m-%d")
        except (TypeError, ValueError) as exc:
            raise ValueError(
                "Date must use YYYY-MM-DD format."
            ) from exc

    def _resolve_latest_dates(
        self,
        session_count: int,
    ) -> list[str]:
        """Resolve the latest available trading sessions."""

        if (
            isinstance(session_count, bool)
            or not isinstance(session_count, int)
            or session_count < 1
        ):
            raise ValueError(
                "session_count must be a positive integer."
            )

        available_dates = self.get_available_dates()

        if not available_dates:
            raise ValueError(
                "No BFO trading-date files are available."
            )

        return available_dates[-session_count:]

    def _resolve_date_range(
        self,
        start_date: str,
        end_date: str,
    ) -> list[str]:
        """Resolve available sessions inside an inclusive date range."""

        start_key = self._normalize_date(start_date)
        end_key = self._normalize_date(end_date)

        if start_key > end_key:
            raise ValueError(
                "start_date cannot be later than end_date."
            )

        available_dates = self.get_available_dates()

        selected_dates = [
            trading_date
            for trading_date in available_dates
            if start_key <= trading_date <= end_key
        ]

        if not selected_dates:
            raise ValueError(
                "No BFO trading sessions found in the selected "
                f"date range: {start_key} to {end_key}."
            )

        return selected_dates

    # ---------------------------------------------------------
    # Public analysis methods
    # ---------------------------------------------------------

    def analyze_latest_sessions(
        self,
        session_count: int = 5,
        expiry_date: str | None = None,
    ) -> tuple[pd.DataFrame, pd.DataFrame]:
        """
        Analyse the latest available trading sessions.

        Defaults to the latest five available sessions.

        Returns:
            contract_history_dataframe
            daily_summary_dataframe
        """

        selected_dates = self._resolve_latest_dates(
            session_count
        )

        return self._analyze_dates(
            trading_dates=selected_dates,
            expiry_date=expiry_date,
        )

    def analyze_date_range(
        self,
        start_date: str,
        end_date: str,
        expiry_date: str | None = None,
    ) -> tuple[pd.DataFrame, pd.DataFrame]:
        """
        Analyse all available trading sessions in a date range.

        Both start_date and end_date are inclusive.

        Non-trading dates and dates without BFO files are skipped.
        """

        selected_dates = self._resolve_date_range(
            start_date,
            end_date,
        )

        return self._analyze_dates(
            trading_dates=selected_dates,
            expiry_date=expiry_date,
        )

    # ---------------------------------------------------------
    # Internal multi-session analysis
    # ---------------------------------------------------------

    def _analyze_dates(
        self,
        trading_dates: list[str],
        expiry_date: str | None = None,
    ) -> tuple[pd.DataFrame, pd.DataFrame]:
        """Load snapshots and construct multi-day contract history."""

        if not trading_dates:
            raise ValueError(
                "At least one trading date is required."
            )

        if expiry_date is not None:
            try:
                expiry_date = datetime.strptime(
                    expiry_date,
                    "%Y-%m-%d",
                ).strftime("%Y-%m-%d")
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    "expiry_date must use YYYY-MM-DD format."
                ) from exc

        observations: list[pd.DataFrame] = []
        session_metadata: list[dict[str, Any]] = []

        for session_index, trading_date in enumerate(
            trading_dates
        ):
            snapshot = self.repository.load_snapshot(
                trading_date=trading_date,
                expiry_date=expiry_date,
            )

            metadata = (
                self.history_service.snapshot_metadata(
                    snapshot
                )
            )

            session_metadata.append(
                {
                    "trade_date": trading_date,
                    "session_index": session_index,
                    "spot": metadata["spot"],
                    "atm_strike": metadata["atm_strike"],
                    "contract_count": metadata["rows"],
                }
            )

            if snapshot.empty:
                continue

            aggregated = (
                self.history_service._aggregate_contracts(
                    snapshot
                )
            )

            aggregated["trade_date"] = trading_date
            aggregated["session_index"] = session_index

            observations.append(aggregated)

        if not observations:
            raise ValueError(
                "No option contracts found in the selected "
                "sessions and expiry."
            )

        observed_history = pd.concat(
            observations,
            ignore_index=True,
        )

        history = self._build_complete_history(
            observed_history=observed_history,
            trading_dates=trading_dates,
        )

        history = self._calculate_contract_trends(
            history
        )

        summary = self._build_daily_summary(
            history=history,
            session_metadata=session_metadata,
            trading_dates=trading_dates,
        )

        self.last_history = history.copy()
        self.last_summary = summary.copy()

        return history, summary

    # ---------------------------------------------------------
    # Complete contract/session grid
    # ---------------------------------------------------------

    def _build_complete_history(
        self,
        observed_history: pd.DataFrame,
        trading_dates: list[str],
    ) -> pd.DataFrame:
        """
        Build one row per contract per selected trading session.

        Missing contract observations are retained as rows with
        snapshot_present=False and NA market values.
        """

        contracts = (
            observed_history[self.KEY_COLUMNS]
            .drop_duplicates()
            .sort_values(self.KEY_COLUMNS)
            .reset_index(drop=True)
        )

        sessions = pd.DataFrame(
            {
                "trade_date": trading_dates,
                "session_index": range(len(trading_dates)),
            }
        )

        contracts["_join_key"] = 1
        sessions["_join_key"] = 1

        complete_grid = contracts.merge(
            sessions,
            on="_join_key",
            how="inner",
        ).drop(columns="_join_key")

        observed = observed_history[
            [
                *self.KEY_COLUMNS,
                "trade_date",
                *self.NUMERIC_COLUMNS,
            ]
        ].copy()

        observed["snapshot_present"] = True

        result = complete_grid.merge(
            observed,
            on=[
                *self.KEY_COLUMNS,
                "trade_date",
            ],
            how="left",
            validate="one_to_one",
        )

        result["snapshot_present"] = (
            result["snapshot_present"]
            .fillna(False)
            .astype(bool)
        )

        for column in self.NUMERIC_COLUMNS:
            result[column] = pd.to_numeric(
                result[column],
                errors="coerce",
            )

        result = result.sort_values(
            [
                *self.KEY_COLUMNS,
                "session_index",
            ]
        ).reset_index(drop=True)

        return result

    # ---------------------------------------------------------
    # Contract trend calculations
    # ---------------------------------------------------------

    @staticmethod
    def _calculate_contract_trends(
        history: pd.DataFrame,
    ) -> pd.DataFrame:
        """
        Calculate OI, volume and premium trends per contract.

        Changes are valid only when the contract is present in
        both the current and immediately preceding selected session.
        """

        result = history.copy()

        grouped = result.groupby(
            MultiDayOptionChainAnalyzer.KEY_COLUMNS,
            sort=False,
        )

        previous_present = grouped[
            "snapshot_present"
        ].shift(1)

        result["previous_session_present"] = (
            previous_present.fillna(False).astype(bool)
        )

        consecutive_present = (
            result["snapshot_present"]
            & result["previous_session_present"]
        )

        result["oi_change"] = (
            grouped["open_interest"]
            .diff()
            .where(consecutive_present)
        )

        result["volume_change"] = (
            grouped["volume"]
            .diff()
            .where(consecutive_present)
        )

        result["premium_change"] = (
            grouped["premium"]
            .diff()
            .where(consecutive_present)
        )

        # Percentage changes remain NA when the previous value
        # is missing or zero.
        for source_column, output_column in (
            ("open_interest", "oi_change_pct"),
            ("volume", "volume_change_pct"),
            ("premium", "premium_change_pct"),
        ):
            previous_values = grouped[source_column].shift(1)

            valid = (
                consecutive_present
                & previous_values.notna()
                & previous_values.ne(0)
                & result[source_column].notna()
            )

            result[output_column] = pd.Series(
                pd.NA,
                index=result.index,
                dtype="Float64",
            )

            result.loc[valid, output_column] = (
                (
                    result.loc[valid, source_column]
                    - previous_values.loc[valid]
                )
                / previous_values.loc[valid]
                * 100.0
            )

        # Direction: positive = OI buildup; negative = unwinding.
        result["oi_direction"] = "NO_CHANGE"

        result.loc[
            result["oi_change"].gt(0),
            "oi_direction",
        ] = "BUILDUP"

        result.loc[
            result["oi_change"].lt(0),
            "oi_direction",
        ] = "UNWINDING"

        result.loc[
            result["oi_change"].isna(),
            "oi_direction",
        ] = "NO_DATA"

        # Consecutive buildup/unwinding streaks.
        # Missing observations and zero changes reset the streak.
        result["oi_streak"] = 0

        for _, group in result.groupby(
            MultiDayOptionChainAnalyzer.KEY_COLUMNS,
            sort=False,
        ):
            streak = 0
            previous_direction: str | None = None

            for index, row in group.iterrows():
                direction = row["oi_direction"]

                if direction not in ("BUILDUP", "UNWINDING"):
                    streak = 0
                    previous_direction = None
                    result.at[index, "oi_streak"] = 0
                    continue

                if direction == previous_direction:
                    streak += 1
                else:
                    streak = 1

                result.at[index, "oi_streak"] = streak
                previous_direction = direction

        # ---------------------------------------------------------
        # Cumulative OI change within uninterrupted observations.
        #
        # Each continuous observed sequence receives a segment ID
        # starting at 1. Missing observations receive NA.
        # ---------------------------------------------------------

        result["oi_segment"] = pd.Series(
            pd.NA,
            index=result.index,
            dtype="Int64",
        )

        result["cumulative_oi_change"] = pd.Series(
            pd.NA,
            index=result.index,
            dtype="Float64",
        )

        for _, group in result.groupby(
            MultiDayOptionChainAnalyzer.KEY_COLUMNS,
            sort=False,
        ):
            segment_id = 0
            previous_present = False
            baseline = None

            for index, row in group.iterrows():
                if not row["snapshot_present"]:
                    previous_present = False
                    baseline = None
                    continue

                if not previous_present:
                    segment_id += 1
                    baseline = row["open_interest"]

                result.at[index, "oi_segment"] = segment_id

                if pd.notna(baseline) and pd.notna(
                    row["open_interest"]
                ):
                    result.at[index, "cumulative_oi_change"] = (
                        row["open_interest"] - baseline
                    )

                previous_present = True

        return result

    # ---------------------------------------------------------
    # Daily summary
    # ---------------------------------------------------------

    @staticmethod
    def _build_daily_summary(
        history: pd.DataFrame,
        session_metadata: list[dict[str, Any]],
        trading_dates: list[str],
    ) -> pd.DataFrame:
        """Build session-level CE/PE OI and volume summaries."""

        metadata_by_date = {
            item["trade_date"]: item
            for item in session_metadata
        }

        summary_rows: list[dict[str, Any]] = []

        for trading_date in trading_dates:
            daily = history[
                history["trade_date"].eq(trading_date)
            ]

            present = daily[
                daily["snapshot_present"]
            ]

            ce = present[
                present["option_type"].eq("CE")
            ]

            pe = present[
                present["option_type"].eq("PE")
            ]

            metadata = metadata_by_date[trading_date]

            def safe_sum(
                dataframe: pd.DataFrame,
                column: str,
            ) -> float | None:
                values = pd.to_numeric(
                    dataframe[column],
                    errors="coerce",
                )

                if values.notna().sum() == 0:
                    return None

                return float(values.sum())

            summary_rows.append(
                {
                    "trade_date": trading_date,
                    "spot": metadata["spot"],
                    "atm_strike": metadata["atm_strike"],
                    "contract_count": metadata["contract_count"],
                    "tracked_contracts": int(len(daily)),
                    "present_contracts": int(
                        daily["snapshot_present"].sum()
                    ),
                    "missing_contracts": int(
                        (~daily["snapshot_present"]).sum()
                    ),
                    "ce_contracts": int(len(ce)),
                    "pe_contracts": int(len(pe)),
                    "ce_open_interest": safe_sum(
                        ce,
                        "open_interest",
                    ),
                    "pe_open_interest": safe_sum(
                        pe,
                        "open_interest",
                    ),
                    "total_open_interest": safe_sum(
                        present,
                        "open_interest",
                    ),
                    "ce_volume": safe_sum(
                        ce,
                        "volume",
                    ),
                    "pe_volume": safe_sum(
                        pe,
                        "volume",
                    ),
                    "total_volume": safe_sum(
                        present,
                        "volume",
                    ),
                }
            )

        return pd.DataFrame(summary_rows)

    # ---------------------------------------------------------
    # Contract history lookup
    # ---------------------------------------------------------

    def get_contract_history(
        self,
        strike: float,
        option_type: str,
        expiry_date: str | None = None,
    ) -> pd.DataFrame:
        """
        Return the multi-day history for one contract.

        Run analyze_latest_sessions() or analyze_date_range()
        before calling this method.
        """

        if self.last_history is None:
            raise RuntimeError(
                "Run a multi-day analysis before requesting "
                "contract history."
            )

        normalized_type = option_type.upper().strip()

        if normalized_type not in ("CE", "PE"):
            raise ValueError(
                "option_type must be CE or PE."
            )

        result = self.last_history[
            self.last_history["strike"].eq(float(strike))
            & self.last_history["option_type"].eq(
                normalized_type
            )
        ].copy()

        if expiry_date is not None:
            expiry_key = self._normalize_date(expiry_date)

            result = result[
                result["expiry_date"].eq(expiry_key)
            ]

        return result.sort_values(
            "session_index"
        ).reset_index(drop=True)

    # ---------------------------------------------------------
    # Summary access
    # ---------------------------------------------------------

    def get_daily_summary(self) -> pd.DataFrame:
        """Return the summary from the most recent analysis."""

        if self.last_summary is None:
            raise RuntimeError(
                "Run a multi-day analysis before requesting "
                "the daily summary."
            )

        return self.last_summary.copy()