"""Seed taxonomy gaps identified during Braemar vessel-broking vendor seeding.

Step 5A gap report identified 5 commodities that could not be mapped to any
existing system-managed commodity, and 3 commodity categories that did not
exist.  All INSERTs use ON CONFLICT DO NOTHING for idempotency.

Changes:

  Gap 1 — commodity_categories: 3 new categories
    1a. CARBON    — EU Emissions Trading System and voluntary carbon markets
    1b. POWER     — Electricity / power markets
    1c. NGL_LPG   — Natural gas liquids and liquefied petroleum gas

  Gap 2 — commodities: 5 new system-managed commodities
    2a. EUA              → CARBON    — EU Emissions Trading System allowance
    2b. NBP_GAS          → NATURAL_GAS — UK National Balancing Point gas
    2c. POWER_ELECTRICITY → POWER    — Generic power / electricity
    2d. FUEL_OIL         → REFINED_PRODUCTS — Heavy fuel oil / VLSFO
    2e. LPG              → NGL_LPG   — Liquefied petroleum gas

Pre-migration safety checks:
  - commodity_categories: no existing rows with codes CARBON, POWER, NGL_LPG.
  - commodities: no existing rows with codes EUA, NBP_GAS, POWER_ELECTRICITY,
      FUEL_OIL, LPG.
  - NATURAL_GAS and REFINED_PRODUCTS category codes already present in
      commodity_categories — used as FK targets for NBP_GAS and FUEL_OIL.

Revision ID: p145a1b2c3d4e5
Revises:     p144a1b2c3d4e5
Create Date: 2026-06-06
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p145a1b2c3d4e5"
down_revision: str | tuple | None = "p144a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    # ── Gap 1: INSERT 3 missing commodity_categories ──────────────────────────
    op.execute(sa.text("""
        INSERT INTO commodity_categories (category_id, category_code, category_name)
        VALUES
            (gen_random_uuid(), 'CARBON',  'Carbon'),
            (gen_random_uuid(), 'POWER',   'Power'),
            (gen_random_uuid(), 'NGL_LPG', 'NGL / LPG')
        ON CONFLICT (category_code) DO NOTHING
    """))

    # ── Gap 2: INSERT 5 missing system-managed commodities ────────────────────
    # NBP_GAS   → NATURAL_GAS category (pre-existing)
    # FUEL_OIL  → REFINED_PRODUCTS category (pre-existing)
    # EUA       → CARBON category (inserted above)
    # POWER_ELECTRICITY → POWER category (inserted above)
    # LPG       → NGL_LPG category (inserted above)
    op.execute(sa.text("""
        INSERT INTO commodities
            (commodity_id, category_id, commodity_name, commodity_code,
             is_system_managed, tenant_id)
        VALUES
            (
                gen_random_uuid(),
                (SELECT category_id FROM commodity_categories WHERE category_code = 'CARBON'),
                'EU Carbon Allowance (EUA)',
                'EUA',
                true, NULL
            ),
            (
                gen_random_uuid(),
                (SELECT category_id FROM commodity_categories WHERE category_code = 'NATURAL_GAS'),
                'UK NBP Gas',
                'NBP_GAS',
                true, NULL
            ),
            (
                gen_random_uuid(),
                (SELECT category_id FROM commodity_categories WHERE category_code = 'POWER'),
                'Power / Electricity',
                'POWER_ELECTRICITY',
                true, NULL
            ),
            (
                gen_random_uuid(),
                (SELECT category_id FROM commodity_categories WHERE category_code = 'REFINED_PRODUCTS'),
                'Fuel Oil',
                'FUEL_OIL',
                true, NULL
            ),
            (
                gen_random_uuid(),
                (SELECT category_id FROM commodity_categories WHERE category_code = 'NGL_LPG'),
                'LPG',
                'LPG',
                true, NULL
            )
        ON CONFLICT (commodity_code) DO NOTHING
    """))


def downgrade() -> None:
    # ── Reverse Gap 2: remove the 5 inserted commodities ─────────────────────
    # Safe only if no product_commodity_coverages rows reference these commodity_ids.
    op.execute(sa.text("""
        DELETE FROM commodities
        WHERE commodity_code IN ('EUA', 'NBP_GAS', 'POWER_ELECTRICITY', 'FUEL_OIL', 'LPG')
          AND is_system_managed = true
          AND tenant_id IS NULL
    """))

    # ── Reverse Gap 1: remove the 3 inserted categories ──────────────────────
    op.execute(sa.text("""
        DELETE FROM commodity_categories
        WHERE category_code IN ('CARBON', 'POWER', 'NGL_LPG')
    """))
