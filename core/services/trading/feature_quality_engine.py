from __future__ import annotations

from datetime import datetime, timedelta, timezone

from dataclasses import dataclass

import numpy as np
import pandas as pd

from core.services.trading.feature_models import TechnicalFeatures


@dataclass(frozen=True)
class FeatureQualityResult:
    """Transparent assessment of market-data feature quality."""

    score: float
    candle_count: int
    reasons: tuple[str, ...]
    is_fresh: bool = True
    freshness_status: str = "not_checked"


class FeatureQualityEngine:
    """
    Evaluate historical candle quality and technical feature availability.

    Score allocation:
        Candle sufficiency and timestamp integrity: 40 points
        OHLC completeness and validity:              25 points
        Indicator availability:                      25 points
        Volume quality:                               10 points
    """

    MINIMUM_CANDLES = 50

    MAX_RETRIEVAL_AGE = timedelta(minutes=2)

    MARKET_TIMEZONE = "Asia/Kolkata"

    MARKET_OPEN = (9, 15)
    MARKET_CLOSE = (15, 30)

    INTERVAL_MINUTES = {
        "1m": 1,
        "3m": 3,
        "5m": 5,
        "10m": 10,
        "15m": 15,
        "30m": 30,
        "1h": 60,
    }

    VALIDATED_INTERVALS = frozenset({"5m"})

    REQUIRED_OHLC_COLUMNS = (
        "open",
        "high",
        "low",
        "close",
    )

    @staticmethod
    def _check_retrieval_freshness(
        retrieved_at: datetime | None,
        now: datetime | None = None,
    ) -> tuple[bool, str]:
        """Validate how recently market data was retrieved."""

        if retrieved_at is None:
            return False, "missing_retrieval_timestamp"

        if not isinstance(retrieved_at, datetime):
            return False, "invalid_retrieval_timestamp"

        current_time = now or datetime.now(timezone.utc)

        if (
            retrieved_at.utcoffset() is None
            or current_time.utcoffset() is None
        ):
            return False, "timezone_missing_from_timestamp"

        retrieved_time = retrieved_at.astimezone(timezone.utc)
        current_time = current_time.astimezone(timezone.utc)

        age = current_time - retrieved_time

        if age.total_seconds() < 0:
            return False, "future_retrieval_timestamp"

        if age > FeatureQualityEngine.MAX_RETRIEVAL_AGE:
            return False, "stale_market_data"

        return True, "fresh"


    @staticmethod
    def _check_candle_freshness(
        market_data: pd.DataFrame,
        interval: str,
        now: datetime | None = None,
    ) -> tuple[bool, str]:
        """Validate candle freshness against the Indian market session."""

        if market_data.empty:
            return False, "no_candles_available"

        if "timestamp" not in market_data.columns:
            return False, "missing_candle_timestamp"

        current_time = pd.Timestamp(
            now or datetime.now(timezone.utc)
        )

        if current_time.tzinfo is None:
            return False, "timezone_missing_from_current_time"

        current_time = current_time.tz_convert("Asia/Kolkata")

        timestamps = pd.to_datetime(
            market_data["timestamp"],
            errors="coerce",
        )

        if timestamps.isna().any():
            return False, "invalid_candle_timestamp"

        if timestamps.dt.tz is None:
            timestamps = timestamps.dt.tz_localize(
                "Asia/Kolkata",
                ambiguous="NaT",
                nonexistent="NaT",
            )
        else:
            timestamps = timestamps.dt.tz_convert("Asia/Kolkata")

        if timestamps.isna().any():
            return False, "invalid_candle_timestamp"

        latest_candle = timestamps.max()

        if latest_candle > current_time:
            return False, "future_candle_timestamp"

        # Daily candle freshness requires exchange-session
        # and holiday-calendar validation, which is not
        # implemented yet. Fail closed for now.
        if interval == "1d":
            return False, "daily_candle_freshness_unverified"

        interval_minutes = FeatureQualityEngine.INTERVAL_MINUTES.get(
            interval
        )

        if interval_minutes is None:
            return False, "unsupported_candle_interval"

        if interval not in FeatureQualityEngine.VALIDATED_INTERVALS:
            return False, "unverified_candle_interval"

        market_open = current_time.replace(
            hour=9,
            minute=15,
            second=0,
            microsecond=0,
        )

        market_close = current_time.replace(
            hour=15,
            minute=30,
            second=0,
            microsecond=0,
        )

        is_weekday = current_time.weekday() < 5

        if not is_weekday:
            return False, "outside_market_hours_session_unverified"

        # During the trading session, allow a reasonable
        # delay based on the requested candle interval.
        if market_open <= current_time < market_close:

            # Reject a candle that has not completed yet.
            candle_close_time = latest_candle + timedelta(
                minutes=interval_minutes
            )

            if candle_close_time > current_time:
                return False, "incomplete_candle"

            allowed_age = timedelta(
                minutes=max(interval_minutes * 3, 15)
            )

            candle_age = current_time - latest_candle

            if candle_age > allowed_age:
                return False, "stale_candle_during_market_hours"

            return True, "fresh"

        # After market close, accept only the final candle
        # from the current trading date.
        if current_time >= market_close:
            expected_final_candle = market_close - timedelta(
                minutes=interval_minutes
            )

            if latest_candle.date() != current_time.date():
                return False, "previous_session_candle_unverified"

            if latest_candle != expected_final_candle:
                return False, "final_session_candle_missing"

            return True, "fresh_after_market_close"

        # Before market opens, the previous session could
        # have been affected by an exchange holiday.
        return False, "previous_session_candle_unverified"

    def evaluate(
        self,
        *,
        market_data: pd.DataFrame,
        technical_features: TechnicalFeatures,
        interval: str = "5m",
        retrieved_at: datetime | None = None,
        now: datetime | None = None,
    ) -> FeatureQualityResult:
        """Calculate a quality score between 0 and 100."""


        retrieval_is_fresh, retrieval_status = (
            self._check_retrieval_freshness(
                retrieved_at=retrieved_at,
                now=now,
            )
        )

        data = market_data.copy()
        data.columns = [
            str(column).strip().lower()
            for column in data.columns
        ]

        candle_is_fresh, candle_status = (
            self._check_candle_freshness(
                market_data=data,
                interval=interval,
                now=now,
            )
        )

        is_fresh = retrieval_is_fresh and candle_is_fresh

        freshness_status = (
            retrieval_status
            if not retrieval_is_fresh
            else candle_status
        )

        reasons: list[str] = []

        if not retrieval_is_fresh:
            reasons.append(
                "Market data retrieval freshness check failed: "
                f"{retrieval_status}."
            )

        if not candle_is_fresh:
            reasons.append(
                "Market candle freshness check failed: "
                f"{candle_status}."
            )

        if market_data.empty:
            reasons.append("No market candles available.")

            return FeatureQualityResult(
                score=0.0,
                candle_count=0,
                reasons=tuple(reasons),
                is_fresh=False,
                freshness_status=freshness_status,
            )

            reasons.append("No market candles available.")

            return FeatureQualityResult(
                score=0.0,
                candle_count=0,
                reasons=tuple(reasons),
                is_fresh=is_fresh,
                freshness_status=freshness_status,
            )

        candle_count = len(data)

        valid_timestamps = self._validate_timestamps(
            data,
            reasons,
        )

        valid_candle_count = int(valid_timestamps.sum())

        candle_score = min(
            valid_candle_count / self.MINIMUM_CANDLES,
            1.0,
        ) * 40.0

        if valid_candle_count < self.MINIMUM_CANDLES:
            reasons.append(
                f"Insufficient valid candle history: "
                f"{valid_candle_count}/{self.MINIMUM_CANDLES} candles."
            )

        completeness_score = self._completeness_score(
            data,
            reasons,
        )

        indicator_score = self._indicator_score(
            technical_features,
            reasons,
        )

        volume_score = self._volume_score(
            data,
            reasons,
        )

        total = (
            candle_score
            + completeness_score
            + indicator_score
            + volume_score
        )

        return FeatureQualityResult(
            score=round(max(0.0, min(total, 100.0)), 2),
            candle_count=candle_count,
            reasons=tuple(reasons),
            is_fresh=is_fresh,
            freshness_status=freshness_status,
        )

    def _validate_timestamps(
        self,
        data: pd.DataFrame,
        reasons: list[str],
    ) -> pd.Series:
        """Reject missing, duplicate and out-of-order candle timestamps."""

        if "timestamp" not in data.columns:
            reasons.append("Candle timestamp column is missing.")
            return pd.Series(False, index=data.index)

        timestamps = pd.to_datetime(
            data["timestamp"],
            errors="coerce",
        )

        if timestamps.dt.tz is None:
            timestamps = timestamps.dt.tz_localize(
                "Asia/Kolkata",
                ambiguous="NaT",
                nonexistent="NaT",
            )
        else:
            timestamps = timestamps.dt.tz_convert("Asia/Kolkata")

        timestamps = timestamps.dt.tz_convert("UTC")

        valid = timestamps.notna()

        if not valid.all():
            reasons.append("Candle timestamps contain invalid values.")

        duplicates = timestamps.duplicated(keep=False) & valid

        if duplicates.any():
            reasons.append("Duplicate candle timestamps detected.")

        chronological = timestamps.diff().gt(pd.Timedelta(0))
        chronological.iloc[0] = True

        out_of_order = ~chronological & valid

        if out_of_order.any():
            reasons.append("Out-of-order candle timestamps detected.")

        return valid & ~duplicates & chronological

    def _completeness_score(
        self,
        data: pd.DataFrame,
        reasons: list[str],
    ) -> float:
        """Measure complete and structurally valid OHLC candles."""

        available = [
            column
            for column in self.REQUIRED_OHLC_COLUMNS
            if column in data.columns
        ]

        if len(available) != len(self.REQUIRED_OHLC_COLUMNS):
            missing = sorted(
                set(self.REQUIRED_OHLC_COLUMNS) - set(available)
            )
            reasons.append(
                f"Missing required OHLC columns: {', '.join(missing)}."
            )

        if not available:
            return 0.0

        numeric = data[available].apply(
            pd.to_numeric,
            errors="coerce",
        ).replace([np.inf, -np.inf], np.nan)

        if len(available) != len(self.REQUIRED_OHLC_COLUMNS):
            return 0.0

        open_price = numeric["open"]
        high_price = numeric["high"]
        low_price = numeric["low"]
        close_price = numeric["close"]

        complete = numeric.notna().all(axis=1)

        positive = (
            (open_price > 0)
            & (high_price > 0)
            & (low_price > 0)
            & (close_price > 0)
        )

        valid_relationships = (
            (high_price >= open_price)
            & (high_price >= low_price)
            & (high_price >= close_price)
            & (low_price <= open_price)
            & (low_price <= close_price)
        )

        valid = complete & positive & valid_relationships

        if not valid.all():
            reasons.append(
                "OHLC candles contain missing, non-positive, "
                "or inconsistent price values."
            )

        return float(valid.mean()) * 25.0

    def _indicator_score(
        self,
        features: TechnicalFeatures,
        reasons: list[str],
    ) -> float:
        """Measure availability of important technical indicators."""

        indicators = {
            "trend": self._known(features.trend),
            "momentum": self._known(features.momentum),
            "volatility": self._known(features.volatility),
            "market regime": self._known(features.market_regime),
            "relative strength": self._valid_number(
                features.relative_strength
            ),
            "support": self._valid_number(features.support),
            "resistance": self._valid_number(features.resistance),
            "volume ratio": self._valid_number(features.volume_ratio),
        }

        available = sum(indicators.values())
        total = len(indicators)

        missing = [
            name
            for name, is_available in indicators.items()
            if not is_available
        ]

        if missing:
            reasons.append(
                "Unavailable indicators: "
                + ", ".join(missing)
                + "."
            )

        return available / total * 25.0

    def _volume_score(
        self,
        data: pd.DataFrame,
        reasons: list[str],
    ) -> float:
        """Measure whether volume data is present and usable."""

        if "volume" not in data.columns:
            reasons.append("Volume column is unavailable.")
            return 0.0

        volume = pd.to_numeric(
            data["volume"],
            errors="coerce",
        ).replace([np.inf, -np.inf], np.nan)

        valid = volume.notna() & (volume >= 0)

        if not valid.all():
            reasons.append("Volume data contains invalid values.")

        return float(valid.mean()) * 10.0

    @staticmethod
    def _known(value: object) -> bool:
        """Return False for missing or UNKNOWN enum values."""

        if value is None:
            return False

        name = getattr(value, "name", None)

        if name is not None:
            return name.upper() != "UNKNOWN"

        raw_value = getattr(value, "value", value)

        return str(raw_value).upper() != "UNKNOWN"

    @staticmethod
    def _valid_number(value: object) -> bool:
        """Check that an optional indicator is finite and numeric."""

        if value is None:
            return False

        try:
            return bool(np.isfinite(float(value)))
        except (TypeError, ValueError):
            return False