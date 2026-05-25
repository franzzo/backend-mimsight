"""Add pricing_model and license_structure snapshot columns to subscription_cost_histories.

Captures the pricing basis in effect at the moment a cost-change entry is written.
Without these columns, reconstructing "what pricing model were we on when we paid
$X in 2024" requires joining across renegotiation history — which is lossy once
the subscription row itself has been updated.

Design decisions:
  - Nullable FKs with ON DELETE SET NULL (not RESTRICT) because these are historical
    snapshots, not live FK references. A taxonomy code being retired must not block
    deletion or break history reads.
  - No RLS policy changes needed — subscription_cost_histories already has tenant
    isolation via the existing tenant_isolation_policy seeded in an earlier migration.
  - Both columns default to NULL so existing history rows are not affected. The
    service layer populates them going forward on create_subscription() and
    update_subscription() cost-change paths.

Revision ID: p125a1b2c3d4e5
Revises: p124a1b2c3d4e5
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p125a1b2c3d4e5"
down_revision: str | tuple | None = "p124a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    op.add_column(
        "subscription_cost_histories",
        sa.Column(
            "pricing_model",
            sa.String(100),
            sa.ForeignKey("taxonomy_pricing_models.code", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "subscription_cost_histories",
        sa.Column(
            "license_structure",
            sa.String(100),
            sa.ForeignKey("taxonomy_license_structures.code", ondelete="SET NULL"),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("subscription_cost_histories", "license_structure")
    op.drop_column("subscription_cost_histories", "pricing_model")
