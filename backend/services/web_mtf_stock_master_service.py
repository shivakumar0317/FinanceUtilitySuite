"""
Finance Utility Suite
Web MTF Stock Master Service

Phase 4B / Phase 5
------------------

Builds the account-wise enriched MTF Stock Master using:

1. MTF upload
   - AccountId
   - Symbol
   - MTF VAR

2. PostgreSQL Exchange Security Master
   - Exchange
   - ISIN
   - Security code
   - Security name
   - Series
   - Exchange VaR
   - ELM
   - Adhoc margin
   - Applicable margin
   - NSE close price
   - Turnover
   - Surveillance

3. Daily NFO file
   - NSE F&O classification

4. Existing Funded Stocks / Stock Master
   - fallback/general business metadata

Important design rules
----------------------

- Every MTF row is preserved.
- Duplicate AccountId + Symbol rows are preserved.
- MTF VAR comes directly from the uploaded MTF dataframe.
- MTF Margin is NOT used.
- MTF Eligibility is NOT stored.
- NFO file is authoritative for nse_fo.
- Exchange data is loaded in bulk.
- No live Yahoo request is performed by this service.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd
from sqlalchemy import select

from backend.database import SessionLocal
from backend.models.exchange_security import ExchangeSecurity
from backend.services.nfo_security_service import NFOSecurityService
from core.services.stock_master_service import StockMasterService


class WebMTFStockMasterService:
    """Build the enriched account-wise MTF Stock Master."""

    DATA_FILE = (
        Path(__file__).resolve().parents[2]
        / "data"
        / "Funded Stocks.csv"
    )

    SURVEILLANCE_FILE = (
        Path(__file__).resolve().parents[2]
        / "data"
        / "Surveillance Reference.csv"
    )

    # Final API/data contract.
    #
    # IMPORTANT:
    # - mtf_var replaces mtf_margin.
    # - mtf_eligibility is intentionally absent.
    OUTPUT_COLUMNS = [
        "account_id",
        "symbol",
        "series",
        "isin",
        "scripcode",
        "var",
        "elm",
        "adhoc",
        "mtf_var",
        "market_cap",
        "turnover",
        "nse_fo",
        "market_cap_category",
        "sur_indicator",
        "company_name",
        "exchange",
        "exchange_close_price",
        "exchange_trading_date",
        "exchange_data_status",
    ]

    _master_dataframe: pd.DataFrame | None = None
    _surveillance_dataframe: pd.DataFrame | None = None
    _stock_master_service: StockMasterService | None = None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    @classmethod
    def build(
        cls,
        dataframe: pd.DataFrame,
        *,
        nfo_file: str | Path | None = None,
        nfo_service: NFOSecurityService | None = None,
    ) -> list[dict[str, Any]]:
        """
        Build the final account-wise MTF Stock Master.

        Parameters
        ----------
        dataframe:
            Normalized MTF upload dataframe.

            Must contain:
                AccountId / account_id
                Symbol / symbol
                MTF VAR / MTF_VAR / mtf_var

        nfo_file:
            Optional daily NSE F&O security file.

        nfo_service:
            Optional already-loaded NFO service.

        Returns
        -------
        list[dict[str, Any]]
            Enriched account-wise MTF Stock Master.
        """

        if dataframe is None or dataframe.empty:
            return []

        working = dataframe.copy()

        # --------------------------------------------------------------
        # Locate MTF columns
        # --------------------------------------------------------------

        account_column = cls._find_column(
            working,
            "ACCOUNTID",
            "AccountId",
            "account_id",
        )

        symbol_column = cls._find_column(
            working,
            "SYMBOL",
            "Symbol",
            "symbol",
        )

        mtf_var_column = cls._find_column(
            working,
            "MTF VAR",
            "MTF_VAR",
            "mtf_var",
        )

        if account_column is None:
            raise ValueError(
                "MTF dataset does not contain an "
                "AccountId column."
            )

        if symbol_column is None:
            raise ValueError(
                "MTF dataset does not contain a "
                "Symbol column."
            )

        if mtf_var_column is None:
            raise ValueError(
                "MTF dataset does not contain an "
                "MTF VAR column."
            )

        # --------------------------------------------------------------
        # Build normalized position dataframe
        # --------------------------------------------------------------
        #
        # IMPORTANT:
        # Do not group by symbol.
        # Do not drop duplicate AccountId + Symbol rows.
        #
        # MTF VAR is position/account-level and therefore must remain
        # attached to the original MTF row.

        records = pd.DataFrame(
            {
                "account_id": working[account_column],
                "symbol": working[symbol_column],
                "mtf_var": working[mtf_var_column],
            }
        )

        records["account_id"] = (
            records["account_id"]
            .fillna("")
            .astype(str)
            .str.strip()
        )

        records["symbol"] = (
            records["symbol"]
            .fillna("")
            .astype(str)
            .str.strip()
            .str.upper()
            .str.replace(
                "#",
                "",
                regex=False,
            )
        )

        records["mtf_var"] = records["mtf_var"].map(
            cls._value
        )

        # Ignore rows without a usable symbol.
        records = records[
            records["symbol"].ne("")
        ].copy()

        # --------------------------------------------------------------
        # Funded Stocks fallback reference
        # --------------------------------------------------------------

        funded_master = cls._load_master().copy()

        funded_master["_lookup_symbol"] = (
            funded_master["SYMBOL"]
            .fillna("")
            .astype(str)
            .str.strip()
            .str.upper()
            .str.replace(
                "#",
                "",
                regex=False,
            )
        )

        funded_master = funded_master[
            funded_master["_lookup_symbol"].ne("")
        ].copy()

        # One general fallback record per symbol.
        funded_master = funded_master.drop_duplicates(
            subset=["_lookup_symbol"],
            keep="first",
        )

        funded_lookup = (
            funded_master
            .set_index("_lookup_symbol")
            .to_dict(orient="index")
        )

        # --------------------------------------------------------------
        # Dedicated surveillance reference
        # --------------------------------------------------------------

        surveillance_master = cls._load_surveillance_reference().copy()

        surveillance_master["_lookup_symbol"] = (
            surveillance_master["SYMBOL"]
            .fillna("")
            .astype(str)
            .str.strip()
            .str.upper()
            .str.replace("#", "", regex=False)
        )

        surveillance_master = surveillance_master[
            surveillance_master["_lookup_symbol"].ne("")
            & surveillance_master["SUR INDICATOR"].notna()
        ].copy()

        surveillance_master["SUR INDICATOR"] = (
            surveillance_master["SUR INDICATOR"]
            .astype(str)
            .str.strip()
        )

        surveillance_master = surveillance_master[
            surveillance_master["SUR INDICATOR"].ne("")
        ].copy()

        surveillance_lookup = (
            surveillance_master
            .drop_duplicates(
                subset=["_lookup_symbol"],
                keep="first",
            )
            .set_index("_lookup_symbol")["SUR INDICATOR"]
            .to_dict()
        )

        # --------------------------------------------------------------
        # Existing Stock Master cache
        # --------------------------------------------------------------

        stock_master = (
            cls._get_stock_master_service()
        )

        # --------------------------------------------------------------
        # Exchange Master
        # --------------------------------------------------------------

        unique_symbols = sorted(
            records["symbol"]
            .dropna()
            .unique()
            .tolist()
        )

        exchange_lookup = (
            cls._load_exchange_lookup(
                unique_symbols
            )
        )

        # --------------------------------------------------------------
        # NFO Master
        # --------------------------------------------------------------

        resolved_nfo_service = nfo_service

        if (
            resolved_nfo_service is None
            and nfo_file is not None
        ):
            resolved_nfo_service = (
                NFOSecurityService.from_file(
                    nfo_file
                )
            )

        # --------------------------------------------------------------
        # Build final records
        # --------------------------------------------------------------

        result: list[dict[str, Any]] = []

        for row in records.itertuples(
            index=False
        ):
            symbol = cls._normalize_symbol(
                row.symbol
            )

            if not symbol:
                continue

            funded_reference = funded_lookup.get(
                symbol,
                {},
            )

            surveillance_reference = surveillance_lookup.get(symbol)

            cached_reference = (
                cls._get_cached_metadata(
                    stock_master,
                    symbol,
                )
            )

            exchange_reference = (
                exchange_lookup.get(
                    symbol,
                    {},
                )
            )

            surveillance = exchange_reference.get(
                "surveillance"
            )

            nfo_status = None

            if resolved_nfo_service is not None:
                nfo_status = (
                    resolved_nfo_service.status(
                        symbol
                    )
                )

            record = cls._build_record(
                account_id=cls._value(
                    row.account_id
                ),
                symbol=symbol,
                mtf_var=row.mtf_var,
                funded_reference=funded_reference,
                cached_reference=cached_reference,
                exchange_reference=exchange_reference,
                nfo_status=nfo_status,
                surveillance=surveillance,
                surveillance_reference=surveillance_reference,
            )

            result.append(record)

        return [
            {
                column: record.get(column)
                for column in cls.OUTPUT_COLUMNS
            }
            for record in result
        ]

    # ------------------------------------------------------------------
    # Stock Master
    # ------------------------------------------------------------------

    @classmethod
    def _get_stock_master_service(
        cls,
    ) -> StockMasterService:
        """Return the shared Stock Master service."""

        if cls._stock_master_service is None:
            cls._stock_master_service = (
                StockMasterService()
            )

        return cls._stock_master_service

    @staticmethod
    def _get_cached_metadata(
        stock_master: StockMasterService,
        symbol: str,
    ) -> dict[str, Any]:
        """
        Read cached stock metadata without
        triggering live Yahoo requests.
        """

        try:
            record = stock_master.cache.get_any(
                symbol
            )

            if record:
                return dict(record)

        except Exception:
            pass

        return {}

    # ------------------------------------------------------------------
    # Exchange Master
    # ------------------------------------------------------------------

    @classmethod
    def _load_exchange_lookup(
        cls,
        symbols: list[str],
    ) -> dict[str, dict[str, Any]]:
        """
        Load exchange/security data required by the MTF Stock Master.

        Data sources are joined according to their natural identifiers:

        - NSE/BSE security records -> trading symbol
        - ICCL VAR/ELM records -> Security Code

        ICCL does not use the same trading-symbol key as the MTF dataset,
        so ICCL records are loaded after resolving BSE security codes.
        """

        if not symbols:
            return {}

        normalized_symbols = {
            cls._normalize_symbol(symbol)
            for symbol in symbols
            if cls._normalize_symbol(symbol)
        }

        if not normalized_symbols:
            return {}

        session = SessionLocal()

        try:
            # --------------------------------------------------------------
            # 1. Load NSE/BSE records matching the MTF symbols.
            # --------------------------------------------------------------
            security_statement = (
                select(ExchangeSecurity)
                .where(
                    ExchangeSecurity.symbol.in_(
                        sorted(normalized_symbols)
                    )
                )
                .order_by(
                    ExchangeSecurity.trading_date.desc(),
                    ExchangeSecurity.id.desc(),
                )
            )

            security_rows = (
                session.execute(
                    security_statement
                )
                .scalars()
                .all()
            )

            # --------------------------------------------------------------
            # 2. Resolve BSE security codes for those symbols.
            # --------------------------------------------------------------
            security_codes = {
                str(row.security_code).strip()
                for row in security_rows
                if (
                    str(row.exchange).strip().upper() == "BSE"
                    and row.security_code
                )
            }

            # --------------------------------------------------------------
            # 3. Load ICCL records using Security Code.
            # --------------------------------------------------------------
            var_rows: list[ExchangeSecurity] = []

            if security_codes:
                var_statement = (
                    select(ExchangeSecurity)
                    .where(
                        ExchangeSecurity.source_type == "var",
                        ExchangeSecurity.security_code.in_(
                            sorted(security_codes)
                        ),
                    )
                    .order_by(
                        ExchangeSecurity.trading_date.desc(),
                        ExchangeSecurity.id.desc(),
                    )
                )

                var_rows = (
                    session.execute(
                        var_statement
                    )
                    .scalars()
                    .all()
                )

        finally:
            session.close()

        # --------------------------------------------------------------
        # Combine normal exchange records + ICCL records.
        # --------------------------------------------------------------
        return cls._build_exchange_lookup(
            [
                *security_rows,
                *var_rows,
            ]
        )

    @classmethod
    def _build_exchange_lookup(
        cls,
        rows: list[ExchangeSecurity],
    ) -> dict[str, dict[str, Any]]:
        """
        Build the final symbol-level exchange lookup.

        Source ownership:

        NSE/BSE Security Master / BhavCopy
            -> identity and market data

        ICCL VAR/ELM dataset
            -> exchange risk values

        NFO classification
            -> handled separately by NFOSecurityService
        """

        # ==============================================================
        # 1. Separate ICCL risk records from symbol-based records.
        # ==============================================================

        symbol_rows: list[ExchangeSecurity] = []
        var_rows: list[ExchangeSecurity] = []
        surveillance_rows: list[ExchangeSecurity] = []

        for row in rows:
            source_type = str(
                row.source_type or ""
            ).strip().lower()

            if source_type == "var":
                var_rows.append(row)
            elif source_type == "surveillance":
                surveillance_rows.append(row)
            else:
                symbol_rows.append(row)

        # ==============================================================
        # 2. Build ICCL lookup by Security Code.
        # ==============================================================

        iccl_by_security_code: dict[
            str,
            ExchangeSecurity,
        ] = {}

        for row in var_rows:
            security_code = str(
                row.security_code or row.symbol or ""
            ).strip()

            if not security_code:
                continue

            # The query is already ordered newest-first.
            # Keep the first record for each security code.
            if security_code not in iccl_by_security_code:
                iccl_by_security_code[
                    security_code
                ] = row

        # ==============================================================
        # 2A. Build surveillance lookup by symbol.
        # ==============================================================

        surveillance_by_symbol: dict[
            str,
            ExchangeSecurity,
        ] = {}

        for row in surveillance_rows:
            symbol = cls._normalize_symbol(
                row.symbol
            )

            if not symbol:
                continue

            # Query ordering is newest-first.
            # Keep the first record for each symbol.
            if symbol not in surveillance_by_symbol:
                surveillance_by_symbol[
                    symbol
                ] = row

        # ==============================================================
        # 3. Group NSE/BSE records by trading symbol.
        # ==============================================================

        grouped: dict[
            str,
            list[ExchangeSecurity],
        ] = {}

        for row in symbol_rows:
            symbol = cls._normalize_symbol(
                row.symbol
            )

            if not symbol:
                continue

            grouped.setdefault(
                symbol,
                [],
            ).append(row)

        lookup: dict[
            str,
            dict[str, Any],
        ] = {}

        # ==============================================================
        # 4. Build one enriched record per symbol.
        # ==============================================================

        for symbol, exchange_records in grouped.items():

            nse_records = [
                row
                for row in exchange_records
                if str(row.exchange)
                .strip()
                .upper()
                == "NSE"
            ]

            bse_records = [
                row
                for row in exchange_records
                if str(row.exchange)
                .strip()
                .upper()
                == "BSE"
            ]

            # ----------------------------------------------------------
            # Select the richest exchange records.
            # ----------------------------------------------------------

            nse = cls._best_exchange_record(
                nse_records,
                "NSE",
                prefer_market_data=True,
            )

            bse = cls._best_exchange_record(
                bse_records,
                "BSE",
                prefer_risk_data=True,
            )

            if nse is None and bse is None:
                continue

            surveillance = surveillance_by_symbol.get(
                symbol
            )

            # ----------------------------------------------------------
            # Resolve ICCL using the BSE security code.
            # ----------------------------------------------------------

            bse_security_code = None

            if bse is not None and bse.security_code:
                bse_security_code = str(
                    bse.security_code
                ).strip()

            iccl = (
                iccl_by_security_code.get(
                    bse_security_code
                )
                if bse_security_code
                else None
            )

            # ----------------------------------------------------------
            # Trading date metadata.
            # ----------------------------------------------------------

            selected_dates = [
                row.trading_date
                for row in (nse, bse, iccl)
                if row is not None
                and row.trading_date is not None
            ]

            latest_date = (
                max(selected_dates)
                if selected_dates
                else None
            )

            # ----------------------------------------------------------
            # Exchange risk source priority:
            #
            # 1. ICCL
            # 2. BSE security master
            # 3. NSE
            # ----------------------------------------------------------

            var = cls._first_value(
                iccl,
                bse,
                nse,
                "var_margin",
            )

            elm = cls._first_value(
                iccl,
                bse,
                nse,
                "elm",
            )

            adhoc = cls._first_value(
                iccl,
                bse,
                nse,
                "adhoc_margin",
            )

            applicable_margin = cls._first_value(
                iccl,
                bse,
                nse,
                "applicable_margin",
            )

            lookup[symbol] = { 
                "surveillance": surveillance,

                "exchange": cls._exchange_label(
                    nse,
                    bse,
                ),

                "series": cls._first_value(
                    nse,
                    bse,
                    "series",
                ),

                "isin": cls._first_value(
                    bse,
                    nse,
                    "isin",
                ),

                "scripcode": cls._first_value(
                    bse,
                    nse,
                    "security_code",
                ),

                "security_name": cls._first_value(
                    nse,
                    bse,
                    "security_name",
                ),

                "var": var,

                "elm": elm,

                "adhoc": adhoc,

                "applicable_margin": applicable_margin,

                "close_price": cls._first_value(
                    nse,
                    bse,
                    "close_price",
                ),

                "turnover": cls._first_value(
                    nse,
                    bse,
                    "turnover",
                ),

                "traded_quantity": cls._first_value(
                    nse,
                    bse,
                    "traded_quantity",
                ),

                # NFO is authoritative through NFOSecurityService.
                "nse_fo": cls._first_value(
                    nse,
                    bse,
                    "nse_fo",
                ),

                "sur_indicator": cls._first_value(
                    bse,
                    nse,
                    "surveillance_indicator",
                ),

                "security_category": cls._first_value(
                    bse,
                    nse,
                    "security_category",
                ),

                "trading_date": latest_date,
            }

        return lookup

    @staticmethod
    def _iccl_record_is_better(
        candidate: ExchangeSecurity,
        existing: ExchangeSecurity,
    ) -> bool:
        """
        Select the better ICCL record.

        Prefer:
            1. populated VAR
            2. populated ELM
            3. populated ADHOC
            4. populated Applicable Margin
            5. newer trading date
            6. newer database id
        """

        def score(
            row: ExchangeSecurity,
        ) -> tuple[int, int, int, int, Any, int]:
            return (
                int(
                    WebMTFStockMasterService._has_value(
                        row.var_margin
                    )
                ),
                int(
                    WebMTFStockMasterService._has_value(
                        row.elm
                    )
                ),
                int(
                    WebMTFStockMasterService._has_value(
                        row.adhoc_margin
                    )
                ),
                int(
                    WebMTFStockMasterService._has_value(
                        row.applicable_margin
                    )
                ),
                row.trading_date
                or date.min,
                row.id or 0,
            )

        return score(candidate) > score(existing)    

    @staticmethod
    def _best_exchange_record(
        records: list[ExchangeSecurity],
        exchange: str,
        *,
        prefer_market_data: bool = False,
        prefer_risk_data: bool = False,
    ) -> ExchangeSecurity | None:
        """Select the richest record for one exchange."""

        candidates = [
            row
            for row in records
            if str(row.exchange)
            .strip()
            .upper()
            == exchange
        ]

        if not candidates:
            return None

        def score(
            row: ExchangeSecurity,
        ) -> tuple[int, int, int]:
            identity_score = sum(
                WebMTFStockMasterService._has_value(
                    value
                )
                for value in (
                    row.isin,
                    row.security_code,
                    row.security_name,
                    row.series,
                )
            )

            risk_score = sum(
                WebMTFStockMasterService._has_value(
                    value
                )
                for value in (
                    row.var_margin,
                    row.elm,
                    row.adhoc_margin,
                    row.applicable_margin,
                    row.surveillance_indicator,
                )
            )

            market_score = sum(
                WebMTFStockMasterService._has_value(
                    value
                )
                for value in (
                    row.close_price,
                    row.turnover,
                    row.traded_quantity,
                )
            )

            if prefer_risk_data:
                return (
                    risk_score,
                    identity_score,
                    market_score,
                )

            if prefer_market_data:
                return (
                    market_score,
                    identity_score,
                    risk_score,
                )

            return (
                identity_score,
                risk_score,
                market_score,
            )

        return max(
            candidates,
            key=score,
        )

    @staticmethod
    def _exchange_label(
        nse: ExchangeSecurity | None,
        bse: ExchangeSecurity | None,
    ) -> str | None:
        """Return combined exchange classification."""

        if nse is not None and bse is not None:
            return "NSE+BSE"

        if nse is not None:
            return "NSE"

        if bse is not None:
            return "BSE"

        return None

    # ------------------------------------------------------------------
    # Final Record
    # ------------------------------------------------------------------

    @classmethod
    def _build_record(
        cls,
        *,
        account_id: Any,
        symbol: str,
        mtf_var: Any,
        funded_reference: dict[str, Any],
        cached_reference: dict[str, Any],
        exchange_reference: dict[str, Any],
        nfo_status: str | None,
        surveillance: ExchangeSecurity | None,
        surveillance_reference: str | None,
    ) -> dict[str, Any]:
        """Build one final enriched MTF row."""

        # ==============================================================
        # Exchange identity
        # ==============================================================

        exchange = cls._value(
            exchange_reference.get(
                "exchange"
            )
        )

        series = cls._first_non_empty(
            exchange_reference.get(
                "series"
            ),
            funded_reference.get(
                "SERIES"
            ),
            cached_reference.get(
                "series"
            ),
        )

        isin = cls._first_non_empty(
            exchange_reference.get(
                "isin"
            ),
            funded_reference.get(
                "ISIN"
            ),
            cached_reference.get(
                "isin"
            ),
        )

        scripcode = cls._first_non_empty(
            exchange_reference.get(
                "scripcode"
            ),
            funded_reference.get(
                "scrip_code"
            ),
            cached_reference.get(
                "scripcode"
            ),
            cached_reference.get(
                "scrip_code"
            ),
        )

        company_name = cls._first_non_empty(
            exchange_reference.get(
                "security_name"
            ),
            funded_reference.get(
                "company_name"
            ),
            cached_reference.get(
                "company_name"
            ),
            symbol,
        )

        # ==============================================================
        # Exchange risk
        # ==============================================================

        # IMPORTANT:
        # This is Exchange VaR, not MTF VAR.
        var = cls._first_non_empty(
            exchange_reference.get(
                "var"
            ),
            funded_reference.get(
                "VaR_Margin"
            ),
            cached_reference.get(
                "var"
            ),
            cached_reference.get(
                "var_margin"
            ),
        )

        elm = cls._first_non_empty(
            exchange_reference.get(
                "elm"
            ),
            funded_reference.get(
                "ELM"
            ),
            cached_reference.get(
                "elm"
            ),
        )

        adhoc = cls._first_non_empty(
            exchange_reference.get(
                "adhoc"
            ),
            funded_reference.get(
                "Adhoc_Margin"
            ),
            cached_reference.get(
                "adhoc"
            ),
        )

        # ==============================================================
        # MTF-specific risk
        # ==============================================================

        # IMPORTANT:
        # mtf_var comes ONLY from the uploaded MTF row.
        #
        # There is deliberately no fallback to:
        # - Funded Stocks.csv
        # - Exchange Master
        # - cached Stock Master
        #
        # This preserves the source ownership of MTF VAR.

        final_mtf_var = cls._value(
            mtf_var
        )

        # ==============================================================
        # Market data
        # ==============================================================

        turnover = cls._first_non_empty(
            exchange_reference.get(
                "turnover"
            ),
            funded_reference.get(
                "Turnover"
            ),
            cached_reference.get(
                "turnover"
            ),
        )

        exchange_close_price = cls._value(
            exchange_reference.get(
                "close_price"
            )
        )

        exchange_trading_date = cls._value(
            exchange_reference.get(
                "trading_date"
            )
        )

        if isinstance(
            exchange_trading_date,
            date,
        ):
            exchange_trading_date = (
                exchange_trading_date.isoformat()
            )

        # ==============================================================
        # Business fallback fields
        # ==============================================================

        market_cap = cls._first_non_empty(
            funded_reference.get(
                "market_cap"
            ),
            cached_reference.get(
                "market_cap"
            ),
        )

        market_cap_category = cls._first_non_empty(
            funded_reference.get(
                "MarKet Cap Category"
            ),
            funded_reference.get(
                "market_cap_category"
            ),
            cached_reference.get(
                "scrip_category"
            ),
            cached_reference.get(
                "market_cap_category"
            ),
        )

        # ==============================================================
        # NFO classification
        # ==============================================================

        # When the NFO file is supplied, it is the authoritative
        # source for NSE F&O classification.
        #
        # YES -> symbol exists in today's NFO file
        # NO  -> symbol does not exist in today's NFO file
        #
        # No fallback to Funded Stocks.csv is performed.

        final_nse_fo = nfo_status

        # ==============================================================
        # Surveillance
        # ==============================================================

        sur_indicator = cls._first_non_empty(
            (
                surveillance.surveillance_indicator
                if surveillance is not None
                else None
            ),
            surveillance_reference,
            funded_reference.get(
                "SUR INDICATOR"
            ),
            cached_reference.get(
                "sur_indicator"
            ),
        )

        # ==============================================================
        # Exchange enrichment status
        # ==============================================================

        exchange_data_status = (
            cls._exchange_status(
                exchange_reference
            )
        )

        # ==============================================================
        # Final 19-field record
        # ==============================================================

        return {
            "account_id": cls._value(
                account_id
            ),
            "symbol": symbol,
            "series": series,
            "isin": isin,
            "scripcode": scripcode,
            "var": var,
            "elm": elm,
            "adhoc": adhoc,
            "mtf_var": final_mtf_var,
            "market_cap": market_cap,
            "turnover": turnover,
            "nse_fo": final_nse_fo,
            "market_cap_category": (
                market_cap_category
            ),
            "sur_indicator": sur_indicator,
            "company_name": company_name,
            "exchange": exchange,
            "exchange_close_price": (
                exchange_close_price
            ),
            "exchange_trading_date": (
                exchange_trading_date
            ),
            "exchange_data_status": (
                exchange_data_status
            ),
        }

    # ------------------------------------------------------------------
    # Exchange Status
    # ------------------------------------------------------------------

    @classmethod
    def _exchange_status(
        cls,
        reference: dict[str, Any],
    ) -> str:
        """Return exchange enrichment status."""

        if not reference:
            return "UNRESOLVED"

        important_fields = (
            "isin",
            "scripcode",
            "security_name",
            "var",
            "elm",
            "close_price",
        )

        populated = sum(
            cls._has_value(
                reference.get(field)
            )
            for field in important_fields
        )

        if populated == len(
            important_fields
        ):
            return "FULL"

        if populated > 0:
            return "PARTIAL"

        return "UNRESOLVED"

    # ------------------------------------------------------------------
    # Funded Stocks
    # ------------------------------------------------------------------

    @classmethod
    def _load_master(
        cls,
    ) -> pd.DataFrame:
        """Load and cache Funded Stocks.csv."""

        if cls._master_dataframe is not None:
            return cls._master_dataframe

        if not cls.DATA_FILE.exists():
            raise FileNotFoundError(
                "Funded Stocks.csv was not found at "
                f"{cls.DATA_FILE}"
            )

        dataframe = pd.read_csv(
            cls.DATA_FILE,
            dtype=str,
        )

        dataframe.columns = [
            str(column).strip()
            for column in dataframe.columns
        ]

        # These are the fields genuinely required from
        # Funded Stocks.csv after moving MTF VAR ownership
        # to the MTF upload.
        required_columns = [
            "SYMBOL",
            "SERIES",
            "ISIN",
            "scrip_code",
            "VaR_Margin",
            "ELM",
            "Adhoc_Margin",
            "market_cap",
            "Turnover",
            "MarKet Cap Category",
            "SUR INDICATOR",
            "company_name",
        ]

        missing = [
            column
            for column in required_columns
            if column not in dataframe.columns
        ]

        if missing:
            raise ValueError(
                "Funded Stocks.csv is missing required "
                f"columns: {', '.join(missing)}"
            )

        cls._master_dataframe = dataframe

        return dataframe

    @classmethod
    def _load_surveillance_reference(
        cls,
    ) -> pd.DataFrame:
        """Load the dedicated Stock Master surveillance reference."""

        if cls._surveillance_dataframe is not None:
            return cls._surveillance_dataframe

        if not cls.SURVEILLANCE_FILE.exists():
            raise FileNotFoundError(
                "Surveillance Reference.csv was not found at "
                f"{cls.SURVEILLANCE_FILE}"
            )

        dataframe = pd.read_csv(
            cls.SURVEILLANCE_FILE,
            dtype=str,
        )

        dataframe.columns = [
            str(column).strip()
            for column in dataframe.columns
        ]

        required_columns = [
            "SYMBOL",
            "SUR INDICATOR",
        ]

        missing = [
            column
            for column in required_columns
            if column not in dataframe.columns
        ]

        if missing:
            raise ValueError(
                "Surveillance Reference.csv is missing required "
                f"columns: {', '.join(missing)}"
            )

        cls._surveillance_dataframe = dataframe

        return dataframe

    @classmethod
    def reload_master(
        cls,
    ) -> None:
        """Clear the Funded Stocks and surveillance caches."""

        cls._master_dataframe = None
        cls._surveillance_dataframe = None

    # ------------------------------------------------------------------
    # Value Helpers
    # ------------------------------------------------------------------

    @classmethod
    def _first_non_empty(
        cls,
        *values: Any,
    ) -> Any:
        """Return the first meaningful value."""

        for value in values:
            normalized = cls._value(
                value
            )

            if normalized is not None:
                return normalized

        return None

    @staticmethod
    def _value(
        value: Any,
    ) -> Any:
        """Normalize empty values to None."""

        if value is None:
            return None

        try:
            if pd.isna(value):
                return None

        except (
            TypeError,
            ValueError,
        ):
            pass

        if isinstance(
            value,
            date,
        ):
            return value

        text = str(value).strip()

        if not text:
            return None

        if text.lower() in {
            "nan",
            "none",
            "null",
            "nat",
        }:
            return None

        return text

    @classmethod
    def _has_value(
        cls,
        value: Any,
    ) -> bool:
        """Return True when a value is meaningful."""

        return (
            cls._value(value)
            is not None
        )

    @staticmethod
    def _normalize_symbol(
        value: Any,
    ) -> str:
        """Normalize symbols consistently across all sources."""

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
            .replace(
                "#",
                "",
            )
        )

    @classmethod
    def _first_value(
        cls,
        *args: Any,
    ) -> Any:
        """
        Return the first populated value for a field.

        Supports multiple exchange records while remaining compatible
        with the original two-record implementation.

        Examples
        --------
        _first_value(nse, bse, "isin")

        _first_value(iccl, bse, nse, "var_margin")
        """

        if len(args) < 2:
            return None

        field = args[-1]
        records = args[:-1]

        for record in records:
            if record is None:
                continue

            value = cls._value(
                getattr(
                    record,
                    field,
                    None,
                )
            )

            if value is not None:
                return value

        return None

    @staticmethod
    def _find_column(
        dataframe: pd.DataFrame,
        *names: str,
    ) -> str | None:
        """
        Find a dataframe column case-insensitively.

        The original dataframe column name is returned.
        """

        lookup = {
            str(column)
            .strip()
            .lower(): column
            for column in dataframe.columns
        }

        for name in names:
            column = lookup.get(
                name.strip().lower()
            )

            if column is not None:
                return column

        return None