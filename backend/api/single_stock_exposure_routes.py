"""
Finance Utility Suite
RMS Single Stock Exposure API

Provides the dedicated Single Stock Exposure Condition endpoint.

This module is intentionally independent from:
- MTF Dashboard
- MTF Stock Master
- MTF Concentration

Author : Shiva Kumar
Project: Finance Utility Suite / RMS
"""

from __future__ import annotations

from typing import Any

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.api.mtf_routes import _build_nfo_service
from backend.auth.dependencies import get_current_user
from backend.database import get_db
from backend.models.user import User
from backend.services.persistent_upload_service import PersistentUploadService
from backend.services.web_mtf_service import WebMTFService
from backend.services.web_mtf_stock_master_service import (
    WebMTFStockMasterService,
)
from core.config.single_stock_exposure import SingleStockExposureConfig
from core.services.index_constituent_service import IndexConstituentService
from core.services.single_stock_exposure_service import (
    SingleStockExposureService,
)


router = APIRouter(
    prefix="/api/single-stock-exposure",
    tags=["Single Stock Exposure"],
)


def _restore_mtf_dataset(
    db: Session,
    user_id: int,
) -> pd.DataFrame | None:
    """
    Restore the user's persisted MTF dataset when it is not already
    available in the Web MTF service cache.
    """

    with WebMTFService._lock:
        dataset = WebMTFService._datasets.get(user_id)

        if dataset is not None:
            return dataset.copy()

    restored = PersistentUploadService.restore_cache(
        db,
        user_id=user_id,
        dataset_type=PersistentUploadService.MTF,
        cache=WebMTFService._datasets,
        lock=WebMTFService._lock,
    )

    if not restored:
        return None

    with WebMTFService._lock:
        dataset = WebMTFService._datasets.get(user_id)

        if dataset is None:
            return None

        return dataset.copy()


def _prepare_dataframe(
    dataframe: pd.DataFrame,
    nfo_service: Any | None = None,
) -> pd.DataFrame:
    """
    Prepare the MTF dataframe for Single Stock Exposure analysis.

    BUY VALUE is retained from the uploaded MTF dataset.

    Stock Master enrichment supplies:
    - market cap category
    - F&O classification

    The supplied nfo_service is the authoritative source for
    NSE F&O classification, matching the existing MTF Stock Master
    implementation.
    """

    working = dataframe.copy()

    # --------------------------------------------------------------
    # Normalize column names used by the exposure engine.
    # --------------------------------------------------------------

    account_column = _find_column(
        working,
        "AccountId",
        "ACCOUNTID",
        "account_id",
    )

    symbol_column = _find_column(
        working,
        "Symbol",
        "SYMBOL",
        "symbol",
    )

    buy_value_column = _find_column(
        working,
        "BUY VALUE",
        "BUY_VALUE",
        "buy_value",
    )

    if account_column is None:
        raise ValueError(
            "MTF dataset does not contain AccountId."
        )

    if symbol_column is None:
        raise ValueError(
            "MTF dataset does not contain Symbol."
        )

    if buy_value_column is None:
        raise ValueError(
            "MTF dataset does not contain BUY VALUE."
        )

    working = working.rename(
        columns={
            account_column: "AccountId",
            symbol_column: "Symbol",
            buy_value_column: "BUY VALUE",
        }
    )

    # --------------------------------------------------------------
    # Build account-wise enriched Stock Master.
    # --------------------------------------------------------------
    #
    # IMPORTANT:
    # Use the same authoritative NFO service used by the existing
    # MTF Stock Master endpoint.
    #
    # This ensures that F&O symbols such as PERSISTENT are correctly
    # classified even when the Funded Stocks file does not contain
    # the symbol.
    # --------------------------------------------------------------

    stock_master_records = WebMTFStockMasterService.build(
        dataframe,
        nfo_service=nfo_service,
    )

    if stock_master_records:
        stock_master = pd.DataFrame(stock_master_records)

        stock_master = stock_master.rename(
            columns={
                "account_id": "AccountId",
                "symbol": "Symbol",
                "market_cap_category": "MarKet Cap Category",
                "nse_fo": "F&O",
            }
        )

        enrichment_columns = [
            "AccountId",
            "Symbol",
            "MarKet Cap Category",
            "F&O",
        ]

        available_columns = [
            column
            for column in enrichment_columns
            if column in stock_master.columns
        ]

        stock_master = stock_master[available_columns].copy()

        # The exposure service works at AccountId + Symbol level.
        # Collapse duplicate enrichment rows without affecting
        # the original BUY VALUE dataset.
        stock_master = stock_master.drop_duplicates(
            subset=["AccountId", "Symbol"],
            keep="first",
        )

        working = working.merge(
            stock_master,
            on=["AccountId", "Symbol"],
            how="left",
            suffixes=("", "_master"),
        )

    return working


