"""Seed ETHANE and ETHANOL as system-managed commodities.

Tier-1 — STEP 5A gap fix for Genscape child vendor seeding.
Taxonomy seed data belongs in Alembic per the Three-Tier Data Architecture
(consistent with p145, p149, p155, p157, p163).

Gap evidence
────────────
ETHANE   — Verbatim (NGLs Monthly Supply & Demand, Genscape/Wood Mackenzie hub page):
            "Gain an understanding of the drivers of NGL supply and demand on a
             regional basis with monthly outlooks for ethane, propane and butane."
            Category: NGL_LPG (ethane is the lightest NGL, C2, extracted from
            natural gas processing alongside propane and butane).
            The seed agent substituted LPG as the closest code (STEP 5A violation:
            'Do NOT map to the closest code').  Those proxy LPG rows are removed
            in the direct-SQL follow-on after this migration.

ETHANOL  — Verbatim (Maritime Commodity Reports, Genscape/Wood Mackenzie):
            "weekly updates of product movements covering flows from the ARA and
             Baltic regions, waterborne crude, refined products, LPG exports, and
             ethanol exports."
            Category: REFINED_PRODUCTS (ethanol tracked as a waterborne commodity
            export alongside refined products in the maritime context).
            The seed agent omitted the coverage row entirely but silently — STEP 5A
            rule 2 ('Do NOT skip silently') was violated.  The missing coverage row
            for Maritime Commodity Reports is added in the direct-SQL follow-on.

Revision ID: p165a1b2c3d4e5
Revises: p164a1b2c3d4e5
Create Date: 2026-06-12
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p165a1b2c3d4e5"
down_revision: str | tuple | None = "p164a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    op.execute(sa.text("""
        INSERT INTO commodities (commodity_id, category_id, commodity_name, commodity_code, is_system_managed, tenant_id)
        VALUES
            (gen_random_uuid(),
             (SELECT category_id FROM commodity_categories WHERE category_code = 'NGL_LPG'),
             'Ethane', 'ETHANE', true, NULL),

            (gen_random_uuid(),
             (SELECT category_id FROM commodity_categories WHERE category_code = 'REFINED_PRODUCTS'),
             'Ethanol', 'ETHANOL', true, NULL)
        ON CONFLICT (commodity_code) DO NOTHING
    """))


def downgrade() -> None:
    op.execute(sa.text("""
        DELETE FROM commodities
        WHERE commodity_code IN ('ETHANE', 'ETHANOL')
          AND is_system_managed = true
          AND NOT EXISTS (
              SELECT 1 FROM product_commodity_coverages pcc
              WHERE pcc.commodity_id = commodities.commodity_id
          )
    """))
