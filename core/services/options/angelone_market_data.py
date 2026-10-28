"""
Finance Utility Suite
Angel One SmartAPI Market Data Service

Read-only market-data adapter for SmartAPI 1.5.5.
No order-placement methods are exposed here.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

import pyotp
from dotenv import load_dotenv
from SmartApi import SmartConnect


@dataclass(frozen=True, slots=True)
class AngelOneSession:
    """Non-sensitive Angel One session status."""

    status: bool
    message: str
    errorcode: str = ""


class AngelOneMarketDataService:
    """Read-only wrapper around Angel One SmartAPI."""

    def __init__(self, *, timeout: int = 10) -> None:
        load_dotenv()

        values = {
            name: os.getenv(name)
            for name in (
                "ANGELONE_API_KEY",
                "ANGELONE_CLIENT_CODE",
                "ANGELONE_PASSWORD",
                "ANGELONE_TOTP_SECRET",
            )
        }

        missing = [name for name, value in values.items() if not value]

        if missing:
            raise RuntimeError(
                "Missing Angel One environment variables: "
                + ", ".join(missing)
            )

        self._client_code = values["ANGELONE_CLIENT_CODE"]
        self._password = values["ANGELONE_PASSWORD"]
        self._totp_secret = values["ANGELONE_TOTP_SECRET"]

        self._api = SmartConnect(
            api_key=values["ANGELONE_API_KEY"],
            timeout=timeout,
        )

        self._authenticated = False

    @property
    def authenticated(self) -> bool:
        """Return whether the current SmartAPI session is authenticated."""
        return self._authenticated

    def login(self) -> AngelOneSession:
        """
        Create a fresh Angel One SmartAPI session.

        SmartConnect.generateSession() automatically stores:
        - access token
        - refresh token
        - feed token
        - user ID
        """

        try:
            totp = pyotp.TOTP(self._totp_secret).now()

            response = self._api.generateSession(
                self._client_code,
                self._password,
                totp,
            )

            self._authenticated = bool(response.get("status"))

            if not self._authenticated:
                return AngelOneSession(
                    status=False,
                    message=str(
                        response.get(
                            "message",
                            "Angel One authentication failed.",
                        )
                    ),
                    errorcode=str(response.get("errorcode", "")),
                )

            # Confirm that SmartAPI actually populated the access token.
            if not getattr(self._api, "access_token", None):
                self._authenticated = False

                return AngelOneSession(
                    status=False,
                    message="Angel One login succeeded but no access token was created.",
                    errorcode="NO_ACCESS_TOKEN",
                )

            # Feed token is normally populated by generateSession().
            # Calling getfeedToken() is harmless and confirms availability.
            self._api.getfeedToken()

            return AngelOneSession(
                status=True,
                message=str(response.get("message", "SUCCESS")),
                errorcode=str(response.get("errorcode", "")),
            )

        except Exception as exc:
            self._authenticated = False

            return AngelOneSession(
                status=False,
                message=str(exc),
                errorcode="LOGIN_EXCEPTION",
            )

    def _require_authentication(self) -> None:
        """Ensure a valid local session exists."""
        if not self._authenticated:
            raise RuntimeError(
                "Angel One session is not authenticated. "
                "Call login() successfully first."
            )

        if not getattr(self._api, "access_token", None):
            self._authenticated = False

            raise RuntimeError(
                "Angel One access token is missing. "
                "Call login() again."
            )

    def _request_with_reauthentication(
        self,
        operation: str,
        request,
    ):
        """
        Execute a SmartAPI request.

        If Angel One reports an invalid/expired token, create a fresh
        session and retry the request once.
        """

        self._require_authentication()

        try:
            response = request()

            if response.get("status"):
                return response

            message = str(response.get("message", ""))

            if "invalid token" not in message.lower():
                return response

        except Exception as exc:
            message = str(exc)

            if "invalid token" not in message.lower():
                raise

        # Token appears invalid/expired.
        self._authenticated = False

        session = self.login()

        if not session.status:
            raise RuntimeError(
                f"Angel One re-authentication failed during {operation}: "
                f"{session.message}"
            )

        response = request()

        return response

    def ltp(
        self,
        exchange: str,
        trading_symbol: str,
        symbol_token: str,
    ) -> dict[str, Any]:
        """Return the current LTP response for one contract."""

        response = self._request_with_reauthentication(
            "LTP request",
            lambda: self._api.ltpData(
                exchange,
                trading_symbol,
                symbol_token,
            ),
        )

        if not response.get("status"):
            raise RuntimeError(
                "Angel One LTP request failed: "
                f"{response.get('message', 'Unknown error')}"
            )

        return dict(response.get("data") or {})

    def market_data(
        self,
        mode: str,
        exchange_tokens: dict[str, list[str]],
    ) -> dict[str, Any]:
        """Return Angel One market-data response."""

        response = self._request_with_reauthentication(
            "market-data request",
            lambda: self._api.getMarketData(
                mode,
                exchange_tokens,
            ),
        )

        if not response.get("status"):
            raise RuntimeError(
                "Angel One market-data request failed: "
                f"{response.get('message', 'Unknown error')}"
            )

        return dict(response.get("data") or {})

    def candles(
        self,
        params: dict[str, Any],
    ) -> list[dict[str, Any]]:
        """Return historical/intraday candle data."""

        response = self._request_with_reauthentication(
            "candle request",
            lambda: self._api.getCandleData(params),
        )

        if not response.get("status"):
            raise RuntimeError(
                "Angel One candle request failed: "
                f"{response.get('message', 'Unknown error')}"
            )

        return list(response.get("data") or [])

    def oi_data(
        self,
        params: dict[str, Any],
    ) -> list[dict[str, Any]]:
        """Return historical OI data."""

        response = self._request_with_reauthentication(
            "OI request",
            lambda: self._api.getOIData(params),
        )

        if not response.get("status"):
            raise RuntimeError(
                "Angel One OI request failed: "
                f"{response.get('message', 'Unknown error')}"
            )

        return list(response.get("data") or [])

    def search_scrip(
        self,
        exchange: str,
        search_text: str,
    ) -> list[dict[str, Any]]:
        """Search Angel One's symbol master through SmartAPI."""

        response = self._request_with_reauthentication(
            "scrip search",
            lambda: self._api.searchScrip(
                exchange,
                search_text,
            ),
        )

        if not response.get("status"):
            raise RuntimeError(
                "Angel One scrip search failed: "
                f"{response.get('message', 'Unknown error')}"
            )

        return list(response.get("data") or [])
