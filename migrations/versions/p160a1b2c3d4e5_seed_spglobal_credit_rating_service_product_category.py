"""Seed CREDIT_RATING_SERVICE into taxonomy_product_categories.

STEP 5A taxonomy gap fix — S&P Global vendor seeding.

Gap identified during S&P Global parent vendor seeding. S&P Global Ratings
produces 24 distinct rating/assessment products (Credit Ratings, Fund Ratings,
Insurer Financial Strength Ratings, Credit Assessments, Climate Transition
Assessments, Second Party Opinions, Servicer Evaluations, etc.) that are formally
issued analytical opinions on credit quality, financial strength, or risk profile
published by a recognised credit rating agency (CRA).

None of the 15 active product_category codes accurately represents this product
class:

  RESEARCH_REPORTS  — general research/intelligence documents; does not capture
                      the regulated-opinion, letter-grade, CRA-issued nature of a
                      credit rating. Used as a temporary proxy during seeding;
                      must be replaced.
  ANALYTICS_PLATFORM — technology/software tool; credit ratings are not platforms.
  PRICE_ASSESSMENT  — commodity price opinions; credit ratings are not price opinions.

CREDIT_RATING_SERVICE is the correct code for:
  - Issuer / issue credit ratings (public, private, confidential)
  - Fund credit quality ratings and principal stability fund ratings
  - Financial strength ratings (insurer, bank)
  - Credit assessments and credit estimates (point-in-time, confidential)
  - Counterparty instrument ratings
  - Preliminary ratings (pre-transaction)
  - Climate transition assessments (credibility opinions on transition plans)
  - Second party opinions (independent review of sustainable finance frameworks)
  - Servicer evaluations (operational risk assessments on loan servicers)
  - National / regional scale credit ratings
  - Asset manager practices classifications

All of the above share the defining characteristics: formally issued opinions
by a recognised/regulated rating provider, distributed as letter-grade ratings
or structured assessments, subject to CRA regulatory frameworks (EU CRA
Regulation, SEC NRSRO registration), and used as regulatory inputs in bond
indentures, capital requirements, and investment mandates.

Verbatim evidence (S&P Global Ratings Credit Ratings product page):
  "S&P Global Ratings is a leading provider of Credit Ratings and trusted
   opinions on issuer creditworthiness and default risk. The world's financial
   markets depend on S&P Global Ratings for our accessible insights and valued
   perspectives that drive clarity and growth in the market."

Verbatim evidence (S&P Global Ratings Second Party Opinions product page):
  "Point-in-time analysis of sustainable finance instruments, programs, or
   frameworks. Covers green, social, sustainability, and transition types of
   Use of Proceeds SPOs."

Verbatim evidence (S&P Global Ratings Servicer Evaluations product page):
  "Consistent, objective analysis of servicer performance introduced in 1989.
   Evaluates a company's ability to handle the demands of servicing loans and
   asset portfolios."

Pre-migration safety checks:
  - taxonomy_product_categories: no existing row with code CREDIT_RATING_SERVICE.
  - No vendor_products rows reference this code (it is new; the 24 affected
    S&P Global Ratings products currently hold RESEARCH_REPORTS as a proxy and
    will be corrected in the Tier-2 direct-SQL step that follows migration apply).
  - display_order=180 is the next available slot after HOSTING_INFRASTRUCTURE=170.

INSERT uses ON CONFLICT (code) DO NOTHING for idempotency.
Not tenant-scoped — taxonomy_product_categories has no RLS.

Revision ID: p160a1b2c3d4e5
Revises: p159a1b2c3d4e5
Create Date: 2026-06-11
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p160a1b2c3d4e5"
down_revision: str | tuple | None = "p159a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    # ── Product Category Gap: CREDIT_RATING_SERVICE ───────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_product_categories
            (id, code, label, description, display_order, is_active, created_at, updated_at)
        VALUES (
            gen_random_uuid(),
            'CREDIT_RATING_SERVICE',
            'Credit Rating Service',
            'Formally issued analytical opinions on credit quality, financial strength, or '
            'risk profile published by a recognised credit rating agency (CRA). Includes '
            'public and private issuer/issue credit ratings, fund ratings, principal '
            'stability fund ratings, financial strength ratings (insurer, bank), credit '
            'assessments, credit estimates, counterparty instrument ratings, preliminary '
            'ratings, national/regional scale ratings, climate transition assessments, '
            'second-party opinions on sustainable finance frameworks, asset manager '
            'practices classifications, and servicer evaluations. Distinguished from '
            'RESEARCH_REPORTS by being subject to CRA regulatory frameworks (EU CRA '
            'Regulation, SEC NRSRO registration) and used as regulatory inputs in bond '
            'indentures, capital requirements, and investment mandates.',
            180,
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
        WHERE code = 'CREDIT_RATING_SERVICE'
    """))
