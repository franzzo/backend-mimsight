"""Add PRODUCT_COVERAGE and PRODUCT_CAPABILITIES to templatetype enum.

Completes the PLATFORM_ADMIN onboarding sequence by adding ingestion template
types for the two remaining coverage tables:
  - PRODUCT_COVERAGE  → product_commodity_coverages / product_geography_coverages
                        / product_datatype_coverages
  - PRODUCT_CAPABILITIES → product_capabilities

Revision ID: p29a1b2c3d4e5
Revises: 3c8f2d17a4d0
Create Date: 2026-03-09
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p29a1b2c3d4e5"
down_revision: str | tuple | None = "3c8f2d17a4d0"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    # PostgreSQL requires ALTER TYPE ADD VALUE outside a transaction block.
    # Alembic wraps migrations in transactions by default — COMMIT first.
    op.execute(sa.text("COMMIT"))
    op.execute(sa.text(
        "ALTER TYPE templatetype ADD VALUE IF NOT EXISTS 'PRODUCT_COVERAGE'"
    ))
    op.execute(sa.text(
        "ALTER TYPE templatetype ADD VALUE IF NOT EXISTS 'PRODUCT_CAPABILITIES'"
    ))


def downgrade() -> None:
    # PostgreSQL does not support removing enum values once added.
    # To fully downgrade: recreate the enum without these values (complex).
    # Document and skip — operators should roll back the application code instead.
    pass
