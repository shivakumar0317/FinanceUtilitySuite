"""
Exchange security master database model.

Finance Utility Suite
Phase 3
"""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (
    Date,
    DateTime,
    Float,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from backend.database import Base


class ExchangeSecurity(Base):
    """
    Normalized NSE/BSE exchange security snapshot.

    A record represents one security identity for one exchange
    and one trading date.

    Security identity is primarily based on security_code where
    available. Symbol and ISIN remain searchable attributes and
    are not used as the sole database identity.

    Historical trading dates are intentionally preserved.
    """

    __tablename__ = "exchange_securities"

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        autoincrement=True,
    )

    # ---------------------------------------------------------
    # Exchange identity
    # ---------------------------------------------------------

    exchange: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
    )

    trading_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
    )

    symbol: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        index=True,
    )

    series: Mapped[str | None] = mapped_column(
        String(20),
        nullable=True,
    )

    isin: Mapped[str | None] = mapped_column(
        String(20),
        nullable=True,
        index=True,
    )

    security_code: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
        index=True,
    )

    security_name: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    group_code: Mapped[str | None] = mapped_column(
        String(20),
        nullable=True,
    )

    security_type: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
    )

    # ---------------------------------------------------------
    # Risk / margin information
    # ---------------------------------------------------------

    var_margin: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    elm: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    adhoc_margin: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    applicable_margin: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    # ---------------------------------------------------------
    # Market information
    # ---------------------------------------------------------

    close_price: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    turnover: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    traded_quantity: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    # ---------------------------------------------------------
    # Eligibility / classification
    # ---------------------------------------------------------

    nse_fo: Mapped[str | None] = mapped_column(
        String(5),
        nullable=True,
    )

    mtf_eligibility: Mapped[str | None] = mapped_column(
        String(5),
        nullable=True,
    )

    surveillance_indicator: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    security_category: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    # ---------------------------------------------------------
    # Traceability
    # ---------------------------------------------------------

    source_file: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
    )

    source_type: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    imported_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=datetime.utcnow,
    )

    raw_record: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    # ---------------------------------------------------------
    # Constraints / indexes
    # ---------------------------------------------------------

    __table_args__ = (
        # Primary daily identity.
        #
        # Security code is the preferred identity because BSE can
        # legitimately contain multiple securities with the same
        # symbol but different security codes.
        UniqueConstraint(
            "exchange",
            "trading_date",
            "security_code",
            name="uq_exchange_security_date_code",
        ),

        # Fast daily exchange lookup.
        Index(
            "ix_exchange_security_lookup",
            "exchange",
            "trading_date",
            "symbol",
        ),

        # Fast ISIN lookup.
        Index(
            "ix_exchange_security_isin",
            "exchange",
            "trading_date",
            "isin",
        ),

        # Useful for latest-date queries.
        Index(
            "ix_exchange_security_latest",
            "exchange",
            "trading_date",
        ),

        # Useful for MTF/security-code enrichment.
        Index(
            "ix_exchange_security_code",
            "exchange",
            "security_code",
        ),
    )