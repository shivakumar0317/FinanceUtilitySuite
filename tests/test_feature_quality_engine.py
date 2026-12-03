from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest

from core.services.trading.feature_models import (
    FeatureSnapshot,
    MarketRegime,
    MomentumState,
    TechnicalFeatures,
    TrendDirection,
)
from core.services.trading.feature_quality_engine import (
    FeatureQualityEngine,
)


def make_market_data(rows=60):
    """Create realistic OHLCV candles for quality tests."""
    dates = pd.date_range(
        "2026-11-01 09:15",
        periods=rows,
        freq="5min",
    )

    close = np.linspace(100, 110, rows)

    return pd.DataFrame(
        {
            "timestamp": dates,
            "open": close - 0.5,
            "high": close + 1.0,
            "low": close - 1.0,
            "close": close,
            "volume": [1000] * rows,
        }
    )


def make_features(
    *,
    trend=TrendDirection.BULLISH,
    momentum=MomentumState.STRONG_POSITIVE,
    volatility=None,
    market_regime=MarketRegime.BULLISH,
    volume_ratio=1.5,
):
    """Create a feature snapshot for quality tests."""
    technical = TechnicalFeatures(
        trend=trend,
        momentum=momentum,
        volatility=volatility,
        market_regime=market_regime,
        volume_ratio=volume_ratio,
        relative_strength=65.0,
        support=100.0,
        resistance=115.0,
    )

    return FeatureSnapshot(
        technical=technical,
        feature_quality_score=0.0,
    )


@pytest.fixture
def engine():
    return FeatureQualityEngine()


def test_complete_market_data_has_high_quality(engine):
    data = make_market_data(rows=60)
    features = make_features()

    result = engine.evaluate(
        market_data=data,
        technical_features=features.technical,
        interval="5m",
    )

    assert 80 <= result.score <= 100
    assert result.candle_count == 60
    assert result.score <= 100
    assert result.score >= 0


def test_insufficient_candles_reduce_quality(engine):
    data = make_market_data(rows=20)
    features = make_features()

    result = engine.evaluate(
        market_data=data,
        technical_features=features.technical,
        interval="5m",
    )

    assert result.score < 100
    assert result.candle_count == 20
    assert any("candle" in reason.lower() for reason in result.reasons)


def test_missing_ohlcv_values_reduce_quality(engine):
    data = make_market_data(rows=60)
    data.loc[0:9, "volume"] = np.nan
    features = make_features()

    result = engine.evaluate(
        market_data=data,
        technical_features=features.technical,
        interval="5m",
    )

    assert result.score < 100
    assert result.score >= 0


def test_missing_indicators_reduce_quality(engine):
    data = make_market_data(rows=60)

    features = make_features(
        trend=TrendDirection.UNKNOWN,
        momentum=MomentumState.UNKNOWN,
        market_regime=MarketRegime.UNKNOWN,
        volume_ratio=None,
    )

    result = engine.evaluate(
        market_data=data,
        technical_features=features.technical,
        interval="5m",
    )

    assert result.score < 100
    assert result.score >= 0


def test_invalid_volume_data_reduces_quality(engine):
    data = make_market_data(rows=60)
    data.loc[10, "volume"] = -100

    features = make_features()

    result = engine.evaluate(
        market_data=data,
        technical_features=features.technical,
        interval="5m",
    )

    assert result.score < 100


def test_empty_market_data_returns_zero_quality(engine):
    data = pd.DataFrame(
        columns=[
            "timestamp",
            "open",
            "high",
            "low",
            "close",
            "volume",
        ]
    )

    features = make_features()

    result = engine.evaluate(
        market_data=data,
        technical_features=features.technical,
        interval="5m",
    )

    assert result.score == 0
    assert result.candle_count == 0


def test_quality_score_is_always_within_bounds(engine):
    data = make_market_data(rows=60)
    features = make_features()

    result = engine.evaluate(
        market_data=data,
        technical_features=features.technical,
        interval="5m",
    )

    assert 0 <= result.score <= 100


def test_missing_required_columns_are_handled(engine):
    data = make_market_data(rows=60)
    data = data.drop(columns=["volume"])

    features = make_features()

    result = engine.evaluate(
        market_data=data,
        technical_features=features.technical,
        interval="5m",
    )

    assert result.score < 100
    assert result.score >= 0


def test_invalid_ohlc_relationships_reduce_quality(engine):
    data = make_market_data(rows=60)
    data.loc[10, "high"] = 90.0

    features = make_features()

    result = engine.evaluate(
        market_data=data,
        technical_features=features.technical,
        interval="5m",
    )

    assert result.score < 100
    assert result.score >= 0


def test_negative_ohlc_prices_reduce_quality(engine):
    data = make_market_data(rows=60)
    data.loc[10, "low"] = -5.0

    features = make_features()

    result = engine.evaluate(
        market_data=data,
        technical_features=features.technical,
        interval="5m",
    )

    assert result.score < 100


