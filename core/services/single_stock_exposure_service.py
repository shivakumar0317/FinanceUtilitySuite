"""
Enterprise RMS - Single Stock Exposure Service.

Calculates client-level and member-level single-scrip exposure against the
approved RMS business limits.

The service is deliberately independent from the existing concentration-risk
service. Existing MTF Dashboard / Stock Master calculations therefore remain
unchanged.
"""

from __future__ import annotations

from collections.abc import Iterable

import pandas as pd

from core.config.single_stock_exposure import SingleStockExposureConfig
from core.services.index_constituent_service import IndexConstituentService


class SingleStockExposureService:
    """Calculate Single Scrip Exposure conditions for RMS."""

    REQUIRED_COLUMNS = {
        "AccountId",
        "Symbol",
        "BUY VALUE",
    }

    @classmethod
    def calculate(
        cls,
        dataframe: pd.DataFrame,
        *,
        config: SingleStockExposureConfig | None = None,
        nifty_50_symbols: Iterable[str] | None = None,
        nifty_next_100_symbols: Iterable[str] | None = None,
    ) -> pd.DataFrame:
        """Return one row per AccountId + Symbol with exposure decisions.

        Classification columns are optional and may be supplied by the
        existing enrichment pipeline:

        - ``NIFTY 50`` / ``NIFTY50``
        - ``NIFTY NEXT 100`` / ``NIFTY_NEXT_100``
        - ``F&O`` / ``IS_FNO``
        - ``MarKet Cap Category`` / ``Market Cap Category``

        If index memberships are not present as columns, symbol sets can be
        supplied through ``nifty_50_symbols`` and ``nifty_next_100_symbols``.

        Unknown or unavailable client-level classification is treated as
        ``Unclassified`` rather than as a zero-limit breach.
        """

        cfg = config or SingleStockExposureConfig()
        cfg.validate()

        # Load the maintained NIFTY reference automatically when explicit
        # symbol sets are not supplied.
        if nifty_50_symbols is None or nifty_next_100_symbols is None:
            index_service = IndexConstituentService()
            index_reference = index_service.load()

            if nifty_50_symbols is None:
                nifty_50_symbols = index_reference["nifty_50"]

            if nifty_next_100_symbols is None:
                nifty_next_100_symbols = index_reference["nifty_next_100"]

        if not isinstance(dataframe, pd.DataFrame):
            raise TypeError("Expected a pandas DataFrame.")

        missing = sorted(
            cls.REQUIRED_COLUMNS.difference(dataframe.columns)
        )

        if missing:
            raise ValueError(
                "Missing required columns: " + ", ".join(missing)
            )

        frame = dataframe.copy()

        # --------------------------------------------------------------
        # Normalize identifiers.
        # --------------------------------------------------------------

        frame["AccountId"] = (
            frame["AccountId"]
            .fillna("")
            .astype(str)
            .str.strip()
        )

        frame["Symbol"] = (
            frame["Symbol"]
            .fillna("")
            .astype(str)
            .str.strip()
            .str.upper()
        )

        frame["BUY VALUE"] = (
            pd.to_numeric(
                frame["BUY VALUE"],
                errors="coerce",
            )
            .fillna(0.0)
        )

        frame = frame[
            frame["AccountId"].ne("")
            & frame["Symbol"].ne("")
        ].copy()

        if frame.empty:
            return cls._empty_result()

        # --------------------------------------------------------------
        # Exposure is based on BUY VALUE, matching the central RMS
        # concentration engine's exposure basis.
        # --------------------------------------------------------------

        grouped = (
            frame.groupby(
                ["AccountId", "Symbol"],
                as_index=False,
                sort=False,
            )
            .agg(
                Exposure=(
                    "BUY VALUE",
                    lambda values: values.abs().sum(),
                )
            )
        )

        # --------------------------------------------------------------
        # Build symbol-level classification.
        # --------------------------------------------------------------

        classification = cls._build_symbol_classification(
            frame,
            nifty_50_symbols=nifty_50_symbols,
            nifty_next_100_symbols=nifty_next_100_symbols,
        )

        grouped = grouped.merge(
            classification,
            on="Symbol",
            how="left",
        )

        grouped["Stock Category"] = (
            grouped["Stock Category"]
            .fillna("Unclassified")
            .replace("", "Unclassified")
        )

        grouped["Is NIFTY 50"] = (
            grouped["Is NIFTY 50"]
            .fillna(False)
            .astype(bool)
        )

        grouped["Is NIFTY NEXT 100"] = (
            grouped["Is NIFTY NEXT 100"]
            .fillna(False)
            .astype(bool)
        )

        grouped["Is F&O"] = (
            grouped["Is F&O"]
            .fillna(False)
            .astype(bool)
        )

        # --------------------------------------------------------------
        # Client-level exposure condition.
        # --------------------------------------------------------------

        grouped["Client Limit"] = grouped.apply(
            lambda row: cls._client_limit(row, cfg),
            axis=1,
        )

        grouped["Client Utilization %"] = cls._utilization(
            grouped["Exposure"],
            grouped["Client Limit"],
        )

        grouped["Client Status"] = grouped.apply(
            cls._client_status,
            axis=1,
        )

        # --------------------------------------------------------------
        # Member-level exposure.
        # --------------------------------------------------------------

        member = (
            grouped.groupby(
                "Symbol",
                as_index=False,
                sort=False,
            )["Exposure"]
            .sum()
            .rename(
                columns={
                    "Exposure": "Member Exposure",
                }
            )
        )

        member["Member Limit"] = member.apply(
            lambda row: cls._member_limit_for_symbol(
                row["Symbol"],
                classification,
                cfg,
            ),
            axis=1,
        )

        member["Member Utilization %"] = cls._utilization(
            member["Member Exposure"],
            member["Member Limit"],
        )

        member["Member Status"] = member.apply(
            lambda row: (
                "Breach"
                if row["Member Exposure"] > row["Member Limit"]
                else "Within Limit"
            ),
            axis=1,
        )

        # --------------------------------------------------------------
        # Combine client + member results.
        # --------------------------------------------------------------

        result = grouped.merge(
            member,
            on="Symbol",
            how="left",
        )

        result["Overall Status"] = result.apply(
            cls._overall_status,
            axis=1,
        )

        # --------------------------------------------------------------
        # Final output columns.
        # --------------------------------------------------------------

        columns = [
            "AccountId",
            "Symbol",
            "Stock Category",
            "Is NIFTY 50",
            "Is NIFTY NEXT 100",
            "Is F&O",
            "Exposure",
            "Client Limit",
            "Client Utilization %",
            "Client Status",
            "Member Exposure",
            "Member Limit",
            "Member Utilization %",
            "Member Status",
            "Overall Status",
        ]

        result = result[columns].sort_values(
            [
                "Overall Status",
                "Client Utilization %",
                "Member Utilization %",
            ],
            ascending=[
                True,
                False,
                False,
            ],
            na_position="last",
        ).reset_index(drop=True)

        # --------------------------------------------------------------
        # Numeric formatting.
        # --------------------------------------------------------------

        for column in (
            "Exposure",
            "Member Exposure",
            "Member Limit",
        ):
            result[column] = pd.to_numeric(
                result[column],
                errors="coerce",
            ).round(2)

        result["Client Limit"] = pd.to_numeric(
            result["Client Limit"],
            errors="coerce",
        ).round(2)

        for column in (
            "Client Utilization %",
            "Member Utilization %",
        ):
            result[column] = result[column].round(2)

        return result

    # ------------------------------------------------------------------
    # Client-level status
    # ------------------------------------------------------------------

    @staticmethod
    def _client_limit(
        row: pd.Series,
        config: SingleStockExposureConfig,
    ) -> float | None:
        """Return the applicable client-level exposure limit.

        Business priority:

        1. NIFTY 50 OR F&O
           -> client-level exposure limit

        2. Large Cap / Mid Cap
           -> large_mid_cap_limit

        3. Small Cap
           -> small_cap_limit

        4. Unknown / Other / Unclassified
           -> no client limit available

        An unknown classification must not be converted into a zero-limit
        breach because zero is not a valid RMS business limit.
        """

        if bool(row["Is NIFTY 50"]) or bool(row["Is F&O"]):
            return config.client_level_exposure_limit

        category = (
            str(row["Stock Category"])
            .strip()
            .lower()
        )

        if category in {
            "large cap",
            "mid cap",
            "large",
            "mid",
        }:
            return config.large_mid_cap_limit

        if category in {
            "small cap",
            "small",
        }:
            return config.small_cap_limit
        # Unknown classification has no client-level limit.
        return None

    @staticmethod
    def _client_status(row: pd.Series) -> str:
        """Return client-level exposure status."""

        client_limit = row["Client Limit"]

        if pd.isna(client_limit):
            return "Unclassified"

        if row["Exposure"] > client_limit:
            return "Breach"

        return "Within Limit"

    # ------------------------------------------------------------------
    # Overall status
    # ------------------------------------------------------------------

    @staticmethod
    def _overall_status(row: pd.Series) -> str:
        """Combine client-level and member-level conditions.

        A genuine client or member breach remains a Breach.

        If the client classification is unavailable but the member condition
        is within its configured limit, the overall condition is reported as
        Unclassified rather than incorrectly reporting a breach.
        """

        if row["Client Status"] == "Breach":
            return "Breach"

        if row["Member Status"] == "Breach":
            return "Breach"

        if row["Client Status"] == "Unclassified":
            return "Unclassified"

        return "Within Limit"

    # ------------------------------------------------------------------
    # Member-level limit
    # ------------------------------------------------------------------

    @staticmethod
    def _member_limit_for_symbol(
        symbol: str,
        classification: pd.DataFrame,
        config: SingleStockExposureConfig,
    ) -> float:
        """Return the configured member-level limit for a symbol."""

        row = classification.loc[
            classification["Symbol"].eq(symbol)
        ]

        if row.empty:
            percent = config.other_member_percent
        else:
            record = row.iloc[0]

            if bool(record["Is NIFTY 50"]):
                percent = config.nifty_50_member_percent

            elif bool(record["Is NIFTY NEXT 100"]):
                percent = config.nifty_next_100_member_percent

            else:
                percent = config.other_member_percent

        return (
            config.mtf_approved_for_member
            * percent
            / 100.0
        )

    # ------------------------------------------------------------------
    # Utilization
    # ------------------------------------------------------------------

    @staticmethod
    def _utilization(
        exposure: pd.Series,
        limit: pd.Series,
    ) -> pd.Series:
        """Calculate utilization percentage.

        Missing client limits produce NA utilization instead of 0%.
        """

        numeric_limit = pd.to_numeric(
            limit,
            errors="coerce",
        )

        numeric_exposure = pd.to_numeric(
            exposure,
            errors="coerce",
        )

        utilization = numeric_exposure.div(
            numeric_limit.where(numeric_limit > 0),
        ).mul(100)

        return utilization

    # ------------------------------------------------------------------
    # Symbol classification
    # ------------------------------------------------------------------

    @classmethod
    def _build_symbol_classification(
        cls,
        frame: pd.DataFrame,
        *,
        nifty_50_symbols: Iterable[str] | None,
        nifty_next_100_symbols: Iterable[str] | None,
    ) -> pd.DataFrame:
        """Build one classification record per symbol."""

        symbols = pd.DataFrame(
            {
                "Symbol": frame["Symbol"].drop_duplicates()
            }
        )

        nifty_50 = {
            str(value).strip().upper()
            for value in (nifty_50_symbols or [])
        }

        nifty_next_100 = {
            str(value).strip().upper()
            for value in (nifty_next_100_symbols or [])
        }

        symbols["Is NIFTY 50"] = (
            symbols["Symbol"].isin(nifty_50)
        )

        symbols["Is NIFTY NEXT 100"] = (
            symbols["Symbol"].isin(nifty_next_100)
        )

        symbols["Is F&O"] = cls._boolean_column(
            frame,
            (
                "F&O",
                "IS_FNO",
                "Is F&O",
            ),
            symbols["Symbol"],
        )

        symbols["Stock Category"] = cls._category_column(
            frame,
            symbols["Symbol"],
        )

        # --------------------------------------------------------------
        # Explicit classification columns take precedence over the
        # optional symbol reference sets.
        # --------------------------------------------------------------

        nifty_50_column = cls._find_column(
            frame,
            (
                "NIFTY 50",
                "NIFTY50",
                "Is NIFTY 50",
            ),
        )

        nifty_next_column = cls._find_column(
            frame,
            (
                "NIFTY NEXT 100",
                "NIFTY_NEXT_100",
                "Is NIFTY NEXT 100",
            ),
        )

        if nifty_50_column:
            symbols["Is NIFTY 50"] = (
                cls._truthy_by_symbol(
                    frame,
                    nifty_50_column,
                    symbols["Symbol"],
                )
            )

        if nifty_next_column:
            symbols["Is NIFTY NEXT 100"] = (
                cls._truthy_by_symbol(
                    frame,
                    nifty_next_column,
                    symbols["Symbol"],
                )
            )

        return symbols

    # ------------------------------------------------------------------
    # Find column
    # ------------------------------------------------------------------

    @staticmethod
    def _find_column(
        frame: pd.DataFrame,
        candidates: tuple[str, ...],
    ) -> str | None:
        """Find a dataframe column case-insensitively."""

        lookup = {
            str(column).strip().upper(): column
            for column in frame.columns
        }

        for candidate in candidates:
            column = lookup.get(candidate.upper())

            if column is not None:
                return str(column)

        return None

    # ------------------------------------------------------------------
    # Boolean classification
    # ------------------------------------------------------------------

    @classmethod
    def _boolean_column(
        cls,
        frame: pd.DataFrame,
        candidates: tuple[str, ...],
        symbols: pd.Series,
    ) -> pd.Series:
        """Return a boolean classification by symbol."""

        column = cls._find_column(
            frame,
            candidates,
        )

        if not column:
            return pd.Series(
                False,
                index=symbols.index,
            )

        return cls._truthy_by_symbol(
            frame,
            column,
            symbols,
        )

    @staticmethod
    def _truthy_by_symbol(
        frame: pd.DataFrame,
        column: str,
        symbols: pd.Series,
    ) -> pd.Series:
        """Evaluate truthy values grouped by symbol."""

        truthy = {
            "1",
            "true",
            "yes",
            "y",
            "t",
        }

        temp = frame[
            ["Symbol", column]
        ].copy()

        temp["_truthy"] = (
            temp[column]
            .astype(str)
            .str.strip()
            .str.lower()
            .isin(truthy)
        )

        flags = (
            temp.groupby("Symbol")["_truthy"]
            .any()
        )

        return (
            symbols.map(flags)
            .fillna(False)
            .astype(bool)
        )

    # ------------------------------------------------------------------
    # Market-cap category
    # ------------------------------------------------------------------

    @classmethod
    def _category_column(
        cls,
        frame: pd.DataFrame,
        symbols: pd.Series,
    ) -> pd.Series:
        """Return market-cap category by symbol."""

        column = cls._find_column(
            frame,
            (
                "MarKet Cap Category",
                "Market Cap Category",
                "MarketCapCategory",
            ),
        )

        if not column:
            return pd.Series(
                "Unclassified",
                index=symbols.index,
            )

        temp = frame[
            ["Symbol", column]
        ].copy()

        temp[column] = (
            temp[column]
            .fillna("")
            .astype(str)
            .str.strip()
        )

        categories = (
            temp[temp[column].ne("")]
            .groupby("Symbol")[column]
            .first()
        )

        return (
            symbols.map(categories)
            .fillna("Unclassified")
            .replace("", "Unclassified")
        )

    # ------------------------------------------------------------------
    # Empty result
    # ------------------------------------------------------------------

    @staticmethod
    def _empty_result() -> pd.DataFrame:
        """Return an empty result with the expected schema."""

        return pd.DataFrame(
            columns=[
                "AccountId",
                "Symbol",
                "Stock Category",
                "Is NIFTY 50",
                "Is NIFTY NEXT 100",
                "Is F&O",
                "Exposure",
                "Client Limit",
                "Client Utilization %",
                "Client Status",
                "Member Exposure",
                "Member Limit",
                "Member Utilization %",
                "Member Status",
                "Overall Status",
            ]
        )