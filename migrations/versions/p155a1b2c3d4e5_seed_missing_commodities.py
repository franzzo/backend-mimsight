"""Seed 14 missing system-managed commodities identified during PRODUCT_COVERAGE ingestion.

Pre-flight validation rejected these commodity names because they had no matching rows
in the commodities table (pre-flight queries commodities WHERE deleted_at IS NULL):

  ammonia, biodiesel, biomass / wood pellets, butane, cobalt, coking coal,
  hydrogen, lithium, map (monoammonium phosphate), methanol, phosphate rock,
  polypropylene, propane, sustainable aviation fuel (saf)

Root cause: p46 seeded only 22 "major" commodities. Gap-filling migrations p145/p149
added 6 more reactively (triggered by Braemar/COMEX vendor data) but the Argus Media
and broader commodity set in exports/product_coverage.csv was never cross-checked
against the commodities table before those migrations were written.

Category assignments:
  FERTILIZERS      — Ammonia, MAP (Monoammonium Phosphate), Phosphate Rock
  REFINED_PRODUCTS — Biodiesel, Sustainable Aviation Fuel (SAF)
  AGRICULTURE      — Biomass / Wood Pellets
  NGL_LPG          — Butane, Propane
  BASE_METALS      — Cobalt, Lithium
  COAL             — Coking Coal
  NATURAL_GAS      — Hydrogen
  PETROCHEMICALS   — Methanol, Polypropylene

Revision ID: p155a1b2c3d4e5
Revises: p154a1b2c3d4e5
Create Date: 2026-06-10
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op


revision: str = "p155a1b2c3d4e5"
down_revision: str | tuple | None = "p154a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    op.execute(sa.text("""
        INSERT INTO commodities
            (commodity_id, category_id, commodity_name, commodity_code,
             is_system_managed, tenant_id)
        VALUES
            (
                gen_random_uuid(),
                (SELECT category_id FROM commodity_categories WHERE category_code = 'FERTILIZERS'),
                'Ammonia',
                'AMMONIA',
                true, NULL
            ),
            (
                gen_random_uuid(),
                (SELECT category_id FROM commodity_categories WHERE category_code = 'REFINED_PRODUCTS'),
                'Biodiesel',
                'BIODIESEL',
                true, NULL
            ),
            (
                gen_random_uuid(),
                (SELECT category_id FROM commodity_categories WHERE category_code = 'AGRICULTURE'),
                'Biomass / Wood Pellets',
                'BIOMASS_WOOD_PELLETS',
                true, NULL
            ),
            (
                gen_random_uuid(),
                (SELECT category_id FROM commodity_categories WHERE category_code = 'NGL_LPG'),
                'Butane',
                'BUTANE',
                true, NULL
            ),
            (
                gen_random_uuid(),
                (SELECT category_id FROM commodity_categories WHERE category_code = 'BASE_METALS'),
                'Cobalt',
                'COBALT',
                true, NULL
            ),
            (
                gen_random_uuid(),
                (SELECT category_id FROM commodity_categories WHERE category_code = 'COAL'),
                'Coking Coal',
                'COKING_COAL',
                true, NULL
            ),
            (
                gen_random_uuid(),
                (SELECT category_id FROM commodity_categories WHERE category_code = 'NATURAL_GAS'),
                'Hydrogen',
                'HYDROGEN',
                true, NULL
            ),
            (
                gen_random_uuid(),
                (SELECT category_id FROM commodity_categories WHERE category_code = 'BASE_METALS'),
                'Lithium',
                'LITHIUM',
                true, NULL
            ),
            (
                gen_random_uuid(),
                (SELECT category_id FROM commodity_categories WHERE category_code = 'FERTILIZERS'),
                'MAP (Monoammonium Phosphate)',
                'MAP',
                true, NULL
            ),
            (
                gen_random_uuid(),
                (SELECT category_id FROM commodity_categories WHERE category_code = 'PETROCHEMICALS'),
                'Methanol',
                'METHANOL',
                true, NULL
            ),
            (
                gen_random_uuid(),
                (SELECT category_id FROM commodity_categories WHERE category_code = 'FERTILIZERS'),
                'Phosphate Rock',
                'PHOSPHATE_ROCK',
                true, NULL
            ),
            (
                gen_random_uuid(),
                (SELECT category_id FROM commodity_categories WHERE category_code = 'PETROCHEMICALS'),
                'Polypropylene',
                'POLYPROPYLENE',
                true, NULL
            ),
            (
                gen_random_uuid(),
                (SELECT category_id FROM commodity_categories WHERE category_code = 'NGL_LPG'),
                'Propane',
                'PROPANE',
                true, NULL
            ),
            (
                gen_random_uuid(),
                (SELECT category_id FROM commodity_categories WHERE category_code = 'REFINED_PRODUCTS'),
                'Sustainable Aviation Fuel (SAF)',
                'SAF',
                true, NULL
            )
        ON CONFLICT (commodity_code) DO NOTHING
    """))


def downgrade() -> None:
    op.execute(sa.text("""
        DELETE FROM commodities
        WHERE commodity_code IN (
            'AMMONIA', 'BIODIESEL', 'BIOMASS_WOOD_PELLETS', 'BUTANE',
            'COBALT', 'COKING_COAL', 'HYDROGEN', 'LITHIUM', 'MAP',
            'METHANOL', 'PHOSPHATE_ROCK', 'POLYPROPYLENE', 'PROPANE', 'SAF'
        )
          AND is_system_managed = true
          AND tenant_id IS NULL
    """))
