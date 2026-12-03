from core.services.trading.feature_models import (
    FeatureSnapshot,
    TechnicalFeatures,
    TrendDirection,
)
from core.services.trading.recommendation_models import (
    OptionRecommendation,
    Recommendation,
    RecommendationAction,
    RecommendationDirection,
)
from core.services.trading.trade_setup_engine import TradeSetupEngine
from core.services.trading.trade_setup_models import TradeSetupStatus


def make_features() -> FeatureSnapshot:
    return FeatureSnapshot(
        technical=TechnicalFeatures(
            trend=TrendDirection.BULLISH,
            support=90.0,
            resistance=120.0,
        ),
        feature_quality_score=80.0,
    )


def make_recommendation(
    *,
    instrument_type: str = "EQUITY",
    direction: RecommendationDirection = RecommendationDirection.BULLISH,
    action: RecommendationAction = RecommendationAction.BUY,
    option_recommendation: OptionRecommendation | None = None,
) -> Recommendation:
    return Recommendation(
        symbol="TEST",
        instrument_type=instrument_type,
        action=action,
        direction=direction,
        score=70.0 if direction == RecommendationDirection.BULLISH else -70.0,
        confidence=80.0,
        option_recommendation=option_recommendation,
    )


def test_bullish_equity_setup_remains_supported() -> None:
    setup = TradeSetupEngine().build(
        make_features(),
        make_recommendation(),
        current_price=100.0,
    )

    assert setup.status == TradeSetupStatus.READY
    assert setup.entry_price == 100.0
    assert setup.stop_loss == 90.0
    assert setup.target_price == 120.0
    assert setup.risk_reward == 2.0


def test_bearish_pe_recommendation_does_not_create_short_setup() -> None:
    recommendation = make_recommendation(
        instrument_type="INDEX_OPTION",
        direction=RecommendationDirection.BEARISH,
        action=RecommendationAction.BUY,
        option_recommendation=OptionRecommendation.PE,
    )

    setup = TradeSetupEngine().build(
        make_features(),
        recommendation,
        current_price=100.0,
    )

    assert setup.status == TradeSetupStatus.NO_SETUP


def test_bullish_ce_recommendation_requires_option_premium_structure() -> None:
    recommendation = make_recommendation(
        instrument_type="INDEX_OPTION",
        direction=RecommendationDirection.BULLISH,
        action=RecommendationAction.BUY,
        option_recommendation=OptionRecommendation.CE,
    )

    setup = TradeSetupEngine().build(
        make_features(),
        recommendation,
        current_price=100.0,
    )

    assert setup.status == TradeSetupStatus.NO_SETUP


def test_non_actionable_recommendation_has_no_setup() -> None:
    recommendation = make_recommendation(
        action=RecommendationAction.HOLD,
    )

    setup = TradeSetupEngine().build(
        make_features(),
        recommendation,
        current_price=100.0,
    )

    assert setup.status == TradeSetupStatus.NO_SETUP