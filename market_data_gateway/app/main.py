from fastapi import FastAPI

from app.api.health import router as health_router
from app.api.market import router as market_router
from app.api.sensex import router as sensex_router

app = FastAPI(
    title="Finance Utility Suite Market Data Gateway",
    version="1.0.0",
    description="Remote market-data gateway for Finance Utility Suite.",
)

app.include_router(health_router)
app.include_router(market_router)
app.include_router(sensex_router)


@app.get("/")
def root() -> dict[str, str]:
    return {
        "service": "market-data-gateway",
        "status": "running",
    }
