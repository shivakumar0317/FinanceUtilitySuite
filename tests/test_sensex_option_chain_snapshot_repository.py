
from datetime import datetime, timezone

import pandas as pd
import pytest

from core.services.options.market_snapshot import MarketSnapshot
from core.services.options.sensex_option_chain_snapshot import (
    SensexOptionChainSnapshot,
)
from core.services.options.sensex_option_chain_snapshot_repository import (
    SensexOptionChainSnapshotRepository,
)


@pytest.fixture
def chain_snapshot():
    captured_at = datetime(
        2026, 10, 29, 10, 0, tzinfo=timezone.utc
    )

    ce = MarketSnapshot(
        snapshot_time=captured_at,
        exchange="BFO",
        trading_symbol="SENSEX29OCT2674300CE",
        symbol_token="12345",
        instrument_type="OPTIDX",
        underlying="SENSEX",
        expiry="2026-10-29",
        strike=74300.0,
        option_type="CE",
        ltp=125.5,
        data_source="test",
    )

    pe = MarketSnapshot(
        snapshot_time=captured_at,
        exchange="BFO",
        trading_symbol="SENSEX29OCT2674300PE",
        symbol_token="12346",
        instrument_type="OPTIDX",
        underlying="SENSEX",
        expiry="2026-10-29",
        strike=74300.0,
        option_type="PE",
        ltp=118.0,
        data_source="test",
    )

    return SensexOptionChainSnapshot.from_capture_result(
        captured_at=captured_at,
        expiry="2026-10-29",
        spot=74312.0,
        atm_strike=74300.0,
        strike_step=100.0,
        below_atm=1,
        above_atm=1,
        snapshots=(ce, pe),
    )


def test_save_and_load_round_trip(tmp_path, chain_snapshot):
    repository = SensexOptionChainSnapshotRepository(tmp_path)

    path = repository.save(chain_snapshot)
    loaded = repository.load(chain_snapshot.capture_id)

    assert path.exists()
    assert path.suffix == ".parquet"
    assert loaded.capture_id == chain_snapshot.capture_id
    assert loaded.captured_at == chain_snapshot.captured_at
    assert loaded.expiry == chain_snapshot.expiry
    assert loaded.spot == chain_snapshot.spot
    assert loaded.atm_strike == chain_snapshot.atm_strike
    assert len(loaded.snapshots) == len(chain_snapshot.snapshots)


def test_load_missing_capture_raises(tmp_path):
    repository = SensexOptionChainSnapshotRepository(tmp_path)

    with pytest.raises(FileNotFoundError, match="Chain snapshot not found"):
        repository.load("missing-capture")


def test_list_latest_and_count(tmp_path, chain_snapshot):
    repository = SensexOptionChainSnapshotRepository(tmp_path)

    repository.save(chain_snapshot)

    snapshots = repository.list_snapshots()

    assert len(snapshots) == 1
    assert snapshots[0].capture_id == chain_snapshot.capture_id
    assert repository.latest().capture_id == chain_snapshot.capture_id
    assert repository.count() == 1


def test_delete_existing_and_missing_capture(
    tmp_path, chain_snapshot
):
    repository = SensexOptionChainSnapshotRepository(tmp_path)

    repository.save(chain_snapshot)

    assert repository.delete(chain_snapshot.capture_id) is True
    assert repository.count() == 0
    assert repository.delete(chain_snapshot.capture_id) is False


def test_latest_returns_none_when_empty(tmp_path):
    repository = SensexOptionChainSnapshotRepository(tmp_path)

    assert repository.latest() is None
    assert repository.list_snapshots() == []
    assert repository.count() == 0


def test_list_skips_malformed_parquet_snapshot(
    tmp_path, chain_snapshot
):
    repository = SensexOptionChainSnapshotRepository(tmp_path)

    repository.save(chain_snapshot)

    malformed_path = (
        tmp_path / "2026-10-29" / "malformed.parquet"
    )
    pd.DataFrame({"unexpected_column": [1]}).to_parquet(
        malformed_path, index=False
    )

    snapshots = repository.list_snapshots()

    assert len(snapshots) == 1
    assert snapshots[0].capture_id == chain_snapshot.capture_id
