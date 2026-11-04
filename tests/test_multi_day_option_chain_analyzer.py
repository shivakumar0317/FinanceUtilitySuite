import pandas as pd
import pytest

from core.services.options.multi_day_option_chain_analyzer import (
    MultiDayOptionChainAnalyzer,
)


@pytest.fixture
def analyzer():
    return MultiDayOptionChainAnalyzer()


def make_history(presence, oi_values):
    """Create a small contract history for trend testing."""

    return pd.DataFrame(
        {
            "expiry_date": ["2026-10-08"] * len(presence),
            "strike": [74000.0] * len(presence),
            "option_type": ["CE"] * len(presence),
            "trade_date": [
                f"2026-09-{24 + index}"
                for index in range(len(presence))
            ],
            "session_index": list(range(len(presence))),
            "snapshot_present": presence,
            "open_interest": oi_values,
            "volume": [
                1000.0 if present else float("nan")
                for present in presence
            ],
            "premium": [
                100.0 if present else float("nan")
                for present in presence
            ],
        }
    )


def test_missing_contract_does_not_create_oi_change():
    history = make_history(
        presence=[True, False, True],
        oi_values=[100.0, float("nan"), 180.0],
    )

    result = (
        MultiDayOptionChainAnalyzer
        ._calculate_contract_trends(history)
    )

    assert pd.isna(result.loc[1, "oi_change"])
    assert pd.isna(result.loc[2, "oi_change"])

    assert result.loc[1, "oi_direction"] == "NO_DATA"
    assert result.loc[2, "oi_direction"] == "NO_DATA"


def test_oi_change_calculated_after_consecutive_presence():
    history = make_history(
        presence=[False, True, True],
        oi_values=[float("nan"), 100.0, 150.0],
    )

    result = (
        MultiDayOptionChainAnalyzer
        ._calculate_contract_trends(history)
    )

    assert pd.isna(result.loc[1, "oi_change"])
    assert result.loc[2, "oi_change"] == 50.0
    assert result.loc[2, "oi_direction"] == "BUILDUP"


def test_zero_oi_is_valid_but_percentage_change_is_na():
    history = make_history(
        presence=[True, True],
        oi_values=[0.0, 100.0],
    )

    result = (
        MultiDayOptionChainAnalyzer
        ._calculate_contract_trends(history)
    )

    assert result.loc[0, "open_interest"] == 0.0
    assert result.loc[1, "oi_change"] == 100.0
    assert pd.isna(result.loc[1, "oi_change_pct"])


def test_buildup_streak_resets_after_missing_contract():
    history = make_history(
        presence=[
            True,
            True,
            True,
            False,
            True,
            True,
            True,
        ],
        oi_values=[
            100.0,
            120.0,
            140.0,
            float("nan"),
            160.0,
            150.0,
            140.0,
        ],
    )

    result = (
        MultiDayOptionChainAnalyzer
        ._calculate_contract_trends(history)
    )

    assert result["oi_streak"].tolist() == [
        0,
        1,
        2,
        0,
        0,
        1,
        2,
    ]


def test_cumulative_oi_change_resets_after_missing_session():
    history = make_history(
        presence=[True, True, False, True, True],
        oi_values=[
            100.0,
            120.0,
            float("nan"),
            200.0,
            250.0,
        ],
    )

    result = (
        MultiDayOptionChainAnalyzer
        ._calculate_contract_trends(history)
    )

    assert result.loc[1, "cumulative_oi_change"] == 20.0
    assert pd.isna(result.loc[2, "cumulative_oi_change"])
    assert result.loc[3, "cumulative_oi_change"] == 0.0
    assert result.loc[4, "cumulative_oi_change"] == 50.0
    assert result["oi_segment"].iloc[0] == 1
    assert result["oi_segment"].iloc[1] == 1
    assert pd.isna(result["oi_segment"].iloc[2])
    assert result["oi_segment"].iloc[3] == 2
    assert result["oi_segment"].iloc[4] == 2


def test_zero_oi_change_resets_streak():
    history = make_history(
        presence=[True, True, True, True],
        oi_values=[100.0, 120.0, 120.0, 140.0],
    )

    result = (
        MultiDayOptionChainAnalyzer
        ._calculate_contract_trends(history)
    )

    assert result["oi_streak"].tolist() == [0, 1, 0, 1]


def test_latest_session_selection():
    class FakeRepository:
        symbol = "SENSEX"

        def list_trading_dates(self):
            return [
                "2026-09-21",
                "2026-09-22",
                "2026-09-23",
                "2026-09-24",
                "2026-09-25",
            ]

    analyzer = MultiDayOptionChainAnalyzer(
        repository=FakeRepository()
    )

    assert analyzer._resolve_latest_dates(3) == [
        "2026-09-23",
        "2026-09-24",
        "2026-09-25",
    ]


def test_custom_date_range_is_inclusive():
    class FakeRepository:
        symbol = "SENSEX"

        def list_trading_dates(self):
            return [
                "2026-09-21",
                "2026-09-22",
                "2026-09-23",
                "2026-09-24",
                "2026-09-25",
            ]

    analyzer = MultiDayOptionChainAnalyzer(
        repository=FakeRepository()
    )

    assert analyzer._resolve_date_range(
        "2026-09-22",
        "2026-09-24",
    ) == [
        "2026-09-22",
        "2026-09-23",
        "2026-09-24",
    ]


def test_invalid_date_range_is_rejected():
    class FakeRepository:
        symbol = "SENSEX"

        def list_trading_dates(self):
            return ["2026-09-21", "2026-09-22"]

    analyzer = MultiDayOptionChainAnalyzer(
        repository=FakeRepository()
    )

    with pytest.raises(ValueError):
        analyzer._resolve_date_range(
            "2026-09-22",
            "2026-09-21",
        )


def test_invalid_session_count_is_rejected():
    class FakeRepository:
        symbol = "SENSEX"

        def list_trading_dates(self):
            return ["2026-09-21"]

    analyzer = MultiDayOptionChainAnalyzer(
        repository=FakeRepository()
    )

    with pytest.raises(ValueError):
        analyzer._resolve_latest_dates(0)