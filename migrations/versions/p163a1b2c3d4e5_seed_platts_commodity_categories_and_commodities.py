"""Seed NUCLEAR + BUILDING_MATERIALS categories and 5 system-managed commodities.

Tier-1 correction — these rows were incorrectly inserted via direct SQL during
Platts (S&P Global) STEP 5A gap fixing instead of via Alembic migration.
Commodity categories and system-managed commodities are platform-level reference
data (recoverable via `alembic upgrade heads`) and belong in Tier-1, consistent
with p145, p149, p155, and p157 which all seeded commodity data via migration.

All INSERTs use ON CONFLICT DO NOTHING — idempotent on local DB where the
rows already exist from the incorrect direct-SQL inserts.

Gap evidence
────────────
NUCLEAR          — required category for URANIUM commodity.
                   Verbatim (Platts Americas Gas & Power Market Data):
                   "Our key areas…for Nuclear and Coal include: Uranium"

BUILDING_MATERIALS — required category for CEMENT commodity.
                   Verbatim (Platts Fertilizers Market Data):
                   "first provider to publish price assessments for
                    low-carbon ammonia, cement and clinker markets"

NAPHTHA          — Verbatim (Platts Fuels & Refined Products Market Data):
                   "The Markets We Cover: …Naphtha… MOPJ Naphtha"
                   Category: REFINED_PRODUCTS

URANIUM          — Verbatim (Platts Americas Gas & Power Market Data):
                   "Our key areas…for Nuclear and Coal include: Uranium"
                   Category: NUCLEAR

LNG_BUNKER       — Verbatim (Platts LNG Market Data):
                   "LNG bunker fuel"; "LNG Bunker Assessments"
                   Category: NATURAL_GAS

CEMENT           — Verbatim (Platts Fertilizers Market Data):
                   "first provider to publish price assessments for
                    low-carbon ammonia, cement and clinker markets"
                   Category: BUILDING_MATERIALS

RGGI_ALLOWANCE   — Regional Greenhouse Gas Initiative allowance.
                   Referenced by Platts Carbon & Scenarios Market Data.
                   Category: CARBON (CARBON category exists from p145/p157)

Revision ID: p163a1b2c3d4e5
Revises: p162a1b2c3d4e5
Create Date: 2026-06-11
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p163a1b2c3d4e5"
down_revision: str | tuple | None = "p162a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    # ── Commodity categories ──────────────────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO commodity_categories (category_id, category_code, category_name)
        VALUES
            (gen_random_uuid(), 'NUCLEAR',            'Nuclear'),
            (gen_random_uuid(), 'BUILDING_MATERIALS', 'Building Materials')
        ON CONFLICT (category_code) DO NOTHING
    """))

    # ── System-managed commodities ────────────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO commodities (commodity_id, category_id, commodity_name, commodity_code, is_system_managed, tenant_id)
        VALUES
            (gen_random_uuid(),
             (SELECT category_id FROM commodity_categories WHERE category_code = 'REFINED_PRODUCTS'),
             'Naphtha', 'NAPHTHA', true, NULL),

            (gen_random_uuid(),
             (SELECT category_id FROM commodity_categories WHERE category_code = 'NUCLEAR'),
             'Uranium', 'URANIUM', true, NULL),

            (gen_random_uuid(),
             (SELECT category_id FROM commodity_categories WHERE category_code = 'NATURAL_GAS'),
             'LNG Bunker Fuel', 'LNG_BUNKER', true, NULL),

            (gen_random_uuid(),
             (SELECT category_id FROM commodity_categories WHERE category_code = 'BUILDING_MATERIALS'),
             'Cement', 'CEMENT', true, NULL),

            (gen_random_uuid(),
             (SELECT category_id FROM commodity_categories WHERE category_code = 'CARBON'),
             'RGGI Allowance', 'RGGI_ALLOWANCE', true, NULL)
        ON CONFLICT (commodity_code) DO NOTHING
    """))


def downgrade() -> None:
    op.execute(sa.text("""
        DELETE FROM commodities
        WHERE commodity_code IN ('NAPHTHA', 'URANIUM', 'LNG_BUNKER', 'CEMENT', 'RGGI_ALLOWANCE')
          AND is_system_managed = true
          AND NOT EXISTS (
              SELECT 1 FROM product_commodity_coverages pcc
              WHERE pcc.commodity_id = commodities.commodity_id
          )
    """))
    op.execute(sa.text("""
        DELETE FROM commodity_categories
        WHERE category_code IN ('NUCLEAR', 'BUILDING_MATERIALS')
          AND NOT EXISTS (
              SELECT 1 FROM commodities c
              WHERE c.category_id = commodity_categories.category_id
          )
    """))
