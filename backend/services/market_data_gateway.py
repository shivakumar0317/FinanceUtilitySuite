from __future__ import annotations

from typing import Any

import requests

from backend.config import get_settings


class MarketDataGatewayError(RuntimeError):
    """Raised when the Market Data Gateway request fails."""

class MarketDataGatewayRateLimitError(MarketDataGatewayError):
    """Raised when the upstream market-data provider rate-limits a request."""

class MarketDataGatewayClient:
    """HTTP client for the Finance Utility Suite Market Data Gateway."""

    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        timeout: float = 15.0,
    ) -> None:
        settings = get_settings()
        self.base_url = (base_url or settings.market_data_gateway_url).rstrip("/")
        self.api_key = api_key or settings.market_data_gateway_key
        self.timeout = timeout

    @property
    def headers(self) -> dict[str, str]:
        if not self.api_key:
            raise MarketDataGatewayError(
                "Market Data Gateway API key is not configured."
            )
        return {"X-Gateway-Key": self.api_key}

    def health(self) -> dict[str, Any]:
        return self._request("GET", "/health", authenticated=False)

    def get_ltp(
        self,
        exchange: str,
        trading_symbol: str,
        symbol_token: str,
    ) -> dict[str, Any]:
        params = {
            "exchange": exchange,
            "trading_symbol": trading_symbol,
            "symbol_token": symbol_token,
        }
        return self._request("GET", "/market/ltp", params=params)

    def get_candles(
        self,
        historic_data_params: dict[str, Any],
    ) -> dict[str, Any]:
        params = {
            "exchange": historic_data_params["exchange"],
            "symbol_token": historic_data_params["symboltoken"],
            "interval": historic_data_params["interval"],
            "fromdate": historic_data_params["fromdate"],
            "todate": historic_data_params["todate"],
        }

        return self._request(
            "GET",
            "/market/candles",
            params=params,
        )

    def get_sensex(self) -> dict[str, Any]:
        return self._request("GET", "/market/sensex")

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        authenticated: bool = True,
    ) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        headers = self.headers if authenticated else {}

        try:
            response = requests.request(
                method=method,
                url=url,
                params=params,
                headers=headers,
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise MarketDataGatewayError(
                f"Market Data Gateway connection failed: {exc}"
            ) from exc

        if not response.ok:
            detail = response.text.strip()

            if "exceeding access rate" in detail.lower():
                raise MarketDataGatewayRateLimitError(
                    "Market Data Gateway rate limit reached: "
                    f"{detail}"
                )

            raise MarketDataGatewayError(
                f"Market Data Gateway returned HTTP {response.status_code}: "
                f"{detail}"
            )

        try:
            payload = response.json()
        except ValueError as exc:
            raise MarketDataGatewayError(
                "Market Data Gateway returned invalid JSON."
            ) from exc

        if not isinstance(payload, dict):
            raise MarketDataGatewayError(
                "Market Data Gateway returned an unexpected response format."
            )

        return payload