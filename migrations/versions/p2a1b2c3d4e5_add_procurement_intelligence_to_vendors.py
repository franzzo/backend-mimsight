"""Add procurement intelligence fields to vendors table.

Adds structured procurement data to the Vendor model:
- typical_discount_range_low / high: discount % bounds
- typical_annual_uplift_low / high: annual price increase % bounds
- switching_difficulty: enum (switchingdifficulty PostgreSQL type)
- switching_difficulty_notes: conditional notes on switching difficulty
- negotiation_leverage_notes: negotiation advice
- procurement_leverage_notes: procurement tactics

All columns are nullable — not every vendor will have this data immediately.
Vendor table is NOT tenant-scoped — no RLS needed.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "p2a1b2c3d4e5"
down_revision: str | tuple | None = "p1a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None

SWITCHINGDIFFICULTY_VALUES = ["LOW", "MEDIUM", "HIGH", "VERY_HIGH"]


def upgrade() -> None:
    # 1. Create the PostgreSQL enum type
    switchingdifficulty = postgresql.ENUM(*SWITCHINGDIFFICULTY_VALUES, name="switchingdifficulty")
    switchingdifficulty.create(op.get_bind(), checkfirst=True)

    # 2. Add all 8 procurement intelligence columns (all nullable)
    op.add_column(
        "vendors",
        sa.Column("typical_discount_range_low", sa.Numeric(5, 2), nullable=True),
    )
    op.add_column(
        "vendors",
        sa.Column("typical_discount_range_high", sa.Numeric(5, 2), nullable=True),
    )
    op.add_column(
        "vendors",
        sa.Column("typical_annual_uplift_low", sa.Numeric(5, 2), nullable=True),
    )
    op.add_column(
        "vendors",
        sa.Column("typical_annual_uplift_high", sa.Numeric(5, 2), nullable=True),
    )
    op.add_column(
        "vendors",
        sa.Column(
            "switching_difficulty",
            sa.Enum(*SWITCHINGDIFFICULTY_VALUES, name="switchingdifficulty"),
            nullable=True,
        ),
    )
    op.add_column(
        "vendors",
        sa.Column("switching_difficulty_notes", sa.Text(), nullable=True),
    )
    op.add_column(
        "vendors",
        sa.Column("negotiation_leverage_notes", sa.Text(), nullable=True),
    )
    op.add_column(
        "vendors",
        sa.Column("procurement_leverage_notes", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("vendors", "procurement_leverage_notes")
    op.drop_column("vendors", "negotiation_leverage_notes")
    op.drop_column("vendors", "switching_difficulty_notes")
    op.drop_column("vendors", "switching_difficulty")
    op.drop_column("vendors", "typical_annual_uplift_high")
    op.drop_column("vendors", "typical_annual_uplift_low")
    op.drop_column("vendors", "typical_discount_range_high")
    op.drop_column("vendors", "typical_discount_range_low")

    switchingdifficulty = postgresql.ENUM(*SWITCHINGDIFFICULTY_VALUES, name="switchingdifficulty")
    switchingdifficulty.drop(op.get_bind(), checkfirst=True)
