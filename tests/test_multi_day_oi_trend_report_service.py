
import pandas as pd
import pytest

from core.services.options.multi_day_oi_trend_report_service import (
    MultiDayOITrendReportService,
)


@pytest.fixture
def history():
    rows = [
        {
            "expiry_date": "2026-10-08",
            "strike": 72000.0,
            "option_type": "PE",
            "trade_date": "2026-10-01",
            "open_interest": 100.0,
            "volume": 500.0,
            "premium": 300.0,
            "snapshot_present": True,
            "previous_session_present": True,
            "oi_change": 20.0,
            "oi_change_pct": 25.0,
            "oi_direction": "BUILDUP",
            "oi_streak": 1,
            "oi_segment": 1,
            "cumulative_oi_change": 20.0,
        },
        {
            "expiry_date": "2026-10-08",
            "strike": 72000.0,
            "option_type": "PE",
            "trade_date": "2026-10-05",
            "open_interest": 150.0,
            "volume": 800.0,
            "premium": 320.0,
            "snapshot_present": True,
            "previous_session_present": True,
            "oi_change": 50.0,
            "oi_change_pct": 50.0,
            "oi_direction": "BUILDUP",
            "oi_streak": 2,
            "oi_segment": 1,
            "cumulative_oi_change": 70.0,
        },
        {
            "expiry_date": "2026-10-08",
            "strike": 72500.0,
            "option_type": "CE",
            "trade_date": "2026-10-05",
            "open_interest": 30.0,
            "volume": 200.0,
            "premium": 250.0,
            "snapshot_present": True,
            "previous_session_present": True,
            "oi_change": -20.0,
            "oi_change_pct": -40.0,
            "oi_direction": "UNWINDING",
            "oi_streak": 1,
            "oi_segment": 1,
            "cumulative_oi_change": -20.0,
        },
        {
            "expiry_date": "2026-10-08",
            "strike": 73000.0,
            "option_type": "PE",
            "trade_date": "2026-10-05",
            "open_interest": 5.0,
            "volume": 10.0,
            "premium": 180.0,
            "snapshot_present": True,
            "previous_session_present": False,
            "oi_change": float("nan"),
            "oi_change_pct": float("nan"),
            "oi_direction": "NO_DATA",
            "oi_streak": 0,
            "oi_segment": 1,
            "cumulative_oi_change": 0.0,
        },
        {
            "expiry_date": "2026-10-08",
            "strike": 73500.0,
            "option_type": "CE",
            "trade_date": "2026-10-05",
            "open_interest": float("nan"),
            "volume": float("nan"),
            "premium": float("nan"),
            "snapshot_present": False,
            "previous_session_present": False,
            "oi_change": float("nan"),
            "oi_change_pct": float("nan"),
            "oi_direction": "NO_DATA",
            "oi_streak": 0,
            "oi_segment": pd.NA,
            "cumulative_oi_change": pd.NA,
        },
        {
            "expiry_date": "2026-11-26",
            "strike": 72000.0,
            "option_type": "PE",
            "trade_date": "2026-10-05",
            "open_interest": 200.0,
            "volume": 900.0,
            "premium": 400.0,
            "snapshot_present": True,
            "previous_session_present": True,
            "oi_change": 60.0,
            "oi_change_pct": 42.86,
            "oi_direction": "BUILDUP",
            "oi_streak": 1,
            "oi_segment": 1,
            "cumulative_oi_change": 60.0,
        },
    ]

    return pd.DataFrame(rows)


@pytest.fixture
def service():
    return MultiDayOITrendReportService()


def test_build_contract_report_defaults_to_latest_date(
    service,
    history,
):
    report = service.build_contract_report(history)

    assert set(report["trade_date"]) == {"2026-10-05"}
    assert len(report) == 5
    assert set(report["expiry_date"]) == {
        "2026-10-08",
        "2026-11-26",
    }

def test_build_contract_report_filters_expiry(
    service,
    history,
):
    report = service.build_contract_report(
        history,
        trade_date="2026-10-05",
        expiry_date="2026-10-08",
    )

    assert len(report) == 4
    assert set(report["expiry_date"]) == {"2026-10-08"}


def test_build_contract_report_preserves_missing_values(
    service,
    history,
):
    report = service.build_contract_report(
        history,
        trade_date="2026-10-05",
        expiry_date="2026-10-08",
    )

    missing = report[
        report["strike"] == 73500.0
    ].iloc[0]

    assert missing["data_status"] == "MISSING"
    assert pd.isna(missing["open_interest"])
    assert pd.isna(missing["oi_change"])


def test_build_contract_report_returns_empty_for_unknown_date(
    service,
    history,
):
    report = service.build_contract_report(
        history,
        trade_date="2026-10-06",
    )

    assert report.empty


def test_direction_summary_counts_all_directions(
    service,
    history,
):
    report = service.build_contract_report(
        history,
        trade_date="2026-10-05",
        expiry_date="2026-10-08",
    )

    summary = service.build_direction_summary(report)
    counts = summary.set_index("oi_direction")[
        "contract_count"
    ].to_dict()

    assert counts == {
        "BUILDUP": 1,
        "UNWINDING": 1,
        "NO_CHANGE": 0,
        "NO_DATA": 2,
    }


def test_no_data_summary_does_not_invent_oi_change(
    service,
    history,
):
    report = service.build_contract_report(
        history,
        trade_date="2026-10-05",
        expiry_date="2026-10-08",
    )

    summary = service.build_direction_summary(report)
    no_data = summary[
        summary["oi_direction"] == "NO_DATA"
    ].iloc[0]

    assert no_data["contract_count"] == 2
    assert no_data["present_contracts"] == 1
    assert no_data["total_open_interest"] == 5.0
    assert pd.isna(no_data["total_oi_change"])


def test_build_report_returns_contracts_and_summary(
    service,
    history,
):
    result = service.build_report(
        history,
        trade_date="2026-10-05",
        expiry_date="2026-10-08",
    )

    assert result.trade_date == "2026-10-05"
    assert result.expiry_date == "2026-10-08"
    assert len(result.contracts) == 4
    assert len(result.direction_summary) == 4


def test_build_report_rejects_empty_result(
    service,
    history,
):
    with pytest.raises(ValueError, match="No option contracts"):
        service.build_report(
            history,
            trade_date="2026-10-06",
        )


def test_validation_rejects_missing_columns(service):
    invalid_history = pd.DataFrame(
        {"trade_date": ["2026-10-05"]}
    )

    with pytest.raises(ValueError, match="missing columns"):
        service.build_contract_report(invalid_history)


def test_validation_rejects_non_dataframe(service):
    with pytest.raises(TypeError, match="pandas DataFrame"):
        service.build_contract_report([])