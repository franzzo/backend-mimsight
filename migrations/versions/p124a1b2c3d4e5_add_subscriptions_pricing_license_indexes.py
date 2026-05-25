"""Add partial indexes on subscriptions.pricing_model and subscriptions.license_structure.

Partial indexes (WHERE deleted_at IS NULL) match the query pattern in every
list_subscriptions call — filtering is always restricted to active rows.
Without these, filter queries on pricing_model or license_structure after
Finding 1 is deployed would do full table scans under load.

These indexes are purely additive DDL — no data changes, no RLS required.

Revision ID: p124a1b2c3d4e5
Revises: p123a1b2c3d4e5
"""

from __future__ import annotations

from alembic import op

revision: str = "p124a1b2c3d4e5"
down_revision: str | tuple | None = "p123a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_subscriptions_pricing_model
            ON subscriptions (pricing_model)
            WHERE deleted_at IS NULL
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_subscriptions_license_structure
            ON subscriptions (license_structure)
            WHERE deleted_at IS NULL
    """)


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_subscriptions_license_structure")
    op.execute("DROP INDEX IF EXISTS ix_subscriptions_pricing_model")
