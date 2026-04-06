"""Fix remaining CSV taxonomy gaps: missing market sectors, subsegments,
   delivery method, and update-frequency forward-horizon values.

Changes:
  Gap 1 — taxonomy_market_sectors: Add two aggregation aliases defined in the
           Vendor Taxonomy CSV but absent from the DB.
    1a. INSERT ALL_COMMODITIES (display_order 20)
    1b. INSERT ALL_FINANCIALS  (display_order 21)

  Gap 2 — taxonomy_subsegments: Add 8 CSV subsegments that had no direct DB match.
    2a. FREIGHT_RATES        → segment SHIPPING_FREIGHT
    2b. OIL_FLOWS            → segment FLOWS_PHYSICAL_INTELLIGENCE
    2c. LNG_FLOWS            → segment FLOWS_PHYSICAL_INTELLIGENCE
    2d. BIOREFINERY_MONITORING → segment CHEMICALS_DOWNSTREAM
    2e. ENERGY_TRANSITION    → segment FUNDAMENTAL_ENERGY
    2f. SHIPPING_NEWS        → segment SHIPPING_FREIGHT
    2g. MACROECONOMICS       → segment FUNDAMENTAL_ENERGY
    2h. COMMODITY_RESEARCH   → segment FUNDAMENTAL_ENERGY
    (display_order 102–109, leaving 101 as the previous maximum)

  Gap 3 — taxonomy_delivery_methods: Add HISTORICAL_ARCHIVES (display_order 12).
    Previously only referenced as capabilitytype.HISTORICAL_ARCHIVE but absent
    as a named delivery-method row, which left CSV's "Historical Archives"
    delivery-format value unmapped.

  Gap 4 — updatefrequency enum: Add forward-horizon values.
    The Vendor Taxonomy CSV places "1-Year Forward" / "2-Year Forward" under the
    Update Frequency dimension to indicate how far forward a data product extends.
    Added after YEARLY to preserve sort order:
    4a. ADD VALUE IF NOT EXISTS 'ONE_YEAR_FORWARD' AFTER 'YEARLY'
    4b. ADD VALUE IF NOT EXISTS 'TWO_YEAR_FORWARD' AFTER 'ONE_YEAR_FORWARD'

All INSERTs use ON CONFLICT (code) DO NOTHING for idempotency.
Enum ADD VALUE IF NOT EXISTS is idempotent (Postgres 9.3+).

Pre-migration safety checks (all passed):
  - taxonomy_market_sectors: no existing rows with code ALL_COMMODITIES/ALL_FINANCIALS
  - taxonomy_subsegments: no existing rows with codes FREIGHT_RATES, OIL_FLOWS,
    LNG_FLOWS, BIOREFINERY_MONITORING, ENERGY_TRANSITION, SHIPPING_NEWS,
    MACROECONOMICS, COMMODITY_RESEARCH
  - segment_code values (SHIPPING_FREIGHT, FLOWS_PHYSICAL_INTELLIGENCE,
    CHEMICALS_DOWNSTREAM, FUNDAMENTAL_ENERGY) are all valid taxonomy_segments.code
    references (FK fk_subsegments_segment_code added in p50 will pass)
  - taxonomy_delivery_methods: no existing row with code HISTORICAL_ARCHIVES
  - vendor_products: no rows use ONE_YEAR_FORWARD or TWO_YEAR_FORWARD

Revision ID: p51a1b2c3d4e5
Revises:     p50a1b2c3d4e5
Create Date: 2026-04-06
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p51a1b2c3d4e5"
down_revision: str | tuple | None = "p50a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    # ── Gap 1: INSERT "All Commodities" and "All Financials" market sectors ─────
    op.execute(sa.text("""
        INSERT INTO taxonomy_market_sectors
            (id, code, label, description, display_order, is_active, created_at, updated_at)
        VALUES
            (
                gen_random_uuid(),
                'ALL_COMMODITIES',
                'All Commodities',
                'Aggregate filter selector covering all commodity market sectors '
                '(Oil, LNG, Gas, Power, Metals, Agriculture, Carbon, Shipping, Renewables). '
                'Used for vendor search and library filtering when no specific commodity is required.',
                20, true, now(), now()
            ),
            (
                gen_random_uuid(),
                'ALL_FINANCIALS',
                'All Financials',
                'Aggregate filter selector covering all financial market sectors '
                '(Fixed Income, Equities, Forex, Derivatives, Cryptocurrencies). '
                'Used for vendor search and library filtering when no specific financial asset is required.',
                21, true, now(), now()
            )
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Gap 2: INSERT 8 missing subsegments ─────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_subsegments
            (id, code, label, description, display_order, is_active, segment_code, created_at, updated_at)
        VALUES
            (
                gen_random_uuid(),
                'FREIGHT_RATES',
                'Freight Rates',
                'Spot and time-charter freight rates across tanker, dry bulk, and LNG shipping markets.',
                102, true, 'SHIPPING_FREIGHT', now(), now()
            ),
            (
                gen_random_uuid(),
                'OIL_FLOWS',
                'Oil Flows',
                'Crude and refined product cargo movements, vessel tracking, and pipeline nominations for oil.',
                103, true, 'FLOWS_PHYSICAL_INTELLIGENCE', now(), now()
            ),
            (
                gen_random_uuid(),
                'LNG_FLOWS',
                'LNG Flows',
                'LNG cargo movements, loadings, discharge tracking, and cross-basin flow analytics.',
                104, true, 'FLOWS_PHYSICAL_INTELLIGENCE', now(), now()
            ),
            (
                gen_random_uuid(),
                'BIOREFINERY_MONITORING',
                'Biorefinery Monitoring',
                'Operational status, run-rates, and intelligence on biorefinery and biofuel production facilities.',
                105, true, 'CHEMICALS_DOWNSTREAM', now(), now()
            ),
            (
                gen_random_uuid(),
                'ENERGY_TRANSITION',
                'Energy Transition',
                'Analysis covering the shift from fossil fuels to renewables, electrification, '
                'hydrogen, and low-carbon technologies.',
                106, true, 'FUNDAMENTAL_ENERGY', now(), now()
            ),
            (
                gen_random_uuid(),
                'SHIPPING_NEWS',
                'Shipping News',
                'Market news, fixture reports, port alerts, and intelligence for shipping and maritime sectors.',
                107, true, 'SHIPPING_FREIGHT', now(), now()
            ),
            (
                gen_random_uuid(),
                'MACROECONOMICS',
                'Macroeconomics',
                'Macro-level economic indicators, GDP, inflation, trade balances, and cross-market '
                'economic analysis relevant to commodity and financial markets.',
                108, true, 'FUNDAMENTAL_ENERGY', now(), now()
            ),
            (
                gen_random_uuid(),
                'COMMODITY_RESEARCH',
                'Commodity Research',
                'In-depth research reports, market outlooks, and analyst commentary across commodity sectors.',
                109, true, 'FUNDAMENTAL_ENERGY', now(), now()
            )
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Gap 3: INSERT HISTORICAL_ARCHIVES delivery method ───────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_delivery_methods
            (id, code, label, description, display_order, is_active, created_at, updated_at)
        VALUES (
            gen_random_uuid(),
            'HISTORICAL_ARCHIVES',
            'Historical Archives',
            'Access to bulk historical datasets, backtesting libraries, or time-series archives '
            '(download or query-based). Distinct from real-time or scheduled data delivery.',
            12, true, now(), now()
        )
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Gap 4: Extend updatefrequency enum with forward-horizon values ───────────
    # "1-Year Forward" / "2-Year Forward" from the CSV Update Frequency dimension
    # represent how far into the future a data product extends (data horizon),
    # not the cadence at which it is refreshed. Placed after YEARLY to preserve
    # natural sort order from real-time → forward-looking.
    op.execute(sa.text(
        "ALTER TYPE updatefrequency ADD VALUE IF NOT EXISTS 'ONE_YEAR_FORWARD' AFTER 'YEARLY'"
    ))
    op.execute(sa.text(
        "ALTER TYPE updatefrequency ADD VALUE IF NOT EXISTS 'TWO_YEAR_FORWARD' AFTER 'ONE_YEAR_FORWARD'"
    ))


