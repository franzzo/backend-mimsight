"""add PORTFOLIO_INSIGHTS to reporttype enum

Revision ID: p72a1b2c3d4e5
Revises: p71a1b2c3d4e5
Create Date: 2026-04-25

"""
from alembic import op

revision = 'p72a1b2c3d4e5'
down_revision = 'p71a1b2c3d4e5'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TYPE reporttype ADD VALUE IF NOT EXISTS 'PORTFOLIO_INSIGHTS'")


def downgrade() -> None:
    # Postgres does not support removing enum values without recreation.
    # Safe no-op: the value simply won't be used if downgraded.
    pass
