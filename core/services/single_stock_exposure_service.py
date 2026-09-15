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
        """
        cfg = config or SingleStockExposureConfig()
        cfg.validate()

        if nifty_50_symbols is None and nifty_next_100_symbols is None:
            index_service = IndexConstituentService()
            nifty_50_symbols = index_service.nifty_50_symbols()
            nifty_next_100_symbols = index_service.nifty_next_100_symbols()

        if not isinstance(dataframe, pd.DataFrame):
            raise TypeError("Expected a pandas DataFrame.")

        missing = sorted(cls.REQUIRED_COLUMNS.difference(dataframe.columns))
        if missing:
            raise ValueError("Missing required columns: " + ", ".join(missing))

        frame = dataframe.copy()
        frame["AccountId"] = (
            frame["AccountId"].fillna("").astype(str).str.strip()
        )
        frame["Symbol"] = (
            frame["Symbol"].fillna("").astype(str).str.strip().str.upper()
        )
        frame["BUY VALUE"] = pd.to_numeric(frame["BUY VALUE"], errors="coerce").fillna(0.0)

        frame = frame[frame["AccountId"].ne("") & frame["Symbol"].ne("")].copy()
        if frame.empty:
            return cls._empty_result()

        # Exposure is based on BUY VALUE, matching the central RMS
        # concentration engine's exposure basis.
        grouped = (
            frame.groupby(["AccountId", "Symbol"], as_index=False, sort=False)
            .agg(Exposure=("BUY VALUE", lambda values: values.abs().sum()))
        )

        classification = cls._build_symbol_classification(
            frame,
            nifty_50_symbols=nifty_50_symbols,
            nifty_next_100_symbols=nifty_next_100_symbols,
        )

        grouped = grouped.merge(classification, on="Symbol", how="left")
        grouped["Stock Category"] = grouped["Stock Category"].fillna("Other")
        grouped["Is NIFTY 50"] = grouped["Is NIFTY 50"].fillna(False)
        grouped["Is NIFTY NEXT 100"] = grouped["Is NIFTY NEXT 100"].fillna(False)
        grouped["Is F&O"] = grouped["Is F&O"].fillna(False)

        grouped["Client Limit"] = grouped.apply(
            lambda row: cls._client_limit(row, cfg), axis=1
        )
        grouped["Client Utilization %"] = cls._utilization(
            grouped["Exposure"], grouped["Client Limit"]
        )
        grouped["Client Status"] = grouped.apply(
            lambda row: "Breach" if row["Exposure"] > row["Client Limit"] else "Within Limit",
            axis=1,
        )

        member = (
            grouped.groupby("Symbol", as_index=False, sort=False)["Exposure"]
            .sum()
            .rename(columns={"Exposure": "Member Exposure"})
        )
        member["Member Limit"] = member.apply(
            lambda row: cls._member_limit_for_symbol(
                row["Symbol"], classification, cfg
            ),
            axis=1,
        )
        member["Member Utilization %"] = cls._utilization(
            member["Member Exposure"], member["Member Limit"]
        )
        member["Member Status"] = member.apply(
            lambda row: "Breach" if row["Member Exposure"] > row["Member Limit"] else "Within Limit",
            axis=1,
        )

        result = grouped.merge(member, on="Symbol", how="left")
        result["Overall Status"] = result.apply(
            lambda row: "Breach"
            if row["Client Status"] == "Breach" or row["Member Status"] == "Breach"
            else "Within Limit",
            axis=1,
        )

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
            ["Overall Status", "Client Utilization %", "Member Utilization %"],
            ascending=[True, False, False],
        ).reset_index(drop=True)

        for column in ("Exposure", "Client Limit", "Member Exposure", "Member Limit"):
            result[column] = result[column].round(2)
        for column in ("Client Utilization %", "Member Utilization %"):
            result[column] = result[column].round(2)

        return result

    @staticmethod
    def _client_limit(row: pd.Series, config: SingleStockExposureConfig) -> float:
        if bool(row["Is NIFTY 50"]) or bool(row["Is F&O"]):
            return config.client_level_exposure_limit

        category = str(row["Stock Category"]).strip().lower()
        if category in {"large cap", "mid cap", "large", "mid"}:
            return config.large_mid_cap_limit
        if category in {"small cap", "small"}:
            return config.small_cap_limit

        # Unknown classification is intentionally not given a permissive
        # default. It must be classified before a production breach decision.
        return 0.0

    @staticmethod
    def _member_limit_for_symbol(
        symbol: str,
        classification: pd.DataFrame,
        config: SingleStockExposureConfig,
    ) -> float:
        row = classification.loc[classification["Symbol"].eq(symbol)]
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

        return config.mtf_approved_for_member * percent / 100.0

    @staticmethod
    def _utilization(exposure: pd.Series, limit: pd.Series) -> pd.Series:
        return exposure.div(limit.replace(0, pd.NA)).mul(100).fillna(0.0)

    @classmethod
    def _build_symbol_classification(
        cls,
        frame: pd.DataFrame,
        *,
        nifty_50_symbols: Iterable[str] | None,
        nifty_next_100_symbols: Iterable[str] | None,
    ) -> pd.DataFrame:
        symbols = pd.DataFrame({"Symbol": frame["Symbol"].drop_duplicates()})

        nifty_50 = {str(value).strip().upper() for value in (nifty_50_symbols or [])}
        nifty_next_100 = {
            str(value).strip().upper() for value in (nifty_next_100_symbols or [])
        }

        symbols["Is NIFTY 50"] = symbols["Symbol"].isin(nifty_50)
        symbols["Is NIFTY NEXT 100"] = symbols["Symbol"].isin(nifty_next_100)
        symbols["Is F&O"] = cls._boolean_column(frame, ("F&O", "IS_FNO", "Is F&O"), symbols["Symbol"])
        symbols["Stock Category"] = cls._category_column(frame, symbols["Symbol"])

        # If explicit classification columns exist, they take precedence over
        # the optional symbol sets.
        nifty_50_column = cls._find_column(frame, ("NIFTY 50", "NIFTY50", "Is NIFTY 50"))
        nifty_next_column = cls._find_column(
            frame, ("NIFTY NEXT 100", "NIFTY_NEXT_100", "Is NIFTY NEXT 100")
        )
        if nifty_50_column:
            symbols["Is NIFTY 50"] = cls._truthy_by_symbol(frame, nifty_50_column, symbols["Symbol"])
        if nifty_next_column:
            symbols["Is NIFTY NEXT 100"] = cls._truthy_by_symbol(
                frame, nifty_next_column, symbols["Symbol"]
            )

        return symbols

    @staticmethod
    def _find_column(frame: pd.DataFrame, candidates: tuple[str, ...]) -> str | None:
        lookup = {str(column).strip().upper(): column for column in frame.columns}
        for candidate in candidates:
            column = lookup.get(candidate.upper())
            if column is not None:
                return str(column)
        return None

    @classmethod
    def _boolean_column(
        cls,
        frame: pd.DataFrame,
        candidates: tuple[str, ...],
        symbols: pd.Series,
    ) -> pd.Series:
        column = cls._find_column(frame, candidates)
        if not column:
            return pd.Series(False, index=symbols.index)
        return cls._truthy_by_symbol(frame, column, symbols)

    @staticmethod
    def _truthy_by_symbol(
        frame: pd.DataFrame,
        column: str,
        symbols: pd.Series,
    ) -> pd.Series:
        truthy = {"1", "true", "yes", "y", "t"}
        temp = frame[["Symbol", column]].copy()
        temp["_truthy"] = temp[column].astype(str).str.strip().str.lower().isin(truthy)
        flags = temp.groupby("Symbol") ["_truthy"].any()
        return symbols.map(flags).fillna(False).astype(bool)

    @classmethod
    def _category_column(cls, frame: pd.DataFrame, symbols: pd.Series) -> pd.Series:
        column = cls._find_column(
            frame,
            ("MarKet Cap Category", "Market Cap Category", "MarketCapCategory"),
        )
        if not column:
            return pd.Series("Other", index=symbols.index)

        temp = frame[["Symbol", column]].copy()
        temp[column] = temp[column].fillna("").astype(str).str.strip()
        categories = (
            temp[temp[column].ne("")]
            .groupby("Symbol")[column]
            .first()
        )
        return symbols.map(categories).fillna("Other")

    @staticmethod
    def _empty_result() -> pd.DataFrame:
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
