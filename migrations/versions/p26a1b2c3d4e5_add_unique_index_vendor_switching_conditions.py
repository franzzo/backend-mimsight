"""Add partial unique index on vendor_switching_difficulty_conditions.

Gap 5 follow-up: enforce uniqueness of (vendor_id, usage_context) for active
rows only. A partial index (WHERE deleted_at IS NULL) is used instead of a
regular unique constraint so that soft-deleted rows do not block re-adding a
condition for the same usage_context after deletion.

Revision ID: p26a1b2c3d4e5
Revises: p25a1b2c3d4e5
Create Date: 2026-03-08
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p26a1b2c3d4e5"
down_revision: str | tuple | None = "p25a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    # Partial unique index: only active (non-deleted) rows compete for
    # uniqueness. Soft-deleted rows retain their (vendor_id, usage_context)
    # slot without blocking future re-insertion of the same combination.
    op.create_index(
        "uq_vendor_switching_conditions_active",
        "vendor_switching_difficulty_conditions",
        ["vendor_id", "usage_context"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_vendor_switching_conditions_active",
        table_name="vendor_switching_difficulty_conditions",
    )
