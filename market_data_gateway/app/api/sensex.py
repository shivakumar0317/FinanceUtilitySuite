from fastapi import APIRouter, Depends, HTTPException

from app.api.auth import require_gateway_key
from app.services.angelone_service import AngelOneService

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
            exchange_tokens={"BSE": ["1"]},
        )

        return {
            "status": "ok",
            "data": data,
        }

    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=str(exc),
        ) from exc
