"""Extend overlapdimension enum with PRICING_MODEL and LICENSE_STRUCTURE.

Revision ID: p130a1b2c3d4e5
Revises: p129a1b2c3d4e5
Create Date: 2026-05-28

Why:
    The overlap engine now detects PRICING_MODEL and LICENSE_STRUCTURE matches
    between subscription pairs.  When a match is detected, a granular
    OverlapCoverageDetail record is stored with the new dimension value,
    making pricing/license overlap queryable via the existing diff/trend APIs.

    ALTER TYPE ADD VALUE cannot run inside a PostgreSQL transaction block and
    this project's env.py wraps all migrations in context.begin_transaction().
    Following the pattern established by p118, we instead CREATE a replacement
    enum type with all values, migrate the one affected column via a USING cast,
    drop the old type, and rename — all within the active transaction.

Affected:
    overlap_coverage_details.dimension — the only column using overlapdimension.
    Existing rows store only COMMODITY, MARKET, or DATATYPE; the USING cast is
    safe because those values exist in both the old and the new type.
"""

from __future__ import annotations

from alembic import op

revision: str = "p130a1b2c3d4e5"
down_revision: str | tuple | None = "p129a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    op.execute(
        "CREATE TYPE overlapdimension_new AS ENUM "
        "('COMMODITY', 'MARKET', 'DATATYPE', 'PRICING_MODEL', 'LICENSE_STRUCTURE')"
    )
    op.execute(
        "ALTER TABLE overlap_coverage_details"
        " ALTER COLUMN dimension TYPE overlapdimension_new"
        " USING dimension::text::overlapdimension_new"
    )
    op.execute("DROP TYPE overlapdimension")
    op.execute("ALTER TYPE overlapdimension_new RENAME TO overlapdimension")


def downgrade() -> None:
    # Remove PRICING_MODEL and LICENSE_STRUCTURE — restore the 3-value type.
    # Any rows with the new values would be orphaned; in practice they only exist
    # when the application code is also rolled back, so the USING cast is safe.
    op.execute(
        "CREATE TYPE overlapdimension_old AS ENUM ('COMMODITY', 'MARKET', 'DATATYPE')"
    )
    op.execute(
        "ALTER TABLE overlap_coverage_details"
        " ALTER COLUMN dimension TYPE overlapdimension_old"
        " USING dimension::text::overlapdimension_old"
    )
    op.execute("DROP TYPE overlapdimension")
    op.execute("ALTER TYPE overlapdimension_old RENAME TO overlapdimension")
