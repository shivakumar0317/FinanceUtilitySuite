
from datetime import datetime, timedelta, timezone

import pytest

from core.services.options.market_snapshot import MarketSnapshot
from core.services.options.sensex_option_chain_comparison import (
    SensexOptionChainComparator,
)
from core.services.options.sensex_option_chain_snapshot import (
    SensexOptionChainSnapshot,
)


@pytest.fixture
def chain_pair():
    earlier_time = datetime(
        2026, 10, 29, 10, 0, tzinfo=timezone.utc
    )
    later_time = earlier_time + timedelta(minutes=5)

    def make_option(
        *,
        captured_at,
        strike,
        option_type,
        ltp,
        token,
    ):
        return MarketSnapshot(
            snapshot_time=captured_at,
            exchange="BFO",
            trading_symbol=f"SENSEX29OCT26{strike}{option_type}",
            symbol_token=token,
            instrument_type="OPTIDX",
            underlying="SENSEX",
            expiry="2026-10-29",
            strike=float(strike),
            option_type=option_type,
            ltp=ltp,
            data_source="test",
        )

    earlier_options = (
        make_option(
            captured_at=earlier_time,
            strike=74300,
            option_type="CE",
            ltp=120.0,
            token="1",
        ),
        make_option(
            captured_at=earlier_time,
            strike=74300,
            option_type="PE",
            ltp=110.0,
            token="2",
        ),
        make_option(
            captured_at=earlier_time,
            strike=74400,
            option_type="CE",
            ltp=80.0,
            token="3",
        ),
        make_option(
            captured_at=earlier_time,
            strike=74400,
            option_type="PE",
            ltp=160.0,
            token="4",
        ),
    )

    later_options = (
        make_option(
            captured_at=later_time,
            strike=74300,
            option_type="CE",
            ltp=135.0,
            token="1",
        ),
        make_option(
            captured_at=later_time,
            strike=74300,
            option_type="PE",
            ltp=100.0,
            token="2",
        ),
        make_option(
            captured_at=later_time,
            strike=74400,
            option_type="CE",
            ltp=90.0,
            token="3",
        ),
        make_option(
            captured_at=later_time,
            strike=74400,
            option_type="PE",
            ltp=150.0,
            token="4",
        ),
    )

    def make_chain(captured_at, options, spot):
        return SensexOptionChainSnapshot.from_capture_result(
            captured_at=captured_at,
            expiry="2026-10-29",
            spot=spot,
            atm_strike=74300.0,
            strike_step=100.0,
            below_atm=0,
            above_atm=1,
            snapshots=options,
        )

    return (
        make_chain(earlier_time, earlier_options, 74312.0),
        make_chain(later_time, later_options, 74365.0),
    )


def test_compare_spot_atm_and_option_prices(chain_pair):
    earlier, later = chain_pair

    result = SensexOptionChainComparator.compare(earlier, later)

    assert result.spot_change == pytest.approx(53.0)
    assert result.atm_change == 0.0
    assert result.elapsed_seconds == pytest.approx(300.0)

    assert result.atm_ce_ltp_before == 120.0
    assert result.atm_ce_ltp_after == 135.0
    assert result.atm_ce_ltp_change == 15.0

    assert result.atm_pe_ltp_before == 110.0
    assert result.atm_pe_ltp_after == 100.0
    assert result.atm_pe_ltp_change == -10.0

    assert result.atm_straddle_before == 230.0
    assert result.atm_straddle_after == 235.0
    assert result.atm_straddle_change == 5.0


def test_compare_common_strikes_and_optional_metrics(chain_pair):
    earlier, later = chain_pair

    result = SensexOptionChainComparator.compare(earlier, later)

    assert result.common_strikes == (74300.0, 74400.0)
    assert len(result.strike_changes) == 2

    atm = result.strike_changes[0]
    assert atm.ce_ltp_change == 15.0
    assert atm.pe_ltp_change == -10.0

    # MarketSnapshot does not currently define OI or volume.
    assert atm.ce_oi_before is None
    assert atm.ce_oi_after is None
    assert atm.ce_volume_before is None
    assert atm.pe_volume_after is None


def test_comparison_to_dict_is_serializable(chain_pair):
    earlier, later = chain_pair

    payload = SensexOptionChainComparator.compare(
        earlier, later
    ).to_dict()

    assert payload["earlier_capture_id"] == earlier.capture_id
    assert payload["later_capture_id"] == later.capture_id
    assert payload["spot_change"] == pytest.approx(53.0)
    assert len(payload["strike_changes"]) == 2


def test_rejects_different_expiries(chain_pair):
    earlier, later = chain_pair

    different_expiry = SensexOptionChainSnapshot.from_capture_result(
        captured_at=later.captured_at,
        expiry="2026-11-05",
        spot=later.spot,
        atm_strike=later.atm_strike,
        strike_step=later.strike_step,
        below_atm=later.below_atm,
        above_atm=later.above_atm,
        snapshots=later.snapshots,
    )

    with pytest.raises(ValueError, match="different expiries"):
        SensexOptionChainComparator.compare(
            earlier, different_expiry
        )


def test_rejects_non_chronological_snapshots(chain_pair):
    earlier, later = chain_pair

    with pytest.raises(
        ValueError, match="Later snapshot must be captured after"
    ):
        SensexOptionChainComparator.compare(later, earlier)


def test_rejects_different_strike_steps(chain_pair):
    earlier, later = chain_pair

    different_step = SensexOptionChainSnapshot.from_capture_result(
        captured_at=later.captured_at,
        expiry=later.expiry,
        spot=later.spot,
        atm_strike=later.atm_strike,
        strike_step=50.0,
        below_atm=later.below_atm,
        above_atm=later.above_atm,
        snapshots=later.snapshots,
    )

    with pytest.raises(ValueError, match="different strike steps"):
        SensexOptionChainComparator.compare(
            earlier, different_step
        )
