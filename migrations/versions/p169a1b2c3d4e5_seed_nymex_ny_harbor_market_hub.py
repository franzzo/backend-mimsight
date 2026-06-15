"""Seed NY_HARBOR market hub for NYMEX vendor seeding.

STEP 5A taxonomy gap fix — NYMEX (CME Group) vendor seeding.

Gap identified during NYMEX product coverage validation:
  - "NY Harbor ULSD Futures" product name explicitly names "NY Harbor"
  - "RBOB Gasoline Futures" settles at NY Harbor (RBOB = Reformulated
    Blendstock for Oxygenate Blending, delivery point New York Harbor)

NY Harbor is the primary delivery hub for NYMEX refined petroleum products
futures, including ULSD (Ultra-Low Sulfur Diesel) and RBOB gasoline.
The product name "NY Harbor ULSD Futures" is the verbatim name as listed
on the CME Group product catalogue.

No existing market hub code covers this location:
  NYMEX — the exchange venue, not the delivery point
  CUSHING_WTI — Oklahoma crude oil delivery hub; not refined products

Pre-migration safety checks:
  - taxonomy_market_hubs: no row with code NY_HARBOR.
  - product_market_coverages: no existing rows referencing NY_HARBOR
    (FK would have rejected them).
  - display_order = 1630 (current max = 1620).

All INSERTs use ON CONFLICT (code) DO NOTHING for idempotency.
taxonomy_market_hubs is platform-scope (not tenant-scoped) — no RLS needed.

Revision ID: p169a1b2c3d4e5
Revises: p168a1b2c3d4e5
Create Date: 2026-06-14
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p169a1b2c3d4e5"
down_revision: str | tuple | None = "p168a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    # ── NY_HARBOR — New York Harbor refined products hub ─────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_market_hubs
            (id, code, label, short_label, domain, sector, hub_type,
             region_code, description, display_order, is_active, created_at, updated_at)
        VALUES (
            gen_random_uuid(),
            'NY_HARBOR',
            'New York Harbor (NY Harbor)',
            'NY Harbor',
            'Commodities',
            'Refined Products',
            'Trading Hub',
            'NORTH_AMERICA',
            'New York Harbor — the primary NYMEX delivery point for refined '
            'petroleum products futures. Delivery hub for NYMEX NY Harbor '
            'Ultra-Low Sulfur Diesel (ULSD) Futures and NYMEX RBOB Gasoline '
            'Futures. Key Northeast US refined products pricing reference.',
            1630,
            true,
            now(),
            now()
        )
        ON CONFLICT (code) DO NOTHING
    """))


def downgrade() -> None:
    op.execute(sa.text("""
        DELETE FROM taxonomy_market_hubs
        WHERE code = 'NY_HARBOR'
          AND NOT EXISTS (
              SELECT 1 FROM product_market_coverages
              WHERE market_hub_code = 'NY_HARBOR'
          )
    """))
