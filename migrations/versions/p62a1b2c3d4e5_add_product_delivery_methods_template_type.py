"""Add PRODUCT_DELIVERY_METHODS to templatetype enum.

The p58 migration created the product_delivery_methods junction table and all
Python-side code (row_models, validators, loaders, templates, service, preflight),
but neglected to add 'PRODUCT_DELIVERY_METHODS' to the PostgreSQL templatetype
enum. Every attempt to upload a PRODUCT_DELIVERY_METHODS.csv therefore hits:

    asyncpg.exceptions.InvalidTextRepresentationError:
        invalid input value for enum templatetype: "PRODUCT_DELIVERY_METHODS"

This migration closes that gap.

Revision ID: p62a1b2c3d4e5
Revises: p61a1b2c3d4e5
Create Date: 2026-04-14
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p62a1b2c3d4e5"
down_revision: str | tuple | None = "p61a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    # ALTER TYPE ADD VALUE cannot run inside a transaction — commit first.
    op.execute(sa.text("COMMIT"))
    op.execute(sa.text(
        "ALTER TYPE templatetype ADD VALUE IF NOT EXISTS 'PRODUCT_DELIVERY_METHODS'"
    ))


def downgrade() -> None:
    # PostgreSQL does not support removing enum values once added.
    pass
