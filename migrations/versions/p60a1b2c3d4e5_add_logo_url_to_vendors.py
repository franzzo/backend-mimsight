"""Add logo_url column to vendors table.

Stores an optional URL pointing to the vendor's company logo image.
Used by the frontend to display real logos with initials fallback.

Revision ID: p60a1b2c3d4e5
Revises: p59a1b2c3d4e5
Create Date: 2026-04-10
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p60a1b2c3d4e5"
down_revision: str | tuple | None = "p59a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    op.add_column(
        "vendors",
        sa.Column("logo_url", sa.String(500), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("vendors", "logo_url")
