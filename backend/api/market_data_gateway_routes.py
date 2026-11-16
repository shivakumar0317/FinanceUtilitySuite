from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query

from backend.auth.dependencies import get_current_user
from backend.models.user import User

from backend.services.market_data_gateway import (
    MarketDataGatewayClient,
    MarketDataGatewayError,
    MarketDataGatewayRateLimitError,
)

router = APIRouter(
    prefix="/api/market-data-gateway",
    tags=["Market Data Gateway"],
)

@router.get("/health")
def gateway_health(
    current_user: User = Depends(get_current_user)
):
    try:
        return MarketDataGatewayClient().health()
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Market Data Gateway unavailable: {exc}",
        ) from exc

@router.get("/ltp")
def gateway_ltp(
    exchange: str = Query(...),
    trading_symbol: str = Query(...),
    symbol_token: str = Query(...),
    current_user: User = Depends(get_current_user)
):
    try:
        return MarketDataGatewayClient().get_ltp(
            exchange=exchange,
            trading_symbol=trading_symbol,
            symbol_token=symbol_token,
        )
    except MarketDataGatewayRateLimitError as exc:
        raise HTTPException(
            status_code=429,
            detail=f"Market Data Gateway LTP rate limit reached: {exc}",
        ) from exc
    except MarketDataGatewayError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Market Data Gateway LTP failed: {exc}",
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Market Data Gateway LTP failed: {exc}",
        ) from exc

@router.get("/sensex")
def gateway_sensex(
    current_user: User = Depends(get_current_user)
):
    try:
        return MarketDataGatewayClient().get_sensex()
    except MarketDataGatewayRateLimitError as exc:
        raise HTTPException(
            status_code=429,
            detail=f"Market Data Gateway SENSEX rate limit reached: {exc}",
        ) from exc
    except MarketDataGatewayError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Market Data Gateway SENSEX request failed: {exc}",
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Market Data Gateway SENSEX request failed: {exc}",
        ) from exc