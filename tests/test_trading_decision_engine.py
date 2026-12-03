from core.services.trading.trading_decision_engine import (
    TradingDecisionEngine,
)
from core.services.trading.risk_engine import RiskInstrumentType


def test_index_resolves_to_index_risk_type() -> None:
    resolved = TradingDecisionEngine._resolve_risk_instrument_type(
        "INDEX",
        None,
    )

    assert resolved == RiskInstrumentType.INDEX


def test_equity_resolves_to_equity_risk_type() -> None:
    resolved = TradingDecisionEngine._resolve_risk_instrument_type(
        "EQUITY",
        None,
    )

    assert resolved == RiskInstrumentType.EQUITY


def test_index_option_resolves_to_option_risk_type() -> None:
    resolved = TradingDecisionEngine._resolve_risk_instrument_type(
        "INDEX_OPTION",
        None,
    )

    assert resolved == RiskInstrumentType.OPTION