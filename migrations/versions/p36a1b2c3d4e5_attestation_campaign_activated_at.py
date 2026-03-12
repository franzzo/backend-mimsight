"""Add activated_at column to attestation_campaigns.

Captures when a campaign transitions from DRAFT → ACTIVE.
Used as period_start for UsageRecords created when the campaign closes.

Revision ID: p36a1b2c3d4e5
Revises: p35a1b2c3d4e5
Create Date: 2026-03-12
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p36a1b2c3d4e5"
down_revision: str | tuple | None = "p35a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    op.add_column(
        "attestation_campaigns",
        sa.Column(
            "activated_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("attestation_campaigns", "activated_at")
