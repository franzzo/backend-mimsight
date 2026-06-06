"""Seed taxonomy gaps identified during CME Group (CBOT) vendor seeding (STEP 5A gap report).

STEP 5A identified two classes of missing taxonomy codes:

  Gap 1 — taxonomy_subsegments: 4 new subsegment codes
    1a. AGRICULTURAL_BENCHMARKS → segment BENCHMARK_PRICE_REPORTING
        Verbatim evidence: "Manage risk, facilitate price discovery and capture market
        opportunities with benchmark CME Group Grain and Oilseed futures and options,
        including Corn, Soybeans, Wheat and more." (CBOT Grain and Oilseed product page)
        "Discover benchmark solutions for managing price risk and accessing opportunities
        in the global wheat markets." (CBOT Wheat Futures product page)
    1b. LIVESTOCK_MARKETS → segment BENCHMARK_PRICE_REPORTING
        Verbatim evidence: "Respond to market fundamentals and capitalize on price
        movements in livestock." / "Manage the inherent price risk of livestock production
        and processing with Live Cattle, Feeder Cattle, Lean Hogs and Pork Cutout futures
        and options." (CBOT Livestock product page)
    1c. DAIRY_MARKETS → segment BENCHMARK_PRICE_REPORTING
        Verbatim evidence: "Manage dairy price risk inherent in your operation with CME
        Group contracts." / "Manage price risk amid weather, production and global demand
        fluctuations with our suite of Dairy futures and options." (CBOT Dairy product page)
    1d. TIMBER_MARKETS → segment BENCHMARK_PRICE_REPORTING
        Verbatim evidence: "The new Lumber futures and options contract reflects changing
        production patterns, which makes it a more effective risk management tool for
        market participants." (CBOT Lumber product page)

  Gap 2 — taxonomy_geographic_markets: 1 new geographic market code
    2a. US_INTEREST_RATE_MARKETS → region NORTH_AMERICA
        Verbatim evidence: "Treasury futures represent the most liquid centralized market
        for U.S. Treasuries, trading on average $774 billion in notional per day in 2024."
        (CBOT U.S. Treasury product page) — mirrors the pattern of US_EQUITIES_MARKETS
        used for the E-mini Dow equity index product.

Pre-migration safety checks:
  - taxonomy_subsegments: no existing rows with codes AGRICULTURAL_BENCHMARKS,
    LIVESTOCK_MARKETS, DAIRY_MARKETS, or TIMBER_MARKETS.
  - taxonomy_geographic_markets: no existing row with code US_INTEREST_RATE_MARKETS.
  - segment_code BENCHMARK_PRICE_REPORTING is a valid taxonomy_segments.code FK target.
  - region_code NORTH_AMERICA is a valid taxonomy_regions.code FK target.
  - No vendor_products or product_market_coverages rows reference these codes yet;
    the dependent product rows will be updated in the Tier-2 direct-SQL step
    that follows migration apply.

All INSERTs use ON CONFLICT (code) DO NOTHING for idempotency.

Revision ID: p148a1b2c3d4e5
Revises:     p147a1b2c3d4e5
Create Date: 2026-06-07
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p148a1b2c3d4e5"
down_revision: str | tuple | None = "p147a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    # ── Gap 1: INSERT 4 missing subsegment codes ──────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_subsegments
            (id, code, label, description, display_order, is_active, segment_code, created_at, updated_at)
        VALUES
            (
                gen_random_uuid(),
                'AGRICULTURAL_BENCHMARKS',
                'Agricultural Benchmarks',
                'Exchange-traded futures and options benchmark contracts for grains, '
                'oilseeds, and related agricultural commodities. Products in this subsegment '
                'serve as global reference prices for price discovery, risk management, and '
                'hedging by commodity producers, merchandisers, processors, and end-users. '
                'Includes benchmark contracts such as Corn, Soybeans, Soybean Meal, Soybean '
                'Oil, and Wheat.',
                118, true, 'BENCHMARK_PRICE_REPORTING', now(), now()
            ),
            (
                gen_random_uuid(),
                'LIVESTOCK_MARKETS',
                'Livestock Markets',
                'Exchange-traded futures and options for livestock commodities, enabling '
                'producers and processors to manage the inherent price risk of livestock '
                'production and processing. Includes benchmark contracts for Live Cattle, '
                'Feeder Cattle, Lean Hogs, and Pork Cutout providing price discovery and '
                'risk management tools for the meat and livestock industry.',
                119, true, 'BENCHMARK_PRICE_REPORTING', now(), now()
            ),
            (
                gen_random_uuid(),
                'DAIRY_MARKETS',
                'Dairy Markets',
                'Exchange-traded futures and options for dairy commodities, enabling '
                'producers and processors to manage price risk amid weather, production, '
                'and global demand fluctuations. Includes benchmark contracts for Class III '
                'Milk, Class IV Milk, Cash-Settled Cheese, Cash-Settled Butter, Non-Fat Dry '
                'Milk, and Dry Whey with listing cycles of up to 24 consecutive months.',
                120, true, 'BENCHMARK_PRICE_REPORTING', now(), now()
            ),
            (
                gen_random_uuid(),
                'TIMBER_MARKETS',
                'Timber & Lumber Markets',
                'Exchange-traded futures and options for timber and lumber commodities, '
                'reflecting changing production patterns and serving as risk management '
                'tools for market participants including western and eastern producing mills. '
                'Includes physically delivered lumber contracts sized at a single truckload '
                'to enable tailored risk management strategies.',
                121, true, 'BENCHMARK_PRICE_REPORTING', now(), now()
            )
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Gap 2: INSERT 1 missing geographic market code ────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_geographic_markets
            (id, code, label, region_code, is_active, description, display_order, created_at, updated_at)
        VALUES
            (
                gen_random_uuid(),
                'US_INTEREST_RATE_MARKETS',
                'US Interest Rate Markets',
                'NORTH_AMERICA',
                true,
                'US government debt and interest rate derivatives markets. Covers the most '
                'liquid centralized markets for U.S. Treasuries including futures and options '
                'across the full yield curve (2-Year, 5-Year, 10-Year, 30-Year). Primary '
                'trading venues include CME Globex, BrokerTec, and CME ClearPort.',
                16,
                now(), now()
            )
        ON CONFLICT (code) DO NOTHING
    """))


def downgrade() -> None:
    # ── Reverse Gap 2: remove the inserted geographic market ──────────────────
    # Safe only if no product_market_coverages rows reference this code.
    op.execute(sa.text("""
        DELETE FROM taxonomy_geographic_markets
        WHERE code = 'US_INTEREST_RATE_MARKETS'
    """))

    # ── Reverse Gap 1: remove the 4 inserted subsegments ─────────────────────
    # Safe only if no vendor_products rows reference these codes.
    op.execute(sa.text("""
        DELETE FROM taxonomy_subsegments
        WHERE code IN (
            'AGRICULTURAL_BENCHMARKS',
            'LIVESTOCK_MARKETS',
            'DAIRY_MARKETS',
            'TIMBER_MARKETS'
        )
    """))
