
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, status

from backend.auth.dependencies import get_current_user
from backend.models.user import User
from backend.schemas.trading_schema import (
    TradingInstrumentRequest,
    TradingScanRequest,
    TradingScanResponse,
)
from backend.services.trading_service import (
    TradingMarketDataUnavailable,
    TradingService,
    TradingServiceError,
)

from core.services.trading.instrument_models import Instrument

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/trading",
    tags=["Trading Recommendations"],
)


def _build_instruments(
    requests: list[TradingInstrumentRequest],
) -> list[Instrument]:
    return [
        Instrument(
            symbol=item.symbol.strip(),
            instrument_type=item.instrument_type,
            exchange=item.exchange,
            symbol_token=item.symbol_token,
            expiry=item.expiry,
            strike=item.strike,
            option_type=item.option_type,
        )
        for item in requests
    ]


@router.get("/health")
def trading_health(
    current_user: User = Depends(get_current_user),
):
    try:
        service = TradingService()

        if not service.health_check():
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Trading market data service is unavailable.",
            )

        return {
            "status": "ok",
            "service": "trading-recommendations",
            "market_data": "available",
        }

    except HTTPException:
        raise
    except Exception:
        logger.exception("Trading health check failed.")

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Trading service is temporarily unavailable.",
        ) from None


@router.post(
    "/scan",
    response_model=TradingScanResponse,
)
def scan_trading_opportunities(
    request: TradingScanRequest,
    current_user: User = Depends(get_current_user),
):
    try:
        instruments = _build_instruments(request.instruments)

        service = TradingService()

        return service.scan(
            instruments,
            interval=request.interval,
            lookback_days=request.lookback_days,
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    except TradingMarketDataUnavailable:
        logger.exception("Trading market data unavailable.")

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Market data is temporarily unavailable.",
        ) from None

    except TradingServiceError:
        logger.exception("Trading service request failed.")

        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Trading recommendation service could not complete the request.",
        ) from None

    except Exception:
        logger.exception("Unexpected trading scan failure.")

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to process the trading scan.",
        ) from None