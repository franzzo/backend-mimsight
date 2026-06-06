"""Seed taxonomy gaps identified during CME Group (parent) vendor seeding (STEP 5A gap report).

STEP 5A identified two classes of missing taxonomy codes:

  Gap 1 — taxonomy_product_categories: 2 new product category codes
    1a. CLEARING_SERVICE
        Verbatim evidence (CME ClearPort): "ClearPort is a comprehensive set of
        flexible clearing services for the global OTC market that clears transactions
        across 1,800 listed contracts over multiple asset classes."
        Verbatim evidence (CME Clearing): "CME Clearing acts as the central
        counterparty for 20 million daily transactions, serving as the buyer for
        every seller and the seller for every buyer."
    1b. HOSTING_INFRASTRUCTURE
        Verbatim evidence (CME Co-Location Services): "CME Group Co-Location Services
        offers connectivity, hosting, and support for electronic trading equipment.
        Located 35 miles from CME Group headquarters, in Aurora, IL, the
        state-of-the-art data center houses customer equipment in addition to the
        trade matching engines for all CME Globex products."

  Gap 2 — taxonomy_subsegments: 2 new subsegment codes
    2a. OTC_CLEARING  → segment DERIVATIVES_RISK_ANALYTICS
        Verbatim evidence: "comprehensive set of flexible clearing services for the
        global OTC market" (CME ClearPort product page)
    2b. EXCHANGE_INFRASTRUCTURE  → segment DERIVATIVES_RISK_ANALYTICS
        Verbatim evidence: "Co-Location and Data Center Services" / "connectivity,
        hosting, and support for electronic trading equipment" (CME Co-Location
        Services product page)

Pre-migration safety checks:
  - taxonomy_product_categories: no existing rows with codes CLEARING_SERVICE or
    HOSTING_INFRASTRUCTURE.
  - taxonomy_subsegments: no existing rows with codes OTC_CLEARING or
    EXCHANGE_INFRASTRUCTURE.
  - segment_code DERIVATIVES_RISK_ANALYTICS is a valid taxonomy_segments.code FK target
    (seeded in early bootstrap migrations, present in DB).
  - No vendor_products rows reference these codes (they are new; the 3 held
    products — CME ClearPort, CME Clearing, CME Co-Location Services — will be
    inserted in the Tier-2 direct-SQL step that follows migration apply).

All INSERTs use ON CONFLICT (code) DO NOTHING for idempotency.

Revision ID: p147a1b2c3d4e5
Revises:     p146a1b2c3d4e5
Create Date: 2026-06-06
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p147a1b2c3d4e5"
down_revision: str | tuple | None = "p146a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    # ── Gap 1: INSERT 2 missing product category codes ────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_product_categories
            (id, code, label, description, display_order, is_active, created_at, updated_at)
        VALUES
            (
                gen_random_uuid(),
                'CLEARING_SERVICE',
                'Clearing Service',
                'Central counterparty clearing and OTC trade registration services. '
                'Includes exchange-operated clearing houses that interpose between buyers '
                'and sellers to mitigate counterparty risk, and OTC clearing portals that '
                'allow participants to submit off-exchange transactions into clearing.',
                160, true, now(), now()
            ),
            (
                gen_random_uuid(),
                'HOSTING_INFRASTRUCTURE',
                'Hosting & Co-Location Infrastructure',
                'Physical co-location and data center hosting services for trading firms. '
                'Includes cabinets, power, bandwidth, and connectivity options within '
                'exchange-operated or proximity data centers that house trading equipment '
                'alongside exchange matching engines for low-latency market access.',
                170, true, now(), now()
            )
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Gap 2: INSERT 2 missing subsegment codes ──────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_subsegments
            (id, code, label, description, display_order, is_active, segment_code, created_at, updated_at)
        VALUES
            (
                gen_random_uuid(),
                'OTC_CLEARING',
                'OTC Clearing',
                'Over-the-counter derivatives clearing services and trade registration '
                'portals. Covers central clearing for interest rate, energy, agricultural, '
                'FX, equity index, and metals OTC products, providing counterparty risk '
                'mitigation and neutral settlement prices across asset classes.',
                116, true, 'DERIVATIVES_RISK_ANALYTICS', now(), now()
            ),
            (
                gen_random_uuid(),
                'EXCHANGE_INFRASTRUCTURE',
                'Exchange Infrastructure & Co-Location',
                'Exchange-operated co-location, data center hosting, and low-latency '
                'connectivity services. Enables trading firms to house equipment alongside '
                'exchange matching engines for minimum-latency access to exchange markets, '
                'including dedicated bandwidth, remote hands support, and tiered power options.',
                117, true, 'DERIVATIVES_RISK_ANALYTICS', now(), now()
            )
        ON CONFLICT (code) DO NOTHING
    """))


def downgrade() -> None:
    # ── Reverse Gap 2: remove the 2 inserted subsegments ─────────────────────
    # Safe only if no vendor_products rows reference these codes.
    op.execute(sa.text("""
        DELETE FROM taxonomy_subsegments
        WHERE code IN ('OTC_CLEARING', 'EXCHANGE_INFRASTRUCTURE')
    """))

    # ── Reverse Gap 1: remove the 2 inserted product categories ──────────────
    # Safe only if no vendor_products rows reference these codes.
    op.execute(sa.text("""
        DELETE FROM taxonomy_product_categories
        WHERE code IN ('CLEARING_SERVICE', 'HOSTING_INFRASTRUCTURE')
    """))
