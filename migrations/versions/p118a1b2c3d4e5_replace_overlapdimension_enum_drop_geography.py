"""Replace overlapdimension PostgreSQL enum — remove stale GEOGRAPHY value.

Revision ID: p118a1b2c3d4e5
Revises: p117a1b2c3d4e5
Create Date: 2026-05-21

Why:
    PostgreSQL has no ALTER TYPE DROP VALUE. Migration p98 renamed
    OverlapDimension.GEOGRAPHY -> MARKET in the Python enum but could not
    remove GEOGRAPHY from the PostgreSQL type. This left a permanent mismatch:
    the DB type accepted GEOGRAPHY while the Python enum did not, causing:
      1. Alembic autogenerate to detect a spurious diff and generate broken
         migrations that attempt to drop GEOGRAPHY (unsupported in PostgreSQL).
      2. A raw-SQL vulnerability: any direct INSERT of GEOGRAPHY would succeed
         at the DB layer but crash with LookupError on the next ORM read.
      3. Permanent developer confusion from seeing GEOGRAPHY in schema dumps.

Approach:
    PostgreSQL does not support DROP VALUE, but it does support creating a new
    enum type, migrating the column to it, dropping the old type, and renaming
    the new type — all within a single transaction. This fully removes GEOGRAPHY
    from the type definition.

Affected:
    overlap_coverage_details.dimension (the only column using overlapdimension).
    All rows already store COMMODITY, MARKET, or DATATYPE (verified by p117).
    The USING cast is safe because no rows contain GEOGRAPHY.
"""

from alembic import op


revision = "p118a1b2c3d4e5"
down_revision = "p117a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Create clean replacement type — no GEOGRAPHY
    op.execute(
        "CREATE TYPE overlapdimension_new AS ENUM ('COMMODITY', 'MARKET', 'DATATYPE')"
    )

    # Migrate the one affected column to the new type.
    # All rows already hold valid values (COMMODITY/MARKET/DATATYPE);
    # the ::text cast is required to bridge between two distinct enum types.
    op.execute(
        "ALTER TABLE overlap_coverage_details"
        " ALTER COLUMN dimension TYPE overlapdimension_new"
        " USING dimension::text::overlapdimension_new"
    )

    # Drop the old type (no longer referenced by any column)
    op.execute("DROP TYPE overlapdimension")

    # Rename so the type matches what SQLAlchemy derives from OverlapDimension
    op.execute("ALTER TYPE overlapdimension_new RENAME TO overlapdimension")


def downgrade() -> None:
    # Restore the 4-value type that existed before this migration
    op.execute(
        "CREATE TYPE overlapdimension_old"
        " AS ENUM ('COMMODITY', 'GEOGRAPHY', 'DATATYPE', 'MARKET')"
    )
    op.execute(
        "ALTER TABLE overlap_coverage_details"
        " ALTER COLUMN dimension TYPE overlapdimension_old"
        " USING dimension::text::overlapdimension_old"
    )
    op.execute("DROP TYPE overlapdimension")
    op.execute("ALTER TYPE overlapdimension_old RENAME TO overlapdimension")
