"""Add pricing_model_match and license_structure_match to overlap_analyses.

Revision ID: p129a1b2c3d4e5
Revises: p128a1b2c3d4e5
Create Date: 2026-05-28

Why:
    The taxonomy split of the old Pricing_Model dimension into two separate
    dimensions (Pricing_Model and License_Structure) now allows the overlap
    engine to detect when two subscriptions share the same contractually-agreed
    pricing model or license structure — a meaningful signal for consolidation
    prioritisation and detail-record storage.

    Two nullable boolean columns are added rather than computed-on-the-fly to
    allow the overlap list API to filter/sort by these signals without a JOIN
    back to the subscriptions table on every request.

    NULL semantics:
        True  — both subscriptions have the same non-null value
        False — both have non-null values that differ
        NULL  — at least one subscription has a null value (unknown/not applicable)

No RLS changes needed — overlap_analyses already has full row-level security.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p129a1b2c3d4e5"
down_revision: str | tuple | None = "p128a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    op.add_column(
        "overlap_analyses",
        sa.Column("pricing_model_match", sa.Boolean(), nullable=True),
    )
    op.add_column(
        "overlap_analyses",
        sa.Column("license_structure_match", sa.Boolean(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("overlap_analyses", "license_structure_match")
    op.drop_column("overlap_analyses", "pricing_model_match")
