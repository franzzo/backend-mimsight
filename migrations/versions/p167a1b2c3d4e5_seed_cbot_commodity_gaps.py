"""Seed 3 system-managed commodities for CBOT vendor seeding.

STEP 5A taxonomy gap fix — CBOT child vendor seeding.

CBOT offers three agricultural commodity futures whose commodity codes
were absent from the system-managed commodities list at seeding time.
All three sit under the existing AGRICULTURE category (no new category
needed).  This migration corrects those gaps so the deferred
product_commodity_coverages rows can be wired up.

Gap evidence (verbatim from CME Group / CBOT product pages)
────────────────────────────────────────────────────────────
CORN         — "Access a central, transparent point of global price
               discovery with Corn futures. Profit from or hedge against
               price movements in the United States' most widely grown crop."
               Source: https://www.cmegroup.com/markets/agriculture/grains/corn.html
               Category: AGRICULTURE

SOYBEAN_MEAL — Product page: https://www.cmegroup.com/markets/agriculture/
               oilseeds/soybean-meal.html
               Soybean Meal futures — benchmark for the global animal feed
               market, a primary protein-rich byproduct of soybean crushing.
               Category: AGRICULTURE

SOYBEAN_OIL  — Product page: https://www.cmegroup.com/markets/agriculture/
               oilseeds/soybean-oil.html
               Soybean Oil futures — benchmark for the global vegetable oil
               market, a primary oil-rich byproduct of soybean crushing.
               Category: AGRICULTURE

All three omitted from product_commodity_coverages during CBOT seeding;
those rows are inserted via direct SQL (Tier-2 bypass) immediately after
this migration applies, consistent with the methodology in
prompt-seed-a-single-vendor.txt.

All INSERTs use ON CONFLICT (commodity_code) DO NOTHING for idempotency.
commodity_categories and commodities are platform-scope tables — no RLS.

Revision ID: p167a1b2c3d4e5
Revises: p166a1b2c3d4e5
Create Date: 2026-06-13
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p167a1b2c3d4e5"
down_revision: str | tuple | None = "p166a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    # AGRICULTURE category already exists — no new category row needed.
    # Seed 3 missing system-managed commodities under AGRICULTURE.
    op.execute(sa.text("""
        INSERT INTO commodities
            (commodity_id, category_id, commodity_name, commodity_code, is_system_managed, tenant_id)
        VALUES
            (gen_random_uuid(),
             (SELECT category_id FROM commodity_categories WHERE category_code = 'AGRICULTURE'),
             'Corn', 'CORN', true, NULL),

            (gen_random_uuid(),
             (SELECT category_id FROM commodity_categories WHERE category_code = 'AGRICULTURE'),
             'Soybean Meal', 'SOYBEAN_MEAL', true, NULL),

            (gen_random_uuid(),
             (SELECT category_id FROM commodity_categories WHERE category_code = 'AGRICULTURE'),
             'Soybean Oil', 'SOYBEAN_OIL', true, NULL)
        ON CONFLICT (commodity_code) DO NOTHING
    """))


def downgrade() -> None:
    op.execute(sa.text("""
        DELETE FROM commodities
        WHERE commodity_code IN ('CORN', 'SOYBEAN_MEAL', 'SOYBEAN_OIL')
          AND is_system_managed = true
          AND NOT EXISTS (
              SELECT 1 FROM product_commodity_coverages pcc
              WHERE pcc.commodity_id = commodities.commodity_id
          )
    """))
