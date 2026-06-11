"""Seed LEVERAGED_LOAN_PRICING into taxonomy_subsegments.

STEP 5A taxonomy gap fix — IHS Markit vendor seeding.

Gap identified during IHS Markit child vendor seeding. IHS Markit's
"Loan and CLO Pricing Data" product explicitly covers:

  - Independent bid-offer pricing, analytics and liquidity measures
    daily for over 8,000 leveraged loan facilities worldwide
  - Mapping to over 400,000 industry identifiers
  - CLO (Collateralised Loan Obligation) pricing

No existing subsegment code accurately represents this niche:

  STRUCTURED_PRODUCTS  — captures CLO/ABS/MBS structured instruments
                         but not the leveraged loan facility pricing
                         side (separate instrument class, separate
                         market participants, separate pricing sources).
  DERIVATIVES_ANALYTICS — covers derivatives/risk analytics tools;
                          leveraged loan pricing is a cash instrument
                          market, not a derivatives product.
  INDEX_DATA            — index data; leveraged loan pricing is
                          per-instrument pricing, not an index.

LEVERAGED_LOAN_PRICING is the correct code for:
  - Independent daily bid-offer pricing of leveraged loan facilities
  - Loan syndication and secondary market pricing data
  - CLO liability and asset pricing
  - Liquidity measures and analytics for leveraged credit instruments
  - Used by CLO managers, leveraged finance desks, loan agents,
    prime brokers, and risk/compliance teams

Placed under FINANCIAL_MULTI_ASSET: leveraged loans and CLOs are
purely financial instruments (not commodity-linked), consumed by
financial services participants — consistent with INDEX_DATA (115)
and FX_MARKETS (114) under the same parent segment.

Verbatim evidence (IHS Markit Loan and CLO Pricing Data product page,
extracted via search index):
  "Independent bid-offer pricing, analytics and liquidity measures
   daily for over 8,000 leveraged loan facilities worldwide mapping
   to over 400,000 industry identifiers."

Pre-migration safety checks:
  - taxonomy_subsegments: no existing row with code LEVERAGED_LOAN_PRICING.
  - No vendor_products rows reference this code (it is new; the
    1 affected IHS Markit product currently has NULL subsegment and
    will be updated via direct SQL after migration apply).
  - display_order=123 is the next available slot after
    PHYSICAL_CLIMATE_RISK=122.
  - segment_code=FINANCIAL_MULTI_ASSET exists in taxonomy_segments.

INSERT uses ON CONFLICT (code) DO NOTHING for idempotency.
Not tenant-scoped — taxonomy_subsegments has no RLS.

Revision ID: p161a1b2c3d4e5
Revises: p160a1b2c3d4e5
Create Date: 2026-06-11
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p161a1b2c3d4e5"
down_revision: str | tuple | None = "p160a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    # ── Subsegment Gap: LEVERAGED_LOAN_PRICING ────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_subsegments
            (id, code, label, description, display_order, is_active,
             segment_code, created_at, updated_at)
        VALUES (
            gen_random_uuid(),
            'LEVERAGED_LOAN_PRICING',
            'Leveraged Loan Pricing',
            'Independent pricing, analytics and liquidity measures for leveraged '
            'loan facilities and CLOs. Covers daily bid-offer pricing of leveraged '
            'loan syndications, secondary market loan trading data, CLO liability '
            'and asset pricing, and associated liquidity metrics. Consumed by CLO '
            'managers, leveraged finance desks, loan agents, prime brokers, and '
            'risk and compliance teams.',
            123,
            true,
            'FINANCIAL_MULTI_ASSET',
            now(),
            now()
        )
        ON CONFLICT (code) DO NOTHING
    """))


def downgrade() -> None:
    # Safe only if no vendor_products rows reference this code.
    op.execute(sa.text("""
        DELETE FROM taxonomy_subsegments
        WHERE code = 'LEVERAGED_LOAN_PRICING'
          AND NOT EXISTS (
              SELECT 1 FROM vendor_products
              WHERE product_subsegment = 'LEVERAGED_LOAN_PRICING'
          )
    """))
