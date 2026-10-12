"""SENSEX-specific options decision orchestration.

Research and paper-trading decisions only. No order placement.
"""

from __future__ import annotations

from core.services.trading.sensex_decision_models import (
    DecisionGate,
    DecisionGateStatus,
    SensexDecision,
    SensexDecisionAction,
    SensexDirection,
)

from core.services.trading.risk_engine import (
    RiskEngine,
    RiskInput,
    RiskInstrumentType,
)


class SensexDecisionEngine:
    """Apply required gates before allowing a SENSEX options decision."""

    REQUIRED_GATES = (
        "underlying_direction",
        "option_chain_confirmation",
        "expiry_safety",
        "strike_quality",
        "risk_validation",
    )

    @staticmethod
    def no_trade(
        *,
        reason: str,
        direction: SensexDirection = SensexDirection.UNKNOWN,
        gates: tuple[DecisionGate, ...] = (),
        warnings: tuple[str, ...] = (),
    ) -> SensexDecision:
        """Create a conservative NO_TRADE decision."""

        return SensexDecision(
            symbol="SENSEX",
            action=SensexDecisionAction.NO_TRADE,
            underlying_direction=direction,
            gates=gates,
            reasons=(reason,),
            warnings=warnings,
        )

    @classmethod
    def finalize(
        cls,
        *,
        direction: SensexDirection,
        gates: tuple[DecisionGate, ...],
        selected_strike: float | None = None,
        entry_premium: float | None = None,
        stop_loss_premium: float | None = None,
        target_premium: float | None = None,
    ) -> SensexDecision:
        """Approve CE/PE only when every required gate passes."""

        gate_names = [gate.name for gate in gates]
        if len(gate_names) != len(set(gate_names)):
            return cls.no_trade(
                reason="Duplicate decision gates detected.",
                direction=direction,
                gates=gates,
                warnings=("Each decision gate must appear exactly once.",),
            )

        statuses = {gate.name: gate.status for gate in gates}
        missing = set(cls.REQUIRED_GATES) - statuses.keys()

        if missing:
            return cls.no_trade(
                reason="Required decision gates are missing.",
                direction=direction,
                gates=gates,
                warnings=(f"Missing gates: {', '.join(sorted(missing))}",),
            )

        if any(
            statuses[name] != DecisionGateStatus.PASS
            for name in cls.REQUIRED_GATES
        ):
            return cls.no_trade(
                reason="One or more required decision gates did not pass.",
                direction=direction,
                gates=gates,
            )

        if direction == SensexDirection.BULLISH:
            action = SensexDecisionAction.BUY_CE
            option_type = "CE"
        elif direction == SensexDirection.BEARISH:
            action = SensexDecisionAction.BUY_PE
            option_type = "PE"
        else:
            return cls.no_trade(
                reason="Underlying direction is not sufficiently directional.",
                direction=direction,
                gates=gates,
            )

        if any(
            value is None or value <= 0
            for value in (
                selected_strike,
                entry_premium,
                stop_loss_premium,
                target_premium,
            )
        ):
            return cls.no_trade(
                reason="Valid strike, entry, stop-loss, and target are required.",
                direction=direction,
                gates=gates,
            )

        if not stop_loss_premium < entry_premium < target_premium:
            return cls.no_trade(
                reason="Invalid long-option premium risk levels.",
                direction=direction,
                gates=gates,
            )

        return SensexDecision(
            symbol="SENSEX",
            action=action,
            underlying_direction=direction,
            gates=gates,
            reasons=("All required gates passed.",),
            selected_strike=selected_strike,
            option_type=option_type,
            entry_premium=entry_premium,
            stop_loss_premium=stop_loss_premium,
            target_premium=target_premium,
        )

    @classmethod
    def evaluate_candidate(
        cls,
        *,
        direction: SensexDirection,
        gates: tuple[DecisionGate, ...],
        selected_strike: float,
        entry_premium: float,
        stop_loss_premium: float,
        target_premium: float,
        capital: float,
        lot_size: int,
        risk_engine: RiskEngine | None = None,
    ) -> SensexDecision:
        """Evaluate a candidate with risk validation enforced internally."""

        # Ignore any caller-supplied risk gate; calculate it ourselves.
        non_risk_gates = tuple(
            gate for gate in gates if gate.name != "risk_validation"
        )

        risk_gate, risk_details = cls.validate_risk(
            capital=capital,
            entry_premium=entry_premium,
            stop_loss_premium=stop_loss_premium,
            target_premium=target_premium,
            lot_size=lot_size,
            risk_engine=risk_engine,
        )

        decision = cls.finalize(
            direction=direction,
            gates=(*non_risk_gates, risk_gate),
            selected_strike=selected_strike,
            entry_premium=entry_premium,
            stop_loss_premium=stop_loss_premium,
            target_premium=target_premium,
        )

        if risk_details:
            return SensexDecision(
                symbol=decision.symbol,
                action=decision.action,
                underlying_direction=decision.underlying_direction,
                gates=decision.gates,
                reasons=decision.reasons,
                warnings=(*decision.warnings, *risk_details),
                selected_strike=decision.selected_strike,
                option_type=decision.option_type,
                entry_premium=decision.entry_premium,
                stop_loss_premium=decision.stop_loss_premium,
                target_premium=decision.target_premium,
            )

        return decision

    @staticmethod
    def validate_risk(
        *,
        capital: float,
        entry_premium: float,
        stop_loss_premium: float,
        target_premium: float,
        lot_size: int,
        risk_engine: RiskEngine | None = None,
    ) -> tuple[DecisionGate, tuple[str, ...]]:
        """Validate a long option against configured capital and risk limits."""

        gate_name = "risk_validation"

        try:
            assessment = (risk_engine or RiskEngine()).assess(
                RiskInput(
                    capital=capital,
                    entry_price=entry_premium,
                    stop_loss=stop_loss_premium,
                    target_price=target_premium,
                    lot_size=lot_size,
                    instrument_type=RiskInstrumentType.OPTION,
                )
            )
        except (ValueError, ZeroDivisionError) as exc:
            return (
                DecisionGate(
                    name=gate_name,
                    status=DecisionGateStatus.FAIL,
                    reasons=(f"Risk validation failed: {exc}",),
                ),
                (),
            )

        passed = assessment.tradeable
        reasons = (
            "Risk, affordability, and reward checks passed."
            if passed
            else "Risk, affordability, or reward checks failed."
        )

        gate = DecisionGate(
            name=gate_name,
            status=(
                DecisionGateStatus.PASS
                if passed
                else DecisionGateStatus.FAIL
            ),
            reasons=(reasons,),
        )

        details = (
            f"Risk per lot: ₹{assessment.risk_per_lot:.2f}",
            f"Maximum risk budget: ₹{assessment.max_risk_amount:.2f}",
            f"Suggested lots: {assessment.suggested_lots}",
            f"Premium required: ₹{assessment.position_value:.2f}",
            *assessment.warnings,
        )
        return gate, details

__all__ = ["SensexDecisionEngine"]