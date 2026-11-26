from __future__ import annotations

import logging
from typing import Any

import pyotp
from SmartApi import SmartConnect

from app.config import settings

class SmartApiSensitiveLogFilter(logging.Filter):
    """Prevent SmartApi from logging authentication request details."""

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()

        if (
            "Error occurred while making a" in message
            and ("Headers:" in message or "Request:" in message)
        ):
            record.msg = (
                "SmartApi request failed. "
                "Sensitive request headers and body have been redacted."
            )
            record.args = ()

        return True


logging.getLogger("logzero_default").addFilter(
    SmartApiSensitiveLogFilter()
)

class AngelOneRateLimitError(RuntimeError):
    """Raised when Angel One explicitly reports an API rate limit."""

def _check_broker_response(
    response: dict[str, Any],
    fallback_message: str,
    ) -> None:
    """Validate a SmartAPI response and identify explicit rate limits."""
    if response.get("status"):
        return

    message = str(response.get("message") or fallback_message)
    normalized_message = message.casefold()

    if "exceeding access rate" in normalized_message:
        raise AngelOneRateLimitError(message)

    raise RuntimeError(message)

class AngelOneService:
    """Angel One market-data service for the gateway."""

    def __init__(self) -> None:
        self._client = SmartConnect(api_key=settings.ANGELONE_API_KEY)
        self._authenticated = False

    @property
    def authenticated(self) -> bool:
        return self._authenticated

    def login(self) -> dict[str, Any]:
        """Authenticate with Angel One SmartAPI."""

        if not settings.ANGELONE_TOTP_SECRET:
            raise RuntimeError("Angel One TOTP secret is not configured.")

        # Generate the current 6-digit TOTP code.
        totp_code = pyotp.TOTP(settings.ANGELONE_TOTP_SECRET).now()

        # SmartConnect.generateSession() handles:
        # - access token
        # - refresh token
        # - feed token
        # - user ID
        # - profile/session initialization
        response = self._client.generateSession(
            settings.ANGELONE_CLIENT_CODE,
            settings.ANGELONE_PASSWORD,
            totp_code,
        )

        if response.get("status"):
            self._authenticated = True

        return {
            "status": bool(response.get("status")),
            "message": response.get("message"),
            "errorcode": response.get("errorcode"),
        }

    def ltp(
        self,
        exchange: str,
        trading_symbol: str,
        symbol_token: str,
    ) -> dict[str, Any]:
        """Fetch LTP for one instrument."""
        if not self._authenticated:
            raise RuntimeError("Angel One service is not authenticated.")

        response = self._client.ltpData(
            exchange,
            trading_symbol,
            symbol_token,
        )

        _check_broker_response(response, "LTP request failed.")

        return response.get("data") or {}

    def market_data(
        self,
        mode: str,
        exchange_tokens: dict[str, list[str]],
    ) -> dict[str, Any]:
        """Fetch market data for multiple instruments."""
        if not self._authenticated:
            raise RuntimeError("Angel One service is not authenticated.")

        response = self._client.getMarketData(
            mode,
            exchange_tokens,
        )

        _check_broker_response(response, "Market data request failed.")

        return response.get("data") or {}

    def candles(self, params: dict[str, Any]) -> dict[str, Any]:
        """Fetch historical candle data."""
        if not self._authenticated:
            raise RuntimeError("Angel One service is not authenticated.")

        response = self._client.getCandleData(params)

        _check_broker_response(response, "Candle request failed.")

        return response.get("data") or []

    def oi_data(self, params: dict[str, Any]) -> dict[str, Any]:
        """Fetch historical open-interest data."""
        if not self._authenticated:
            raise RuntimeError("Angel One service is not authenticated.")

        response = self._client.getOIData(params)

        _check_broker_response(response, "OI request failed.")

        return response.get("data") or []

    def search_scrip(
        self,
        exchange: str,
        search_text: str,
    ) -> dict[str, Any]:
        """Search Angel One instruments."""
        if not self._authenticated:
            raise RuntimeError("Angel One service is not authenticated.")

        response = self._client.searchScrip(
            exchange,
            search_text,
        )

        _check_broker_response(response, "Scrip search failed.")

        return response.get("data") or []