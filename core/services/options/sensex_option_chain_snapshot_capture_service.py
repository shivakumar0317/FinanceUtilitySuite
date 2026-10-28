"""
SENSEX Option Chain Snapshot Capture Service.

Captures a complete near-ATM SENSEX option chain from Angel One
SmartAPI, persists the individual MarketSnapshot records, and returns
metadata that can be converted directly into a
SensexOptionChainSnapshot without relying on repository ordering.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from core.services.options.angelone_market_data import (
    AngelOneMarketDataService,
)
from core.services.options.angelone_scrip_master import (
    AngelOneScripMaster,
    IndexContract,
)
from core.services.options.market_snapshot import MarketSnapshot
from core.services.options.market_snapshot_repository import (
    MarketSnapshotRepository,
)
from core.services.options.sensex_atm_resolver import (
    SensexATMResolver,
)
from core.services.options.sensex_spot_snapshot import (
    SensexSpotSnapshot,
)
from core.services.options.sensex_option_chain_snapshot import (
    SensexOptionChainSnapshot,
)


@dataclass(frozen=True, slots=True)
class SensexOptionChainCaptureResult:
    """Result of one complete SENSEX option-chain capture."""

    captured_at: datetime
    expiry: str
    spot: float
    atm_strike: float
    strike_step: float
    below_atm: int
    above_atm: int
    strike_count: int
    contract_count: int
    snapshot_count: int
    snapshots: tuple[MarketSnapshot, ...]
    contracts: tuple[IndexContract, ...]

    @property
    def capture_id(self) -> str:
        """Stable identifier for this chain capture."""
        return (
            f"SENSEX:{self.expiry}:"
            f"{self.captured_at.isoformat()}"
        )

    def to_chain_snapshot(self) -> SensexOptionChainSnapshot:
        """
        Build the chain-level immutable snapshot directly from this
        capture result.

        This intentionally uses self.snapshots rather than reading
        records back from the repository, so multiple captures cannot
        be mixed accidentally.
        """
        return SensexOptionChainSnapshot.from_capture_result(
            captured_at=self.captured_at,
            expiry=self.expiry,
            spot=self.spot,
            atm_strike=self.atm_strike,
            strike_step=self.strike_step,
            below_atm=self.below_atm,
            above_atm=self.above_atm,
            snapshots=self.snapshots,
        )

    def to_dict(self) -> dict[str, Any]:
        """Return a serializable capture summary."""
        return {
            "capture_id": self.capture_id,
            "captured_at": self.captured_at.isoformat(),
            "expiry": self.expiry,
            "spot": self.spot,
            "atm_strike": self.atm_strike,
            "strike_step": self.strike_step,
            "below_atm": self.below_atm,
            "above_atm": self.above_atm,
            "strike_count": self.strike_count,
            "contract_count": self.contract_count,
            "snapshot_count": self.snapshot_count,
            "atm_straddle_ltp": (
                self.to_chain_snapshot().atm_straddle_ltp
            ),
            "snapshots": [
                snapshot.to_dict()
                for snapshot in self.snapshots
            ],
        }


class SensexOptionChainSnapshotCaptureService:
    """
    Capture a near-ATM SENSEX option chain using Angel One SmartAPI.

    Responsibilities:
    - authenticate with Angel One
    - fetch SENSEX spot
    - resolve ATM and nearby contracts
    - fetch option quotes
    - create immutable MarketSnapshot objects
    - persist each observation
    - return a chain-level capture result

    This class does not generate BUY/SELL/WATCH/NO-TRADE decisions.
    """

    SPOT_EXCHANGE = "BSE"
    SPOT_SYMBOL = "BSX"
    SPOT_TOKEN = "1"

    OPTION_EXCHANGE = "BFO"
    OPTION_INSTRUMENT_TYPE = "OPTIDX"

    def __init__(
        self,
        *,
        market_data: AngelOneMarketDataService | None = None,
        scrip_master: AngelOneScripMaster | None = None,
        repository: MarketSnapshotRepository | None = None,
        resolver: SensexATMResolver | None = None,
    ) -> None:
        self._market_data = (
            market_data or AngelOneMarketDataService()
        )

        self._scrip_master = (
            scrip_master or AngelOneScripMaster()
        )

        if scrip_master is None:
            self._scrip_master.load_cached()

        self._repository = (
            repository or MarketSnapshotRepository()
        )

        self._resolver = (
            resolver
            or SensexATMResolver(
                scrip_master=self._scrip_master,
            )
        )

    def login(self):
        """Authenticate the underlying Angel One service."""
        return self._market_data.login()

    @property
    def authenticated(self) -> bool:
        """Return whether the market-data service is authenticated."""
        return self._market_data.authenticated

    def capture(
        self,
        *,
        expiry: str,
        below_atm: int = 5,
        above_atm: int = 5,
        strike_step: float = 100.0,
        snapshot_time: datetime | None = None,
    ) -> SensexOptionChainCaptureResult:
        """
        Capture one near-ATM SENSEX option chain.

        The returned result contains the exact tuple of snapshots
        captured in this operation. Consumers should use
        result.to_chain_snapshot() rather than reconstructing the
        chain from repository list ordering.
        """
        if below_atm < 0:
            raise ValueError("below_atm must be >= 0.")

        if above_atm < 0:
            raise ValueError("above_atm must be >= 0.")

        if strike_step <= 0:
            raise ValueError("strike_step must be > 0.")

        if not self.authenticated:
            raise RuntimeError(
                "Angel One session is not authenticated. "
                "Call login() first."
            )


        captured_at = snapshot_time or datetime.now(timezone.utc)

        if (
            not isinstance(captured_at, datetime)
            or captured_at.tzinfo is None
            or captured_at.utcoffset() is None
        ):
            raise ValueError(
                "snapshot_time must be a timezone-aware datetime."
            )

        spot = self._capture_spot(snapshot_time=captured_at)


        window, contracts_df = self._resolver.resolve(
            spot,
            expiry=expiry,
            below_atm=below_atm,
            above_atm=above_atm,
        )

        contracts = tuple(
            IndexContract(
                token=str(row['token']),
                symbol=str(row['symbol']),
                name=str(row['name']),
                exchange_segment=str(row['exch_seg']),
                expiry=str(row['expiry']),
                strike=float(row['strike']),
                option_type=str(row['option_type']),
                lot_size=int(row['lot_size']),
                tick_size=float(row['tick_size']),
            )
            for _, row in contracts_df.iterrows()
        )

        if not contracts:
            raise RuntimeError(
                "No SENSEX option contracts were resolved "
                f"for expiry {expiry}."
            )

        snapshots = self._capture_option_snapshots(
            contracts=contracts,
            captured_at=captured_at,
        )

        if not snapshots:
            raise RuntimeError(
                "No SENSEX option snapshots were captured."
            )

        self._repository.save_many(snapshots)

        strike_count = len(
            {
                snapshot.strike
                for snapshot in snapshots
                if snapshot.strike is not None
            }
        )

        return SensexOptionChainCaptureResult(
            captured_at=captured_at,
            expiry=expiry,
            spot=float(spot.spot),
            atm_strike=float(window.atm_strike),
            strike_step=float(strike_step),
            below_atm=below_atm,
            above_atm=above_atm,
            strike_count=strike_count,
            contract_count=len(contracts),
            snapshot_count=len(snapshots),
            snapshots=tuple(snapshots),
            contracts=contracts,
        )


    def _capture_spot(
        self,
        *,
        snapshot_time: datetime,
    ) -> SensexSpotSnapshot:
        """Fetch and validate the current SENSEX spot from BSE."""
        response = self._market_data.market_data(
            "LTP",
            {
                self.SPOT_EXCHANGE: [
                    self.SPOT_TOKEN,
                ]
            },
        )

        try:
            return SensexSpotSnapshot.from_market_data(
                response=response,
                snapshot_time=snapshot_time,
                exchange=self.SPOT_EXCHANGE,
                trading_symbol=self.SPOT_SYMBOL,
                symbol_token=self.SPOT_TOKEN,
            )
        except ValueError as exc:
            raise RuntimeError(
                f"Invalid SENSEX spot market data: {exc}"
            ) from exc


    def _capture_option_snapshots(
        self,
        *,
        contracts: tuple[IndexContract, ...],
        captured_at: datetime,
    ) -> list[MarketSnapshot]:
        """Fetch and normalize option quotes for all contracts."""
        snapshots: list[MarketSnapshot] = []

        exchange_tokens = {
            self.OPTION_EXCHANGE: [
                contract.token
                for contract in contracts
            ]
        }

        response = self._market_data.market_data(
            "LTP",
            exchange_tokens,
        )

        fetched = response.get("fetched", [])

        by_token = {
            str(item.get("symbolToken")): item
            for item in fetched
            if item.get("symbolToken") is not None
        }

        for contract in contracts:
            item = by_token.get(str(contract.token))

            if item is None:
                continue

            normalized_item = dict(item)

            normalized_item["tradingsymbol"] = (
                item.get("tradingsymbol")
                or item.get("tradingSymbol")
            )
            normalized_item["symboltoken"] = (
                item.get("symboltoken")
                or item.get("symbolToken")
            )

            snapshot = MarketSnapshot.from_ltp_response(
                response=normalized_item,
                snapshot_time=captured_at,
                exchange=self.OPTION_EXCHANGE,
                instrument_type=self.OPTION_INSTRUMENT_TYPE,
                underlying=contract.name,
                expiry=contract.expiry,
                strike=contract.strike,
                option_type=contract.option_type,
                lot_size=contract.lot_size,
                tick_size=contract.tick_size,
            )

            snapshots.append(snapshot)

        return snapshots

    def latest(self) -> MarketSnapshot | None:
        """Return the repository's latest individual snapshot."""
        return self._repository.latest()

    def list_snapshots(self) -> list[MarketSnapshot]:
        """Return persisted individual option snapshots."""
        return self._repository.list_snapshots()

    def count(self) -> int:
        """Return the number of persisted individual snapshots."""
        return self._repository.count()
