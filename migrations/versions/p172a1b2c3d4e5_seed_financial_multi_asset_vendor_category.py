"""Seed FINANCIAL_MULTI_ASSET into taxonomy_categories.

STEP 5A taxonomy gap fix — FactSet vendor seeding.

Gap identified during FactSet vendor seeding. The prompt-seed mapping rules
state: 'financial terminals / multi-asset' → FINANCIAL_MULTI_ASSET for
vendor_type. The code was absent from taxonomy_categories.

FINANCIAL_MULTI_ASSET is the correct code for vendors whose primary business
model is delivering integrated multi-asset financial data platforms — combining
equities, fixed income, FX, derivatives, and alternatives — typically via a
centralized workstation or data layer for buy-side and sell-side investment
professionals.

Distinction from adjacent codes already in the table:

  PURE_PLAY_FINANCIAL   — correct for vendors offering narrow, single-asset-
                          class financial data products (e.g. fixed-income-only
                          pricing providers). Does NOT capture the broad multi-
                          asset terminal/platform business model.

  MULTI_ASSET           — a structural descriptor for product coverage breadth,
                          not a vendor-type business model classification.
                          taxonomy_categories classifies vendor business model,
                          not product scope.

  HYBRID_DATA_VENDOR    — reserved for vendors that span both original
                          analytical research AND proprietary data/technology
                          delivery (p156). Not the right fit for financial
                          terminal vendors whose core product is data
                          aggregation and platform access.

FINANCIAL_MULTI_ASSET applies to vendors such as FactSet, whose core offering
is an integrated workstation connecting 800+ data sources (proprietary,
third-party, and in-house) for financial professionals across multiple asset
classes — supplemented by data feeds, APIs, and workflow tools.

Pre-migration safety checks:
  - taxonomy_categories: no existing row with code FINANCIAL_MULTI_ASSET.
  - The code FINANCIAL_MULTI_ASSET already exists in taxonomy_segments
    (primary_segment dimension, p146); the two tables are independent.
    Sharing a code string across dimensions is safe — each table has its
    own unique constraint on (code) and carries different semantics.
  - FactSet vendor_type was temporarily set to PURE_PLAY_FINANCIAL during
    seeding; corrected to FINANCIAL_MULTI_ASSET via Tier-2 direct SQL after
    this migration applies.
  - display_order=8 is the next available slot after HYBRID_DATA_VENDOR=7.

INSERT uses ON CONFLICT (code) DO NOTHING for idempotency.
Not tenant-scoped — taxonomy_categories has no RLS.

Revision ID: p172a1b2c3d4e5
Revises: p171a1b2c3d4e5
Create Date: 2026-06-20
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p172a1b2c3d4e5"
down_revision: str | tuple | None = "p171a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    # ── Vendor Category Gap: FINANCIAL_MULTI_ASSET ────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_categories
            (id, code, label, description, display_order, is_active, created_at, updated_at)
        VALUES (
            gen_random_uuid(),
            'FINANCIAL_MULTI_ASSET',
            'Financial Multi-Asset',
            'Multi-asset financial data and terminal vendors offering integrated platforms '
            'covering equities, fixed income, FX, derivatives, and alternatives. Typically '
            'serve buy-side and sell-side investment professionals with a centralized '
            'workstation or data layer that aggregates proprietary, third-party, and '
            'in-house content across multiple asset classes. Examples: FactSet, Bloomberg, '
            'Refinitiv/LSEG. Distinct from PURE_PLAY_FINANCIAL (narrow single-asset-class '
            'financial data) and HYBRID_DATA_VENDOR (spans original analytical research '
            'plus data/technology delivery).',
            8,
            true,
            now(),
            now()
        )
        ON CONFLICT (code) DO NOTHING
    """))


def downgrade() -> None:
    # Safe only if no vendors rows reference this code.
    # If FactSet (or other vendors) have been updated to FINANCIAL_MULTI_ASSET,
    # revert those rows to PURE_PLAY_FINANCIAL before running downgrade.
    op.execute(sa.text("""
        DELETE FROM taxonomy_categories
        WHERE code = 'FINANCIAL_MULTI_ASSET'
    """))
