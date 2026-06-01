"""add SCENARIOS_REPORT to reporttype enum

Revision ID: p138a1b2c3d4e5
Revises: p137a1b2c3d4e5
Create Date: 2026-06-02

"""
from alembic import op

revision = 'p138a1b2c3d4e5'
down_revision = 'p137a1b2c3d4e5'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TYPE reporttype ADD VALUE IF NOT EXISTS 'SCENARIOS_REPORT'")


def downgrade() -> None:
    # Postgres does not support removing enum values without recreation.
    # Safe no-op: the value simply won't be used if downgraded.
    pass
