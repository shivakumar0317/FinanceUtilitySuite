from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.auth import require_gateway_key
from app.services.angelone_service import (
    AngelOneRateLimitError,
    AngelOneService,
)

router = APIRouter(prefix="/market", tags=["market"])

_service = AngelOneService()


@router.get("/ltp", dependencies=[Depends(require_gateway_key)])
def get_ltp(
    exchange: str = Query(...),
    trading_symbol: str = Query(...),
    symbol_token: str = Query(...),
) -> dict:
    try:
        if not _service.authenticated:
            login_result = _service.login()

            if not login_result["status"]:
                raise HTTPException(
                    status_code=502,
                    detail="Angel One authentication failed.",
                )

        data = _service.ltp(
            exchange=exchange,
            trading_symbol=trading_symbol,
            symbol_token=symbol_token,
        )

        return {
            "status": "ok",
            "data": data,
        }

    except HTTPException:
        raise
    except AngelOneRateLimitError as exc:
        raise HTTPException(
            status_code=429,
            detail="Angel One API rate limit reached. Please retry later.",
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=str(exc),
        ) from exc

@router.get("/candles", dependencies=[Depends(require_gateway_key)])
def get_candles(
    exchange: str = Query(...),
    symbol_token: str = Query(...),
    interval: str = Query(...),
    fromdate: str = Query(...),
    todate: str = Query(...),
) -> dict:
    try:
        if not _service.authenticated:
            login_result = _service.login()

            if not login_result["status"]:
                raise HTTPException(
                    status_code=502,
                    detail="Angel One authentication failed.",
                )

        params = {
            "exchange": exchange,
            "symboltoken": symbol_token,
            "interval": interval,
            "fromdate": fromdate,
            "todate": todate,
        }

        data = _service.candles(params)

        return {
            "status": "ok",
            "data": data,
        }

    except HTTPException:
        raise
    except AngelOneRateLimitError as exc:
        raise HTTPException(
            status_code=429,
            detail="Angel One API rate limit reached. Please retry later.",
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=str(exc),
        ) from exc