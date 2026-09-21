from __future__ import annotations

import pandas as pd

from core.config.single_stock_exposure import SingleStockExposureConfig
from core.services.single_stock_exposure_service import SingleStockExposureService


def test_current_member_limits_are_calculated_from_42_crore() -> None:
    data = pd.DataFrame(
        {
            "AccountId": ["C1", "C2", "C3"],
            "Symbol": ["NIFTY50STK", "NEXTSTK", "OTHERSTK"],
            "BUY VALUE": [1_000_000, 1_000_000, 1_000_000],
            "Market Cap Category": ["Large Cap", "Mid Cap", "Small Cap"],
        }
    )

    result = SingleStockExposureService.calculate(
        data,
        nifty_50_symbols={"NIFTY50STK"},
        nifty_next_100_symbols={"NEXTSTK"},
    )

    limits = result.set_index("Symbol")["Member Limit"]
    assert limits["NIFTY50STK"] == 168_000_000
    assert limits["NEXTSTK"] == 126_000_000
    assert limits["OTHERSTK"] == 84_000_000


def test_client_priority_nifty50_and_fno_use_150_lakh_limit() -> None:
    data = pd.DataFrame(
        {
            "AccountId": ["C1", "C2", "C3", "C4"],
            "Symbol": ["N50", "FNO", "MID", "SMALL"],
            "BUY VALUE": [16_000_000, 16_000_000, 5_000_001, 2_500_001],
            "Market Cap Category": ["Large Cap", "Large Cap", "Mid Cap", "Small Cap"],
            "F&O": ["No", "Yes", "No", "No"],
        }
    )

    result = SingleStockExposureService.calculate(data, nifty_50_symbols={"N50"})
    by_symbol = result.set_index("Symbol")

    assert by_symbol.loc["N50", "Client Limit"] == 15_000_000
    assert by_symbol.loc["FNO", "Client Limit"] == 15_000_000
    assert by_symbol.loc["MID", "Client Limit"] == 5_000_000
    assert by_symbol.loc["SMALL", "Client Limit"] == 2_500_000

    assert by_symbol.loc["N50", "Client Status"] == "Breach"
    assert by_symbol.loc["FNO", "Client Status"] == "Breach"
    assert by_symbol.loc["MID", "Client Status"] == "Breach"
    assert by_symbol.loc["SMALL", "Client Status"] == "Breach"


def test_config_changes_flow_through_without_code_changes() -> None:
    config = SingleStockExposureConfig(
        client_level_exposure_limit=20_000_000,
        large_mid_cap_limit=6_000_000,
        small_cap_limit=3_000_000,
        mtf_approved_for_member=500_000_000,
    )

    data = pd.DataFrame(
        {
            "AccountId": ["C1"],
            "Symbol": ["ABC"],
            "BUY VALUE": [5_500_000],
            "Market Cap Category": ["Large Cap"],
        }
    )

    result = SingleStockExposureService.calculate(data, config=config)
    row = result.iloc[0]

    assert row["Client Limit"] == 6_000_000
    assert row["Member Limit"] == 100_000_000
    assert row["Client Status"] == "Within Limit"

def test_unknown_classification_is_unclassified_not_breach():
    """Unknown stock classification must not become a zero-limit breach."""
    import pandas as pd

    from core.services.single_stock_exposure_service import (
        SingleStockExposureService,
    )

    dataframe = pd.DataFrame(
        [
            {
                "AccountId": "UNKNOWN001",
                "Symbol": "UNKNOWN",
                "BUY VALUE": 10_000_000,
                "MarKet Cap Category": "",
                "Is NIFTY 50": False,
                "Is NIFTY NEXT 100": False,
                "Is F&O": False,
            }
        ]
    )

    service = SingleStockExposureService()
    result = service.calculate(dataframe)

    row = result.iloc[0]

    assert pd.isna(row["Client Limit"])
    assert pd.isna(row["Client Utilization %"])
    assert row["Client Status"] == "Unclassified"
    assert row["Member Status"] == "Within Limit"
    assert row["Overall Status"] == "Unclassified"

def test_member_breach_overrides_unclassified_client():
    """A member-level breach must override an unclassified client status."""
    import pandas as pd

    from core.config.single_stock_exposure import SingleStockExposureConfig
    from core.services.single_stock_exposure_service import (
        SingleStockExposureService,
    )

    config = SingleStockExposureConfig(
        mtf_approved_for_member=10_000_000,
    )

    dataframe = pd.DataFrame(
        [
            {
                "AccountId": "UNKNOWN001",
                "Symbol": "UNKNOWN",
                "BUY VALUE": 6_000_000,
                "MarKet Cap Category": "",
                "Is NIFTY 50": False,
                "Is NIFTY NEXT 100": False,
                "Is F&O": False,
            },
            {
                "AccountId": "UNKNOWN002",
                "Symbol": "UNKNOWN",
                "BUY VALUE": 6_000_000,
                "MarKet Cap Category": "",
                "Is NIFTY 50": False,
                "Is NIFTY NEXT 100": False,
                "Is F&O": False,
            },
        ]
    )

    service = SingleStockExposureService()
    result = service.calculate(dataframe, config=config)

    row = result.iloc[0]

    assert pd.isna(row["Client Limit"])
    assert row["Client Status"] == "Unclassified"
    assert row["Member Exposure"] == 12_000_000
    assert row["Member Limit"] == 2_000_000
    assert row["Member Status"] == "Breach"
    assert row["Overall Status"] == "Breach"    