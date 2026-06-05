"""Seed taxonomy gaps identified during Cboe vendor seeding (STEP 5A gap report).

STEP 5A identified two classes of missing taxonomy codes:

  Gap 1 — taxonomy_subsegments: 2 new subsegment codes
    1a. FX_MARKETS  → segment FINANCIAL_MULTI_ASSET
        Verbatim evidence: "$55.41B spot average daily volume",
        "anonymous quotes from top global bank market makers"
        (Cboe FX Market Data product page)
    1b. INDEX_DATA  → segment FINANCIAL_MULTI_ASSET
        Verbatim evidence: "1,900+ index values including SPX and VIX"
        (Cboe Global Indices Feed product page)

  Gap 2 — taxonomy_geographic_markets: 5 new financial-market codes
    Cboe products cover financial exchange markets that have no matching
    codes in the commodity-focused geographic market taxonomy.
    Verbatim evidence: "data from 23 global markets", "Pan-European markets",
    "Canadian listed companies", "Australian equities"
    2a. US_EQUITIES_MARKETS       → region NORTH_AMERICA  (display_order 11)
    2b. EUROPE_EQUITIES_MARKETS   → region EUROPE         (display_order 12)
    2c. CANADA_EQUITIES_MARKETS   → region NORTH_AMERICA  (display_order 13)
    2d. AUSTRALIA_EQUITIES_MARKETS → region ASIA_PACIFIC  (display_order 14)
    2e. GLOBAL_FX                 → region GLOBAL         (display_order 15)

Pre-migration safety checks:
  - taxonomy_subsegments: no existing rows with codes FX_MARKETS or INDEX_DATA.
  - segment_code FINANCIAL_MULTI_ASSET is a valid taxonomy_segments.code FK target.
  - taxonomy_geographic_markets: no existing rows with any of the 5 new codes.
  - region_code values NORTH_AMERICA, EUROPE, ASIA_PACIFIC, GLOBAL all exist
    in taxonomy_regions (seeded in p49, p94).
  - No vendor_products or product_market_coverages rows reference these codes
    (they are new; product_market_coverages rows are inserted in the Tier-2
    direct-SQL step that follows migration apply).

All INSERTs use ON CONFLICT DO NOTHING for idempotency.

Revision ID: p146a1b2c3d4e5
Revises:     p145a1b2c3d4e5
Create Date: 2026-06-06
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p146a1b2c3d4e5"
down_revision: str | tuple | None = "p145a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    # ── Gap 1: INSERT 2 missing subsegments ──────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_subsegments
            (id, code, label, description, display_order, is_active, segment_code, created_at, updated_at)
        VALUES
            (
                gen_random_uuid(),
                'FX_MARKETS',
                'FX Markets',
                'Spot and forward foreign exchange market data, pricing, and analytics '
                'from bank market makers and electronic trading venues. Covers major, '
                'minor, and exotic currency pairs.',
                114, true, 'FINANCIAL_MULTI_ASSET', now(), now()
            ),
            (
                gen_random_uuid(),
                'INDEX_DATA',
                'Index Data',
                'Real-time and historical equity index values, constituent data, and '
                'index methodology content. Covers broad market indices (e.g. SPX), '
                'volatility indices (e.g. VIX), sector indices, and strategy indices.',
                115, true, 'FINANCIAL_MULTI_ASSET', now(), now()
            )
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Gap 2: INSERT 5 missing geographic market codes ───────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_geographic_markets
            (id, code, label, region_code, is_active, description, display_order, created_at, updated_at)
        VALUES
            (
                gen_random_uuid(),
                'US_EQUITIES_MARKETS',
                'US Equities Markets',
                'NORTH_AMERICA',
                true,
                'United States equity, options, and index markets including Cboe, NYSE, and Nasdaq '
                'exchange venues. Covers equities, listed options, index derivatives, and related '
                'financial instruments traded on US exchanges.',
                11, now(), now()
            ),
            (
                gen_random_uuid(),
                'EUROPE_EQUITIES_MARKETS',
                'European Equities Markets',
                'EUROPE',
                true,
                'Pan-European equity and derivatives markets spanning multiple exchange venues '
                'across the EU and UK, including equities, ETFs, and listed derivatives on '
                'European companies and indices.',
                12, now(), now()
            ),
            (
                gen_random_uuid(),
                'CANADA_EQUITIES_MARKETS',
                'Canadian Equities Markets',
                'NORTH_AMERICA',
                true,
                'Canadian listed equities and derivatives markets, covering TSX, TSXV, and '
                'Cboe Canada exchange venues. Includes market data for Canadian-listed companies '
                'and equity options.',
                13, now(), now()
            ),
            (
                gen_random_uuid(),
                'AUSTRALIA_EQUITIES_MARKETS',
                'Australian Equities Markets',
                'ASIA_PACIFIC',
                true,
                'Australian equity and derivatives markets operated by Cboe Australia and ASX, '
                'covering listed equities, ETFs, and exchange-traded derivatives on Australian '
                'companies and indices.',
                14, now(), now()
            ),
            (
                gen_random_uuid(),
                'GLOBAL_FX',
                'Global FX',
                'GLOBAL',
                true,
                'Global foreign exchange market covering spot, forward, and swap transactions '
                'across all currency pairs. Includes inter-dealer and dealer-to-client venues '
                'with anonymous and disclosed liquidity from top global bank market makers.',
                15, now(), now()
            )
        ON CONFLICT (code) DO NOTHING
    """))


def downgrade() -> None:
    # ── Reverse Gap 2: remove the 5 inserted geographic markets ──────────────
    # Safe only if no product_market_coverages rows reference these codes.
    op.execute(sa.text("""
        DELETE FROM taxonomy_geographic_markets
        WHERE code IN (
            'US_EQUITIES_MARKETS',
            'EUROPE_EQUITIES_MARKETS',
            'CANADA_EQUITIES_MARKETS',
            'AUSTRALIA_EQUITIES_MARKETS',
            'GLOBAL_FX'
        )
    """))

    # ── Reverse Gap 1: remove the 2 inserted subsegments ─────────────────────
    # Safe only if no vendor_products rows reference these codes.
    op.execute(sa.text("""
        DELETE FROM taxonomy_subsegments
        WHERE code IN ('FX_MARKETS', 'INDEX_DATA')
    """))
