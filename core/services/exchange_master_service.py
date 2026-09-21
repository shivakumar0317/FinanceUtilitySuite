"""
Finance Utility Suite
Unified Exchange Master Service

Phase 2A
--------
Builds a deterministic exchange security master from the
normalized Phase 1 exchange datasets.

Identity strategy
-----------------
BSE:
    Security Code -> primary identity
    ISIN          -> secondary identity

NSE:
    ISIN + Symbol -> primary identity
    Symbol        -> fallback

ICCL:
    ISIN + Security Code -> exact match
    ISIN                -> fallback
    Symbol              -> final fallback

REG1:
    ScripCode -> exact BSE match
    Symbol    -> fallback

No database writes are performed here.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pandas as pd


@dataclass(slots=True)
class ExchangeMasterValidation:
    mtf_symbols: int
    resolved_symbols: int
    unresolved_symbols: list[str]

    isin_coverage: int
    security_code_coverage: int
    company_name_coverage: int

    var_coverage: int
    elm_coverage: int
    applicable_margin_coverage: int

    price_coverage: int
    turnover_coverage: int
    surveillance_coverage: int

    duplicate_identity_count: int
    isin_conflict_count: int
    symbol_conflict_count: int

    warnings: list[str] = field(default_factory=list)

    @property
    def resolution_rate(self) -> float:
        if self.mtf_symbols == 0:
            return 0.0

        return (
            self.resolved_symbols
            / self.mtf_symbols
            * 100.0
        )


@dataclass(slots=True)
class ExchangeMasterResult:
    dataframe: pd.DataFrame
    validation: ExchangeMasterValidation


class ExchangeMasterService:
    """Build and validate the unified exchange security master."""

    OUTPUT_COLUMNS = [
        "exchange",
        "trading_date",
        "symbol",
        "series",
        "isin",
        "security_code",
        "security_name",
        "group_code",
        "security_type",
        "var_margin",
        "elm",
        "adhoc_margin",
        "applicable_margin",
        "close_price",
        "turnover",
        "traded_quantity",
        "nse_fo",
        "mtf_eligibility",
        "surveillance_indicator",
        "security_category",
        "source_file",
        "source_type",
        "imported_at",
        "raw_record",
    ]

    # ---------------------------------------------------------
    # Public API
    # ---------------------------------------------------------

    @classmethod
    def build(
        cls,
        *,
        bse: pd.DataFrame,
        reg1: pd.DataFrame,
        iccl: pd.DataFrame,
        nse: pd.DataFrame,
        mtf_symbols: set[str] | list[str] | None = None,
    ) -> ExchangeMasterResult:
        """
        Build the unified exchange master.

        Database persistence is deliberately excluded.
        """

        bse = cls._prepare(bse)
        reg1 = cls._prepare(reg1)
        iccl = cls._prepare(iccl)
        nse = cls._prepare(nse)

        master = cls._build_identity_master(
            bse=bse,
            nse=nse,
        )

        master = cls._attach_iccl(
            master,
            iccl,
        )

        master = cls._attach_reg1(
            master,
            reg1,
        )

        master = cls._finalize(master)

        validation = cls._validate(
            master,
            mtf_symbols=mtf_symbols,
        )

        return ExchangeMasterResult(
            dataframe=master,
            validation=validation,
        )

    # ---------------------------------------------------------
    # Identity master
    # ---------------------------------------------------------

    @classmethod
    def _build_identity_master(
        cls,
        *,
        bse: pd.DataFrame,
        nse: pd.DataFrame,
    ) -> pd.DataFrame:
        records: dict[
            tuple[str, str],
            dict[str, Any],
        ] = {}

        # BSE identity is security-code based.
        for _, row in bse.iterrows():
            cls._add_bse_record(
                records,
                row,
            )

        # NSE identity is ISIN/symbol based.
        for _, row in nse.iterrows():
            cls._add_nse_record(
                records,
                row,
            )

        if not records:
            return pd.DataFrame(
                columns=cls.OUTPUT_COLUMNS
            )

        return pd.DataFrame(
            list(records.values())
        )

    @classmethod
    def _add_bse_record(
        cls,
        records: dict[tuple[str, str], dict[str, Any]],
        row: pd.Series,
    ) -> None:
        symbol = cls._normalize_symbol(
            row.get("symbol")
        )

        code = cls._normalize_code(
            row.get("security_code")
        )

        isin = cls._normalize_isin(
            row.get("isin")
        )

        if code:
            key = (
                "BSE",
                f"CODE:{code}",
            )
        elif isin:
            key = (
                "BSE",
                f"ISIN:{isin}",
            )
        elif symbol:
            key = (
                "BSE",
                f"SYMBOL:{symbol}",
            )
        else:
            return

        record = records.get(key)

        if record is None:
            record = cls._empty_record(
                exchange="BSE",
                symbol=symbol,
            )
            records[key] = record

        cls._copy_fields(
            record,
            row,
        )

        # Security-code identity must remain explicit.
        if code:
            record["security_code"] = code

        if isin:
            record["isin"] = isin

        cls._append_source(
            record,
            row,
        )

    @classmethod
    def _add_nse_record(
        cls,
        records: dict[tuple[str, str], dict[str, Any]],
        row: pd.Series,
    ) -> None:
        symbol = cls._normalize_symbol(
            row.get("symbol")
        )

        isin = cls._normalize_isin(
            row.get("isin")
        )

        if isin:
            key = (
                "NSE",
                f"ISIN:{isin}",
            )
        elif symbol:
            key = (
                "NSE",
                f"SYMBOL:{symbol}",
            )
        else:
            return

        record = records.get(key)

        if record is None:
            record = cls._empty_record(
                exchange="NSE",
                symbol=symbol,
            )
            records[key] = record

        cls._copy_fields(
            record,
            row,
        )

        if isin:
            record["isin"] = isin

        cls._append_source(
            record,
            row,
        )

    # ---------------------------------------------------------
    # ICCL enrichment
    # ---------------------------------------------------------

    @classmethod
    def _attach_iccl(
        cls,
        master: pd.DataFrame,
        iccl: pd.DataFrame,
    ) -> pd.DataFrame:
        if master.empty or iccl.empty:
            return master

        # ICCL lookup maps only to BSE records.
        by_code: dict[str, list[int]] = {}
        by_isin: dict[str, list[int]] = {}
        by_symbol: dict[str, list[int]] = {}

        for index, row in master.iterrows():
            if str(row.get("exchange")) != "BSE":
                continue

            code = cls._normalize_code(
                row.get("security_code")
            )

            isin = cls._normalize_isin(
                row.get("isin")
            )

            symbol = cls._normalize_symbol(
                row.get("symbol")
            )

            if code:
                by_code.setdefault(
                    code,
                    [],
                ).append(index)

            if isin:
                by_isin.setdefault(
                    isin,
                    [],
                ).append(index)

            if symbol:
                by_symbol.setdefault(
                    symbol,
                    [],
                ).append(index)

        for _, row in iccl.iterrows():
            code = cls._normalize_code(
                row.get("security_code")
            )

            isin = cls._normalize_isin(
                row.get("isin")
            )

            symbol = cls._normalize_symbol(
                row.get("symbol")
            )

            matches: list[int] = []

            # Strongest: ISIN + code.
            if isin and code:
                candidates = by_code.get(
                    code,
                    [],
                )

                matches = [
                    index
                    for index in candidates
                    if cls._normalize_isin(
                        master.at[
                            index,
                            "isin",
                        ]
                    )
                    == isin
                ]

            # Second: security code.
            if not matches and code:
                matches = by_code.get(
                    code,
                    [],
                )

            # Third: ISIN.
            if not matches and isin:
                matches = by_isin.get(
                    isin,
                    [],
                )

            # Last fallback: symbol.
            if not matches and symbol:
                matches = by_symbol.get(
                    symbol,
                    [],
                )

            # Never attach ambiguous ICCL data.
            if len(matches) != 1:
                continue

            index = matches[0]

            for field in (
                "var_margin",
                "elm",
                "adhoc_margin",
                "applicable_margin",
            ):
                value = row.get(field)

                if cls._has_value(value):
                    master.at[
                        index,
                        field,
                    ] = cls._number(value)

            if cls._has_value(
                row.get("security_category")
            ):
                master.at[
                    index,
                    "security_category",
                ] = cls._prefer_value(
                    master.at[
                        index,
                        "security_category",
                    ],
                    row.get(
                        "security_category"
                    ),
                )

            master.at[
                index,
                "source_type",
            ] = cls._append_source_type(
                master.at[
                    index,
                    "source_type",
                ],
                "ICCL_VAR_ELM",
            )

        return master

    # ---------------------------------------------------------
    # REG1 enrichment
    # ---------------------------------------------------------

    @classmethod
    def _attach_reg1(
        cls,
        master: pd.DataFrame,
        reg1: pd.DataFrame,
    ) -> pd.DataFrame:
        if master.empty or reg1.empty:
            return master

        by_code: dict[str, list[int]] = {}
        by_symbol: dict[str, list[int]] = {}

        for index, row in master.iterrows():
            if str(row.get("exchange")) != "BSE":
                continue

            code = cls._normalize_code(
                row.get("security_code")
            )

            symbol = cls._normalize_symbol(
                row.get("symbol")
            )

            if code:
                by_code.setdefault(
                    code,
                    [],
                ).append(index)

            if symbol:
                by_symbol.setdefault(
                    symbol,
                    [],
                ).append(index)

        for _, row in reg1.iterrows():
            code = cls._normalize_code(
                row.get("security_code")
            )

            symbol = cls._normalize_symbol(
                row.get("symbol")
            )

            matches: list[int] = []

            if code:
                matches = by_code.get(
                    code,
                    [],
                )

            if not matches and symbol:
                candidates = by_symbol.get(
                    symbol,
                    [],
                )

                # A symbol can represent multiple BSE
                # securities. Only use the fallback when
                # the mapping is unambiguous.
                if len(candidates) == 1:
                    matches = candidates

            if len(matches) != 1:
                continue

            index = matches[0]

            surveillance = row.get(
                "surveillance_indicator"
            )

            if cls._has_value(
                surveillance
            ):
                master.at[
                    index,
                    "surveillance_indicator",
                ] = surveillance

            if cls._has_value(
                row.get("security_category")
            ):
                master.at[
                    index,
                    "security_category",
                ] = cls._prefer_value(
                    master.at[
                        index,
                        "security_category",
                    ],
                    row.get(
                        "security_category"
                    ),
                )

            master.at[
                index,
                "source_type",
            ] = cls._append_source_type(
                master.at[
                    index,
                    "source_type",
                ],
                "BSE_REG1",
            )

        return master

    # ---------------------------------------------------------
    # Validation
    # ---------------------------------------------------------

    @classmethod
    def _validate(
        cls,
        master: pd.DataFrame,
        *,
        mtf_symbols: set[str] | list[str] | None,
    ) -> ExchangeMasterValidation:
        mtf = set()

        if mtf_symbols:
            mtf = {
                cls._normalize_symbol(symbol)
                for symbol in mtf_symbols
                if cls._normalize_symbol(symbol)
            }

        master_symbols = {
            cls._normalize_symbol(symbol)
            for symbol in master["symbol"]
            if cls._normalize_symbol(symbol)
        }

        resolved = mtf & master_symbols

        unresolved = sorted(
            mtf - master_symbols
        )

        return ExchangeMasterValidation(
            mtf_symbols=len(mtf),
            resolved_symbols=len(resolved),
            unresolved_symbols=unresolved,
            isin_coverage=cls._coverage(
                master,
                "isin",
            ),
            security_code_coverage=cls._coverage(
                master,
                "security_code",
            ),
            company_name_coverage=cls._coverage(
                master,
                "security_name",
            ),
            var_coverage=cls._coverage(
                master,
                "var_margin",
            ),
            elm_coverage=cls._coverage(
                master,
                "elm",
            ),
            applicable_margin_coverage=cls._coverage(
                master,
                "applicable_margin",
            ),
            price_coverage=cls._coverage(
                master,
                "close_price",
            ),
            turnover_coverage=cls._coverage(
                master,
                "turnover",
            ),
            surveillance_coverage=cls._coverage(
                master,
                "surveillance_indicator",
            ),
            duplicate_identity_count=cls._duplicate_identity_count(
                master
            ),
            isin_conflict_count=cls._isin_conflict_count(
                master
            ),
            symbol_conflict_count=cls._symbol_conflict_count(
                master
            ),
            warnings=[],
        )

    @staticmethod
    def _coverage(
        dataframe: pd.DataFrame,
        column: str,
    ) -> int:
        if dataframe.empty:
            return 0

        return int(
            dataframe[column]
            .apply(
                ExchangeMasterService._has_value
            )
            .sum()
        )

    @staticmethod
    def _duplicate_identity_count(
        dataframe: pd.DataFrame,
    ) -> int:
        if dataframe.empty:
            return 0

        return int(
            dataframe.duplicated(
                subset=[
                    "exchange",
                    "symbol",
                    "security_code",
                ],
                keep=False,
            ).sum()
        )

    @classmethod
    def _isin_conflict_count(
        cls,
        dataframe: pd.DataFrame,
    ) -> int:
        if dataframe.empty:
            return 0

        conflicts = 0

        for (
            exchange,
            group,
        ) in dataframe.groupby(
            "exchange",
            dropna=False,
        ):
            del exchange

            for _, symbol_group in group.groupby(
                "symbol",
                dropna=False,
            ):
                isins = {
                    cls._normalize_isin(value)
                    for value in symbol_group["isin"]
                    if cls._normalize_isin(value)
                }

                if len(isins) > 1:
                    conflicts += 1

        return conflicts

    @classmethod
    def _symbol_conflict_count(
        cls,
        dataframe: pd.DataFrame,
    ) -> int:
        if dataframe.empty:
            return 0

        conflicts = 0

        for (
            exchange,
            group,
        ) in dataframe.groupby(
            "exchange",
            dropna=False,
        ):
            del exchange

            for _, isin_group in group.groupby(
                "isin",
                dropna=False,
            ):
                symbols = {
                    cls._normalize_symbol(value)
                    for value in isin_group["symbol"]
                    if cls._normalize_symbol(value)
                }

                if len(symbols) > 1:
                    conflicts += 1

        return conflicts

    # ---------------------------------------------------------
    # Helpers
    # ---------------------------------------------------------

    @classmethod
    def _prepare(
        cls,
        dataframe: pd.DataFrame,
    ) -> pd.DataFrame:
        result = dataframe.copy()

        for column in cls.OUTPUT_COLUMNS:
            if column not in result.columns:
                result[column] = None

        result["symbol"] = result[
            "symbol"
        ].apply(
            cls._normalize_symbol
        )

        result["isin"] = result[
            "isin"
        ].apply(
            cls._normalize_isin
        )

        result["security_code"] = result[
            "security_code"
        ].apply(
            cls._normalize_code
        )

        return result

    @classmethod
    def _finalize(
        cls,
        dataframe: pd.DataFrame,
    ) -> pd.DataFrame:
        result = dataframe.copy()

        for column in cls.OUTPUT_COLUMNS:
            if column not in result.columns:
                result[column] = None

        result = result[
            cls.OUTPUT_COLUMNS
        ]

        result["symbol"] = result[
            "symbol"
        ].apply(
            cls._normalize_symbol
        )

        result = result[
            result["symbol"].ne("")
        ].copy()

        result = result.drop_duplicates(
            subset=[
                "exchange",
                "security_code",
                "isin",
                "symbol",
            ],
            keep="first",
        )

        return result.reset_index(
            drop=True
        )

    @classmethod
    def _copy_fields(
        cls,
        target: dict[str, Any],
        source: pd.Series,
    ) -> None:
        fields = (
            "trading_date",
            "symbol",
            "series",
            "isin",
            "security_code",
            "security_name",
            "group_code",
            "security_type",
            "close_price",
            "turnover",
            "traded_quantity",
            "nse_fo",
            "mtf_eligibility",
            "security_category",
        )

        for field in fields:
            value = source.get(field)

            if cls._has_value(value):
                if not cls._has_value(
                    target.get(field)
                ):
                    target[field] = value

    @staticmethod
    def _empty_record(
        *,
        exchange: str,
        symbol: str,
    ) -> dict[str, Any]:
        return {
            "exchange": exchange,
            "trading_date": None,
            "symbol": symbol,
            "series": None,
            "isin": None,
            "security_code": None,
            "security_name": None,
            "group_code": None,
            "security_type": None,
            "var_margin": None,
            "elm": None,
            "adhoc_margin": None,
            "applicable_margin": None,
            "close_price": None,
            "turnover": None,
            "traded_quantity": None,
            "nse_fo": None,
            "mtf_eligibility": None,
            "surveillance_indicator": None,
            "security_category": None,
            "source_file": "",
            "source_type": "",
            "imported_at": None,
            "raw_record": None,
        }

    @classmethod
    def _append_source(
        cls,
        target: dict[str, Any],
        source: pd.Series,
    ) -> None:
        source_file = str(
            source.get("source_file") or ""
        ).strip()

        source_type = str(
            source.get("source_type") or ""
        ).strip()

        if source_file:
            current = str(
                target.get("source_file") or ""
            )

            values = [
                item.strip()
                for item in current.split(" | ")
                if item.strip()
            ]

            if source_file not in values:
                values.append(source_file)

            target["source_file"] = (
                " | ".join(values)
            )

        if source_type:
            target["source_type"] = (
                cls._append_source_type(
                    target.get("source_type"),
                    source_type,
                )
            )

        if not target.get(
            "imported_at"
        ):
            target["imported_at"] = source.get(
                "imported_at"
            )

        if not target.get(
            "raw_record"
        ):
            target["raw_record"] = source.get(
                "raw_record"
            )

    @staticmethod
    def _append_source_type(
        current: Any,
        value: str,
    ) -> str:
        values = [
            item.strip()
            for item in str(
                current or ""
            ).split(" | ")
            if item.strip()
        ]

        if value and value not in values:
            values.append(value)

        return " | ".join(values)

    @staticmethod
    def _prefer_value(
        current: Any,
        candidate: Any,
    ) -> Any:
        if ExchangeMasterService._has_value(
            current
        ):
            return current

        return candidate

    @staticmethod
    def _has_value(value: Any) -> bool:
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

    @staticmethod
    def _number(
        value: Any,
    ) -> float | None:
        try:
            number = float(
                str(value)
                .replace(",", "")
                .replace("%", "")
                .strip()
            )

            if pd.isna(number):
                return None

            return number

        except (
            TypeError,
            ValueError,
        ):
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
    def _normalize_isin(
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

        return str(
            value
        ).strip().upper()

    @staticmethod
    def _normalize_code(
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

        text = str(value).strip()

        if text.endswith(".0"):
            text = text[:-2]

        return text.upper()