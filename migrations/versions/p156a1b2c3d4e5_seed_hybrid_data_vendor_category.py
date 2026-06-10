"""Seed HYBRID_DATA_VENDOR into taxonomy_categories.

Pure data migration — no schema changes. Taxonomy reference data only.

Gap identified during Energy Aspects vendor seeding. Energy Aspects operates
as a hybrid: it combines original analytical research (like a pure-play
commodity research firm) with proprietary data sets, satellite-derived
metrics, and technology tools (AI assistant, Data Explorer, Data API).
No existing vendor_type code accurately represents this multi-model
positioning:

  PURE_PLAY_COMMODITY   — research/analysis focused; EA also has data
                          products, satellite feeds, and tech tools
  BROKERS_AND_ANALYTICS — implies brokerage; EA has no brokerage function

HYBRID_DATA_VENDOR covers vendors whose offering spans both original
research/analysis AND proprietary data products/technology delivery —
the dominant model among modern energy market intelligence firms.

Taxonomy insert uses ON CONFLICT (code) DO NOTHING — safe to re-run.
Not tenant-scoped — taxonomy_categories has no RLS.

Revision ID: p156a1b2c3d4e5
Revises: p155a1b2c3d4e5
Create Date: 2026-06-10
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p156a1b2c3d4e5"
down_revision: str | tuple | None = "p155a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    # ── Vendor Category Gap: HYBRID_DATA_VENDOR ───────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_categories
            (id, code, label, description, display_order, is_active, created_at, updated_at)
        VALUES (
            gen_random_uuid(),
            'HYBRID_DATA_VENDOR',
            'Hybrid Data & Analytics Vendor',
            'Vendor whose offering spans both original analytical research and proprietary data products or technology delivery tools. Characteristic of modern energy and commodity intelligence firms that combine domain-expert research with satellite feeds, data APIs, AI tools, and platform access — e.g. Energy Aspects, Wood Mackenzie. Distinct from PURE_PLAY_COMMODITY (research-only) and BROKERS_AND_ANALYTICS (brokerage-inclusive).',
            7,
            true,
            now(),
            now()
        )
        ON CONFLICT (code) DO NOTHING
    """))


def downgrade() -> None:
    op.execute(sa.text("""
        DELETE FROM taxonomy_categories
        WHERE code = 'HYBRID_DATA_VENDOR'
    """))
