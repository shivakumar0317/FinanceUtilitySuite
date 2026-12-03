from core.services.trading.recommendation_models import (
    Recommendation,
    RecommendationAction,
    RecommendationDirection,
)
from core.services.trading.risk_engine import (
    RiskAssessment,
    RiskInstrumentType,
)
from core.services.trading.trade_setup_models import (
    TradeSetup,
    TradeSetupStatus,
)
from core.services.trading.trading_setup_decision import (
    TradingSetupDecision,
)


def make_recommendation() -> Recommendation:
    return Recommendation(
        symbol="TEST",
        instrument_type="EQUITY",
        action=RecommendationAction.BUY,
        direction=RecommendationDirection.BULLISH,
        score=70.0,
        confidence=80.0,
    )


def make_setup(
    status: TradeSetupStatus = TradeSetupStatus.READY,
) -> TradeSetup:
    if status == TradeSetupStatus.READY:
        return TradeSetup(
            status=status,
            direction=RecommendationDirection.BULLISH,
            entry_price=100.0,
            stop_loss=90.0,
            target_price=120.0,
            risk_reward=2.0,
        )

    return TradeSetup(
        status=status,
        direction=RecommendationDirection.BULLISH,
        reasons=("No valid setup",),
    )


def make_risk(tradeable: bool = True) -> RiskAssessment:
    return RiskAssessment(
        capital=3000.0,
        entry_price=100.0,
        stop_loss=90.0,
        target_price=120.0,
        lot_size=1,
        instrument_type=RiskInstrumentType.EQUITY,
        risk_per_unit=10.0,
        reward_per_unit=20.0,
        risk_per_lot=10.0,
        reward_per_lot=20.0,
        risk_reward_ratio=2.0,
        max_risk_amount=60.0,
        actual_risk_amount=10.0 if tradeable else 0.0,
        risk_pct=0.3333 if tradeable else 0.0,
        suggested_quantity=1 if tradeable else 0,
        suggested_lots=1 if tradeable else 0,
        position_value=100.0 if tradeable else 0.0,
        position_pct=3.3333 if tradeable else 0.0,
        passes_risk_limit=tradeable,
        passes_reward_limit=True,
        capital_affordable=True,
        tradeable=tradeable,
    )


def test_unready_setup_is_not_tradeable() -> None:
    decision = TradingSetupDecision(
        recommendation=make_recommendation(),
        trade_setup=make_setup(TradeSetupStatus.NO_SETUP),
        risk=make_risk(),
    )

    assert not decision.ready
    assert not decision.tradeable


def test_missing_risk_assessment_is_not_tradeable() -> None:
    decision = TradingSetupDecision(
        recommendation=make_recommendation(),
        trade_setup=make_setup(),
        risk=None,
    )

    assert not decision.ready
    assert not decision.tradeable


def test_rejected_risk_assessment_is_not_tradeable() -> None:
    decision = TradingSetupDecision(
        recommendation=make_recommendation(),
        trade_setup=make_setup(),
        risk=make_risk(tradeable=False),
    )

    assert not decision.ready
    assert not decision.tradeable


def test_ready_setup_with_accepted_risk_is_tradeable() -> None:
    decision = TradingSetupDecision(
        recommendation=make_recommendation(),
        trade_setup=make_setup(),
        risk=make_risk(),
    )

    assert decision.ready
    assert decision.tradeable
    assert decision.entry_price == 100.0
    assert decision.stop_loss == 90.0
    assert decision.target_price == 120.0
    assert decision.risk_reward_ratio == 2.0