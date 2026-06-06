"""Seed taxonomy gaps identified during CME Group (COMEX) vendor seeding (STEP 5A gap report).

STEP 5A identified two classes of missing taxonomy entries:

  Gap 1 — taxonomy_geographic_markets: 1 new geographic market code
    1a. TURKEY → region EUROPE
        Verbatim evidence: "HMS 80/20 Ferrous Scrap, CFR Turkey (Platts TSI) Futures"
        product page on CME Group (COMEX). Turkey is the world's largest importer of
        ferrous scrap and the CFR Turkey price is the dominant global ferrous scrap
        benchmark, published daily by Platts (S&P Global). The Turkey steel market
        sits within the EUROPE region classification for commodity market coverage
        purposes.

  Gap 2 — commodities: 1 new system-managed commodity
    2a. MOLYBDENUM (BASE_METALS category)
        Verbatim evidence: "Molybdenum Oxide (Platts) Futures" product page on CME
        Group (COMEX). Molybdenum is a base metal used as an alloying agent in steel
        production. The Platts Molybdenum Oxide assessment (Dealer Oxide) is an
        industry-standard benchmark. No MOLYBDENUM commodity_code existed in the
        system-managed commodity list prior to this migration.

        category_id resolved via subquery:
          (SELECT category_id FROM commodity_categories WHERE category_code = 'BASE_METALS')

Pre-migration safety checks:
  - taxonomy_geographic_markets: no existing row with code TURKEY.
  - region_code EUROPE is a valid taxonomy_regions.code FK target.
  - commodities: no existing row with commodity_code MOLYBDENUM.
  - commodity_categories: BASE_METALS category exists.
  - No product_market_coverages or product_commodity_coverages rows reference these
    codes/ids yet; the dependent product rows will be added in the Tier-2 direct-SQL
    step that follows migration apply.

All INSERTs use ON CONFLICT DO NOTHING for idempotency.

Revision ID: p149a1b2c3d4e5
Revises:     p148a1b2c3d4e5
Create Date: 2026-06-07
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p149a1b2c3d4e5"
down_revision: str | tuple | None = "p148a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    # ── Gap 1: INSERT 1 missing geographic market code ────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_geographic_markets
            (id, code, label, region_code, is_active, description, display_order, created_at, updated_at)
        VALUES
            (
                gen_random_uuid(),
                'TURKEY',
                'Turkey',
                'EUROPE',
                true,
                'Turkey steel and ferrous scrap import market. Turkey is the world''s largest '
                'importer of ferrous scrap and a major steel producer. The CFR Turkey price is '
                'the dominant global ferrous scrap benchmark, assessed daily by Platts (S&P '
                'Global). Covers Turkish steel mills, scrap importers, and related commodity '
                'markets. Classified within the European region for commodity market coverage '
                'purposes.',
                17,
                now(), now()
            )
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Gap 2: INSERT 1 missing system-managed commodity ─────────────────────
    op.execute(sa.text("""
        INSERT INTO commodities
            (commodity_id, category_id, commodity_name, commodity_code, is_system_managed, tenant_id)
        VALUES
            (
                gen_random_uuid(),
                (SELECT category_id FROM commodity_categories WHERE category_code = 'BASE_METALS'),
                'Molybdenum',
                'MOLYBDENUM',
                true,
                NULL
            )
        ON CONFLICT (commodity_code) DO NOTHING
    """))


def downgrade() -> None:
    # ── Reverse Gap 2: remove the inserted commodity ──────────────────────────
    # Safe only if no product_commodity_coverages rows reference this commodity.
    op.execute(sa.text("""
        DELETE FROM commodities
        WHERE commodity_code = 'MOLYBDENUM'
          AND is_system_managed = true
    """))

    # ── Reverse Gap 1: remove the inserted geographic market ──────────────────
    # Safe only if no product_market_coverages rows reference this code.
    op.execute(sa.text("""
        DELETE FROM taxonomy_geographic_markets
        WHERE code = 'TURKEY'
    """))