def test_duplicate_timestamps_reduce_quality(engine):
    data = make_market_data(rows=60)
    data.loc[10, "timestamp"] = data.loc[9, "timestamp"]

    features = make_features()

    result = engine.evaluate(
        market_data=data,
        technical_features=features.technical,
        interval="5m",
    )

    assert result.score < 100


def test_out_of_order_timestamps_reduce_quality(engine):
    data = make_market_data(rows=60)

    timestamp_10 = data.loc[10, "timestamp"]
    timestamp_11 = data.loc[11, "timestamp"]

    data.loc[10, "timestamp"] = timestamp_11
    data.loc[11, "timestamp"] = timestamp_10

    features = make_features()

    result = engine.evaluate(
        market_data=data,
        technical_features=features.technical,
        interval="5m",
    )

    assert result.score < 100


def test_missing_volatility_indicator_reduces_quality(engine):
    data = make_market_data(rows=60)

    missing_features = make_features(volatility=None)
    available_features = make_features(volatility="LOW")

    missing_result = engine.evaluate(
        market_data=data,
        technical_features=missing_features.technical,
        interval="5m",
    )

    available_result = engine.evaluate(
        market_data=data,
        technical_features=available_features.technical,
        interval="5m",
    )

    assert missing_result.score < available_result.score


def test_recently_retrieved_market_data_is_fresh(engine):
    now = datetime(2026, 12, 2, 9, 30, tzinfo=timezone.utc)

    market_data = make_market_data()

    market_data["timestamp"] = pd.date_range(
        end="2026-12-02 14:55:00",
        periods=len(market_data),
        freq="5min",
        tz="Asia/Kolkata",
    )

    result = engine.evaluate(
        market_data=market_data,
        technical_features=make_features().technical,
        retrieved_at=now - timedelta(seconds=30),
        now=now,
    )

    assert result.is_fresh is True
    assert result.freshness_status == "fresh"


def test_old_retrieval_is_marked_stale(engine):
    now = datetime(2026, 12, 2, 9, 30, tzinfo=timezone.utc)

    result = engine.evaluate(
        market_data=make_market_data(),
        technical_features=make_features().technical,
        retrieved_at=now - timedelta(minutes=3),
        now=now,
    )

    assert result.is_fresh is False
    assert result.freshness_status == "stale_market_data"
    assert any("freshness" in reason.lower() for reason in result.reasons)


def test_missing_retrieval_timestamp_is_invalid(engine):
    now = datetime(2026, 12, 2, 9, 30, tzinfo=timezone.utc)

    result = engine.evaluate(
        market_data=make_market_data(),
        technical_features=make_features().technical,
        retrieved_at=None,
        now=now,
    )

    assert result.is_fresh is False
    assert result.freshness_status == "missing_retrieval_timestamp"


def test_future_retrieval_timestamp_is_invalid(engine):
    now = datetime(2026, 12, 2, 9, 30, tzinfo=timezone.utc)

    result = engine.evaluate(
        market_data=make_market_data(),
        technical_features=make_features().technical,
        retrieved_at=now + timedelta(seconds=30),
        now=now,
    )

    assert result.is_fresh is False
    assert result.freshness_status == "future_retrieval_timestamp"


def test_retrieval_timestamp_without_timezone_is_invalid(engine):
    now = datetime(2026, 12, 2, 9, 30, tzinfo=timezone.utc)
    retrieved_at = datetime(2026, 12, 2, 9, 29)

    result = engine.evaluate(
        market_data=make_market_data(),
        technical_features=make_features().technical,
        retrieved_at=retrieved_at,
        now=now,
    )

    assert result.is_fresh is False
    assert result.freshness_status == "timezone_missing_from_timestamp"


def test_fresh_intraday_candle_is_accepted(engine):
    now = datetime(2026, 12, 2, 9, 30, tzinfo=timezone.utc)

    data = pd.DataFrame({
        "timestamp": [
            pd.Timestamp("2026-12-02 14:55:00", tz="Asia/Kolkata")
        ]
    })

    is_fresh, status = engine._check_candle_freshness(
        market_data=data,
        interval="5m",
        now=now,
    )

    assert is_fresh is True
    assert status == "fresh"


def test_stale_intraday_candle_is_rejected(engine):
    now = datetime(2026, 12, 2, 9, 30, tzinfo=timezone.utc)

    data = pd.DataFrame({
        "timestamp": [
            pd.Timestamp("2026-12-02 14:30:00", tz="Asia/Kolkata")
        ]
    })

    is_fresh, status = engine._check_candle_freshness(
        market_data=data,
        interval="5m",
        now=now,
    )

    assert is_fresh is False
    assert status == "stale_candle_during_market_hours"


