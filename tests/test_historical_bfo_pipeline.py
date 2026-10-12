from __future__ import annotations

import pandas as pd
import pytest

from core.services.options.historical_bfo_validation_engine import (
    HistoricalBFOValidationEngine,
)
from core.services.options.historical_bfo_regime_validation_engine import (
    HistoricalBFORegimeValidationEngine,
)


def bfo_rows() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "trade_date": "2026-09-15",
                "expiry_date": "2026-09-17",
                "days_to_expiry": 2,
                "bfo_signal": "BULLISH",
                "bfo_signal_score": 35.0,
                "bfo_confidence": 35.0,
            },
            {
                "trade_date": "2026-09-15",
                "expiry_date": "2026-09-24",
                "days_to_expiry": 9,
                "bfo_signal": "BEARISH",
                "bfo_signal_score": -40.0,
                "bfo_confidence": 40.0,
            },
        ]
    )


def outcome(
    direction: str,
    available: bool = True,
) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "valuation_date": "2026-09-15",
                "outcome_available": available,
                "outcome_direction": direction,
                "underlying_change_points": 100.0,
                "underlying_change_pct": 0.30,
            }
        ]
    )


def test_nearest_expiry_preserves_values_from_same_original_row() -> None:
    bfo = bfo_rows()
    bfo.loc[0, "bfo_signal"] = None

    selected = HistoricalBFOValidationEngine().select_nearest_expiry(
        bfo
    )

    assert len(selected) == 1
    assert selected.iloc[0]["expiry_date"] == pd.Timestamp("2026-09-17")
    assert pd.isna(selected.iloc[0]["bfo_signal"])


@pytest.mark.parametrize(
    ("signal", "direction", "expected"),
    [
        ("BULLISH", "UP", True),
        ("BEARISH", "DOWN", True),
        ("NEUTRAL", "FLAT", True),
        ("BULLISH", "DOWN", False),
    ],
)
def test_signal_validation_maps_signal_to_outcome_direction(
    signal: str,
    direction: str,
    expected: bool,
) -> None:
    bfo = bfo_rows().iloc[[0]].copy()
    bfo.loc[:, "bfo_signal"] = signal

    result = HistoricalBFOValidationEngine().validate(
        bfo,
        outcome(direction),
    )

    assert len(result) == 1
    assert bool(result.iloc[0]["prediction_correct"]) is expected


def test_unavailable_outcomes_are_excluded() -> None:
    result = HistoricalBFOValidationEngine().validate(
        bfo_rows(),
        outcome("UP", available=False),
    )

    assert result.empty


def test_unknown_outcomes_are_excluded_from_validation_accuracy() -> None:
    result = HistoricalBFOValidationEngine().validate(
        bfo_rows(),
        outcome("UNKNOWN"),
    )

    assert result.empty


def test_expansion_regime_has_explicit_non_directional_mapping() -> None:
    engine = HistoricalBFORegimeValidationEngine()

    assert "EXPANSION" in engine.REGIME_DIRECTION_MAP
    assert engine.REGIME_DIRECTION_MAP["EXPANSION"] == "UNKNOWN"


def test_regime_validation_excludes_unavailable_outcomes() -> None:
    regimes = pd.DataFrame(
        [
            {
                "trade_date": "2026-09-15",
                "expiry_date": "2026-09-17",
                "days_to_expiry": 2,
                "bfo_regime": "BULLISH_PRESSURE",
                "bfo_regime_score": 30.0,
                "bfo_regime_confidence": 70.0,
            }
        ]
    )
    outcomes = pd.DataFrame(
        [
            {
                "valuation_date": "2026-09-15",
                "outcome_direction": "UP",
                "underlying_change_points": 100.0,
                "underlying_change_pct": 0.30,
                "outcome_available": False,
            }
        ]
    )

    result = HistoricalBFORegimeValidationEngine().validate(
        regimes,
        outcomes,
    )

    assert result.empty

def test_regime_summary_excludes_unknown_directions_from_accuracy():
    engine = HistoricalBFORegimeValidationEngine()

    result = pd.DataFrame(
        [
            {
                "bfo_regime": "BULLISH_PRESSURE",
                "regime_expected_direction": "UP",
                "outcome_direction": "UP",
                "prediction_correct": True,
            },
            {
                "bfo_regime": "EXPANSION",
                "regime_expected_direction": "UNKNOWN",
                "outcome_direction": "DOWN",
                "prediction_correct": False,
            },
            {
                "bfo_regime": "UNRELIABLE",
                "regime_expected_direction": "UNKNOWN",
                "outcome_direction": "UP",
                "prediction_correct": False,
            },
        ]
    )

    summary = engine.summary(result)

    assert summary.rows == 3
    assert summary.correct == 1
    assert summary.incorrect == 0
    assert summary.accuracy_pct == 100.0
    assert summary.unreliable_rows == 1


def test_regime_performance_excludes_unknown_directions_from_accuracy():
    result = pd.DataFrame(
        [
            {
                "bfo_regime": "BULLISH_PRESSURE",
                "regime_expected_direction": "UP",
                "outcome_direction": "UP",
                "prediction_correct": True,
                "underlying_change_pct": 0.30,
                "underlying_change_points": 100.0,
            },
            {
                "bfo_regime": "EXPANSION",
                "regime_expected_direction": "UNKNOWN",
                "outcome_direction": "DOWN",
                "prediction_correct": False,
                "underlying_change_pct": -0.40,
                "underlying_change_points": -120.0,
            },
        ]
    )

    performance = (
        HistoricalBFORegimeValidationEngine()
        .regime_performance(result)
        .set_index("bfo_regime")
    )

    assert performance.loc["BULLISH_PRESSURE", "accuracy_pct"] == 100.0
    assert pd.isna(performance.loc["EXPANSION", "accuracy_pct"])