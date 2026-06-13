"""Seed 3 system-managed commodities for COMEX vendor seeding.

STEP 5A taxonomy gap fix — COMEX child vendor seeding.

COMEX offers futures on three precious metals whose commodity codes
were absent from the system-managed commodities list at seeding time.
All three sit under the existing PRECIOUS_METALS category (no new
category needed).  This migration corrects those gaps so the deferred
product_commodity_coverages rows can be wired up.

Gap evidence (verbatim from CME Group / COMEX product pages)
────────────────────────────────────────────────────────────
SILVER    — "Used as a safe haven extensively in time of financial
             uncertainty, Silver futures and options are designed to
             help you harness the benefits of financial risk management
             tools and rein in risk to a level that works best for you."
             Source: https://www.cmegroup.com/markets/metals/precious/silver.html
             Category: PRECIOUS_METALS

PLATINUM  — "Platinum futures and options are powerful tools for
             managing price risk and gaining exposure to the platinum
             market, especially as demand for clean energy technologies
             grows."
             Source: https://www.cmegroup.com/markets/metals/precious/platinum.html
             Category: PRECIOUS_METALS

PALLADIUM — "Palladium's diverse uses, ranging from automotive catalytic
             converters and electronics to dental and chemical
             applications, make Palladium futures and options a vital
             tool to navigate the dynamic global palladium market."
             Source: https://www.cmegroup.com/markets/metals/precious/palladium.html
             Category: PRECIOUS_METALS

All three omitted from product_commodity_coverages during COMEX seeding;
those rows are inserted via direct SQL (Tier-2 bypass) immediately after
this migration applies, consistent with the methodology in
prompt-seed-a-single-vendor.txt.

All INSERTs use ON CONFLICT (commodity_code) DO NOTHING for idempotency.
commodity_categories and commodities are platform-scope tables — no RLS.

Revision ID: p168a1b2c3d4e5
Revises: p167a1b2c3d4e5
Create Date: 2026-06-13
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p168a1b2c3d4e5"
down_revision: str | tuple | None = "p167a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    # PRECIOUS_METALS category already exists — no new category row needed.
    # Seed 3 missing system-managed commodities under PRECIOUS_METALS.
    op.execute(sa.text("""
        INSERT INTO commodities
            (commodity_id, category_id, commodity_name, commodity_code, is_system_managed, tenant_id)
        VALUES
            (gen_random_uuid(),
             (SELECT category_id FROM commodity_categories WHERE category_code = 'PRECIOUS_METALS'),
             'Silver', 'SILVER', true, NULL),

            (gen_random_uuid(),
             (SELECT category_id FROM commodity_categories WHERE category_code = 'PRECIOUS_METALS'),
             'Platinum', 'PLATINUM', true, NULL),

            (gen_random_uuid(),
             (SELECT category_id FROM commodity_categories WHERE category_code = 'PRECIOUS_METALS'),
             'Palladium', 'PALLADIUM', true, NULL)
        ON CONFLICT (commodity_code) DO NOTHING
    """))


def downgrade() -> None:
    op.execute(sa.text("""
        DELETE FROM commodities
        WHERE commodity_code IN ('SILVER', 'PLATINUM', 'PALLADIUM')
          AND is_system_managed = true
          AND NOT EXISTS (
              SELECT 1 FROM product_commodity_coverages pcc
              WHERE pcc.commodity_id = commodities.commodity_id
          )
    """))
