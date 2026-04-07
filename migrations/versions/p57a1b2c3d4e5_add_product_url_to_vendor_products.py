"""Add product_url column to vendor_products table.

Revision ID:  p57a1b2c3d4e5
Revises:      p56a1b2c3d4e5
Create Date:  2026-04-07
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p57a1b2c3d4e5"
down_revision: str | tuple | None = "p56a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    op.add_column(
        "vendor_products",
        sa.Column("product_url", sa.String(500), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("vendor_products", "product_url")
