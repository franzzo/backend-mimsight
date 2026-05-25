"""Extend costchangereason Postgres enum with PRICING_MODEL_CHANGE.

costchangereason is a native Postgres enum type (USER-DEFINED), not a plain
VARCHAR. Adding a new value to the Python CostChangeReason class is not enough —
the DB will reject any INSERT/UPDATE that uses the new value until the type is
extended with ALTER TYPE ... ADD VALUE.

This migration is safe to run on a live DB:
  - ALTER TYPE ... ADD VALUE acquires only a brief ShareUpdateExclusiveLock
    on pg_enum, not a table lock — zero downtime.
  - The new value is immediately visible to all sessions.
  - There is no rollback for enum value additions in Postgres (values can only
    be soft-retired via application logic, never hard-dropped). The downgrade()
    here is therefore a no-op.

Revision ID: p126a1b2c3d4e5
Revises: p125a1b2c3d4e5
"""

from __future__ import annotations

from alembic import op

revision: str = "p126a1b2c3d4e5"
down_revision: str | tuple | None = "p125a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    op.execute("ALTER TYPE costchangereason ADD VALUE IF NOT EXISTS 'PRICING_MODEL_CHANGE'")


def downgrade() -> None:
    # Postgres does not support removing enum values. No-op is the correct
    # downgrade — the value simply stays unused if the app is rolled back.
    pass
