"""Add VENDOR_SWITCHING_CONDITIONS to templatetype enum.

Gap 5 ingestion template: adds the new TemplateType value so the
VENDOR_SWITCHING_CONDITIONS ingestion template can be uploaded.

Revision ID: p27a1b2c3d4e5
Revises: p26a1b2c3d4e5
Create Date: 2026-03-08
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p27a1b2c3d4e5"
down_revision: str | tuple | None = "p26a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    # PostgreSQL requires ALTER TYPE ADD VALUE outside a transaction block.
    # Alembic wraps migrations in transactions by default — COMMIT first.
    op.execute(sa.text("COMMIT"))
    op.execute(sa.text(
        "ALTER TYPE templatetype ADD VALUE IF NOT EXISTS 'VENDOR_SWITCHING_CONDITIONS'"
    ))


def downgrade() -> None:
    # PostgreSQL does not support removing enum values.
    # To fully downgrade: recreate the enum without this value (complex — document and skip).
    pass