def test_future_candle_timestamp_is_rejected(engine):
    now = datetime(2026, 12, 2, 9, 30, tzinfo=timezone.utc)

    data = pd.DataFrame({
        "timestamp": [
            pd.Timestamp("2026-12-02 15:05:00", tz="Asia/Kolkata")
        ]
    })

    is_fresh, status = engine._check_candle_freshness(
        market_data=data,
        interval="5m",
        now=now,
    )

    assert is_fresh is False
    assert status == "future_candle_timestamp"


def test_final_candle_is_accepted_after_market_close(engine):
    now = datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)

    data = pd.DataFrame({
        "timestamp": [
            pd.Timestamp("2026-12-02 15:25:00", tz="Asia/Kolkata")
        ]
    })

    is_fresh, status = engine._check_candle_freshness(
        market_data=data,
        interval="5m",
        now=now,
    )

    assert is_fresh is True
    assert status == "fresh_after_market_close"


def test_missing_final_candle_is_rejected_after_market_close(engine):
    now = datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)

    data = pd.DataFrame({
        "timestamp": [
            pd.Timestamp("2026-12-02 15:20:00", tz="Asia/Kolkata")
        ]
    })

    is_fresh, status = engine._check_candle_freshness(
        market_data=data,
        interval="5m",
        now=now,
    )

    assert is_fresh is False
    assert status == "final_session_candle_missing"


def test_weekend_candles_are_rejected(engine):
    # Saturday, December 5, 2026, at 10:00 IST.
    now = datetime(2026, 12, 5, 4, 30, tzinfo=timezone.utc)

    data = pd.DataFrame({
        "timestamp": [
            pd.Timestamp("2026-12-04 15:25:00", tz="Asia/Kolkata")
        ]
    })

    is_fresh, status = engine._check_candle_freshness(
        market_data=data,
        interval="5m",
        now=now,
    )

    assert is_fresh is False
    assert status == "outside_market_hours_session_unverified"


def test_daily_candle_freshness_is_unverified(engine):
    now = datetime(2026, 12, 2, 9, 30, tzinfo=timezone.utc)

    data = pd.DataFrame({
        "timestamp": [
            pd.Timestamp("2026-12-02 09:15:00", tz="Asia/Kolkata")
        ]
    })

    is_fresh, status = engine._check_candle_freshness(
        market_data=data,
        interval="1d",
        now=now,
    )

    assert is_fresh is False
    assert status == "daily_candle_freshness_unverified"


def test_unsupported_interval_is_rejected(engine):
    now = datetime(2026, 12, 2, 9, 30, tzinfo=timezone.utc)

    data = pd.DataFrame({
        "timestamp": [
            pd.Timestamp("2026-12-02 14:55:00", tz="Asia/Kolkata")
        ]
    })

    is_fresh, status = engine._check_candle_freshness(
        market_data=data,
        interval="2m",
        now=now,
    )

    assert is_fresh is False
    assert status == "unsupported_candle_interval"

@pytest.mark.parametrize(
    "interval",
    ["1m", "3m", "10m", "15m", "30m", "1h"],
)
def test_unverified_intervals_are_rejected(engine, interval):
    now = datetime(2026, 12, 2, 9, 30, tzinfo=timezone.utc)

    data = pd.DataFrame({
        "timestamp": [
            pd.Timestamp("2026-12-02 14:55:00", tz="Asia/Kolkata")
        ]
    })

    is_fresh, status = engine._check_candle_freshness(
        market_data=data,
        interval=interval,
        now=now,
    )

    assert is_fresh is False
    assert status == "unverified_candle_interval"

def test_incomplete_intraday_candle_is_rejected(engine):
    # 14:59 IST. The 14:55 five-minute candle
    # will not complete until 15:00 IST.
    now = datetime(2026, 12, 2, 9, 29, tzinfo=timezone.utc)

    data = pd.DataFrame({
        "timestamp": [
            pd.Timestamp("2026-12-02 14:55:00", tz="Asia/Kolkata")
        ]
    })

    is_fresh, status = engine._check_candle_freshness(
        market_data=data,
        interval="5m",
        now=now,
    )

    assert is_fresh is False
    assert status == "incomplete_candle"

def test_completed_intraday_candle_is_accepted_at_close_time(engine):
    # 15:00 IST. The 14:55 five-minute candle is now complete.
    now = datetime(2026, 12, 2, 9, 30, tzinfo=timezone.utc)

    data = pd.DataFrame({
        "timestamp": [
            pd.Timestamp("2026-12-02 14:55:00", tz="Asia/Kolkata")
        ]
    })

    is_fresh, status = engine._check_candle_freshness(
        market_data=data,
        interval="5m",
        now=now,
    )

    assert is_fresh is True
    assert status == "fresh"