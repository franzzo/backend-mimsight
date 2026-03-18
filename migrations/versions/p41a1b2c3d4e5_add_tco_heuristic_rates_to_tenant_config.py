"""Add tco_retraining_pct and tco_expansion_premium_pct to tenant_configurations

Revision ID: p41a1b2c3d4e5
Revises: p40a1b2c3d4e5
Create Date: 2026-03-18 00:00:00.000000

Changes:
1. Add tco_retraining_pct (Numeric 4,3) to tenant_configurations with server_default=0.100.
   Represents % of switchover cost allocated to retraining (Prosci industry range: 10–40%).

2. Add tco_expansion_premium_pct (Numeric 4,3) to tenant_configurations with server_default=0.150.
   Represents premium applied to target vendor annual cost during consolidation
   (Forrester industry range: 15–20%).

Both columns are NOT NULL with server_default so existing rows get the industry-standard
defaults without a data migration. No RLS changes needed — tenant_configurations already
has row-level security.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "p41a1b2c3d4e5"
down_revision: Union[str, Sequence[str], None] = "p40a1b2c3d4e5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "tenant_configurations",
        sa.Column(
            "tco_retraining_pct",
            sa.Numeric(4, 3),
            nullable=False,
            server_default="0.100",
        ),
    )
    op.add_column(
        "tenant_configurations",
        sa.Column(
            "tco_expansion_premium_pct",
            sa.Numeric(4, 3),
            nullable=False,
            server_default="0.150",
        ),
    )


def downgrade() -> None:
    op.drop_column("tenant_configurations", "tco_expansion_premium_pct")
    op.drop_column("tenant_configurations", "tco_retraining_pct")
