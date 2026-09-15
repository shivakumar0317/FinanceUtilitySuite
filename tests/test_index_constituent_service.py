from __future__ import annotations

import json

import pytest

from core.services.index_constituent_service import IndexConstituentService


def _write_reference_file(tmp_path, data):
    path = tmp_path / "index_constituents.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_load_normalizes_symbols(tmp_path):
    path = _write_reference_file(
        tmp_path,
        {
            "effective_date": "2026-09-30",
            "nifty_50": [" reliance ", "TCS", "hdfcbank"],
            "nifty_next_100": ["BEL", " Trent "],
        },
    )

    service = IndexConstituentService(path)

    assert service.nifty_50_symbols() == {
        "RELIANCE",
        "TCS",
        "HDFCBANK",
    }

    assert service.nifty_next_100_symbols() == {
        "BEL",
        "TRENT",
    }


def test_classify_symbol(tmp_path):
    path = _write_reference_file(
        tmp_path,
        {
            "effective_date": "2026-09-30",
            "nifty_50": ["RELIANCE"],
            "nifty_next_100": ["BEL"],
        },
    )

    service = IndexConstituentService(path)

    assert service.classify_symbol("reliance") == "NIFTY 50"
    assert service.classify_symbol("BEL") == "NIFTY NEXT 100"
    assert service.classify_symbol("INFY") == "OTHER"


def test_nifty_50_takes_priority_on_overlap(tmp_path):
    path = _write_reference_file(
        tmp_path,
        {
            "effective_date": "2026-09-30",
            "nifty_50": ["RELIANCE"],
            "nifty_next_100": ["RELIANCE"],
        },
    )

    service = IndexConstituentService(path)

    assert service.classify_symbol("RELIANCE") == "NIFTY 50"


def test_invalid_symbol_collection_is_rejected(tmp_path):
    path = _write_reference_file(
        tmp_path,
        {
            "effective_date": "2026-09-30",
            "nifty_50": "RELIANCE",
            "nifty_next_100": [],
        },
    )

    service = IndexConstituentService(path)

    with pytest.raises(ValueError, match="must be stored as lists"):
        service.load()


def test_missing_reference_file_is_rejected(tmp_path):
    missing_path = tmp_path / "missing.json"

    service = IndexConstituentService(missing_path)

    with pytest.raises(FileNotFoundError):
        service.load()