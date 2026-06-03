"""Reactivate SATELLITE_DERIVED_METRICS and COST_CURVES in taxonomy_product_categories.

Both codes were seeded in p30a1b2c3d4e5 and later soft-deleted, leaving them
inactive (is_active=false, deleted_at set) while the code rows still exist.

SATELLITE_DERIVED_METRICS: required for Kayrros satellite analytics products
(Kayrros Asset Watch, Kayrros Methane Watch, Kayrros Natural Gas Storage).
Without this, the ingestion pipeline and /taxonomy/ API do not expose it as a
valid product_category, forcing catalogue data to fall back to ANALYTICS_PLATFORM.

COST_CURVES: currently referenced by the live CRU Cost Curves product
(vendor_products row). The DB FK (ON DELETE RESTRICT on code, not is_active)
permitted the insert, but the soft-delete leaves the API unable to validate or
list this category. Reactivating restores L2/L3 integrity consistency.

The other two soft-deleted categories (FORWARD_CURVES, TRANSACTION_DATA) are
intentionally left soft-deleted — no live product rows reference them and no
active seed requires them at this time.

Revision ID: p141a1b2c3d4e5
Revises: p140a1b2c3d4e5
Create Date: 2026-06-04
"""

from __future__ import annotations

from alembic import op


revision: str = "p141a1b2c3d4e5"
down_revision: str | tuple | None = "p140a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    op.execute("""
        UPDATE taxonomy_product_categories
        SET    is_active  = true,
               deleted_at = NULL,
               updated_at = NOW()
        WHERE  code IN ('SATELLITE_DERIVED_METRICS', 'COST_CURVES')
          AND  is_active = false
    """)


def downgrade() -> None:
    op.execute("""
        UPDATE taxonomy_product_categories
        SET    is_active  = false,
               deleted_at = NOW(),
               updated_at = NOW()
        WHERE  code IN ('SATELLITE_DERIVED_METRICS', 'COST_CURVES')
          AND  is_active = true
    """)
