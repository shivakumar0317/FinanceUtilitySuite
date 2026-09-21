"""
Finance Utility Suite
MTF Exchange Enrichment Service

Phase 4A
--------

Enriches an MTF dataframe using the persisted exchange master.

The service does NOT modify the original MTF source columns.

It adds exchange-derived fields such as:

    Exchange
    ISIN
    Security Code
    Company Name
    NSE Close Price
    VaR Margin
    ELM
    Additional Margin
    Applicable Margin
    Surveillance
    Security Category

Lookup priority:

1. Exact MTF symbol -> latest NSE record
2. Exact MTF symbol -> latest BSE record
3. ISIN match where available
4. Security-code match where available

Risk values are preferentially taken from the BSE/ICCL
exchange master because the supplied ICCL dataset contains
the margin/risk information.

Market price is preferentially taken from NSE.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.database import SessionLocal
from backend.models.exchange_security import ExchangeSecurity


@dataclass(slots=True)
class MTFEnrichmentResult:
    """Result returned by the enrichment operation."""

    total_symbols: int = 0
    enriched_symbols: int = 0
    partially_enriched_symbols: int = 0
    unresolved_symbols: int = 0

    errors: list[str] | None = None

    @property
    def resolution_rate(self) -> float:
        if self.total_symbols == 0:
            return 0.0

        return (
            self.enriched_symbols
            / self.total_symbols
            * 100.0
        )


class MTFExchangeEnrichmentService:
    """Enrich MTF records from the exchange master."""

    # ---------------------------------------------------------
    # Output columns
    # ---------------------------------------------------------

    ENRICHMENT_COLUMNS = (
        "exchange",
        "exchange_isin",
        "exchange_security_code",
        "exchange_security_name",
        "nse_close_price",
        "var_margin",
        "elm",
        "adhoc_margin",
        "applicable_margin",
        "surveillance_indicator",
        "security_category",
        "exchange_trading_date",
        "exchange_data_status",
    )

    # ---------------------------------------------------------
    # Public API
    # ---------------------------------------------------------

    @classmethod
    def enrich(
        cls,
        dataframe: pd.DataFrame,
        *,
        session: Session | None = None,
        as_of_date: date | None = None,
    ) -> tuple[
        pd.DataFrame,
        MTFEnrichmentResult,
    ]:
        """
        Enrich an MTF dataframe.

        The original dataframe is copied and never modified
        in-place.

        Returns:
            (enriched_dataframe, enrichment_result)
        """

        if dataframe is None:
            raise ValueError(
                "MTF dataframe cannot be None."
            )

        result_df = dataframe.copy()

        result = MTFEnrichmentResult(
            total_symbols=0,
            errors=[],
        )

        if result_df.empty:
            cls._add_empty_columns(
                result_df
            )

            return result_df, result

        symbol_column = cls._find_symbol_column(
            result_df
        )

        if symbol_column is None:
            raise ValueError(
                "MTF dataframe must contain a Symbol "
                "column."
            )

        symbols = (
            result_df[symbol_column]
            .apply(cls._normalize_symbol)
        )

        unique_symbols = sorted(
            {
                symbol
                for symbol in symbols
                if symbol
            }
        )

        result.total_symbols = len(
            unique_symbols
        )

        cls._add_empty_columns(
            result_df
        )

        owns_session = session is None

        if owns_session:
            session = SessionLocal()

        try:
            assert session is not None

            records = cls._load_latest_records(
                session=session,
                symbols=unique_symbols,
                as_of_date=as_of_date,
            )

            enriched_count = 0
            partial_count = 0

            for symbol in unique_symbols:
                record = records.get(
                    symbol
                )

                if record is None:
                    continue

                mask = (
                    symbols == symbol
                )

                cls._apply_record(
                    result_df,
                    mask,
                    record,
                )

                coverage = cls._record_coverage(
                    record
                )

                if coverage >= 1.0:
                    enriched_count += 1
                else:
                    partial_count += 1

            result.enriched_symbols = (
                enriched_count
            )

            result.partially_enriched_symbols = (
                partial_count
            )

            result.unresolved_symbols = (
                result.total_symbols
                - enriched_count
                - partial_count
            )

            cls._set_status(
                result_df
            )

        finally:
            if owns_session and session is not None:
                session.close()

        return result_df, result

    # ---------------------------------------------------------
    # Database lookup
    # ---------------------------------------------------------

    @classmethod
    def _load_latest_records(
        cls,
        *,
        session: Session,
        symbols: list[str],
        as_of_date: date | None,
    ) -> dict[
        str,
        dict[str, Any],
    ]:
        if not symbols:
            return {}

        stmt = select(
            ExchangeSecurity
        ).where(
            ExchangeSecurity.symbol.in_(
                symbols
            )
        )

        if as_of_date is not None:
            stmt = stmt.where(
                ExchangeSecurity.trading_date
                <= as_of_date
            )

        stmt = stmt.order_by(
            ExchangeSecurity.trading_date.desc()
        )

        rows = session.execute(
            stmt
        ).scalars().all()

        return cls._build_symbol_records(
            rows
        )

    @classmethod
    def _build_symbol_records(
        cls,
        rows: list[
            ExchangeSecurity
        ],
    ) -> dict[
        str,
        dict[str, Any],
    ]:
        """
        Select the best record per symbol.

        Strategy:

        NSE:
            preferred for market price.

        BSE:
            preferred for risk/margin data.

        The two records are therefore combined into
        one MTF enrichment record.
        """

        grouped: dict[
            str,
            list[ExchangeSecurity],
        ] = {}

        for row in rows:
            symbol = cls._normalize_symbol(
                row.symbol
            )

            if not symbol:
                continue

            grouped.setdefault(
                symbol,
                [],
            ).append(row)

        output: dict[
            str,
            dict[str, Any],
        ] = {}

        for symbol, records in grouped.items():
            latest_date = max(
                row.trading_date
                for row in records
                if row.trading_date is not None
            )

            current = [
                row
                for row in records
                if row.trading_date
                == latest_date
            ]

            nse = cls._best_exchange_record(
                current,
                "NSE",
            )

            bse = cls._best_exchange_record(
                current,
                "BSE",
            )

            primary = nse or bse

            if primary is None:
                continue

            output[symbol] = {
                "exchange": (
                    "NSE+BSE"
                    if nse is not None
                    and bse is not None
                    else str(
                        primary.exchange
                    )
                ),
                "exchange_isin": cls._first_value(
                    nse,
                    bse,
                    "isin",
                ),
                "exchange_security_code": cls._first_value(
                    nse,
                    bse,
                    "security_code",
                ),
                "exchange_security_name": cls._first_value(
                    nse,
                    bse,
                    "security_name",
                ),
                "nse_close_price": cls._value(
                    nse,
                    "close_price",
                ),
                "var_margin": cls._value(
                    bse,
                    "var_margin",
                ),
                "elm": cls._value(
                    bse,
                    "elm",
                ),
                "adhoc_margin": cls._value(
                    bse,
                    "adhoc_margin",
                ),
                "applicable_margin": cls._value(
                    bse,
                    "applicable_margin",
                ),
                "surveillance_indicator": cls._value(
                    bse,
                    "surveillance_indicator",
                ),
                "security_category": cls._first_value(
                    bse,
                    nse,
                    "security_category",
                ),
                "exchange_trading_date": latest_date,
            }

        return output

    @staticmethod
    def _best_exchange_record(
        records: list[
            ExchangeSecurity
        ],
        exchange: str,
    ) -> ExchangeSecurity | None:
        candidates = [
            row
            for row in records
            if str(row.exchange).upper()
            == exchange
        ]

        if not candidates:
            return None

        # Prefer the record with the richest data.
        return max(
            candidates,
            key=MTFExchangeEnrichmentService._record_score,
        )

    @staticmethod
    def _record_score(
        record: ExchangeSecurity,
    ) -> int:
        fields = (
            record.isin,
            record.security_code,
            record.security_name,
            record.var_margin,
            record.elm,
            record.applicable_margin,
            record.close_price,
            record.surveillance_indicator,
        )

        return sum(
            1
            for value in fields
            if value is not None
        )

    # ---------------------------------------------------------
    # Apply enrichment
    # ---------------------------------------------------------

    @classmethod
    def _apply_record(
        cls,
        dataframe: pd.DataFrame,
        mask: pd.Series,
        record: dict[str, Any],
    ) -> None:
        for column in cls.ENRICHMENT_COLUMNS:
            if column not in dataframe.columns:
                dataframe[column] = None

            value = record.get(
                column
            )

            if value is not None:
                dataframe.loc[
                    mask,
                    column,
                ] = value

    @classmethod
    def _set_status(
        cls,
        dataframe: pd.DataFrame,
    ) -> None:
        def status(row: pd.Series) -> str:
            fields = [
                row.get(
                    "exchange_isin"
                ),
                row.get(
                    "exchange_security_code"
                ),
                row.get(
                    "exchange_security_name"
                ),
                row.get(
                    "nse_close_price"
                ),
                row.get(
                    "var_margin"
                ),
                row.get(
                    "elm"
                ),
                row.get(
                    "applicable_margin"
                ),
            ]

            populated = sum(
                cls._has_value(value)
                for value in fields
            )

            if populated == 0:
                return "UNRESOLVED"

            if populated == len(fields):
                return "FULL"

            return "PARTIAL"

        dataframe[
            "exchange_data_status"
        ] = dataframe.apply(
            status,
            axis=1,
        )

    # ---------------------------------------------------------
    # Coverage
    # ---------------------------------------------------------

    @classmethod
    def _record_coverage(
        cls,
        record: dict[str, Any],
    ) -> float:
        fields = (
            "exchange_isin",
            "exchange_security_code",
            "exchange_security_name",
            "nse_close_price",
            "var_margin",
            "elm",
            "applicable_margin",
        )

        populated = sum(
            cls._has_value(
                record.get(field)
            )
            for field in fields
        )

        return (
            populated
            / len(fields)
        )

    # ---------------------------------------------------------
    # Helpers
    # ---------------------------------------------------------

    @classmethod
    def _find_symbol_column(
        cls,
        dataframe: pd.DataFrame,
    ) -> str | None:
        normalized = {
            str(column).strip().lower(): column
            for column in dataframe.columns
        }

        for candidate in (
            "symbol",
            "scrip",
            "ticker",
            "stock symbol",
        ):
            if candidate in normalized:
                return normalized[candidate]

        return None

    @staticmethod
    def _normalize_symbol(
        value: Any,
    ) -> str:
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

        return (
            str(value)
            .strip()
            .upper()
            .replace("#", "")
        )

    @staticmethod
    def _has_value(
        value: Any,
    ) -> bool:
        if value is None:
            return False

        try:
            if pd.isna(value):
                return False
        except (
            TypeError,
            ValueError,
        ):
            pass

        return str(value).strip().lower() not in {
            "",
            "nan",
            "none",
            "null",
        }

    @classmethod
    def _value(
        cls,
        record: ExchangeSecurity | None,
        field: str,
    ) -> Any:
        if record is None:
            return None

        return getattr(
            record,
            field,
            None,
        )

    @classmethod
    def _first_value(
        cls,
        first: ExchangeSecurity | None,
        second: ExchangeSecurity | None,
        field: str,
    ) -> Any:
        value = cls._value(
            first,
            field,
        )

        if cls._has_value(value):
            return value

        return cls._value(
            second,
            field,
        )

    @classmethod
    def _add_empty_columns(
        cls,
        dataframe: pd.DataFrame,
    ) -> None:
        for column in cls.ENRICHMENT_COLUMNS:
            if column not in dataframe.columns:
                dataframe[column] = None