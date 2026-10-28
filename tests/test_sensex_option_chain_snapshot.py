
from datetime import datetime, timezone

import pytest

from core.services.options.sensex_option_chain_snapshot import (
    SensexOptionChainSnapshot,
)


def test_chain_snapshot_rejects_timezone_naive_timestamp():
    with pytest.raises(
        ValueError,
        match="captured_at must be timezone-aware",
    ):
        SensexOptionChainSnapshot(
            captured_at=datetime(2026, 10, 26, 10, 0),
            expiry="2026-10-29",
            spot=74321.5,
            atm_strike=74300.0,
            strike_step=100.0,
            below_atm=1,
            above_atm=1,
            snapshots=(),
        )


def test_chain_snapshot_accepts_timezone_aware_timestamp():
    captured_at = datetime(
        2026, 10, 26, 10, 0, tzinfo=timezone.utc
    )

    snapshot = SensexOptionChainSnapshot(
        captured_at=captured_at,
        expiry="2026-10-29",
        spot=74321.5,
        atm_strike=74300.0,
        strike_step=100.0,
        below_atm=1,
        above_atm=1,
        snapshots=(),
    )

    assert snapshot.captured_at == captured_at
