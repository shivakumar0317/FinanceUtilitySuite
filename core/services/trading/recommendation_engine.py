"""
Finance Utility Suite
Trading Recommendation Engine

Converts FeatureSnapshot objects into standardized trading
recommendations for:

- Equity shares
- Index instruments
- Index options

The engine is intentionally instrument-agnostic.
No Sensex/NIFTY-specific logic belongs here.
"""

from __future__ import annotations

from dataclasses import dataclass

from .feature_models import (
    FeatureSnapshot,
    MarketRegime,
    MomentumState,
    TrendDirection,
)
from .recommendation_models import (
    OptionRecommendation,
    Recommendation,
    RecommendationAction,
    RecommendationDirection,
    RiskLevels,
)


@dataclass(frozen=True)
class RecommendationConfig:
    """Configurable scoring thresholds."""

    buy_threshold: float = 60.0
    sell_threshold: float = -60.0

    strong_buy_threshold: float = 75.0
    strong_sell_threshold: float = -75.0

    minimum_confidence: float = 55.0

    option_near_expiry_days: int = 2
    option_low_rr_threshold: float = 1.20


class RecommendationEngine:
    """
    Generate standardized trading recommendations from features.

    The engine calculates a directional score first, then converts
    that score into an actionable recommendation.
    """

    def __init__(
        self,
        config: RecommendationConfig | None = None,
    ) -> None:
        self.config = config or RecommendationConfig()

    def evaluate(
        self,
        features: FeatureSnapshot,
        *,
        symbol: str,
        instrument_type: str,
        risk: RiskLevels | None = None,
    ) -> Recommendation:
        """
        Evaluate a FeatureSnapshot.

        Parameters
        ----------
        features:
            Calculated market/option features.

        symbol:
            Instrument symbol.

        instrument_type:
            EQUITY, INDEX, INDEX_OPTION, etc.

        risk:
            Optional entry/target/stop-loss information.
        """

        score = self._calculate_score(features)

        direction = self._direction_from_score(score)

        confidence = self._calculate_confidence(
            features,
            score,
        )

        action = self._action_from_score(
            score,
            confidence,
        )

        option_recommendation = self._option_recommendation(
            features,
            direction,
            action,
        )

        reasons = self._build_reasons(
            features,
            direction,
            score,
        )

        warnings = self._build_warnings(
            features,
            risk,
        )

        return Recommendation(
            symbol=symbol,
            instrument_type=instrument_type,
            action=action,
            direction=direction,
            score=round(score, 2),
            confidence=round(confidence, 2),
            risk=risk or RiskLevels(),
            option_recommendation=option_recommendation,
            reasons=tuple(reasons),
            warnings=tuple(warnings),
        )

    # ------------------------------------------------------------------
    # SCORE
    # ------------------------------------------------------------------

    def _calculate_score(
        self,
        features: FeatureSnapshot,
    ) -> float:
        """
        Calculate directional score from -100 to +100.

        Current weighting:

        Trend       : 30
        Momentum    : 25
        Market Regime: 20
        Relative Strength: 15
        Volume      : 10

        Option-specific adjustments are applied separately.
        """

        technical = features.technical

        score = 0.0

        # Trend ---------------------------------------------------------
        trend_scores = {
            TrendDirection.BULLISH: 30.0,
            TrendDirection.BEARISH: -30.0,
            TrendDirection.SIDEWAYS: 0.0,
        }

        score += trend_scores.get(
            technical.trend,
            0.0,
        )

        # Momentum ------------------------------------------------------
        momentum_scores = {
            MomentumState.STRONG_POSITIVE: 25.0,
            MomentumState.POSITIVE: 15.0,
            MomentumState.NEUTRAL: 0.0,
            MomentumState.NEGATIVE: -15.0,
            MomentumState.STRONG_NEGATIVE: -25.0,
        }

        score += momentum_scores.get(
            technical.momentum,
            0.0,
        )

        # Market regime -------------------------------------------------
        regime_scores = {
            MarketRegime.BULLISH: 20.0,
            MarketRegime.BEARISH: -20.0,
            MarketRegime.RANGE_BOUND: 0.0,
        }

        score += regime_scores.get(
            technical.market_regime,
            0.0,
        )

        # Relative strength --------------------------------------------
        if technical.relative_strength is not None:
            rs = float(technical.relative_strength)

            if rs >= 70:
                score += 15.0
            elif rs >= 60:
                score += 8.0
            elif rs <= 30:
                score -= 15.0
            elif rs <= 40:
                score -= 8.0

        # Volume --------------------------------------------------------
        if technical.volume_ratio is not None:
            volume_ratio = float(technical.volume_ratio)

            if volume_ratio >= 1.50:
                score += 10.0
            elif volume_ratio >= 1.20:
                score += 5.0
            elif volume_ratio <= 0.70:
                score -= 5.0

        # Option adjustments -------------------------------------------
        if features.is_option and features.option is not None:
            score += self._option_score_adjustment(features)

        return max(
            -100.0,
            min(100.0, score),
        )

    def _option_score_adjustment(
        self,
        features: FeatureSnapshot,
    ) -> float:
        """Apply option-specific directional adjustments."""

        option = features.option

        adjustment = 0.0

        # Call/put ratio -----------------------------------------------
        if option.call_put_ratio is not None:
            cpr = float(option.call_put_ratio)

            if cpr >= 1.30:
                adjustment += 8.0
            elif cpr >= 1.10:
                adjustment += 4.0
            elif cpr <= 0.70:
                adjustment -= 8.0
            elif cpr <= 0.90:
                adjustment -= 4.0

        # OI change -----------------------------------------------------
        if option.oi_change_pct is not None:
            oi_change = float(option.oi_change_pct)

            if oi_change >= 15:
                adjustment += 5.0
            elif oi_change <= -15:
                adjustment -= 5.0

        # Option volume ------------------------------------------------
        if option.option_volume_ratio is not None:
            volume_ratio = float(option.option_volume_ratio)

            if volume_ratio >= 1.50:
                adjustment += 4.0
            elif volume_ratio <= 0.70:
                adjustment -= 3.0

        return adjustment

    # ------------------------------------------------------------------
    # DIRECTION
    # ------------------------------------------------------------------

    def _direction_from_score(
        self,
        score: float,
    ) -> RecommendationDirection:

        if score >= self.config.buy_threshold:
            return RecommendationDirection.BULLISH

        if score <= self.config.sell_threshold:
            return RecommendationDirection.BEARISH

        return RecommendationDirection.NEUTRAL

    # ------------------------------------------------------------------
    # ACTION
    # ------------------------------------------------------------------

    def _action_from_score(
        self,
        score: float,
        confidence: float,
    ) -> RecommendationAction:

        if confidence < self.config.minimum_confidence:
            return RecommendationAction.HOLD

        if score >= self.config.buy_threshold:
            return RecommendationAction.BUY

        if score <= self.config.sell_threshold:
            return RecommendationAction.SELL

        return RecommendationAction.HOLD

    # ------------------------------------------------------------------
    # CONFIDENCE
    # ------------------------------------------------------------------

    def _calculate_confidence(
        self,
        features: FeatureSnapshot,
        score: float,
    ) -> float:
        """
        Estimate recommendation confidence.

        Confidence combines:

        - Feature quality
        - Directional strength
        - Option-specific quality
        """

        quality = float(
            features.feature_quality_score or 0.0
        )

        directional_strength = abs(score)

        # Directional strength contributes up to 60%.
        strength_component = min(
            directional_strength,
            100.0,
        ) * 0.60

        # Feature quality contributes up to 40%.
        quality_component = min(
            max(quality, 0.0),
            100.0,
        ) * 0.40

        confidence = (
            strength_component
            + quality_component
        )

        # Penalize unreliable near-expiry options.
        if features.is_option and features.option is not None:
            if (
                features.option.days_to_expiry is not None
                and features.option.days_to_expiry
                <= self.config.option_near_expiry_days
            ):
                confidence *= 0.90

        return max(
            0.0,
            min(100.0, confidence),
        )

    # ------------------------------------------------------------------
    # OPTION
    # ------------------------------------------------------------------

    def _option_recommendation(
        self,
        features: FeatureSnapshot,
        direction: RecommendationDirection,
        action: RecommendationAction,
    ) -> OptionRecommendation | None:

        if not features.is_option:
            return None

        if action not in {
            RecommendationAction.BUY,
            RecommendationAction.SELL,
        }:
            return OptionRecommendation.AVOID

        if direction == RecommendationDirection.BULLISH:
            return OptionRecommendation.CE

        if direction == RecommendationDirection.BEARISH:
            return OptionRecommendation.PE

        return OptionRecommendation.AVOID

    # ------------------------------------------------------------------
    # REASONS
    # ------------------------------------------------------------------

    def _build_reasons(
        self,
        features: FeatureSnapshot,
        direction: RecommendationDirection,
        score: float,
    ) -> list[str]:

        reasons: list[str] = []

        technical = features.technical

        if technical.trend == TrendDirection.BULLISH:
            reasons.append("Bullish trend")
        elif technical.trend == TrendDirection.BEARISH:
            reasons.append("Bearish trend")

        if technical.momentum == MomentumState.STRONG_POSITIVE:
            reasons.append("Strong positive momentum")
        elif technical.momentum == MomentumState.POSITIVE:
            reasons.append("Positive momentum")
        elif technical.momentum == MomentumState.STRONG_NEGATIVE:
            reasons.append("Strong negative momentum")
        elif technical.momentum == MomentumState.NEGATIVE:
            reasons.append("Negative momentum")

        if technical.market_regime == MarketRegime.BULLISH:
            reasons.append("Bullish market regime")
        elif technical.market_regime == MarketRegime.BEARISH:
            reasons.append("Bearish market regime")

        if (
            technical.relative_strength is not None
            and technical.relative_strength >= 70
        ):
            reasons.append("Strong relative strength")

        if (
            technical.volume_ratio is not None
            and technical.volume_ratio >= 1.20
        ):
            reasons.append("Volume confirmation")

        if features.is_option and features.option is not None:

            if (
                features.option.oi_change_pct is not None
                and features.option.oi_change_pct >= 15
            ):
                reasons.append("Strong OI increase")

            if (
                features.option.option_volume_ratio is not None
                and features.option.option_volume_ratio >= 1.50
            ):
                reasons.append("Strong option participation")

            if (
                features.option.call_put_ratio is not None
                and features.option.call_put_ratio >= 1.30
            ):
                reasons.append("Positive call/put ratio")

        if not reasons:
            reasons.append(
                f"Directional score: {score:.1f}"
            )

        return reasons

    # ------------------------------------------------------------------
    # WARNINGS
    # ------------------------------------------------------------------

    def _build_warnings(
        self,
        features: FeatureSnapshot,
        risk: RiskLevels | None,
    ) -> list[str]:

        warnings: list[str] = []

        if features.feature_quality_score is not None:
            if features.feature_quality_score < 50:
                warnings.append(
                    "Low feature quality"
                )

        if features.is_option and features.option is not None:

            dte = features.option.days_to_expiry

            if (
                dte is not None
                and dte <= self.config.option_near_expiry_days
            ):
                warnings.append(
                    "Near expiry"
                )

            if (
                risk is not None
                and risk.risk_reward is not None
                and risk.risk_reward
                < self.config.option_low_rr_threshold
            ):
                warnings.append(
                    "Low risk/reward ratio"
                )

        return warnings