def _find_column(
    dataframe: pd.DataFrame,
    *names: str,
) -> str | None:
    """Find a dataframe column case-insensitively."""

    lookup = {
        str(column).strip().lower(): column
        for column in dataframe.columns
    }

    for name in names:
        column = lookup.get(name.strip().lower())

        if column is not None:
            return column

    return None


def _serialize_value(value: Any) -> Any:
    """Convert pandas/numpy values into JSON-safe values."""

    if value is None:
        return None

    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass

    if hasattr(value, "item"):
        try:
            return value.item()
        except (ValueError, TypeError):
            pass

    return value


def _records_to_json(
    dataframe: pd.DataFrame,
) -> list[dict[str, Any]]:
    """Convert result dataframe to JSON-safe dictionaries."""

    records = dataframe.to_dict(orient="records")

    return [
        {
            str(key): _serialize_value(value)
            for key, value in record.items()
        }
        for record in records
    ]


@router.get("")
async def get_single_stock_exposure(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """
    Calculate the RMS Single Stock Exposure Condition.

    The endpoint analyses the currently active MTF dataset for
    the authenticated user.
    """

    try:
        # ----------------------------------------------------------
        # 1. Get active MTF dataset
        # ----------------------------------------------------------

        dataframe = _restore_mtf_dataset(
            db,
            current_user.id,
        )

        if dataframe is None or dataframe.empty:
            raise HTTPException(
                status_code=404,
                detail=(
                    "No active MTF dataset found. "
                    "Please upload an MTF file first."
                ),
            )

        # ----------------------------------------------------------
        # 2. Restore authoritative NFO service
        # ----------------------------------------------------------
        #
        # This uses the same NFO source resolution as the existing
        # MTF Stock Master:
        #
        # 1. Persisted user NFO dataset
        # 2. PostgreSQL exchange security master
        #
        # This is important for correct F&O classification.
        # ----------------------------------------------------------

        nfo_service = _build_nfo_service(
            db,
            current_user.id,
        )

        # ----------------------------------------------------------
        # 3. Prepare enrichment
        # ----------------------------------------------------------

        working = _prepare_dataframe(
            dataframe,
            nfo_service=nfo_service,
        )

        # ----------------------------------------------------------
        # 4. Load official/local index reference
        # ----------------------------------------------------------

        index_service = IndexConstituentService()

        nifty_50_symbols = (
            index_service.nifty_50_symbols()
        )

        nifty_next_100_symbols = (
            index_service.nifty_next_100_symbols()
        )

        # ----------------------------------------------------------
        # 5. Apply RMS Single Stock Exposure rules
        # ----------------------------------------------------------

        config = SingleStockExposureConfig()
        config.validate()

        result = SingleStockExposureService.calculate(
            working,
            config=config,
            nifty_50_symbols=nifty_50_symbols,
            nifty_next_100_symbols=nifty_next_100_symbols,
        )

        # ----------------------------------------------------------
        # 6. Build summary
        # ----------------------------------------------------------

        total_rows = len(result)

        client_breaches = int(
            (result["Client Status"] == "Breach").sum()
        )

        member_breaches = int(
            (result["Member Status"] == "Breach").sum()
        )

        overall_breaches = int(
            (result["Overall Status"] == "Breach").sum()
        )

        clients = (
            int(result["AccountId"].nunique())
            if not result.empty
            else 0
        )

        symbols = (
            int(result["Symbol"].nunique())
            if not result.empty
            else 0
        )

        # ----------------------------------------------------------
        # 7. Configuration summary
        # ----------------------------------------------------------

        config_summary = {
            "client_level_exposure_limit": (
                config.client_level_exposure_limit
            ),
            "large_mid_cap_limit": (
                config.large_mid_cap_limit
            ),
            "small_cap_limit": (
                config.small_cap_limit
            ),
            "mtf_approved_for_member": (
                config.mtf_approved_for_member
            ),
            "nifty_50_member_percent": (
                config.nifty_50_member_percent
            ),
            "nifty_next_100_member_percent": (
                config.nifty_next_100_member_percent
            ),
            "other_member_percent": (
                config.other_member_percent
            ),
            "nifty_50_member_limit": (
                config.mtf_approved_for_member
                * config.nifty_50_member_percent
                / 100.0
            ),
            "nifty_next_100_member_limit": (
                config.mtf_approved_for_member
                * config.nifty_next_100_member_percent
                / 100.0
            ),
            "other_member_limit": (
                config.mtf_approved_for_member
                * config.other_member_percent
                / 100.0
            ),
        }

        return {
            "success": True,
            "summary": {
                "rows": total_rows,
                "clients": clients,
                "symbols": symbols,
                "client_breaches": client_breaches,
                "member_breaches": member_breaches,
                "overall_breaches": overall_breaches,
            },
            "config": config_summary,
            "records": _records_to_json(result),
        }

    except HTTPException:
        raise

    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=(
                "Unable to calculate Single Stock Exposure: "
                f"{exc}"
            ),
        ) from exc