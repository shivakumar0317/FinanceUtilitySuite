"""
Finance Utility Suite
Phase 3A - PostgreSQL Exchange Security Identity Migration

Changes:

OLD:
    UNIQUE(exchange, trading_date, symbol)

NEW:
    UNIQUE(exchange, trading_date, security_code)

Also expands:
    surveillance_indicator VARCHAR(100) -> VARCHAR(255)
    source_file VARCHAR(255) -> VARCHAR(500)
    source_type VARCHAR(50) -> VARCHAR(100)

No exchange-security rows are deleted.
"""

from __future__ import annotations

from sqlalchemy import inspect, text

from backend.database import engine


TABLE = "exchange_securities"

OLD_CONSTRAINT = "uq_exchange_security_date_symbol"
NEW_CONSTRAINT = "uq_exchange_security_date_code"


def migrate() -> None:
    print("=" * 70)
    print("PHASE 3A - POSTGRESQL EXCHANGE SECURITY MIGRATION")
    print("=" * 70)

    print(f"Database: {engine.url.drivername}")

    if not engine.url.drivername.startswith("postgresql"):
        raise RuntimeError(
            "This migration is intended for PostgreSQL. "
            f"Detected: {engine.url.drivername}"
        )

    inspector = inspect(engine)

    if TABLE not in inspector.get_table_names():
        raise RuntimeError(
            f"Table '{TABLE}' does not exist."
        )

    # ---------------------------------------------------------
    # Current state
    # ---------------------------------------------------------

    with engine.connect() as connection:
        current_count = connection.execute(
            text(
                """
                SELECT COUNT(*)
                FROM exchange_securities
                """
            )
        ).scalar_one()

    print(f"Existing rows: {current_count}")

    # ---------------------------------------------------------
    # Check security-code duplicates before changing
    # the unique constraint.
    # ---------------------------------------------------------

    with engine.connect() as connection:
        duplicates = connection.execute(
            text(
                """
                SELECT
                    exchange,
                    trading_date,
                    security_code,
                    COUNT(*) AS row_count
                FROM exchange_securities
                WHERE security_code IS NOT NULL
                GROUP BY
                    exchange,
                    trading_date,
                    security_code
                HAVING COUNT(*) > 1
                ORDER BY row_count DESC
                """
            )
        ).fetchall()

    if duplicates:
        print()
        print("ERROR: Duplicate security identities found.")
        print(
            "The migration has NOT changed the database."
        )
        print()

        for row in duplicates[:20]:
            print(
                f"  exchange={row[0]} "
                f"date={row[1]} "
                f"code={row[2]} "
                f"rows={row[3]}"
            )

        raise RuntimeError(
            "Cannot create the new security-code unique "
            "constraint while duplicate identities exist."
        )

    print(
        "Security-code duplicate check: PASS"
    )

    # ---------------------------------------------------------
    # Perform migration in one transaction.
    # ---------------------------------------------------------

    with engine.begin() as connection:

        # -----------------------------------------------------
        # Remove old constraint.
        # -----------------------------------------------------

        old_constraint_exists = connection.execute(
            text(
                """
                SELECT 1
                FROM pg_constraint
                WHERE conname = :constraint_name
                AND conrelid = 'exchange_securities'::regclass
                """
            ),
            {
                "constraint_name": OLD_CONSTRAINT,
            },
        ).scalar()

        if old_constraint_exists:
            print(
                f"Dropping old constraint: "
                f"{OLD_CONSTRAINT}"
            )

            connection.execute(
                text(
                    f"""
                    ALTER TABLE exchange_securities
                    DROP CONSTRAINT
                    {OLD_CONSTRAINT}
                    """
                )
            )
        else:
            print(
                "Old symbol-based constraint not found."
            )

        # -----------------------------------------------------
        # Add new constraint.
        # -----------------------------------------------------

        new_constraint_exists = connection.execute(
            text(
                """
                SELECT 1
                FROM pg_constraint
                WHERE conname = :constraint_name
                AND conrelid = 'exchange_securities'::regclass
                """
            ),
            {
                "constraint_name": NEW_CONSTRAINT,
            },
        ).scalar()

        if not new_constraint_exists:
            print(
                f"Creating new constraint: "
                f"{NEW_CONSTRAINT}"
            )

            connection.execute(
                text(
                    f"""
                    ALTER TABLE exchange_securities
                    ADD CONSTRAINT
                    {NEW_CONSTRAINT}
                    UNIQUE (
                        exchange,
                        trading_date,
                        security_code
                    )
                    """
                )
            )
        else:
            print(
                "New security-code constraint already exists."
            )

        # -----------------------------------------------------
        # Expand columns to match the Python model.
        # -----------------------------------------------------

        print(
            "Updating column sizes..."
        )

        connection.execute(
            text(
                """
                ALTER TABLE exchange_securities
                ALTER COLUMN surveillance_indicator
                TYPE VARCHAR(255)
                """
            )
        )

        connection.execute(
            text(
                """
                ALTER TABLE exchange_securities
                ALTER COLUMN source_file
                TYPE VARCHAR(500)
                """
            )
        )

        connection.execute(
            text(
                """
                ALTER TABLE exchange_securities
                ALTER COLUMN source_type
                TYPE VARCHAR(100)
                """
            )
        )

    # ---------------------------------------------------------
    # Final verification
    # ---------------------------------------------------------

    inspector = inspect(engine)

    unique_constraints = (
        inspector.get_unique_constraints(
            TABLE
        )
    )

    indexes = inspector.get_indexes(
        TABLE
    )

    print()
    print("FINAL UNIQUE CONSTRAINTS:")

    for constraint in unique_constraints:
        print(
            f"  {constraint['name']}: "
            f"{constraint['column_names']}"
        )

    print()
    print("FINAL INDEXES:")

    for index in indexes:
        print(
            f"  {index['name']}: "
            f"{index['column_names']}"
        )

    with engine.connect() as connection:
        final_count = connection.execute(
            text(
                """
                SELECT COUNT(*)
                FROM exchange_securities
                """
            )
        ).scalar_one()

    print()
    print(f"Rows before migration: {current_count}")
    print(f"Rows after migration:  {final_count}")

    if current_count != final_count:
        raise RuntimeError(
            "Row count changed unexpectedly."
        )

    new_constraint = next(
        (
            item
            for item in unique_constraints
            if item["name"] == NEW_CONSTRAINT
        ),
        None,
    )

    if not new_constraint:
        raise RuntimeError(
            "New security-code constraint was not "
            "found after migration."
        )

    expected_columns = [
        "exchange",
        "trading_date",
        "security_code",
    ]

    if new_constraint["column_names"] != expected_columns:
        raise RuntimeError(
            "New constraint has unexpected columns: "
            f"{new_constraint['column_names']}"
        )

    print()
    print("=" * 70)
    print("PHASE 3A MIGRATION COMPLETE")
    print("=" * 70)
    print(
        "Identity: "
        "(exchange, trading_date, security_code)"
    )
    print(
        "Historical rows preserved: YES"
    )
    print(
        "Row count preserved: YES"
    )


if __name__ == "__main__":
    migrate()