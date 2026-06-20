"""Seed ADVISORY_CONSULTING into taxonomy_product_categories.

STEP 5A taxonomy gap fix — FGE NexantECA vendor seeding.

Gap identified during FGE NexantECA (Facts Global Energy) vendor seeding.
FGE's LNG Commercial Advisory Services (CAS) product is a bespoke advisory
and contract review service — it does not produce research reports, price
assessments, data feeds, or analytics platforms.

None of the 16 active product_category codes accurately represents this class:

  RESEARCH_REPORTS  — general research/intelligence publications; does not
                      capture the bespoke contract negotiation, deal
                      structuring, and commercial advisory nature of CAS-type
                      services. Used as a temporary proxy during seeding.
  ANALYTICS_PLATFORM — technology/software tool; advisory services are not
                      platforms.
  DATA_FEED_API     — data delivery mechanism; not applicable.

ADVISORY_CONSULTING is the correct code for:
  - Bespoke contract review and finalization advisory (e.g. LNG commercial
    contracts, pricing formula review)
  - Deal structuring and commercial due diligence services
  - Strategic consulting retainers focused on market entry, M&A, and
    asset valuation
  - Expert witness and regulatory advisory mandates
  - Bespoke feasibility and market intelligence studies delivered as
    consulting engagements (not as recurring publications)

All of the above share the defining characteristics: engagements delivered by
analysts or experts on a bespoke / project basis, not as standardised recurring
publications, data feeds, or platform subscriptions.

Verbatim evidence (FGE LNG Commercial Advisory Services product page):
  "FGE's LNG commercial team has engaged in the review and finalization of
   more than ten major LNG commercial contracts over the past three years,
   involving major international oil companies (IOCs), traditional Asian &
   Middle Eastern LNG suppliers, portfolio players, as well as buyers from
   new markets."

Pre-migration safety checks:
  - taxonomy_product_categories: no existing row with code ADVISORY_CONSULTING.
  - No vendor_products rows reference this code (it is new; the affected FGE
    product currently holds RESEARCH_REPORTS as a proxy and will be corrected
    in the Tier-2 direct-SQL step that follows migration apply).
  - display_order=190 is the next available slot after CREDIT_RATING_SERVICE=180.

INSERT uses ON CONFLICT (code) DO NOTHING for idempotency.
Not tenant-scoped — taxonomy_product_categories has no RLS.

Revision ID: p171a1b2c3d4e5
Revises: p170a1b2c3d4e5
Create Date: 2026-06-20
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p171a1b2c3d4e5"
down_revision: str | tuple | None = "p170a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    # ── Product Category Gap: ADVISORY_CONSULTING ─────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_product_categories
            (id, code, label, description, display_order, is_active, created_at, updated_at)
        VALUES (
            gen_random_uuid(),
            'ADVISORY_CONSULTING',
            'Advisory & Consulting',
            'Bespoke advisory and consulting engagements delivered by analysts or domain '
            'experts on a project or retainer basis. Includes commercial contract review '
            'and finalization advisory (e.g. LNG, gas supply agreements), deal structuring '
            'and commercial due diligence, strategic consulting retainers covering market '
            'entry, M&A, and asset valuation, expert witness and regulatory advisory '
            'mandates, and bespoke feasibility or market intelligence studies delivered as '
            'consulting engagements rather than recurring publications. Distinguished from '
            'RESEARCH_REPORTS by being project-scoped and bespoke (not a standardised '
            'recurring publication) and from ANALYTICS_PLATFORM / DATA_FEED_API by '
            'delivering expert judgment and advice rather than data or software tools.',
            190,
            true,
            now(),
            now()
        )
        ON CONFLICT (code) DO NOTHING
    """))


def downgrade() -> None:
    # Safe only if no vendor_products rows reference this code.
    op.execute(sa.text("""
        DELETE FROM taxonomy_product_categories
        WHERE code = 'ADVISORY_CONSULTING'
    """))
