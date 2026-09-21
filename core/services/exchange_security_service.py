"""
Finance Utility Suite
Exchange Security Database Service

Phase 3B
--------
Persists the unified exchange master into PostgreSQL.

Responsibilities:
- Dry-run validation
- Insert new exchange security records
- Update existing records
- Preserve historical trading dates
- Handle NULL security codes safely
- Transactional database writes
- Import statistics
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.database import SessionLocal
from backend.models.exchange_security import ExchangeSecurity


@dataclass(slots=True)
class ExchangeUpsertResult:
    """Result returned by an exchange-security upsert."""

    total_records: int = 0
    inserted: int = 0
    updated: int = 0
    skipped: int = 0
    failed: int = 0
    dry_run: bool = False
    errors: list[str] | None = None

    @property
    def successful(self) -> int:
        return self.inserted + self.updated

    @property
    def success_rate(self) -> float:
        if self.total_records == 0:
            return 0.0

        return (
            self.successful
            / self.total_records
            * 100.0
        )


class ExchangeSecurityService:
    """Database persistence service for exchange securities."""

    MODEL_FIELDS = (
        "exchange",
        "trading_date",
        "symbol",
        "series",
        "isin",
        "security_code",
        "security_name",
        "group_code",
        "security_type",
        "var_margin",
        "elm",
        "adhoc_margin",
        "applicable_margin",
        "close_price",
        "turnover",
        "traded_quantity",
        "nse_fo",
        "mtf_eligibility",
        "surveillance_indicator",
        "security_category",
        "source_file",
        "source_type",
        "imported_at",
        "raw_record",
    )

    # ---------------------------------------------------------
    # Public API
    # ---------------------------------------------------------

    @classmethod
    def upsert(
        cls,
        dataframe: pd.DataFrame,
        *,
        dry_run: bool = False,
        session: Session | None = None,
    ) -> ExchangeUpsertResult:
        """
        Insert or update exchange-security records.

        Identity:
            exchange + trading_date + security_code

        Records without a security_code are matched using:
            exchange + trading_date + symbol + ISIN
        """

        result = ExchangeUpsertResult(
            total_records=(
                len(dataframe)
                if dataframe is not None
                else 0
            ),
            dry_run=dry_run,
            errors=[],
        )

        if dataframe is None or dataframe.empty:
            return result

        prepared = cls._prepare_dataframe(
            dataframe
        )

        if dry_run:
            return cls._dry_run(
                prepared,
                result,
            )

        owns_session = session is None

        if owns_session:
            session = SessionLocal()

        try:
            assert session is not None

            for row_number, (_, row) in enumerate(
                prepared.iterrows(),
                start=1,
            ):
                try:
                    action = cls._upsert_row(
                        session,
                        row,
                    )

                    if action == "inserted":
                        result.inserted += 1

                    elif action == "updated":
                        result.updated += 1

                    elif action == "skipped":
                        result.skipped += 1

                except Exception as exc:
                    result.failed += 1

                    result.errors.append(
                        f"Row {row_number}: {exc}"
                    )

                    # Keep processing remaining rows.
                    continue

            if result.failed:
                session.rollback()
            else:
                session.commit()

        except Exception as exc:
            if session is not None:
                session.rollback()

            result.failed = (
                result.total_records
                - result.successful
                - result.skipped
            )

            result.errors.append(
                f"Transaction failure: {exc}"
            )

        finally:
            if owns_session and session is not None:
                session.close()

        return result

    @classmethod
    def count(
        cls,
        *,
        session: Session | None = None,
    ) -> int:
        """Return total exchange-security rows."""

        owns_session = session is None

        if owns_session:
            session = SessionLocal()

        try:
            assert session is not None

            return len(
                session.execute(
                    select(
                        ExchangeSecurity.id
                    )
                ).all()
            )

        finally:
            if owns_session and session is not None:
                session.close()

    @classmethod
    def count_by_exchange(
        cls,
        *,
        session: Session | None = None,
    ) -> dict[str, int]:
        """Return row counts grouped by exchange."""

        owns_session = session is None

        if owns_session:
            session = SessionLocal()

        try:
            assert session is not None

            rows = session.execute(
                select(
                    ExchangeSecurity.exchange,
                    ExchangeSecurity.id,
                )
            ).all()

            counts: dict[str, int] = {}

            for exchange, _ in rows:
                key = str(exchange).upper()

                counts[key] = (
                    counts.get(key, 0) + 1
                )

            return counts

        finally:
            if owns_session and session is not None:
                session.close()

    @classmethod
    def count_by_date(
        cls,
        *,
        session: Session | None = None,
    ) -> dict[str, int]:
        """Return row counts grouped by trading date."""

        owns_session = session is None

        if owns_session:
            session = SessionLocal()

        try:
            assert session is not None

            rows = session.execute(
                select(
                    ExchangeSecurity.trading_date,
                    ExchangeSecurity.id,
                )
            ).all()

            counts: dict[str, int] = {}

            for trading_date, _ in rows:
                key = str(trading_date)

                counts[key] = (
                    counts.get(key, 0) + 1
                )

            return counts

        finally:
            if owns_session and session is not None:
                session.close()

    # ---------------------------------------------------------
    # Row upsert
    # ---------------------------------------------------------

    @classmethod
    def _upsert_row(
        cls,
        session: Session,
        row: pd.Series,
    ) -> str:
        exchange = cls._string(
            row.get("exchange")
        )

        trading_date = cls._date(
            row.get("trading_date")
        )

        symbol = cls._string(
            row.get("symbol")
        )

        security_code = cls._string(
            row.get("security_code")
        )

        isin = cls._string(
            row.get("isin")
        )

        if not exchange:
            return "skipped"

        if not trading_date:
            return "skipped"

        if not symbol:
            return "skipped"

        existing = cls._find_existing(
            session=session,
            exchange=exchange,
            trading_date=trading_date,
            symbol=symbol,
            security_code=security_code,
            isin=isin,
        )

        values = cls._row_values(
            row
        )

        if existing is None:
            record = ExchangeSecurity(
                **values
            )

            session.add(record)

            return "inserted"

        changed = False

        for field, value in values.items():
            if field == "id":
                continue

            if value is None:
                continue

            current = getattr(
                existing,
                field,
                None,
            )

            if cls._different(
                current,
                value,
            ):
                setattr(
                    existing,
                    field,
                    value,
                )

                changed = True

        return (
            "updated"
            if changed
            else "skipped"
        )

    @classmethod
    def _find_existing(
        cls,
        *,
        session: Session,
        exchange: str,
        trading_date: date,
        symbol: str,
        security_code: str,
        isin: str,
    ) -> ExchangeSecurity | None:
        # -----------------------------------------------------
        # Strongest identity:
        #
        # exchange + date + security_code
        # -----------------------------------------------------

        if security_code:
            stmt = select(
                ExchangeSecurity
            ).where(
                ExchangeSecurity.exchange
                == exchange,
                ExchangeSecurity.trading_date
                == trading_date,
                ExchangeSecurity.security_code
                == security_code,
            )

            return session.execute(
                stmt
            ).scalar_one_or_none()

        # -----------------------------------------------------
        # Fallback for records without a code:
        #
        # exchange + date + symbol + ISIN
        # -----------------------------------------------------

        if isin:
            stmt = select(
                ExchangeSecurity
            ).where(
                ExchangeSecurity.exchange
                == exchange,
                ExchangeSecurity.trading_date
                == trading_date,
                ExchangeSecurity.symbol
                == symbol,
                ExchangeSecurity.isin
                == isin,
                ExchangeSecurity.security_code
                .is_(None),
            )

            return session.execute(
                stmt
            ).scalar_one_or_none()

        # -----------------------------------------------------
        # Last-resort identity for code-less records.
        # -----------------------------------------------------

        stmt = select(
            ExchangeSecurity
        ).where(
            ExchangeSecurity.exchange
            == exchange,
            ExchangeSecurity.trading_date
            == trading_date,
            ExchangeSecurity.symbol
            == symbol,
            ExchangeSecurity.security_code
            .is_(None),
        )

        return session.execute(
            stmt
        ).scalar_one_or_none()

    # ---------------------------------------------------------
    # Dry run
    # ---------------------------------------------------------

    @classmethod
    def _dry_run(
        cls,
        dataframe: pd.DataFrame,
        result: ExchangeUpsertResult,
    ) -> ExchangeUpsertResult:
        """Validate records without database writes."""

        for _, row in dataframe.iterrows():
            exchange = cls._string(
                row.get("exchange")
            )

            trading_date = cls._date(
                row.get("trading_date")
            )

            symbol = cls._string(
                row.get("symbol")
            )

            if not exchange:
                result.skipped += 1
                continue

            if not trading_date:
                result.skipped += 1
                continue

            if not symbol:
                result.skipped += 1
                continue

            result.inserted += 1

        return result

    # ---------------------------------------------------------
    # Data preparation
    # ---------------------------------------------------------

    @classmethod
    def _prepare_dataframe(
        cls,
        dataframe: pd.DataFrame,
    ) -> pd.DataFrame:
        result = dataframe.copy()

        for field in cls.MODEL_FIELDS:
            if field not in result.columns:
                result[field] = None

        result["exchange"] = result[
            "exchange"
        ].apply(cls._string)

        result["symbol"] = result[
            "symbol"
        ].apply(cls._string)

        result["isin"] = result[
            "isin"
        ].apply(cls._string)

        result["security_code"] = result[
            "security_code"
        ].apply(cls._string)

        result["trading_date"] = result[
            "trading_date"
        ].apply(cls._date)

        result["imported_at"] = result[
            "imported_at"
        ].apply(
            lambda value: (
                value
                if isinstance(
                    value,
                    datetime,
                )
                else datetime.utcnow()
            )
        )

        return result[
            list(cls.MODEL_FIELDS)
        ].copy()

    @classmethod
    def _row_values(
        cls,
        row: pd.Series,
    ) -> dict[str, Any]:
        values: dict[str, Any] = {}

        for field in cls.MODEL_FIELDS:
            value = row.get(field)

            if field in {
                "exchange",
                "symbol",
                "series",
                "isin",
                "security_code",
                "security_name",
                "group_code",
                "security_type",
                "nse_fo",
                "mtf_eligibility",
                "surveillance_indicator",
                "security_category",
                "source_file",
                "source_type",
                "raw_record",
            }:
                value = cls._string_or_none(
                    value
                )

            elif field in {
                "var_margin",
                "elm",
                "adhoc_margin",
                "applicable_margin",
                "close_price",
                "turnover",
                "traded_quantity",
            }:
                value = cls._number_or_none(
                    value
                )

            elif field == "trading_date":
                value = cls._date(value)

            elif field == "imported_at":
                if not isinstance(
                    value,
                    datetime,
                ):
                    value = datetime.utcnow()

            values[field] = value

        return values

    # ---------------------------------------------------------
    # Normalization helpers
    # ---------------------------------------------------------

    @staticmethod
    def _string(
        value: Any,
    ) -> str:
        if value is None:
            return ""

        try:
            if pd.isna(value):
                return ""
        except (
            TypeError,
            ValueError,
        ):
            pass

        text = str(value).strip()

        if text.lower() in {
            "",
            "nan",
            "none",
            "null",
        }:
            return ""

        return text

    @classmethod
    def _string_or_none(
        cls,
        value: Any,
    ) -> str | None:
        text = cls._string(value)

        return text or None

    @staticmethod
    def _date(
        value: Any,
    ) -> date | None:
        if value is None:
            return None

        if isinstance(
            value,
            datetime,
        ):
            return value.date()

        if isinstance(
            value,
            date,
        ):
            return value

        try:
            parsed = pd.to_datetime(
                value,
                errors="coerce",
            )

            if pd.isna(parsed):
                return None

            return parsed.date()

        except (
            TypeError,
            ValueError,
        ):
            return None

    @staticmethod
    def _number_or_none(
        value: Any,
    ) -> float | None:
        if value is None:
            return None

        try:
            if pd.isna(value):
                return None
        except (
            TypeError,
            ValueError,
        ):
            pass

        try:
            number = float(
                str(value)
                .replace(",", "")
                .replace("%", "")
                .strip()
            )

            if pd.isna(number):
                return None

            return number

        except (
            TypeError,
            ValueError,
        ):
            return None

    @staticmethod
    def _different(
        current: Any,
        incoming: Any,
    ) -> bool:
        if current is None and incoming is None:
            return False

        if isinstance(
            current,
            float,
        ) and isinstance(
            incoming,
            float,
        ):
            return abs(
                current - incoming
            ) > 1e-12

        return current != incoming