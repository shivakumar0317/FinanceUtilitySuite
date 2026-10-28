
from datetime import datetime, timezone

import pandas as pd
import pytest

from core.services.options.sensex_atm_resolver import (
    SensexATMResolver,
    SensexStrikeWindow,
)
from core.services.options.sensex_spot_snapshot import SensexSpotSnapshot


class FakeScripMaster:
    def __init__(self, contracts: pd.DataFrame | None = None) -> None:
        self.contracts = (
            contracts.copy()
            if contracts is not None
            else make_contracts((74200.0, 74300.0, 74400.0))
        )

    def index_options(
        self,
        *,
        index_name: str,
        exchange_segment: str,
        expiry: str,
    ) -> pd.DataFrame:
        assert index_name == "SENSEX"
        assert exchange_segment == "BFO"
        assert expiry == "2026-10-29"
        return self.contracts.copy()


def make_contracts(strikes: tuple[float, ...]) -> pd.DataFrame:
    rows = []
    for strike in strikes:
        for option_type in ("CE", "PE"):
            rows.append(
                {
                    "strike": float(strike),
                    "option_type": option_type,
                    "token": f"{int(strike)}{option_type}",
                    "symbol": f"SENSEX{int(strike)}{option_type}",
                }
            )
    return pd.DataFrame(rows)


def make_snapshot(spot: float = 74320.0) -> SensexSpotSnapshot:
    return SensexSpotSnapshot(
        snapshot_time=datetime(
    2026, 10, 26, 10, 0, 0, tzinfo=timezone.utc
),
        exchange="BSE",
        trading_symbol="BSX",
        symbol_token="1",
        spot=spot,
    )


def make_window(
    strikes: tuple[float, ...] = (74200.0, 74300.0, 74400.0),
) -> SensexStrikeWindow:
    return SensexStrikeWindow(
        spot=74320.0,
        atm_strike=74300.0,
        strike_step=100.0,
        strikes=strikes,
        expiry="2026-10-29",
        below_atm=1,
        above_atm=1,
    )


@pytest.mark.parametrize("step", [0, -1, float("nan"), float("inf"), -float("inf")])
def test_constructor_rejects_invalid_strike_step(step):
    with pytest.raises(ValueError, match="strike_step"):
        SensexATMResolver(FakeScripMaster(), strike_step=step)


@pytest.mark.parametrize("spot", [0, -1, float("nan"), float("inf"), -float("inf")])
def test_calculate_atm_rejects_invalid_spot(spot):
    resolver = SensexATMResolver(FakeScripMaster())

    with pytest.raises(ValueError, match="SENSEX spot"):
        resolver.calculate_atm(spot)


@pytest.mark.parametrize(
    ("spot", "expected"),
    [
        (74300, 74300.0),
        (74320, 74300.0),
        (74380, 74400.0),
        (74350, 74400.0),
    ],
)
def test_calculate_atm_rounds_to_nearest_strike(spot, expected):
    resolver = SensexATMResolver(FakeScripMaster())
    assert resolver.calculate_atm(spot) == expected


def test_build_strike_window_has_expected_strikes():
    resolver = SensexATMResolver(FakeScripMaster())

    window = resolver.build_strike_window(
        make_snapshot(74320),
        expiry="2026-10-29",
        below_atm=1,
        above_atm=2,
    )

    assert window.atm_strike == 74300.0
    assert window.strikes == (
        74200.0,
        74300.0,
        74400.0,
        74500.0,
    )
    assert window.strike_count == 4


def test_resolve_returns_one_ce_and_one_pe_per_strike():
    resolver = SensexATMResolver(FakeScripMaster())

    result = resolver.resolve_option_contracts(make_window())

    assert len(result) == 6
    assert not result.duplicated(["strike", "option_type"]).any()

    for strike in make_window().strikes:
        types = result.loc[
            result["strike"] == strike, "option_type"
        ].tolist()
        assert sorted(types) == ["CE", "PE"]


def test_resolve_rejects_missing_option_contract():
    contracts = make_contracts((74200.0, 74300.0, 74400.0))
    contracts = contracts[
        ~(
            (contracts["strike"] == 74300.0)
            & (contracts["option_type"] == "PE")
        )
    ]

    resolver = SensexATMResolver(FakeScripMaster(contracts))

    with pytest.raises(ValueError, match="Incomplete or duplicate"):
        resolver.resolve_option_contracts(make_window())


def test_resolve_rejects_duplicate_even_when_total_count_matches():
    contracts = make_contracts((74200.0, 74300.0, 74400.0))

    duplicate_ce = contracts[
        (contracts["strike"] == 74200.0)
        & (contracts["option_type"] == "CE")
    ]
    contracts = pd.concat(
        [
            contracts[
                ~(
                    (contracts["strike"] == 74400.0)
                    & (contracts["option_type"] == "PE")
                )
            ],
            duplicate_ce,
        ],
        ignore_index=True,
    )

    assert len(contracts) == 6

    resolver = SensexATMResolver(FakeScripMaster(contracts))

    with pytest.raises(ValueError, match="Incomplete or duplicate"):
        resolver.resolve_option_contracts(make_window())