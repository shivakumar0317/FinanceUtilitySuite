
from datetime import datetime, timedelta, UTC
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from jose import jwt

from backend.api import market_data_gateway_routes as routes
from backend.auth.jwt_handler import ALGORITHM, SECRET_KEY, create_access_token
from backend.database import get_db
from backend.main import app
from backend.services.market_data_gateway import (
    MarketDataGatewayError,
    MarketDataGatewayRateLimitError,
)


@pytest.fixture
def test_client():
    db = Mock()
    active_user = SimpleNamespace(
        id=1,
        name="Gateway Test User",
        email="gateway-test@example.com",
        is_active=True,
    )
    db.get.return_value = active_user

    def override_get_db():
        yield db

    app.dependency_overrides[get_db] = override_get_db

    with TestClient(app) as client:
        yield client, db

    app.dependency_overrides.clear()


def auth_headers():
    token = create_access_token({"sub": "1"})
    return {"Authorization": f"Bearer {token}"}


# ---------------------------------------------------------
# Existing direct route tests
# ---------------------------------------------------------

def test_ltp_route_preserves_rate_limit_classification():
    client = Mock()
    client.get_ltp.side_effect = MarketDataGatewayRateLimitError(
        "rate limit reached"
    )

    with patch.object(
        routes,
        "MarketDataGatewayClient",
        return_value=client,
    ):
        with pytest.raises(HTTPException) as exc_info:
            routes.gateway_ltp(
                exchange="BSE",
                trading_symbol="SENSEX",
                symbol_token="1",
            )

    assert exc_info.value.status_code == 429


def test_ltp_route_maps_general_gateway_error_to_502():
    client = Mock()
    client.get_ltp.side_effect = MarketDataGatewayError(
        "gateway unavailable"
    )

    with patch.object(
        routes,
        "MarketDataGatewayClient",
        return_value=client,
    ):
        with pytest.raises(HTTPException) as exc_info:
            routes.gateway_ltp(
                exchange="BSE",
                trading_symbol="SENSEX",
                symbol_token="1",
            )

    assert exc_info.value.status_code == 502


def test_sensex_route_preserves_rate_limit_classification():
    client = Mock()
    client.get_sensex.side_effect = MarketDataGatewayRateLimitError(
        "rate limit reached"
    )

    with patch.object(
        routes,
        "MarketDataGatewayClient",
        return_value=client,
    ):
        with pytest.raises(HTTPException) as exc_info:
            routes.gateway_sensex()

    assert exc_info.value.status_code == 429


def test_health_route_maps_gateway_error_to_502():
    client = Mock()
    client.health.side_effect = MarketDataGatewayError(
        "gateway unavailable"
    )

    with patch.object(
        routes,
        "MarketDataGatewayClient",
        return_value=client,
    ):
        with pytest.raises(HTTPException) as exc_info:
            routes.gateway_health()

    assert exc_info.value.status_code == 502


# ---------------------------------------------------------
# Authentication integration tests
# ---------------------------------------------------------

PROTECTED_ENDPOINTS = [
    "/api/market-data-gateway/health",
    "/api/market-data-gateway/ltp"
    "?exchange=BSE&trading_symbol=SENSEX&symbol_token=1",
    "/api/market-data-gateway/sensex",
]


@pytest.mark.parametrize("endpoint", PROTECTED_ENDPOINTS)
def test_gateway_rejects_missing_token(test_client, endpoint):
    client, _ = test_client

    with patch.object(routes, "MarketDataGatewayClient") as gateway:
        response = client.get(endpoint)

    assert response.status_code == 401
    gateway.assert_not_called()


@pytest.mark.parametrize("endpoint", PROTECTED_ENDPOINTS)
def test_gateway_rejects_invalid_token(test_client, endpoint):
    client, _ = test_client

    headers = {"Authorization": "Bearer invalid-token"}

    with patch.object(routes, "MarketDataGatewayClient") as gateway:
        response = client.get(endpoint, headers=headers)

    assert response.status_code == 401
    gateway.assert_not_called()


def test_gateway_rejects_expired_token(test_client):
    client, _ = test_client

    expired_token = jwt.encode(
        {
            "sub": "1",
            "exp": datetime.now(UTC) - timedelta(minutes=5),
        },
        SECRET_KEY,
        algorithm=ALGORITHM,
    )

    headers = {"Authorization": f"Bearer {expired_token}"}

    with patch.object(routes, "MarketDataGatewayClient") as gateway:
        response = client.get(
            "/api/market-data-gateway/sensex",
            headers=headers,
        )

    assert response.status_code == 401
    gateway.assert_not_called()


def test_gateway_rejects_inactive_user(test_client):
    client, db = test_client
    db.get.return_value = SimpleNamespace(
        id=1,
        is_active=False,
    )

    with patch.object(routes, "MarketDataGatewayClient") as gateway:
        response = client.get(
            "/api/market-data-gateway/sensex",
            headers=auth_headers(),
        )

    assert response.status_code == 401
    gateway.assert_not_called()


# ---------------------------------------------------------
# Authenticated gateway functionality
# ---------------------------------------------------------

@pytest.mark.parametrize(
    ("endpoint", "method_name"),
    [
        ("/api/market-data-gateway/health", "health"),
        (
            "/api/market-data-gateway/ltp"
            "?exchange=BSE&trading_symbol=SENSEX&symbol_token=1",
            "get_ltp",
        ),
        ("/api/market-data-gateway/sensex", "get_sensex"),
    ],
)
def test_gateway_accepts_valid_token(
    test_client,
    endpoint,
    method_name,
):
    client, _ = test_client

    gateway = Mock()
    getattr(gateway, method_name).return_value = {
        "status": True,
        "data": {},
    }

    with patch.object(
        routes,
        "MarketDataGatewayClient",
        return_value=gateway,
    ):
        response = client.get(
            endpoint,
            headers=auth_headers(),
        )

    assert response.status_code == 200
    assert response.json() == {"status": True, "data": {}}
    getattr(gateway, method_name).assert_called_once()