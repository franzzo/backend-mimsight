"""Add primary_segment and secondary_segments to vendors table.

Adds MarketSegment classification to the Vendor model:
- primary_segment: required enum column (marketsegment PostgreSQL type)
- secondary_segments: optional ARRAY(String) for multi-segment vendors

Two-step approach for the NOT NULL column:
  1. Add primary_segment as nullable
  2. Backfill existing rows with NICHE_REGIONAL
  3. Alter to NOT NULL

Vendor table is NOT tenant-scoped — no RLS needed.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "p1a1b2c3d4e5"
down_revision: str | tuple | None = "p24a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None

MARKETSEGMENT_VALUES = [
    "BENCHMARK_PRICE_REPORTING",
    "FUNDAMENTAL_ENERGY",
    "FINANCIAL_MULTI_ASSET",
    "FLOWS_PHYSICAL_INTELLIGENCE",
    "CHEMICALS_DOWNSTREAM",
    "SHIPPING_FREIGHT",
    "POWER_GAS",
    "ALTERNATIVE_SATELLITE",
    "DERIVATIVES_RISK_ANALYTICS",
    "NICHE_REGIONAL",
]


def upgrade() -> None:
    # 1. Create the PostgreSQL enum type
    marketsegment = postgresql.ENUM(*MARKETSEGMENT_VALUES, name="marketsegment")
    marketsegment.create(op.get_bind(), checkfirst=True)

    # 2. Add primary_segment as nullable first
    op.add_column(
        "vendors",
        sa.Column("primary_segment", sa.Enum(*MARKETSEGMENT_VALUES, name="marketsegment"), nullable=True),
    )

    # 3. Add secondary_segments as nullable ARRAY(String)
    op.add_column(
        "vendors",
        sa.Column("secondary_segments", postgresql.ARRAY(sa.String(50)), nullable=True),
    )

    # 4. Backfill existing rows — use NICHE_REGIONAL as the safe default
    op.execute(
        sa.text("UPDATE vendors SET primary_segment = 'NICHE_REGIONAL' WHERE primary_segment IS NULL")
    )

    # 5. Alter primary_segment to NOT NULL
    op.alter_column("vendors", "primary_segment", nullable=False)


def downgrade() -> None:
    op.drop_column("vendors", "secondary_segments")
    op.drop_column("vendors", "primary_segment")

    # Drop the enum type
    marketsegment = postgresql.ENUM(*MARKETSEGMENT_VALUES, name="marketsegment")
    marketsegment.drop(op.get_bind(), checkfirst=True)
