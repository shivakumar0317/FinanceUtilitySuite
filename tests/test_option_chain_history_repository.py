
from pathlib import Path

import pandas as pd
import pytest

from core.services.options.option_chain_history import OptionChainHistory
from core.services.options.option_chain_history_repository import (
    OptionChainHistoryRepository,
)


@pytest.fixture
def bfo_directory(tmp_path):
    """Create sample BFO EOD files."""

    filenames = [
        "MS_20260924-01.CSV",
        "MS_20260925-01.CSV",
        "MS_20260928-01.CSV",
        "invalid_file.CSV",
        "MS_20261340-01.CSV",
    ]

    for filename in filenames:
        (tmp_path / filename).touch()

    return tmp_path


@pytest.fixture
def repository(bfo_directory):
    return OptionChainHistoryRepository(
        root_dir=bfo_directory
    )


def test_list_trading_dates_returns_sorted_dates(repository):
    dates = repository.list_trading_dates()

    assert dates == [
        "2026-09-24",
        "2026-09-25",
        "2026-09-28",
    ]


def test_get_file_path_returns_correct_file(repository):
    path = repository.get_file_path("2026-09-24")

    assert path.name == "MS_20260924-01.CSV"
    assert path.exists()


def test_get_file_path_raises_for_missing_date(repository):
    with pytest.raises(FileNotFoundError):
        repository.get_file_path("2026-09-29")


def test_invalid_trading_date_raises_error(repository):
    with pytest.raises(ValueError):
        repository.get_file_path("24-09-2026")


def test_invalid_calendar_date_raises_error(repository):
    with pytest.raises(ValueError):
        repository.get_file_path("2026-02-30")


def test_same_comparison_dates_are_rejected(repository):
    with pytest.raises(ValueError, match="must differ"):
        repository.compare_dates(
            previous_date="2026-09-24",
            current_date="2026-09-24",
        )


def test_missing_root_directory_raises_error(tmp_path):
    repository = OptionChainHistoryRepository(
        root_dir=tmp_path / "missing"
    )

    with pytest.raises(FileNotFoundError):
        repository.list_trading_dates()


def test_non_directory_root_raises_error(tmp_path):
    file_path = tmp_path / "not_a_directory.txt"
    file_path.touch()

    repository = OptionChainHistoryRepository(
        root_dir=file_path
    )

    with pytest.raises(NotADirectoryError):
        repository.list_trading_dates()


def test_unsupported_symbol_is_rejected(tmp_path):
    with pytest.raises(ValueError, match="supports SENSEX only"):
        OptionChainHistoryRepository(
            root_dir=tmp_path,
            symbol="BANKEX",
        )


def test_compare_dates_delegates_to_history_service(
    repository,
    monkeypatch,
):
    expected_comparison = pd.DataFrame(
        {"contract_status": ["COMMON", "NEW"]}
    )

    expected_summary = {
        "rows": 2,
        "common_contracts": 1,
        "new_contracts": 1,
        "removed_contracts": 0,
    }

    captured = {}

    def fake_compare_files(
        self,
        previous_path,
        current_path,
    ):
        captured["previous_path"] = Path(previous_path)
        captured["current_path"] = Path(current_path)

        return expected_comparison, expected_summary

    monkeypatch.setattr(
        OptionChainHistory,
        "compare_files",
        fake_compare_files,
    )

    comparison, summary = repository.compare_dates(
        previous_date="2026-09-24",
        current_date="2026-09-25",
        expiry_date="2026-10-01",
    )

    assert comparison.equals(expected_comparison)
    assert summary == expected_summary

    assert captured["previous_path"].name == (
        "MS_20260924-01.CSV"
    )

    assert captured["current_path"].name == (
        "MS_20260925-01.CSV"
    )


def test_original_bfo_files_are_not_modified(
    repository,
    bfo_directory,
):
    original_files = {
        path.name
        for path in bfo_directory.iterdir()
    }

    repository.list_trading_dates()

    final_files = {
        path.name
        for path in bfo_directory.iterdir()
    }

    assert final_files == original_files
