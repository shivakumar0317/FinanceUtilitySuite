"""
Finance Utility Suite
Exchange Data Import Service

Phase 1:
- BSE Security Master
- BSE REG1 surveillance
- ICCL VaR / ELM / margin
- NSE BhavCopy

The service normalizes the daily exchange files into a common
DataFrame structure suitable for persistence in ExchangeSecurity.

No database writes are performed in this phase.
"""

from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass
from datetime import date, datetime
from io import BytesIO
from pathlib import Path
from typing import Any

import pandas as pd


@dataclass(slots=True)
class ExchangeImportResult:
    dataframe: pd.DataFrame
    source_counts: dict[str, int]
    trading_dates: dict[str, date | None]
    warnings: list[str]


class ExchangeDataImportService:
    """
    Normalize NSE/BSE/ICCL daily exchange data.

    Phase 1 deliberately keeps persistence outside this service.
    The output is a normalized DataFrame ready for database upsert.
    """

    OUTPUT_COLUMNS = (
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
    )

    @classmethod
    def import_files(
        cls,
        *,
        bse_security_file: str | Path,
        reg1_file: str | Path,
        iccl_file: str | Path,
        nse_bhavcopy_file: str | Path,
    ) -> ExchangeImportResult:
        """
        Import all four daily exchange/reference sources.

        Returns one normalized DataFrame.

        Database persistence is intentionally not performed here.
        """

        warnings: list[str] = []

        bse = cls._read_csv(bse_security_file)
        reg1 = cls._read_csv(reg1_file)
        iccl = cls._read_csv(iccl_file)
        nse = cls._read_nse_bhavcopy(nse_bhavcopy_file)

        bse_normalized = cls._normalize_bse_security(
            bse,
            source_file=Path(bse_security_file).name,
        )

        reg1_normalized = cls._normalize_reg1(
            reg1,
            source_file=Path(reg1_file).name,
        )

        iccl_normalized = cls._normalize_iccl(
            iccl,
            source_file=Path(iccl_file).name,
        )

        nse_normalized = cls._normalize_nse(
            nse,
            source_file=Path(nse_bhavcopy_file).name,
        )

        combined = cls._combine_sources(
            bse=bse_normalized,
            reg1=reg1_normalized,
            iccl=iccl_normalized,
            nse=nse_normalized,
            warnings=warnings,
        )

        source_counts = {
            "bse_security_master": len(bse_normalized),
            "reg1": len(reg1_normalized),
            "iccl": len(iccl_normalized),
            "nse_bhavcopy": len(nse_normalized),
            "combined": len(combined),
        }

        trading_dates = {
            "bse_security_master": cls._detect_date_from_filename(
                Path(bse_security_file).name
            ),
            "reg1": cls._detect_date_from_filename(
                Path(reg1_file).name
            ),
            "iccl": cls._detect_date_from_filename(
                Path(iccl_file).name
            ),
            "nse_bhavcopy": cls._detect_date_from_filename(
                Path(nse_bhavcopy_file).name
            ),
        }

        return ExchangeImportResult(
            dataframe=combined,
            source_counts=source_counts,
            trading_dates=trading_dates,
            warnings=warnings,
        )

    # ------------------------------------------------------------------
    # File readers
    # ------------------------------------------------------------------

    @staticmethod
    def _read_csv(
        path: str | Path,
    ) -> pd.DataFrame:
        path = Path(path)

        if not path.exists():
            raise FileNotFoundError(
                f"Exchange file not found: {path}"
            )

        return pd.read_csv(
            path,
            dtype=str,
            encoding="utf-8-sig",
        )

    @classmethod
    def _read_nse_bhavcopy(
        cls,
        path: str | Path,
    ) -> pd.DataFrame:
        path = Path(path)

        if not path.exists():
            raise FileNotFoundError(
                f"NSE BhavCopy file not found: {path}"
            )

        if path.suffix.lower() == ".zip":
            with zipfile.ZipFile(path) as archive:
                csv_members = [
                    name
                    for name in archive.namelist()
                    if name.lower().endswith(".csv")
                ]

                if not csv_members:
                    raise ValueError(
                        f"No CSV file found inside NSE BhavCopy ZIP: {path}"
                    )

                # Prefer the first CSV member. The official daily
                # BhavCopy ZIP normally contains one relevant CSV.
                member = csv_members[0]

                with archive.open(member) as stream:
                    content = stream.read()

                return pd.read_csv(
                    BytesIO(content),
                    dtype=str,
                    encoding="utf-8-sig",
                )

        return cls._read_csv(path)

    # ------------------------------------------------------------------
    # BSE Security Master
    # ------------------------------------------------------------------

    @classmethod
    def _normalize_bse_security(
        cls,
        dataframe: pd.DataFrame,
        *,
        source_file: str,
    ) -> pd.DataFrame:
        cls._require_columns(
            dataframe,
            (
                "FinInstrmId",
                "TckrSymb",
                "SctySrs",
                "FinInstrmNm",
                "ISIN",
            ),
            "BSE Security Master",
        )

        result = pd.DataFrame(index=dataframe.index)

        result["exchange"] = "BSE"
        result["trading_date"] = cls._date_from_filename(source_file)
        result["symbol"] = cls._clean_symbol(dataframe["TckrSymb"])
        result["series"] = cls._clean_text(dataframe["SctySrs"])
        result["isin"] = cls._clean_text(dataframe["ISIN"])
        result["security_code"] = cls._clean_text(dataframe["FinInstrmId"])
        result["security_name"] = cls._clean_text(dataframe["FinInstrmNm"])

        result["group_code"] = cls._first_existing(
            dataframe,
            (
                "GrpNm",
                "Group",
                "GroupName",
            ),
        )

        result["security_type"] = cls._first_existing(
            dataframe,
            (
                "FinInstrmTp",
                "Instrument",
                "InstrumentType",
            ),
        )

        result["nse_fo"] = None
        result["mtf_eligibility"] = None
        result["surveillance_indicator"] = None
        result["security_category"] = cls._first_existing(
            dataframe,
            (
                "SctySrs",
                "Group",
            ),
        )

        result["source_file"] = source_file
        result["source_type"] = "BSE_SECURITY_MASTER"
        result["imported_at"] = datetime.utcnow()

        result["raw_record"] = cls._raw_records(dataframe)

        return cls._finalize(result)

    # ------------------------------------------------------------------
    # REG1 surveillance
    # ------------------------------------------------------------------

    @classmethod
    def _normalize_reg1(
        cls,
        dataframe: pd.DataFrame,
        *,
        source_file: str,
    ) -> pd.DataFrame:
        cls._require_columns(
            dataframe,
            (
                "Symbol",
            ),
            "REG1",
        )

        result = pd.DataFrame(index=dataframe.index)

        result["exchange"] = "BSE"
        result["trading_date"] = cls._date_from_filename(source_file)
        result["symbol"] = cls._clean_symbol(dataframe["Symbol"])

        result["series"] = cls._first_existing(
            dataframe,
            ("Series",),
        )

        result["isin"] = None

        result["security_code"] = cls._first_existing(
            dataframe,
            ("ScripCode",),
        )

        result["security_name"] = None
        result["group_code"] = None
        result["security_type"] = None

        result["var_margin"] = None
        result["elm"] = None
        result["adhoc_margin"] = None
        result["applicable_margin"] = None
        result["close_price"] = None
        result["turnover"] = None
        result["traded_quantity"] = None
        result["nse_fo"] = None
        result["mtf_eligibility"] = None

        result["surveillance_indicator"] = cls._build_surveillance_indicator(
            dataframe
        )

        result["security_category"] = cls._first_existing(
            dataframe,
            (
                "Status",
                "Series",
            ),
        )

        result["source_file"] = source_file
        result["source_type"] = "BSE_REG1"
        result["imported_at"] = datetime.utcnow()

        result["raw_record"] = cls._raw_records(dataframe)

        return cls._finalize(result)

    # ------------------------------------------------------------------
    # ICCL VaR / ELM / Margin
    # ------------------------------------------------------------------

    @classmethod
    def _normalize_iccl(
        cls,
        dataframe: pd.DataFrame,
        *,
        source_file: str,
    ) -> pd.DataFrame:
        cls._require_columns(
            dataframe,
            (
                "Security Name",
                "ISIN",
            ),
            "ICCL VaR/ELM",
        )

        result = pd.DataFrame(index=dataframe.index)

        result["exchange"] = "BSE"
        result["trading_date"] = cls._date_from_filename(source_file)

        result["symbol"] = cls._clean_symbol(
            dataframe["Security Name"]
        )

        result["series"] = None
        result["isin"] = cls._clean_text(dataframe["ISIN"])

        result["security_code"] = cls._first_existing(
            dataframe,
            (
                "Security Code",
                "ScripCode",
            ),
        )

        result["security_name"] = cls._clean_text(
            dataframe["Security Name"]
        )

        result["group_code"] = cls._first_existing(
            dataframe,
            (
                "Group Name",
                "Group",
            ),
        )

        result["security_type"] = None

        result["var_margin"] = cls._numeric_column(
            dataframe,
            "VaR Margin",
        )

        result["elm"] = cls._numeric_column(
            dataframe,
            "Extreme Loss Margin",
        )

        result["adhoc_margin"] = cls._numeric_column(
            dataframe,
            "Additional Margin",
        )

        result["applicable_margin"] = cls._numeric_column(
            dataframe,
            "Applicable Margin",
        )

        result["close_price"] = None
        result["turnover"] = None
        result["traded_quantity"] = None

        result["nse_fo"] = None
        result["mtf_eligibility"] = None
        result["surveillance_indicator"] = None

        result["security_category"] = cls._first_existing(
            dataframe,
            (
                "VAR Group",
                "Group Name",
            ),
        )

        result["source_file"] = source_file
        result["source_type"] = "ICCL_VAR_ELM"
        result["imported_at"] = datetime.utcnow()

        result["raw_record"] = cls._raw_records(dataframe)

        return cls._finalize(result)

    # ------------------------------------------------------------------
    # NSE BhavCopy
    # ------------------------------------------------------------------

    @classmethod
    def _normalize_nse(
        cls,
        dataframe: pd.DataFrame,
        *,
        source_file: str,
    ) -> pd.DataFrame:
        cls._require_columns(
            dataframe,
            (
                "TckrSymb",
                "ISIN",
                "ClsPric",
            ),
            "NSE BhavCopy",
        )

        result = pd.DataFrame(index=dataframe.index)

        result["exchange"] = "NSE"
        result["trading_date"] = cls._date_from_filename(source_file)
        result["symbol"] = cls._clean_symbol(dataframe["TckrSymb"])

        result["series"] = cls._first_existing(
            dataframe,
            ("SctySrs",),
        )

        result["isin"] = cls._clean_text(dataframe["ISIN"])

        result["security_code"] = cls._first_existing(
            dataframe,
            (
                "FinInstrmId",
                "SecurityId",
            ),
        )

        result["security_name"] = cls._first_existing(
            dataframe,
            (
                "FinInstrmNm",
                "SecurityName",
            ),
        )

        result["group_code"] = None

        result["security_type"] = cls._first_existing(
            dataframe,
            (
                "FinInstrmTp",
                "InstrumentType",
            ),
        )

        result["var_margin"] = None
        result["elm"] = None
        result["adhoc_margin"] = None
        result["applicable_margin"] = None

        result["close_price"] = cls._numeric_column(
            dataframe,
            "ClsPric",
        )

        result["turnover"] = cls._numeric_column(
            dataframe,
            "TtlTrfVal",
        )

        result["traded_quantity"] = cls._numeric_column(
            dataframe,
            "TtlTradgVol",
        )

        result["nse_fo"] = None
        result["mtf_eligibility"] = None
        result["surveillance_indicator"] = None
        result["security_category"] = None

        result["source_file"] = source_file
        result["source_type"] = "NSE_BHAVCOPY"
        result["imported_at"] = datetime.utcnow()

        result["raw_record"] = cls._raw_records(dataframe)

        return cls._finalize(result)

    # ------------------------------------------------------------------
    # Source combination
    # ------------------------------------------------------------------

    @classmethod
    def _combine_sources(
        cls,
        *,
        bse: pd.DataFrame,
        reg1: pd.DataFrame,
        iccl: pd.DataFrame,
        nse: pd.DataFrame,
        warnings: list[str],
    ) -> pd.DataFrame:
        """
        Combine source-specific records.

        The first Phase 1 version keeps source records separate rather
        than attempting a destructive merge. This gives us complete
        traceability and lets Phase 2 perform deterministic upserts.
        """

        frames = [
            frame
            for frame in (
                bse,
                reg1,
                iccl,
                nse,
            )
            if not frame.empty
        ]

        if not frames:
            raise ValueError(
                "No exchange records were produced."
            )

        combined = pd.concat(
            frames,
            ignore_index=True,
        )

        combined = cls._finalize(combined)

        # Remove records without a usable symbol.
        before = len(combined)

        combined = combined[
            combined["symbol"].ne("")
        ].copy()

        removed = before - len(combined)

        if removed:
            warnings.append(
                f"Removed {removed} exchange records without a symbol."
            )

        return combined.reset_index(drop=True)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _require_columns(
        dataframe: pd.DataFrame,
        columns: tuple[str, ...],
        source_name: str,
    ) -> None:
        missing = [
            column
            for column in columns
            if column not in dataframe.columns
        ]

        if missing:
            raise ValueError(
                f"{source_name} is missing required columns: "
                + ", ".join(missing)
            )

    @staticmethod
    def _clean_text(
        series: pd.Series | None,
    ) -> pd.Series:
        if series is None:
            return pd.Series(dtype=str)

        return (
            series
            .fillna("")
            .astype(str)
            .str.strip()
        )

    @staticmethod
    def _clean_symbol(
        series: pd.Series,
    ) -> pd.Series:
        return (
            series
            .fillna("")
            .astype(str)
            .str.strip()
            .str.upper()
            .str.replace("#", "", regex=False)
        )

    @classmethod
    def _numeric_column(
        cls,
        dataframe: pd.DataFrame,
        column: str,
    ) -> pd.Series:
        if column not in dataframe.columns:
            return pd.Series(
                [None] * len(dataframe),
                index=dataframe.index,
                dtype="float64",
            )

        cleaned = (
            dataframe[column]
            .fillna("")
            .astype(str)
            .str.strip()
            .str.replace(",", "", regex=False)
            .str.replace("%", "", regex=False)
        )

        return pd.to_numeric(
            cleaned,
            errors="coerce",
        )

    @classmethod
    def _first_existing(
        cls,
        dataframe: pd.DataFrame,
        columns: tuple[str, ...],
    ) -> pd.Series:
        for column in columns:
            if column in dataframe.columns:
                return cls._clean_text(
                    dataframe[column]
                )

        return pd.Series(
            [""] * len(dataframe),
            index=dataframe.index,
            dtype=str,
        )

    @staticmethod
    def _raw_records(
        dataframe: pd.DataFrame,
    ) -> pd.Series:
        return dataframe.apply(
            lambda row: row.to_json(
                force_ascii=False
            ),
            axis=1,
        )

    @classmethod
    def _build_surveillance_indicator(
        cls,
        dataframe: pd.DataFrame,
    ) -> pd.Series:
        """
        Build a compact surveillance indicator from available REG1 flags.

        Only non-empty/positive flags are included.
        """

        candidate_columns = (
            "GSM",
            "Long Term ASM",
            "Short Term ASM",
            "ESM",
            "Under BZ/SZ Series",
            "Default",
            "Pledge",
        )

        available = [
            column
            for column in candidate_columns
            if column in dataframe.columns
        ]

        if not available:
            return pd.Series(
                [""] * len(dataframe),
                index=dataframe.index,
                dtype=str,
            )

        values: list[str] = []

        for _, row in dataframe.iterrows():
            flags: list[str] = []

            for column in available:
                value = str(row.get(column, "") or "").strip()

                if not value:
                    continue

                normalized = value.upper()

                if normalized in {
                    "N",
                    "NO",
                    "0",
                    "FALSE",
                    "NA",
                    "NAN",
                }:
                    continue

                flags.append(
                    f"{column}={value}"
                )

            values.append(
                " | ".join(flags)
            )

        return pd.Series(
            values,
            index=dataframe.index,
            dtype=str,
        )

    @staticmethod
    def _finalize(
        dataframe: pd.DataFrame,
    ) -> pd.DataFrame:
        result = dataframe.copy()

        for column in ExchangeDataImportService.OUTPUT_COLUMNS:
            if column not in result.columns:
                result[column] = None

        result = result[
            list(ExchangeDataImportService.OUTPUT_COLUMNS)
        ]

        return result

    @staticmethod
    def _date_from_filename(
        filename: str,
    ) -> date:
        detected = ExchangeDataImportService._detect_date_from_filename(
            filename
        )

        if detected is not None:
            return detected

        # Phase 1 fallback:
        # if the source filename does not expose a date, use today's UTC
        # date. Phase 2 can make this explicit through an import request.
        return datetime.utcnow().date()

    @staticmethod
    def _detect_date_from_filename(
        filename: str,
    ) -> date | None:
        name = Path(filename).name

        patterns = (
            r"(?<!\d)(20\d{6})(?!\d)",
            r"(?<!\d)(\d{2})(\d{2})(\d{4})(?!\d)",
            r"(?<!\d)(\d{2})(\d{2})(\d{2})(?!\d)",
        )

        for pattern in patterns:
            match = re.search(pattern, name)

            if not match:
                continue

            value = match.group(1)

            try:
                if len(value) == 8 and value.startswith("20"):
                    return datetime.strptime(
                        value,
                        "%Y%m%d",
                    ).date()

                if len(match.groups()) == 3:
                    groups = match.groups()

                    if len(groups[2]) == 4:
                        return datetime.strptime(
                            "".join(groups),
                            "%d%m%Y",
                        ).date()

                    return datetime.strptime(
                        "".join(groups),
                        "%d%m%y",
                    ).date()

            except ValueError:
                continue

        return None