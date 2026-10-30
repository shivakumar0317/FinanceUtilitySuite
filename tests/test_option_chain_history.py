
import pandas as pd
import pytest

from core.services.options.option_chain_history import (
    OptionChainHistory,
    OptionChainHistoryConfig,
)


@pytest.fixture
def history():
    return OptionChainHistory()


@pytest.fixture
def previous_data():
    return pd.DataFrame(
        [
            {
                "symbol": "SENSEX",
                "asset_code": "BSX",
                "instrument_type": "BSXOPT",
                "expiry_date": "2026-10-29",
                "strike": 74300,
                "option_type": "CE",
                "last_price": 120,
                "volume": 1000,
                "open_interest": 5000,
                "underlying_price": 74312,
            },
            {
                "symbol": "SENSEX",
                "asset_code": "BSX",
                "instrument_type": "BSXOPT",
                "expiry_date": "2026-10-29",
                "strike": 74300,
                "option_type": "PE",
                "last_price": 110,
                "volume": 800,
                "open_interest": 4000,
                "underlying_price": 74312,
            },
            {
                "symbol": "SENSEX",
                "asset_code": "BSX",
                "instrument_type": "BSXOPT",
                "expiry_date": "2026-10-29",
                "strike": 74400,
                "option_type": "CE",
                "last_price": 80,
                "volume": 500,
                "open_interest": 2500,
                "underlying_price": 74312,
            },
        ]
    )


@pytest.fixture
def current_data():
    return pd.DataFrame(
        [
            {
                "symbol": "SENSEX",
                "asset_code": "BSX",
                "instrument_type": "BSXOPT",
                "expiry_date": "2026-10-29",
                "strike": 74300,
                "option_type": "CE",
                "last_price": 135,
                "volume": 1200,
                "open_interest": 5500,
                "underlying_price": 74365,
            },
            {
                "symbol": "SENSEX",
                "asset_code": "BSX",
                "instrument_type": "BSXOPT",
                "expiry_date": "2026-10-29",
                "strike": 74300,
                "option_type": "PE",
                "last_price": 100,
                "volume": 900,
                "open_interest": 4200,
                "underlying_price": 74365,
            },
            {
                "symbol": "SENSEX",
                "asset_code": "BSX",
                "instrument_type": "BSXOPT",
                "expiry_date": "2026-10-29",
                "strike": 74500,
                "option_type": "CE",
                "last_price": 60,
                "volume": 300,
                "open_interest": 1800,
                "underlying_price": 74365,
            },
        ]
    )


def test_classifies_common_new_and_removed_contracts(
    history, previous_data, current_data
):
    result = history.compare(previous_data, current_data)

    status = {
        (row.strike, row.option_type): row.contract_status
        for row in result.itertuples()
    }

    assert status[(74300, "CE")] == "COMMON"
    assert status[(74300, "PE")] == "COMMON"
    assert status[(74400, "CE")] == "REMOVED"
    assert status[(74500, "CE")] == "NEW"


def test_calculates_changes_only_for_common_contracts(
    history, previous_data, current_data
):
    result = history.compare(previous_data, current_data)

    ce = result.loc[
        (result["strike"] == 74300)
        & (result["option_type"] == "CE")
    ].iloc[0]

    assert ce["oi_change"] == 500
    assert ce["volume_change"] == 200
    assert ce["premium_change"] == 15
    assert ce["oi_change_pct"] == pytest.approx(10.0)
    assert ce["volume_change_pct"] == pytest.approx(20.0)
    assert ce["premium_change_pct"] == pytest.approx(12.5)

    new_contract = result.loc[
        result["contract_status"] == "NEW"
    ].iloc[0]

    removed_contract = result.loc[
        result["contract_status"] == "REMOVED"
    ].iloc[0]

    for column in (
        "oi_change",
        "oi_change_pct",
        "volume_change",
        "volume_change_pct",
        "premium_change",
        "premium_change_pct",
    ):
        assert pd.isna(new_contract[column])
        assert pd.isna(removed_contract[column])


