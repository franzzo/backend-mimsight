"""Denormalize vendor_name onto vendor_risk_scores.

Removes the cross-domain hybrid_property that traversed self.vendor.vendor_name
(banned per backend/CLAUDE.md cross-domain boundary rules).  Stores the name as
a plain VARCHAR column populated during every recompute — same pattern as other
denormalized name fields (e.g. contract.vendor_name via _contract_to_read).

Backfill: JOIN vendors to set vendor_name for all existing rows so the column
is non-nullable without a transitional DEFAULT.

Revision ID: p91a1b2c3d4e5
Revises: p90a1b2c3d4e5
"""

from alembic import op
import sqlalchemy as sa

revision = "p91a1b2c3d4e5"
down_revision = "p90a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Add nullable first so the backfill UPDATE can run without a DEFAULT.
    op.add_column(
        "vendor_risk_scores",
        sa.Column("vendor_name", sa.String(255), nullable=True),
    )

    # Backfill from vendors for all existing rows (deleted or not).
    op.execute(sa.text("""
        UPDATE vendor_risk_scores vrs
        SET vendor_name = v.vendor_name
        FROM vendors v
        WHERE v.vendor_id = vrs.vendor_id
    """))

    # Now enforce NOT NULL — every row has a value after the backfill.
    op.alter_column("vendor_risk_scores", "vendor_name", nullable=False)


def downgrade() -> None:
    op.drop_column("vendor_risk_scores", "vendor_name")
