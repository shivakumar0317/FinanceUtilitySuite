from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from datetime import datetime, timezone

import math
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
        key = (interval or "1d").lower()
        if key not in mapping:
            raise MarketDataProviderError(
                f"Unsupported candle interval: {interval!r}. "
                f"Supported intervals: {', '.join(mapping)}"
            )
        return mapping[key]

    def get_history(self, request: MarketDataRequest) -> MarketDataResult:
        exchange, symbol, token = self._resolve_market_identity(request.instrument)
        params: dict[str, Any] = {
            "exchange": exchange,
            "symboltoken": token,
            "interval": self._map_interval(request.interval),
            "fromdate": (
                request.start.strftime("%Y-%m-%d %H:%M") if request.start else None
            ),
            "todate": (request.end.strftime("%Y-%m-%d %H:%M") if request.end else None),
        }

        try:
            response = self.client.get_candles(params)
        except MarketDataGatewayRateLimitError as exc:
            raise MarketDataRateLimitError(
                f"Angel One historical data rate limit reached for {symbol}: {exc}"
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
            retrieved_at=datetime.now(timezone.utc),
        )

    def get_option_data(
        self,
        instrument: Instrument,
        *,
        underlying_price: float,
    ) -> OptionDataResult:
        if instrument.instrument_type not in {
            InstrumentType.INDEX_OPTION,
            InstrumentType.EQUITY_OPTION,
        }:
            raise MarketDataProviderError(
                f"Option data requested for non-option instrument: "
                f"{instrument.display_name}"
            )

        # The current gateway provides LTP only. It does not provide
        # the complete option metrics required by OptionMarketData.
        # Do not fabricate missing metrics or treat LTP as sufficient
        # evidence for a live trading recommendation.
        raise MarketDataProviderError(
            "Angel One option data is not yet supported: "
            "validated option metrics, quote freshness, and premium "
            "candle history are required."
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
                price = float(value)
            except (TypeError, ValueError, OverflowError):
                continue

            if math.isfinite(price) and price > 0:
                return price

        return None

    @staticmethod
    def _candles_to_dataframe(response: dict[str, Any]) -> pd.DataFrame:
        columns = [
            "timestamp",
            "open",
            "high",
            "low",
            "close",
            "volume",
        ]
        data = response.get("data", response)

        if not isinstance(data, list):
            raise ValueError("Candle response data must be a list.")

        rows: list[dict[str, Any]] = []
        parsed_timestamps: list[pd.Timestamp] = []

        for index, candle in enumerate(data):
            if not isinstance(candle, (list, tuple)) or len(candle) < 6:
                raise ValueError(
                    f"Candle at index {index} must contain timestamp and OHLCV."
                )

            try:
                timestamp = pd.Timestamp(candle[0])
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError(
                    f"Candle at index {index} has an invalid timestamp."
                ) from exc

            if pd.isna(timestamp) or timestamp.tzinfo is None:
                raise ValueError(
                    f"Candle at index {index} must have a valid timezone-aware timestamp."
                )

            now = pd.Timestamp.now(tz="UTC")
            timestamp_utc = timestamp.tz_convert("UTC")

            if timestamp_utc > now + pd.Timedelta(seconds=2):
                raise ValueError(
                    "Candle timestamp exceeds the allowed future clock skew."
                )

            if parsed_timestamps and timestamp <= parsed_timestamps[-1]:
                raise ValueError(
                    f"Candle at index {index} has a duplicate or out-of-order timestamp."
                )

            parsed_timestamps.append(timestamp)

            try:
                open_price = float(candle[1])
                high_price = float(candle[2])
                low_price = float(candle[3])
                close_price = float(candle[4])
                volume = float(candle[5])
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError(
                    f"Candle at index {index} contains non-numeric OHLCV values."
                ) from exc

            values = (open_price, high_price, low_price, close_price, volume)
            if not all(
                pd.notna(value) and abs(value) != float("inf") for value in values
            ):
                raise ValueError(
                    f"Candle at index {index} contains non-finite OHLCV values."
                )

            if min(open_price, high_price, low_price, close_price) <= 0:
                raise ValueError(f"Candle at index {index} has a non-positive price.")
            if volume < 0:
                raise ValueError(f"Candle at index {index} has negative volume.")
            if high_price < max(open_price, low_price, close_price):
                raise ValueError(
                    f"Candle at index {index} has a high below another OHLC price."
                )
            if low_price > min(open_price, high_price, close_price):
                raise ValueError(
                    f"Candle at index {index} has a low above another OHLC price."
                )

            rows.append(
                {
                    "timestamp": candle[0],
                    "open": open_price,
                    "high": high_price,
                    "low": low_price,
                    "close": close_price,
                    "volume": volume,
                }
            )

        return pd.DataFrame(rows, columns=columns)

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
