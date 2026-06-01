"""Add annual_savings_goal column to tenant_configurations.

Revision ID: p137a1b2c3d4e5
Revises:     p136a1b2c3d4e5
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p137a1b2c3d4e5"
down_revision: str | tuple | None = "p136a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    op.add_column(
        "tenant_configurations",
        sa.Column("annual_savings_goal", sa.Numeric(18, 2), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("tenant_configurations", "annual_savings_goal")
