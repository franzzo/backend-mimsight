"""Seed BITUMEN and REFINERY_FEEDSTOCKS system-managed commodities (Vortexa STEP 5A gap).

The Dirty petroleum products (DPP) product page for Vortexa explicitly states:
  "Vortexa Analytics tracks over 25 unique grades across fuel oil, refinery feedstocks
   and bitumen"
  "fuel oil, feedstocks, asphalt and bitumen"

FUEL_OIL was correctly inserted into product_commodity_coverages during original seeding.
BITUMEN and REFINERY_FEEDSTOCKS were silently omitted without filing a STEP 5A gap report.

Both are independently verifiable on the live Vortexa DPP product page. No new commodity
category is required — both belong under the existing REFINED_PRODUCTS category (bitumen
and refinery feedstocks are petroleum-refinery-derived or refinery-destined products,
consistent with the REFINED_PRODUCTS grouping that includes FUEL_OIL, NAPHTHA, etc.).

Gap evidence
────────────
BITUMEN          — Verbatim (Vortexa Dirty petroleum products trading data page):
                   "Vortexa Analytics tracks over 25 unique grades across fuel oil,
                    refinery feedstocks and bitumen"
                   "fuel oil, feedstocks, asphalt and bitumen"
                   Category: REFINED_PRODUCTS

REFINERY_FEEDSTOCKS — Verbatim (Vortexa Dirty petroleum products trading data page):
                   "Vortexa Analytics tracks over 25 unique grades across fuel oil,
                    refinery feedstocks and bitumen"
                   "fuel oil, feedstocks, asphalt and bitumen"
                   Category: REFINED_PRODUCTS

Revision ID: p176a1b2c3d4e5
Revises: p175a1b2c3d4e5
Create Date: 2026-06-22
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p176a1b2c3d4e5"
down_revision: str | tuple | None = "p175a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    # ── System-managed commodities ────────────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO commodities (commodity_id, category_id, commodity_name, commodity_code, is_system_managed, tenant_id)
        VALUES
            (gen_random_uuid(),
             (SELECT category_id FROM commodity_categories WHERE category_code = 'REFINED_PRODUCTS'),
             'Bitumen / Asphalt', 'BITUMEN', true, NULL),

            (gen_random_uuid(),
             (SELECT category_id FROM commodity_categories WHERE category_code = 'REFINED_PRODUCTS'),
             'Refinery Feedstocks', 'REFINERY_FEEDSTOCKS', true, NULL)
        ON CONFLICT (commodity_code) DO NOTHING
    """))


def downgrade() -> None:
    op.execute(sa.text("""
        DELETE FROM commodities
        WHERE commodity_code IN ('BITUMEN', 'REFINERY_FEEDSTOCKS')
          AND is_system_managed = true
          AND NOT EXISTS (
              SELECT 1 FROM product_commodity_coverages pcc
              WHERE pcc.commodity_id = commodities.commodity_id
          )
    """))