def test_summary_uses_common_contracts_only(
    history, previous_data, current_data
):
    result = history.compare(previous_data, current_data)
    summary = history.summary(result)

    assert summary["common_contracts"] == 2
    assert summary["new_contracts"] == 1
    assert summary["removed_contracts"] == 1
    assert summary["previous_spot"] == 74312
    assert summary["current_spot"] == 74365
    assert summary["underlying_change"] == 53
    assert summary["ce_oi_change"] == 500
    assert summary["pe_oi_change"] == 200


def test_zero_previous_value_has_no_percentage_change():
    previous = pd.Series([0.0, 100.0, None])
    current = pd.Series([10.0, 125.0, 150.0])

    result = OptionChainHistory._calculate_percentage_change(
        previous, current
    )

    assert pd.isna(result.iloc[0])
    assert result.iloc[1] == pytest.approx(25.0)
    assert pd.isna(result.iloc[2])


def test_prepare_snapshot_normalizes_and_deduplicates(history):
    data = pd.DataFrame(
        [
            {
                "symbol": "SENSEX",
                "asset_code": "BSX",
                "instrument_type": "BSXOPT",
                "expiry_date": "29 Oct 2026",
                "strike": "74300",
                "option_type": " ce ",
                "last_price": "120",
                "volume": "1,000",
                "open_interest": "5,000",
                "underlying_price": "74312",
            },
            {
                "symbol": "SENSEX",
                "asset_code": "BSX",
                "instrument_type": "BSXOPT",
                "expiry_date": "29 Oct 2026",
                "strike": "74300",
                "option_type": "CE",
                "last_price": "125",
                "volume": "1,100",
                "open_interest": "5,100",
                "underlying_price": "74312",
            },
        ]
    )

    result = history.prepare_snapshot(data)

    assert len(result) == 1
    assert result.iloc[0]["option_type"] == "CE"
    assert result.iloc[0]["last_price"] == 125
    assert result.iloc[0]["volume"] == 1100



@pytest.mark.parametrize(
    ("premium_column", "premium_value"),
    [
        ("close", 118),
        ("settlement_price", 115),
    ],
)
def test_supports_fallback_premium_columns(
    history, premium_column, premium_value
):
    data = pd.DataFrame(
        [
            {
                "symbol": "SENSEX",
                "asset_code": "BSX",
                "instrument_type": "BSXOPT",
                "expiry_date": "2026-10-29",
                "strike": 74300,
                "option_type": "CE",
                "last_price": None,
                "close": 118 if premium_column == "close" else None,
                "settlement_price": (
                    115 if premium_column == "settlement_price" else None
                ),
                "volume": 1000,
                "open_interest": 5000,
                "underlying_price": 74312,
            }
        ]
    )

    prepared = history.prepare_snapshot(data)
    aggregated = history._aggregate_contracts(prepared)

    assert aggregated.iloc[0]["premium"] == premium_value

def test_rejects_missing_required_columns(history):
    with pytest.raises(
        ValueError, match="Missing required option-chain columns"
    ):
        history.prepare_snapshot(
            pd.DataFrame({"strike": [74300]})
        )


def test_missing_file_raises_file_not_found(tmp_path, history):
    with pytest.raises(
        FileNotFoundError, match="Option-chain file not found"
    ):
        history.load_snapshot(tmp_path / "missing.csv")


def test_expiry_configuration_filters_snapshot(
    previous_data, current_data
):
    history = OptionChainHistory(
        OptionChainHistoryConfig(expiry_date="2026-10-29")
    )

    result = history.compare(previous_data, current_data)

    assert set(result["expiry_date"]) == {"2026-10-29"}



def test_prepare_snapshot_accepts_close_without_last_price(
    history,
    current_data,
):
    dataframe = current_data.drop(columns=["last_price"]).copy()
    dataframe["close"] = [120, 115, 60]

    result = history.prepare_snapshot(dataframe)

    assert not result.empty
    assert "close" in result.columns