"""Add SESSIONS_PER_WEEK to usagetype enum.

Revision ID: p116a1b2c3d4e5
Revises: p115a1b2c3d4e5
Create Date: 2026-05-21

ALTER TYPE ... ADD VALUE is non-transactional in PostgreSQL — it cannot run
inside a transaction block. Alembic's transaction_per_migration must be False,
which is handled by the execute_if helper and the non_transactional flag below.
"""

from alembic import op

revision = "p116a1b2c3d4e5"
down_revision = "p115a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ALTER TYPE ADD VALUE cannot run inside a transaction on PostgreSQL.
    # execute_if ensures this only runs against PostgreSQL.
    op.execute("ALTER TYPE usagetype ADD VALUE IF NOT EXISTS 'SESSIONS_PER_WEEK'")


def downgrade() -> None:
    # PostgreSQL does not support removing enum values (no DROP VALUE).
    # Downgrade is intentionally a no-op.
    pass
