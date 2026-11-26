
from fastapi import APIRouter, Depends, HTTPException

from app.api.auth import require_gateway_key
from app.services.angelone_service import (
    AngelOneRateLimitError,
    AngelOneService,
)

router = APIRouter(prefix="/market", tags=["market"])

_service = AngelOneService()


@router.get("/sensex", dependencies=[Depends(require_gateway_key)])
def get_sensex() -> dict:
    try:
        if not _service.authenticated:
            login_result = _service.login()

            if not login_result["status"]:
                raise HTTPException(
                    status_code=502,
                    detail="Angel One authentication failed.",
                )

        data = _service.market_data(
            mode="LTP",
            exchange_tokens={"BSE": ["99919000"]},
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
            detail="Angel One market-data request failed. Check gateway logs.",
        ) from exc
