"""
Finance Utility Suite
SENSEX Spot Snapshot

Immutable point-in-time SENSEX spot observation from Angel One SmartAPI.
Data-only model: no trading decision logic.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any
from math import isfinite


@dataclass(frozen=True, slots=True)
class SensexSpotSnapshot:
    """Immutable SENSEX spot observation."""

    snapshot_time: datetime
    exchange: str
    trading_symbol: str
    symbol_token: str
    spot: float
    data_source: str = "Angel One SmartAPI"

    def __post_init__(self) -> None:
        """Validate snapshot fields regardless of construction path."""
        if not isinstance(self.snapshot_time, datetime):
            raise ValueError("snapshot_time must be a datetime.")

        if (
            self.snapshot_time.tzinfo is None
            or self.snapshot_time.utcoffset() is None
        ):
            raise ValueError(
                "snapshot_time must be timezone-aware."
            )

        try:
            spot = float(self.spot)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                "SENSEX spot must be a valid number."
            ) from exc

        if not isfinite(spot) or spot <= 0:
            raise ValueError(
                "SENSEX spot must be finite and greater than zero."
            )

        if not str(self.exchange).strip():
            raise ValueError("exchange must not be empty.")

        if not str(self.symbol_token).strip():
            raise ValueError("symbol_token must not be empty.")

        object.__setattr__(self, "spot", spot)

    @property
    def snapshot_id(self) -> str:
        """Return a stable identifier for this observation."""
        timestamp = self.snapshot_time.isoformat()
        return f"{self.exchange}:{self.symbol_token}:{timestamp}"

    @classmethod
    def from_market_data(
        cls,
        *,
        response: dict[str, Any],
        snapshot_time: datetime,
        exchange: str = "BSE",
        trading_symbol: str = "BSX",
        symbol_token: str = "1",
    ) -> "SensexSpotSnapshot":
        """Build a snapshot from Angel One market-data response."""
        fetched = response.get("fetched") or []

        if not fetched:
            raise ValueError("Angel One response contains no fetched market data.")

        item = next(
            (
                row
                for row in fetched
                if str(row.get("symbolToken", "")) == str(symbol_token)
            ),
            None,
        )

        if item is None:
            raise ValueError(
                f"SENSEX spot token {symbol_token!r} was not found in market data."
            )

        try:
            spot = float(item["ltp"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(
                "SENSEX market data contains an invalid LTP."
            ) from exc

        if not isfinite(spot) or spot <= 0:
            raise ValueError(
                "SENSEX LTP must be a finite number greater than zero."
            )

        return cls(
            snapshot_time=snapshot_time,
            exchange=str(item.get("exchange") or exchange),
            trading_symbol=str(
                item.get("tradingSymbol") or trading_symbol
            ),
            symbol_token=str(
                item.get("symbolToken") or symbol_token
            ),
            spot=spot,
        )

    def to_dict(self) -> dict[str, Any]:
        """Return a serializable dictionary."""
        return asdict(self)
