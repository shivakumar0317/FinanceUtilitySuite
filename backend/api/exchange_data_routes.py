"""Exchange data API routes."""

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, File, Form, UploadFile
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.services.exchange_data_service import (
    ExchangeDataService,
)

router = APIRouter(
    prefix="/api/exchange",
    tags=["Exchange Data"],
)


@router.post("/upload")
async def upload_exchange_file(
    exchange: str = Form(...),
    trading_date: date = Form(...),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """
    Upload one NSE/BSE exchange reference file.
    """

    content = await file.read()

    result = ExchangeDataService.import_file(
        db=db,
        content=content,
        filename=file.filename
        or "exchange-upload",
        exchange=exchange,
        trading_date=trading_date,
    )

    return {
        "success": True,
        **result,
    }


@router.get("/status")
def exchange_status(
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Return latest available exchange dates."""

    nse_latest = ExchangeDataService.get_latest(
        db,
        exchange="NSE",
    )

    bse_latest = ExchangeDataService.get_latest(
        db,
        exchange="BSE",
    )

    return {
        "nse": (
            nse_latest.isoformat()
            if nse_latest
            else None
        ),
        "bse": (
            bse_latest.isoformat()
            if bse_latest
            else None
        ),
    }


@router.get("/lookup/{symbol}")
def lookup_exchange_symbol(
    symbol: str,
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    """Look up a symbol in the latest exchange dataset."""

    records = ExchangeDataService.lookup(
        db,
        symbol=symbol,
    )

    return [
        {
            "exchange": record.exchange,
            "trading_date": (
                record.trading_date.isoformat()
            ),
            "symbol": record.symbol,
            "series": record.series,
            "isin": record.isin,
            "security_code": record.security_code,
            "security_name": record.security_name,
            "var_margin": record.var_margin,
            "elm": record.elm,
            "adhoc_margin": record.adhoc_margin,
            "applicable_margin": (
                record.applicable_margin
            ),
            "close_price": record.close_price,
            "turnover": record.turnover,
            "traded_quantity": (
                record.traded_quantity
            ),
            "nse_fo": record.nse_fo,
            "mtf_eligibility": (
                record.mtf_eligibility
            ),
            "surveillance_indicator": (
                record.surveillance_indicator
            ),
            "security_category": (
                record.security_category
            ),
            "source_file": record.source_file,
            "source_type": record.source_type,
        }
        for record in records
    ]