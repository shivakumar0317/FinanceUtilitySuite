from __future__ import annotations

from core.services.trading.sensex_decision_engine import (
    SensexDecisionEngine,
)
from core.services.trading.sensex_decision_models import (
    DecisionGate,
    DecisionGateStatus,
    SensexDecisionAction,
    SensexDirection,
)


def passing_gates() -> tuple[DecisionGate, ...]:
    """Create passing non-risk gates for isolated engine tests."""
    return (
        DecisionGate("underlying_direction", DecisionGateStatus.PASS),
        DecisionGate("option_chain_confirmation", DecisionGateStatus.PASS),
        DecisionGate("expiry_safety", DecisionGateStatus.PASS),
        DecisionGate("strike_quality", DecisionGateStatus.PASS),
    )


def test_missing_required_gate_returns_no_trade() -> None:
    decision = SensexDecisionEngine.finalize(
        direction=SensexDirection.BULLISH,
        gates=passing_gates()[:3],
        selected_strike=75000,
        entry_premium=100,
        stop_loss_premium=95,
        target_premium=115,
    )

    assert decision.action == SensexDecisionAction.NO_TRADE
    assert not decision.approved
    assert any("Missing gates" in warning for warning in decision.warnings)


def test_failed_required_gate_returns_no_trade() -> None:
    gates = (
        *passing_gates(),
        DecisionGate("risk_validation", DecisionGateStatus.FAIL),
    )

    decision = SensexDecisionEngine.finalize(
        direction=SensexDirection.BULLISH,
        gates=gates,
        selected_strike=75000,
        entry_premium=100,
        stop_loss_premium=95,
        target_premium=115,
    )

    assert decision.action == SensexDecisionAction.NO_TRADE
    assert not decision.approved


def test_sideways_direction_returns_no_trade() -> None:
    gates = (
        *passing_gates(),
        DecisionGate("risk_validation", DecisionGateStatus.PASS),
    )

    decision = SensexDecisionEngine.finalize(
        direction=SensexDirection.SIDEWAYS,
        gates=gates,
        selected_strike=75000,
        entry_premium=100,
        stop_loss_premium=95,
        target_premium=115,
    )

    assert decision.action == SensexDecisionAction.NO_TRADE
    assert not decision.approved


def test_invalid_premium_levels_return_no_trade() -> None:
    gates = (
        *passing_gates(),
        DecisionGate("risk_validation", DecisionGateStatus.PASS),
    )

    decision = SensexDecisionEngine.finalize(
        direction=SensexDirection.BULLISH,
        gates=gates,
        selected_strike=75000,
        entry_premium=100,
        stop_loss_premium=105,
        target_premium=115,
    )

    assert decision.action == SensexDecisionAction.NO_TRADE
    assert not decision.approved


def test_candidate_risk_is_calculated_internally() -> None:
    decision = SensexDecisionEngine.evaluate_candidate(
        direction=SensexDirection.BULLISH,
        gates=passing_gates(),
        selected_strike=75000,
        entry_premium=100,
        stop_loss_premium=90,
        target_premium=120,
        capital=3000,
        lot_size=20,
    )

    risk_gate = next(
        gate for gate in decision.gates
        if gate.name == "risk_validation"
    )

    assert risk_gate.status == DecisionGateStatus.FAIL
    assert decision.action == SensexDecisionAction.NO_TRADE
    assert not decision.approved