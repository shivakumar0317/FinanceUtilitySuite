from __future__ import annotations

import pandas as pd

from core.services.single_stock_exposure_service import SingleStockExposureService


def test_real_index_reference_drives_member_limits():
    dataframe = pd.DataFrame(
        [
            {
                "AccountId": "CLIENT001",
                "Symbol": "RELIANCE",
                "BUY VALUE": 10_000_000,
            },
            {
                "AccountId": "CLIENT002",
                "Symbol": "ABB",
                "BUY VALUE": 10_000_000,
            },
            {
                "AccountId": "CLIENT003",
                "Symbol": "ZEEL",
                "BUY VALUE": 10_000_000,
            },
        ]
    )

    result = SingleStockExposureService.calculate(dataframe)

    reliance = result.loc[result["Symbol"].eq("RELIANCE")].iloc[0]
    abb = result.loc[result["Symbol"].eq("ABB")].iloc[0]
    zeel = result.loc[result["Symbol"].eq("ZEEL")].iloc[0]

    assert bool(reliance["Is NIFTY 50"]) is True
    assert bool(reliance["Is NIFTY NEXT 100"]) is False

    assert bool(abb["Is NIFTY 50"]) is False
    assert bool(abb["Is NIFTY NEXT 100"]) is True

    assert bool(zeel["Is NIFTY 50"]) is False
    assert bool(zeel["Is NIFTY NEXT 100"]) is False
    assert zeel["Member Limit"] == 84_000_000.0