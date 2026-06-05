"""Seed two missing geographic market codes: RUSSIA_CIS and MIDDLE_EAST.

Gaps identified during Argus Media vendor seeding:
  - Argus Eurasia Energy covers the former Soviet Union (primary scope).
    No FSU/CIS geographic market existed; RUSSIA_CIS fills that gap.
  - Argus Ammonia explicitly names the Middle East as a principal market.
    No broad Middle East market code existed; MIDDLE_EAST fills that gap.

Both codes reference region_code values already present in taxonomy_regions
(CIS_RUSSIA and MIDDLE_EAST respectively — added in p94).

These codes are high-reuse additions: CIS/Russia and Middle East coverage
appear across crude oil (Urals, ESPO), pipeline gas, coal, metals, and
fertilizer products and will be needed for future vendor seedings
(S&P Global Commodity Insights, Wood Mackenzie, ICIS, Fastmarkets, etc.).

display_order: continues from current max of 8 (AUSTRALIA_LNG).
  RUSSIA_CIS  → 9
  MIDDLE_EAST → 10

All INSERTs use ON CONFLICT (code) DO NOTHING for idempotency.

Pre-migration safety checks:
  - taxonomy_geographic_markets: no existing rows with code RUSSIA_CIS or MIDDLE_EAST.
  - region_code 'CIS_RUSSIA' present in taxonomy_regions (p94).
  - region_code 'MIDDLE_EAST' present in taxonomy_regions (p94).
  - No product_market_coverages rows reference these codes (they are new).

Revision ID: p144a1b2c3d4e5
Revises:     p143a1b2c3d4e5
Create Date: 2026-06-05
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p144a1b2c3d4e5"
down_revision: str | tuple | None = "p143a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    op.execute(sa.text("""
        INSERT INTO taxonomy_geographic_markets
            (id, code, label, region_code, is_active, description, display_order, created_at, updated_at)
        VALUES
            (
                gen_random_uuid(),
                'RUSSIA_CIS',
                'Russia / CIS',
                'CIS_RUSSIA',
                true,
                'Russia and the broader Commonwealth of Independent States (former Soviet Union) '
                'covering crude oil (Urals, ESPO), pipeline gas, coal, metals, and fertilizer markets.',
                9, now(), now()
            ),
            (
                gen_random_uuid(),
                'MIDDLE_EAST',
                'Middle East',
                'MIDDLE_EAST',
                true,
                'Broad Middle East region covering crude oil, LNG, petrochemicals, fertilizers, '
                'and ammonia markets across Gulf states and the wider region.',
                10, now(), now()
            )
        ON CONFLICT (code) DO NOTHING
    """))


def downgrade() -> None:
    # Safe only if no product_market_coverages rows reference these codes.
    op.execute(sa.text("""
        DELETE FROM taxonomy_geographic_markets
        WHERE code IN ('RUSSIA_CIS', 'MIDDLE_EAST')
    """))