def downgrade() -> None:
    # ── Reverse Gap 4: Postgres cannot drop enum values directly.
    # Safe sequence: migrate rows using removed values → cast column to text
    # → drop type → recreate without new values → re-cast.
    # (No rows should use ONE_YEAR_FORWARD / TWO_YEAR_FORWARD at this point.)
    op.execute(sa.text("""
        UPDATE vendor_products
        SET update_frequency = 'AD_HOC'
        WHERE update_frequency::text IN ('ONE_YEAR_FORWARD', 'TWO_YEAR_FORWARD')
    """))
    op.execute(sa.text("""
        ALTER TABLE vendor_products
        ALTER COLUMN update_frequency TYPE text USING update_frequency::text
    """))
    op.execute(sa.text("DROP TYPE updatefrequency"))
    op.execute(sa.text("""
        CREATE TYPE updatefrequency AS ENUM (
            'REAL_TIME', 'INTRADAY', 'DAILY', 'WEEKLY', 'BIWEEKLY',
            'MONTHLY', 'QUARTERLY', 'YEARLY', 'AD_HOC'
        )
    """))
    op.execute(sa.text("""
        ALTER TABLE vendor_products
        ALTER COLUMN update_frequency TYPE updatefrequency
        USING update_frequency::updatefrequency
    """))

    # ── Reverse Gap 3: Remove HISTORICAL_ARCHIVES delivery method ─────────────
    op.execute(sa.text(
        "DELETE FROM taxonomy_delivery_methods WHERE code = 'HISTORICAL_ARCHIVES'"
    ))

    # ── Reverse Gap 2: Remove the 8 inserted subsegments ──────────────────────
    op.execute(sa.text("""
        DELETE FROM taxonomy_subsegments
        WHERE code IN (
            'FREIGHT_RATES', 'OIL_FLOWS', 'LNG_FLOWS',
            'BIOREFINERY_MONITORING', 'ENERGY_TRANSITION',
            'SHIPPING_NEWS', 'MACROECONOMICS', 'COMMODITY_RESEARCH'
        )
    """))

    # ── Reverse Gap 1: Remove ALL_COMMODITIES / ALL_FINANCIALS ────────────────
    op.execute(sa.text("""
        DELETE FROM taxonomy_market_sectors
        WHERE code IN ('ALL_COMMODITIES', 'ALL_FINANCIALS')
    """))
