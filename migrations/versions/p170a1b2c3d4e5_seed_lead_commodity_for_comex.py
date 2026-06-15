"""Seed LEAD commodity for COMEX vendor seeding (STEP 5A gap report).

STEP 5A taxonomy gap identified during COMEX vendor seeding validation:

  Gap — commodities: 1 new system-managed commodity
    LEAD (BASE_METALS category)
    Verbatim evidence: "Lead Futures" (LED) product page on CME Group (COMEX).
    URL: https://www.cmegroup.com/markets/metals/base/lead.html
    Page states: "Physically delivered Lead futures contract (LED) is designed
    to meet the needs of the evolving lead marketplace and builds on the long
    history of our benchmark physically delivered futures contracts."
    Lead is a base metal traded on COMEX with its own dedicated futures
    contract (ticker LED). No LEAD commodity_code existed in the
    system-managed commodity list prior to this migration.

    category_id resolved via subquery:
      (SELECT category_id FROM commodity_categories WHERE category_code = 'BASE_METALS')

Pre-migration safety checks:
  - commodities: no existing row with commodity_code LEAD (verified).
  - commodity_categories: BASE_METALS category exists (category_code confirmed).
  - No product_commodity_coverages rows reference LEAD yet; the dependent
    product rows will be added in the Tier-2 direct-SQL step that follows.

All INSERTs use ON CONFLICT DO NOTHING for idempotency.

Revision ID: p170a1b2c3d4e5
Revises:     p169a1b2c3d4e5
Create Date: 2026-06-15
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p170a1b2c3d4e5"
down_revision: str | tuple | None = "p169a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    # ── LEAD — base metal commodity ───────────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO commodities
            (commodity_id, category_id, commodity_name, commodity_code, is_system_managed, tenant_id)
        VALUES
            (
                gen_random_uuid(),
                (SELECT category_id FROM commodity_categories WHERE category_code = 'BASE_METALS'),
                'Lead',
                'LEAD',
                true,
                NULL
            )
        ON CONFLICT (commodity_code) DO NOTHING
    """))


def downgrade() -> None:
    # Safe only if no product_commodity_coverages rows reference this commodity.
    op.execute(sa.text("""
        DELETE FROM commodities
        WHERE commodity_code = 'LEAD'
          AND is_system_managed = true
          AND NOT EXISTS (
              SELECT 1 FROM product_commodity_coverages pcc
              WHERE pcc.commodity_id = (
                  SELECT commodity_id FROM commodities
                  WHERE commodity_code = 'LEAD' AND is_system_managed = true
              )
          )
    """))
