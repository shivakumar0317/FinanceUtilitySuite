"""NSE/BSE exchange data ingestion service."""

from __future__ import annotations

import csv
import io
import re
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pandas as pd
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from backend.models.exchange_security import ExchangeSecurity


class ExchangeDataService:

    """
    Import and normalize NSE/BSE exchange files.

    The service intentionally accepts CSV and Excel files because
    exchange reports can arrive in either format.

    It does not invent missing values. Fields absent from a source
    remain NULL.
    """
    REG_DEFAULT_VALUE = "100"

    SUPPORTED_EXTENSIONS = {
        ".csv",
        ".xlsx",
        ".xls",
    }

    COLUMN_ALIASES = {
        # ------------------------------------------------------------------
        # Symbol
        # ------------------------------------------------------------------
        "SYMBOL": "symbol",
        "SYMBOL CODE": "symbol",
        "SECURITY SYMBOL": "symbol",
        "SCRIPID": "symbol",
        "SCRIP ID": "symbol",
        "SECURITYCODE": "security_code",
        "SECURITY CODE": "security_code",

        # NSE native
        "TCKRSYMB": "symbol",

        # ------------------------------------------------------------------
        # Series
        # ------------------------------------------------------------------
        "SERIES": "series",
        "SECURITY SERIES": "series",

        # NSE native
        "SCTY SRS": "series",
        "SCTYSRS": "series",

        # ------------------------------------------------------------------
        # ISIN
        # ------------------------------------------------------------------
        "ISIN": "isin",
        "ISIN NO": "isin",
        "ISIN NUMBER": "isin",

        # ------------------------------------------------------------------
        # Security / Instrument Code
        # ------------------------------------------------------------------
        "FININSTRMID": "security_code",
        "FIN INSTRM ID": "security_code",

        # ICCL
        "SECURITY CODE": "security_code",

        # ------------------------------------------------------------------
        # Security Name
        # ------------------------------------------------------------------
        "SECURITY NAME": "security_name",
        "SECURITYNAME": "security_name",
        "NAME OF SECURITY": "security_name",

        # NSE native
        "FININSTRMNM": "security_name",
        "FIN INSTRM NM": "security_name",

        # ------------------------------------------------------------------
        # BSE
        # ------------------------------------------------------------------
        "GROUP": "group_code",
        "GROUP CODE": "group_code",

        # ------------------------------------------------------------------
        # Risk
        # ------------------------------------------------------------------
        "VAR": "var_margin",
        "VAR MARGIN": "var_margin",
        "SECURITY VAR": "var_margin",
        "SECURITY VAR (%)": "var_margin",
        "VAR MARGIN (%)": "var_margin",

        # ICCL
        "SECURITY VAR": "var_margin",

        "ELM": "elm",
        "ELM (%)": "elm",
        "EXTREME LOSS MARGIN": "elm",
        "EXTREME LOSS MARGIN (%)": "elm",

        "ADHOC": "adhoc_margin",
        "ADHOC MARGIN": "adhoc_margin",
        "ADDITIONAL MARGIN": "adhoc_margin",

        "APPLICABLE MARGIN": "applicable_margin",
        "APPLICABLE MARGIN (%)": "applicable_margin",

        # ------------------------------------------------------------------
        # Market data
        # ------------------------------------------------------------------
        "CLOSE": "close_price",
        "CLOSE PRICE": "close_price",
        "CLOSING PRICE": "close_price",
        "LAST PRICE": "close_price",

        # NSE native
        "CLSPRIC": "close_price",

        "TURNOVER": "turnover",
        "TOTAL TURNOVER": "turnover",

        # NSE native
        "TTLTRFVAL": "turnover",

        "TRADED QTY": "traded_quantity",
        "TRADED QUANTITY": "traded_quantity",
        "TOTAL TRADED QUANTITY": "traded_quantity",

        # NSE native
        "TTLTRADGVOL": "traded_quantity",

        # ------------------------------------------------------------------
        # Flags
        # ------------------------------------------------------------------
        "NSE FO": "nse_fo",
        "NSE F&O": "nse_fo",
        "FO": "nse_fo",

        "MTF ELIGIBILITY": "mtf_eligibility",
        "MTF ELIGIBLE": "mtf_eligibility",

        "SUR INDICATOR": "surveillance_indicator",
        "SURVEILLANCE INDICATOR": "surveillance_indicator",
        "SURVEILLANCE": "surveillance_indicator",

        "SECURITY CATEGORY": "security_category",
        "CATEGORY": "security_category",

        # ------------------------------------------------------------------
        # BSE REG surveillance fields
        # ------------------------------------------------------------------
        "GSM": "GSM",
        "LONG TERM ADDITIONAL SURVEILLANCE MEASURE (LONG TERM ASM)": (
            "Long_Term_Additional_Surveillance_Measure (Long Term ASM)"
        ),
        "INSOLVENCY RESOLUTION PROCESS(IRP)": (
            "Insolvency_Resolution_Process(IRP)"
        ),
        "SHORT TERM ADDITIONAL SURVEILLANCE MEASURE (SHORT TERM ASM)": (
            "Short_Term_Additional_Surveillance_Measure (Short Term ASM)"
        ),
        "DEFAULT": "Default",
        "ICA": "ICA",
        "PLEDGE": "Pledge",
        "ADD-ON PB": "Add-on_PB",
        "TOTAL PLEDGE": "Total Pledge",
        "SOCIAL MEDIA PLATFORMS": "Social Media Platforms",
        "ESM": "ESM",
        "LOSS MAKING": "Loss making",
        "THE OVERALL ENCUMBERED SHARE IN THE SCRIP IS MORE THAN 50 PERCENT.": (
            "The Overall encumbered share in the scrip is more than 50 Percent."
        ),
        "UNDER Z GROUP": "Under Z Group",
        "COMPANY HAS FAILED TO PAY ANNUAL LISTING FEE": (
            "Company has failed to pay Annual listing fee"
        ),
        "DERIVATIVE CONTRACTS IN THE SCRIP TO BE MOVED OUT OF F AND O": (
            "Derivative contracts in the scrip to be moved out of F and O"
        ),
    }

    NORMALIZED_COLUMNS = {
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
    }

    # ------------------------------------------------------------------
    # BSE REG surveillance fields
    # ------------------------------------------------------------------
    REG_SURVEILLANCE_FIELDS = (
        "GSM",
        "Long_Term_Additional_Surveillance_Measure (Long Term ASM)",
        "Insolvency_Resolution_Process(IRP)",
        "Short_Term_Additional_Surveillance_Measure (Short Term ASM)",
        "Default",
        "ICA",
        "Pledge",
        "Add-on_PB",
        "Total Pledge",
        "Social Media Platforms",
        "ESM",
        "Loss making",
        "The Overall encumbered share in the scrip is more than 50 Percent.",
        "Under Z Group",
        "Company has failed to pay Annual listing fee",
        "Derivative contracts in the scrip to be moved out of F and O",
    )

    # BSE REG uses 100 as the default / not-applicable code.
    REG_DEFAULT_VALUE = "100"

    NUMERIC_COLUMNS = {
        "var_margin",
        "elm",
        "adhoc_margin",
        "applicable_margin",
        "close_price",
        "turnover",
        "traded_quantity",
    }

    @classmethod
    def import_file(
        cls,
        db: Session,
        *,
        content: bytes,
        filename: str,
        exchange: str,
        trading_date: date,
        source_type: str | None = None,
    ) -> dict[str, Any]:
        """Import one NSE/BSE exchange file."""

        exchange = cls._normalize_exchange(exchange)

        if not content:
            raise ValueError("The exchange file is empty.")

        extension = Path(filename).suffix.lower()

        if extension not in cls.SUPPORTED_EXTENSIONS:
            raise ValueError(
                "Unsupported exchange file format. "
                "Use CSV, XLSX or XLS."
            )

        dataframe = cls._read_dataframe(
            content=content,
            extension=extension,
        )

        if dataframe.empty:
            raise ValueError(
                "The exchange file does not contain any records."
            )

        dataframe = cls._normalize_columns(dataframe)

        # Detect source before validating symbol identity.
        source_type = (
            source_type
            or cls.detect_source_type(
                filename=filename,
                dataframe=dataframe,
            )
        )

        # ---------------------------------------------------------
        # ICCL fallback identity
        # ---------------------------------------------------------
        # ICCL margin files do not provide a conventional trading
        # symbol. Security Code is the stable identifier available
        # in the source and is therefore used as the temporary
        # symbol identity for normalized storage.
        if "symbol" not in dataframe.columns:
            if (
                source_type == "var"
                and "security_code" in dataframe.columns
            ):
                dataframe["symbol"] = dataframe["security_code"]

        if "symbol" not in dataframe.columns:
            raise ValueError(
                "Unable to identify the Symbol column in "
                f"{filename}."
            )

        dataframe = cls._clean_dataframe(dataframe)

        if dataframe.empty:
            raise ValueError(
                "No valid security records remain after cleaning."
            )

        source_type = (
            source_type
            or cls.detect_source_type(
                filename=filename,
                dataframe=dataframe,
            )
        )

        inserted = cls._replace_source_dataset(
            db=db,
            dataframe=dataframe,
            exchange=exchange,
            trading_date=trading_date,
            filename=filename,
            source_type=source_type,
        )

        return {
            "exchange": exchange,
            "trading_date": trading_date.isoformat(),
            "source_file": filename,
            "source_type": source_type,
            "records_received": len(dataframe),
            "records_imported": inserted,
        }

    @classmethod
    def _read_dataframe(
        cls,
        *,
        content: bytes,
        extension: str,
    ) -> pd.DataFrame:
        stream = io.BytesIO(content)

        if extension == ".csv":
            try:
                return pd.read_csv(
                    stream,
                    dtype=str,
                    low_memory=False,
                )
            except UnicodeDecodeError:
                stream.seek(0)
                return pd.read_csv(
                    stream,
                    dtype=str,
                    encoding="latin1",
                    low_memory=False,
                )

        return pd.read_excel(
            stream,
            dtype=str,
        )

    @classmethod
    def _normalize_columns(
        cls,
        dataframe: pd.DataFrame,
    ) -> pd.DataFrame:
        result = dataframe.copy()

        renamed: dict[Any, str] = {}

        for column in result.columns:
            original = str(column).strip()
            normalized_key = cls._column_key(original)

            target = cls.COLUMN_ALIASES.get(
                normalized_key,
                normalized_key.lower().replace(" ", "_"),
            )

            renamed[column] = target

        result = result.rename(columns=renamed)

        # Keep the first occurrence if a source file happens to
        # contain duplicate logical columns.
        result = result.loc[
            :,
            ~result.columns.duplicated(),
        ]

        return result

    @classmethod
    def _clean_dataframe(
        cls,
        dataframe: pd.DataFrame,
    ) -> pd.DataFrame:
        result = dataframe.copy()

        for column in result.columns:
            result[column] = (
                result[column]
                .fillna("")
                .astype(str)
                .str.strip()
            )

        if "symbol" in result.columns:
            result["symbol"] = (
                result["symbol"]
                .str.upper()
                .str.strip()
                .str.replace("#", "", regex=False)
            )

        if "isin" in result.columns:
            result["isin"] = (
                result["isin"]
                .str.upper()
                .str.strip()
            )

        for column in cls.NUMERIC_COLUMNS:
            if column in result.columns:
                result[column] = pd.to_numeric(
                    result[column],
                    errors="coerce",
                )

        result = result[
            result["symbol"].ne("")
        ].copy()

        result = result.drop_duplicates(
            subset=["symbol"],
            keep="last",
        )

        return result.reset_index(drop=True)

    @staticmethod
    def _derive_surveillance_indicator(record: dict) -> str | None:
        """
        Derive the display-level surveillance indicator from BSE REG data.

        The raw REG values are preserved separately in raw_record.
        This method intentionally returns ONE human-readable indicator,
        matching the SUR INDICATOR representation used by Stock Master.
        """

        def is_active(field_name: str) -> bool:
            value = str(record.get(field_name, "")).strip()

            if not value:
                return False

            return value != ExchangeDataService.REG_DEFAULT_VALUE

        # Display priority.
        #
        # The reference Stock Master file represents one indicator per
        # security, so multiple raw REG flags must not be concatenated.
        priority_rules = (
            (
                "long_term_additional_surveillance_measure_(long_term_asm)",
                {
                    "1": "LT ASM Stage - 1",
                    "2": "LT ASM Stage - 2",
                },
            ),
            (
                "short_term_additional_surveillance_measure_(short_term_asm)",
                {
                    "1": "ST ASM Stage - 1",
                    "2": "ST ASM Stage - 2",
                },
            ),
            (
                "Loss making",
                {
                    "*": "Loss making",
                },
            ),
        )   

        for field_name, mappings in priority_rules:
            value = str(record.get(field_name, "")).strip()

            if not value or value == ExchangeDataService.REG_DEFAULT_VALUE:
                continue

            if value in mappings:
                return mappings[value]

            if "*" in mappings and is_active(field_name):
                return mappings["*"]

        return None

    @classmethod
    def _replace_source_dataset(
        cls,
        db: Session,
        *,
        dataframe: pd.DataFrame,
        exchange: str,
        trading_date: date,
        filename: str,
        source_type: str,
    ) -> int:
        """
        Replace records belonging to this exact exchange/date/source type.

        This makes re-uploading the same daily file idempotent.
        """

        db.execute(
            delete(ExchangeSecurity).where(
                ExchangeSecurity.exchange == exchange,
                ExchangeSecurity.trading_date == trading_date,
                ExchangeSecurity.source_type == source_type,
            )
        )

        imported_at = datetime.utcnow()
        count = 0

        for row in dataframe.to_dict(orient="records"):
            surveillance_indicator = cls._text(
                row.get("surveillance_indicator")
            )

            if source_type == "surveillance":
                surveillance_indicator = (
                    cls._derive_surveillance_indicator(row)
                )

            record = ExchangeSecurity(
                exchange=exchange,
                trading_date=trading_date,
                symbol=cls._text(
                    row.get("symbol")
                ),
                series=cls._text(
                    row.get("series")
                ),
                isin=cls._text(
                    row.get("isin")
                ),
                security_code=cls._text(
                    row.get("security_code")
                ),
                security_name=cls._text(
                    row.get("security_name")
                ),
                group_code=cls._text(
                    row.get("group_code")
                ),
                security_type=cls._text(
                    row.get("security_type")
                ),
                var_margin=cls._number(
                    row.get("var_margin")
                ),
                elm=cls._number(
                    row.get("elm")
                ),
                adhoc_margin=cls._number(
                    row.get("adhoc_margin")
                ),
                applicable_margin=cls._number(
                    row.get("applicable_margin")
                ),
                close_price=cls._number(
                    row.get("close_price")
                ),
                turnover=cls._number(
                    row.get("turnover")
                ),
                traded_quantity=cls._number(
                    row.get("traded_quantity")
                ),
                nse_fo=cls._text(
                    row.get("nse_fo")
                ),
                mtf_eligibility=cls._text(
                    row.get("mtf_eligibility")
                ),
                surveillance_indicator=surveillance_indicator,
                security_category=cls._text(
                    row.get("security_category")
                ),
                source_file=filename,
                source_type=source_type,
                imported_at=imported_at,
                raw_record=cls._raw_record(row),
            )

            db.add(record)
            count += 1

        db.commit()

        return count

    @classmethod
    def detect_source_type(
        cls,
        *,
        filename: str,
        dataframe: pd.DataFrame,
    ) -> str:
        """
        Best-effort source classification.

        Classification is based primarily on the source filename,
        with normalized columns used as a fallback.
        """

        text = filename.upper()

        # ---------------------------------------------------------
        # BSE surveillance / REG_IND file
        # ---------------------------------------------------------
        # Check REG before generic security/master rules because
        # REG files contain ScripId and many regulatory columns.
        if "REG_IND" in text or "SUR" in text:
            return "surveillance"

        # ICCL VAR / ELM / additional-margin file
        if "VARELM" in text or "VAR" in text:
            return "var"

        # NSE BhavCopy
        if "BHAV" in text:
            return "bhavcopy"

        # NSE F&O security list
        if "SECURITIES-IN-F&O" in text:
            return "nse_fo"

        # BSE / NSE security master
        if "BSE_EQ_SCRIP" in text:
            return "security_master"

        if "SECURITY" in text:
            return "security_master"

        # Generic margin source
        if "MARGIN" in text:
            return "margin"

        columns = {
            str(column).lower()
            for column in dataframe.columns
        }

        # REG fallback based on distinctive surveillance fields.
        reg_columns = {
            "gsm",
            "long_term_additional_surveillance_measure (long term asm)",
            "insolvency_resolution_process(ir)",
            "short_term_additional_surveillance_measure (short term asm)",
            "default",
            "ica",
            "pledge",
            "add-on_pb",
            "total pledge",
            "social media platforms",
            "esm",
            "loss making",
            "under z group",
        }

        if columns.intersection(reg_columns):
            return "surveillance"

        if "var_margin" in columns or "elm" in columns:
            return "margin"

        if "security_code" in columns:
            return "security_master"

        return "exchange_reference"

    @classmethod
    def get_latest(
        cls,
        db: Session,
        *,
        exchange: str,
    ) -> date | None:
        exchange = cls._normalize_exchange(exchange)

        return db.scalar(
            select(
                func.max(
                    ExchangeSecurity.trading_date
                )
            ).where(
                ExchangeSecurity.exchange == exchange
            )
        )

    @classmethod
    def lookup(
        cls,
        db: Session,
        *,
        symbol: str,
        trading_date: date | None = None,
    ) -> list[ExchangeSecurity]:
        symbol = cls._normalize_symbol(symbol)

        statement = select(
            ExchangeSecurity
        ).where(
            ExchangeSecurity.symbol == symbol
        )

        if trading_date is not None:
            statement = statement.where(
                ExchangeSecurity.trading_date
                == trading_date
            )
        else:
            latest_date = db.scalar(
                select(
                    func.max(
                        ExchangeSecurity.trading_date
                    )
                ).where(
                    ExchangeSecurity.symbol
                    == symbol
                )
            )

            if latest_date is not None:
                statement = statement.where(
                    ExchangeSecurity.trading_date
                    == latest_date
                )

        statement = statement.order_by(
            ExchangeSecurity.exchange.asc()
        )

        return list(
            db.scalars(statement).all()
        )

    @staticmethod
    def _column_key(value: str) -> str:
        value = value.strip().upper()

        value = re.sub(
            r"[\r\n\t]+",
            " ",
            value,
        )

        value = re.sub(
            r"\s+",
            " ",
            value,
        )

        return value

    @staticmethod
    def _normalize_exchange(value: str) -> str:
        exchange = str(value or "").strip().upper()

        aliases = {
            "NSE": "NSE",
            "NATIONAL STOCK EXCHANGE": "NSE",
            "BSE": "BSE",
            "BOMBAY STOCK EXCHANGE": "BSE",
        }

        normalized = aliases.get(exchange)

        if normalized is None:
            raise ValueError(
                "Exchange must be NSE or BSE."
            )

        return normalized

    @staticmethod
    def _normalize_symbol(value: Any) -> str:
        return (
            str(value or "")
            .strip()
            .upper()
            .replace("#", "")
        )

    @staticmethod
    def _text(value: Any) -> str | None:
        if value is None:
            return None

        text = str(value).strip()

        if not text or text.lower() in {
            "nan",
            "none",
            "null",
        }:
            return None

        return text

    @staticmethod
    def _number(value: Any) -> float | None:
        if value is None:
            return None

        try:
            number = float(value)
        except (TypeError, ValueError):
            return None

        if number != number:
            return None

        return number

    @staticmethod
    def _raw_record(
        row: dict[str, Any],
    ) -> str:
        safe = {}

        for key, value in row.items():
            if pd.isna(value):
                safe[key] = None
            elif isinstance(
                value,
                (float, int, str, bool),
            ):
                safe[key] = value
            else:
                safe[key] = str(value)

        import json

        return json.dumps(
            safe,
            ensure_ascii=False,
        )