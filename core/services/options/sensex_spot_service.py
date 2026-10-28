"""
Finance Utility Suite
SENSEX Spot Service

Live SENSEX spot integration using Angel One SmartAPI.

Responsibilities:
- Authenticate through AngelOneMarketDataService.
- Fetch SENSEX LTP through Angel One.
- Convert the response into SensexSpotSnapshot.
- Keep market-data acquisition separate from trading/decision logic.
"""

from __future__ import annotations

from datetime import datetime, timezone

from .angelone_market_data import AngelOneMarketDataService
from .sensex_spot_snapshot import SensexSpotSnapshot


class SensexSpotService:
    """Create immutable live SENSEX spot snapshots."""

    DEFAULT_EXCHANGE = "BSE"
    DEFAULT_TRADING_SYMBOL = "BSX"
    DEFAULT_SYMBOL_TOKEN = "1"

    def __init__(
        self,
        market_data_service: AngelOneMarketDataService | None = None,
    ) -> None:
        self._market_data = (
            market_data_service
            if market_data_service is not None
            else AngelOneMarketDataService()
        )

    @property
    def authenticated(self) -> bool:
        """Return the current Angel One authentication state."""
        return self._market_data.authenticated

    def login(self):
        """Authenticate with Angel One."""
        return self._market_data.login()

    def capture(self) -> SensexSpotSnapshot:
        """
        Fetch the current SENSEX LTP and create a snapshot.

        Returns:
            Immutable SensexSpotSnapshot.
        """

        if not self._market_data.authenticated:
            session = self._market_data.login()

            if not session.status:
                raise RuntimeError(
                    "Angel One authentication failed: "
                    f"{session.message}"
                )

        response = self._market_data.market_data(
            mode="LTP",
            exchange_tokens={
                self.DEFAULT_EXCHANGE: [
                    self.DEFAULT_SYMBOL_TOKEN
                ]
            },
        )

        return SensexSpotSnapshot.from_market_data(
            response=response,
            snapshot_time=datetime.now(timezone.utc),
            exchange=self.DEFAULT_EXCHANGE,
            trading_symbol=self.DEFAULT_TRADING_SYMBOL,
            symbol_token=self.DEFAULT_SYMBOL_TOKEN,
        )