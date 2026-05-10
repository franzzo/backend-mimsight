"""add XLSX to reportformat enum

Revision ID: p96a1b2c3d4e5
Revises: p95a1b2c3d4e5
Create Date: 2026-05-10

"""
from alembic import op

revision = 'p96a1b2c3d4e5'
down_revision = 'p95a1b2c3d4e5'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TYPE reportformat ADD VALUE IF NOT EXISTS 'XLSX'")


def downgrade() -> None:
    # PostgreSQL does not support removing enum values; downgrade is a no-op
    pass
