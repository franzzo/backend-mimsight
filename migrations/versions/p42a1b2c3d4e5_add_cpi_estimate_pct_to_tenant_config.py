"""Add cpi_estimate_pct to tenant_configurations

Revision ID: p42a1b2c3d4e5
Revises: p41a1b2c3d4e5
Create Date: 2026-03-19 00:00:00.000000

Changes:
1. Add cpi_estimate_pct (Numeric 4,2) to tenant_configurations with server_default=2.50.
   CPI assumption used for CPI_ONLY and CPI_PLUS escalation term forecasting.
   Previously hardcoded at 2.5% — now tenant-configurable so each tenant can set
   their own estimate based on regional or economic outlook.

Column is NOT NULL with server_default so existing rows get the industry-standard
default without a data migration. No RLS changes needed — tenant_configurations
already has row-level security.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "p42a1b2c3d4e5"
down_revision: Union[str, Sequence[str], None] = "p41a1b2c3d4e5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "tenant_configurations",
        sa.Column(
            "cpi_estimate_pct",
            sa.Numeric(4, 2),
            nullable=False,
            server_default="2.50",
        ),
    )


def downgrade() -> None:
    op.drop_column("tenant_configurations", "cpi_estimate_pct")
