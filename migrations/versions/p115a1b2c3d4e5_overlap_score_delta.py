"""Add score_delta to overlap_analyses for trend chip display.

Revision ID: p115a1b2c3d4e5
Revises: p114a1b2c3d4e5
Create Date: 2026-05-21
"""

from alembic import op
import sqlalchemy as sa

revision = "p115a1b2c3d4e5"
down_revision = "p114a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "overlap_analyses",
        sa.Column("score_delta", sa.Numeric(6, 2), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("overlap_analyses", "score_delta")
