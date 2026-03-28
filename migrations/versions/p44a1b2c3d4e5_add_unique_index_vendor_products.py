"""Add partial unique index on vendor_products(vendor_id, lower(product_name)).

The ingestion pipeline uses (vendor_id, product_name) as the upsert match key
for the PRODUCT_CATALOG template. This uniqueness was previously enforced only
at the application layer (validator pre-load dict). This migration adds a
database-level partial unique index so the constraint holds regardless of how
data enters the table.

A partial index (WHERE deleted_at IS NULL) is used instead of a plain unique
constraint so that soft-deleted products do not block re-insertion of a product
with the same name under the same vendor after deletion.

lower(product_name) matches the case-insensitive lookup used by the validator:
    product_cache[(vendor_id, product_name.lower())]

If this migration fails to apply, it means duplicate active products already
exist in vendor_products. Identify and resolve them before re-running:

    SELECT vendor_id, lower(product_name), count(*)
    FROM vendor_products
    WHERE deleted_at IS NULL
    GROUP BY vendor_id, lower(product_name)
    HAVING count(*) > 1;

Revision ID: p44a1b2c3d4e5
Revises: p43a1b2c3d4e5
Create Date: 2026-03-27
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p44a1b2c3d4e5"
down_revision: str | tuple | None = "p43a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    # Functional partial unique index: only active (non-deleted) rows compete
    # for uniqueness. lower() ensures case-insensitive matching consistent with
    # the validator's product_cache key: (vendor_id, product_name.lower()).
    op.execute(sa.text(
        "CREATE UNIQUE INDEX uq_vendor_products_active "
        "ON vendor_products(vendor_id, lower(product_name)) "
        "WHERE deleted_at IS NULL"
    ))


def downgrade() -> None:
    op.execute(sa.text(
        "DROP INDEX IF EXISTS uq_vendor_products_active"
    ))
