from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from datetime import datetime

import pandas as pd

from core.services.trading.instrument_models import Instrument, InstrumentType
from core.services.trading.market_data_provider import (
    MarketDataProvider,
    MarketDataProviderError,
    MarketDataRateLimitError,
    MarketDataRequest,
    MarketDataResult,
    OptionDataResult,
)
from backend.services.market_data_gateway import (
    MarketDataGatewayClient,
    MarketDataGatewayError,
    MarketDataGatewayRateLimitError,
)

@dataclass(frozen=True)
class AngelOneProviderConfig:
    timeout_seconds: float = 10.0


class AngelOneMarketDataProvider(MarketDataProvider):
    """Market-data adapter backed by the existing Market Data Gateway."""

    def __init__(
        self,
        client: MarketDataGatewayClient | None = None,
        config: AngelOneProviderConfig | None = None,
    ) -> None:
        self.config = config or AngelOneProviderConfig()
        self.client = client or MarketDataGatewayClient(
            timeout=self.config.timeout_seconds
        )

    @property
    def name(self) -> str:
        return "ANGELONE"

    def health_check(self) -> bool:
        try:
            response = self.client.health()
        except Exception:
            return False
        return response.get("status") == "ok"

    def get_latest_price(self, instrument: Instrument) -> float | None:
        exchange, symbol, token = self._resolve_market_identity(instrument)
        try:
            response = self.client.get_ltp(
                exchange=exchange,
                trading_symbol=symbol,
                symbol_token=token,
            )
        except MarketDataGatewayError:
            return None
        return self._extract_price(response)

    @staticmethod
    def _map_interval(interval: str | None) -> str:
        mapping = {
            "1m": "ONE_MINUTE",
            "3m": "THREE_MINUTE",
            "5m": "FIVE_MINUTE",
            "10m": "TEN_MINUTE",
            "15m": "FIFTEEN_MINUTE",
            "30m": "THIRTY_MINUTE",
            "1h": "ONE_HOUR",
            "1d": "ONE_DAY",
        }
        return mapping.get((interval or "1d").lower(), "ONE_DAY")

    def get_history(self, request: MarketDataRequest) -> MarketDataResult:
        exchange, symbol, token = self._resolve_market_identity(
            request.instrument
        )
        params: dict[str, Any] = {
            "exchange": exchange,
            "symboltoken": token,
            "interval": self._map_interval(request.interval),
            "fromdate": (
                request.start.strftime("%Y-%m-%d %H:%M")
                if request.start
                else None
            ),
            "todate": (
                request.end.strftime("%Y-%m-%d %H:%M")
                if request.end
                else None
            ),
        }

        try:
            response = self.client.get_candles(params)
        except MarketDataGatewayRateLimitError as exc:
            raise MarketDataRateLimitError(
                f"Angel One historical data rate limit reached for {symbol}: "
                f"{exc}"
            ) from exc
        except (MarketDataGatewayError, ValueError) as exc:
            raise MarketDataProviderError(
                f"Angel One historical data request failed for {symbol}: {exc}"
            ) from exc

        try:
            data = self._candles_to_dataframe(response)
        except (TypeError, ValueError, OverflowError) as exc:
            raise MarketDataProviderError(
                f"Angel One returned invalid candle data for {symbol}: {exc}"
            ) from exc

        return MarketDataResult(
            instrument=request.instrument,
            data=data,
            source=self.name,
            retrieved_at=datetime.now(),
        )

    def get_option_data(
        self,
        request: MarketDataRequest,
    ) -> OptionDataResult:
        instrument = request.instrument

        if instrument.instrument_type not in {
            InstrumentType.INDEX_OPTION,
            InstrumentType.EQUITY_OPTION,
        }:
            return OptionDataResult.empty(
                instrument=instrument,
                source=self.name,
            )

        exchange, symbol, token = self._resolve_market_identity(instrument)

        try:
            response = self.client.get_ltp(
                exchange=exchange,
                trading_symbol=symbol,
                symbol_token=token,
            )
        except MarketDataGatewayError as exc:
            raise RuntimeError(
                f"Angel One option data request failed for {symbol}: {exc}"
            ) from exc

        price = self._extract_price(response)
        if price is None:
            return OptionDataResult.empty(
                instrument=instrument,
                source=self.name,
            )

        return OptionDataResult(
            instrument=instrument,
            option_data={"ltp": price},
            source=self.name,
        )

    @staticmethod
    def _extract_price(response: dict[str, Any]) -> float | None:
        data = response.get("data")
        candidates = (
            response.get("ltp"),
            data.get("ltp") if isinstance(data, dict) else None,
        )

        for value in candidates:
            if value is None:
                continue
            try:
                return float(value)
            except (TypeError, ValueError):
                continue
        return None

    @staticmethod
    def _candles_to_dataframe(response: dict[str, Any]) -> pd.DataFrame:
        data = response.get("data", response)

        if not isinstance(data, list):
            return pd.DataFrame(
                columns=["timestamp", "open", "high", "low", "close", "volume"]
            )

        rows: list[dict[str, Any]] = []
        for candle in data:
            if not isinstance(candle, (list, tuple)) or len(candle) < 6:
                continue

            rows.append(
                {
                    "timestamp": candle[0],
                    "open": float(candle[1]),
                    "high": float(candle[2]),
                    "low": float(candle[3]),
                    "close": float(candle[4]),
                    "volume": float(candle[5]),
                }
            )

        return pd.DataFrame(
            rows,
            columns=[
                "timestamp",
                "open",
                "high",
                "low",
                "close",
                "volume",
            ],
        )

    @staticmethod
    def _resolve_market_identity(
        instrument: Instrument,
    ) -> tuple[str, str, str]:
        exchange = instrument.exchange.value
        symbol = instrument.symbol
        token = getattr(instrument, "symbol_token", None)

        if token is None:
            raise ValueError(
                f"Angel One token is required for {symbol}. "
                "Resolve the instrument through the Angel One Scrip Master "
                "before requesting market data."
            )

        return exchange, symbol, str(token)
