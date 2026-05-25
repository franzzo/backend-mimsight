"""Add subscriptions.pricing_model and subscriptions.license_structure (p122).

These fields capture tenant-negotiated actuals at the subscription level,
mirroring the existing criticality_override pattern (p82):

  vendor_products.pricing_model       — catalog default set by platform admin
  subscriptions.pricing_model         — tenant-negotiated actual (this migration)

  vendor_products.license_structure   — catalog default set by platform admin
  subscriptions.license_structure     — tenant-negotiated actual (this migration)

Both are nullable FKs to their respective taxonomy tables with ON DELETE RESTRICT.
NULL means "inherit the product catalog default" — never auto-populated by code.

Revision ID: p122a1b2c3d4e5
Revises: p121a1b2c3d4e5
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p122a1b2c3d4e5"
down_revision: str | tuple | None = "p121a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    op.add_column(
        "subscriptions",
        sa.Column(
            "pricing_model",
            sa.String(100),
            sa.ForeignKey("taxonomy_pricing_models.code", ondelete="RESTRICT"),
            nullable=True,
        ),
    )
    op.add_column(
        "subscriptions",
        sa.Column(
            "license_structure",
            sa.String(100),
            sa.ForeignKey("taxonomy_license_structures.code", ondelete="RESTRICT"),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("subscriptions", "license_structure")
    op.drop_column("subscriptions", "pricing_model")
