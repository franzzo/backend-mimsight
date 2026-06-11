"""Seed 4 missing carbon market commodities identified during PRODUCT_COVERAGE ingestion.

Pre-flight validation in _preflight_product_coverage() rejected these commodity
item_name values because the commodities table had no matching rows:

  california carbon allowance (cca)  → California Carbon Allowance (CCA)
  carbon offset / vcu                → Carbon Offset / VCU
  rggi allowance                     → RGGI Allowance
  uk allowance (uka)                 → UK Allowance (UKA)

Root cause: p145 seeded only the EU EUA into the CARBON category. The three
other compliance market instruments (CCA, RGGI, UKA) and voluntary carbon
credits (VCU) were never added.

The CARBON commodity_category was created by p145 — no new categories needed.

Category assignments:
  CARBON — California Carbon Allowance (CCA)   — CA cap-and-trade allowance
  CARBON — Carbon Offset / VCU                 — voluntary carbon unit
  CARBON — RGGI Allowance                      — Regional Greenhouse Gas Initiative
  CARBON — UK Allowance (UKA)                  — UK ETS allowance (post-Brexit)

Revision ID: p157a1b2c3d4e5
Revises: p156a1b2c3d4e5
Create Date: 2026-06-10
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op


revision: str = "p157a1b2c3d4e5"
down_revision: str | tuple | None = "p156a1b2c3d4e5"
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
                (SELECT category_id FROM commodity_categories WHERE category_code = 'CARBON'),
                'California Carbon Allowance (CCA)',
                'CCA',
                true, NULL
            ),
            (
                gen_random_uuid(),
                (SELECT category_id FROM commodity_categories WHERE category_code = 'CARBON'),
                'Carbon Offset / VCU',
                'CARBON_OFFSET_VCU',
                true, NULL
            ),
            (
                gen_random_uuid(),
                (SELECT category_id FROM commodity_categories WHERE category_code = 'CARBON'),
                'RGGI Allowance',
                'RGGI',
                true, NULL
            ),
            (
                gen_random_uuid(),
                (SELECT category_id FROM commodity_categories WHERE category_code = 'CARBON'),
                'UK Allowance (UKA)',
                'UKA',
                true, NULL
            )
        ON CONFLICT (commodity_code) DO NOTHING
    """))


def downgrade() -> None:
    op.execute(sa.text("""
        DELETE FROM commodities
        WHERE commodity_code IN ('CCA', 'CARBON_OFFSET_VCU', 'RGGI', 'UKA')
          AND is_system_managed = true
          AND tenant_id IS NULL
    """))
