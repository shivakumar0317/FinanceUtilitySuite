from __future__ import annotations

from math import inf, nan

import pytest

from core.services.trading.risk_engine import (
    RiskInput,
    RiskLimits,
)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("capital", nan),
        ("capital", inf),
        ("entry_price", nan),
        ("entry_price", inf),
        ("stop_loss", nan),
        ("target_price", nan),
    ],
)
def test_risk_input_rejects_non_finite_values(
    field: str,
    value: float,
) -> None:
    values = {
        "capital": 3000.0,
        "entry_price": 100.0,
        "stop_loss": 90.0,
        "target_price": 120.0,
        "lot_size": 1,
    }
    values[field] = value

    with pytest.raises(ValueError):
        RiskInput(**values)


@pytest.mark.parametrize(
    "field",
    [
        "max_risk_pct",
        "min_risk_reward",
        "option_max_risk_pct",
    ],
)
@pytest.mark.parametrize("value", [nan, inf])
def test_risk_limits_reject_non_finite_values(
    field: str,
    value: float,
) -> None:
    values = {
        "max_risk_pct": 2.0,
        "min_risk_reward": 1.5,
        "max_position_pct": 100.0,
        "option_max_risk_pct": 5.0,
        "option_max_position_pct": 100.0,
    }
    values[field] = value

    with pytest.raises(ValueError):
        RiskLimits(**values)
