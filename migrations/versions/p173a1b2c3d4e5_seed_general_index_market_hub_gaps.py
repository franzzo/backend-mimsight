"""Seed 7 market hub codes for General Index vendor seeding.

STEP 5A taxonomy gap fix — General Index vendor seeding.

Seven market hub codes were identified as missing during General Index
seeding. No product_market_coverages rows were inserted for these hubs
until this migration resolves them. All seven are Commodities-domain
hubs covering natural gas, carbon markets, power certificates, and
hydrogen production cost pricing.

─── Gap 1: SOCAL_CITYGATE ───────────────────────────────────────────────────

Verbatim (North America Natural Gas Price Indexes product page):
  "covering Henry Hub to SoCal Citygate with next-day, bidweek and bidmonth pricing"

SoCal Citygate is the delivery point for Southern California Gas (SoCalGas)
and the primary natural gas price reference point for the US West Coast /
Pacific markets. It is a standard basis location traded against Henry Hub
and is distinct from any existing NORTH_AMERICA hub in the taxonomy.

Affected: General Index North America Natural Gas Price Indexes (product P03).

─── Gap 2: ETF_ESTONIAN_GAS ────────────────────────────────────────────────

Verbatim (European Natural Gas Price Indexes product page):
  "7 daily European natural gas price indexes ... covering TTF, NBP, THE, PEG,
   ZTP, CEGH, and ETF"

ETF = Estonian Gas Transfer Facility — the Baltic state's virtual gas trading
point. Distinct from TTF, NBP, THE (THE_TRADING_HUB_EUROPE), PEG
(PEG_FRENCH_GAS), ZTP (ZEEBRUGGE_GAS), and CEGH (CEGH_CENTRAL_EUROPE_GAS),
all of which are already in the taxonomy. ETF represents the easternmost
European gas hub in the General Index product.

Affected: General Index European Natural Gas Price Indexes (product P04).

─── Gap 3: UK_ETS ───────────────────────────────────────────────────────────

Verbatim (Compliance Carbon Price Indexes product page):
  "front-month and December contract prices for both UKA and EUA Emissions
   Trading Systems (ETS) markets"

The UK Emissions Trading Scheme (UK ETS) was launched post-Brexit as the
UK's domestic cap-and-trade system, replacing UK participation in EU ETS.
UK Allowances (UKA) are its tradeable units. EU_ETS already exists for
EUA/EU ETS coverage; UK_ETS is the parallel UK-specific market hub.

Affected: General Index Compliance Carbon Price Indexes (product P10).

─── Gap 4: EUROPEAN_GO_MARKET ───────────────────────────────────────────────

Verbatim (Guarantees of Origin Price Indexes product page):
  "40+ daily Guarantees of Origin price assessments ... covering 6 technologies
   (hydro, wind, solar, nuclear, HWS, renewable) across 6-7 vintages
   (2023-2029) in EUR/MWh for European power markets"

Guarantees of Origin (GOs) are European renewable energy certificates traded
in a pan-European OTC market. They are distinct from carbon allowances
(EU_ETS, UK_ETS) or green power RECs. No existing hub covers this market.
The European GO market is the primary trading venue for GO certificates.

Affected: General Index Guarantees of Origin Price Indexes (product P14).

─── Gaps 5-7: HYDROGEN_EUROPE, HYDROGEN_ASIA, HYDROGEN_NORTH_AMERICA ───────

Verbatim (Hydrogen Price Indexes product page):
  "92+ daily production cost-based hydrogen price indexes covering green, blue,
   grey and electrolysis hydrogen across Europe, Asia and North America
   production hubs"

Hydrogen does not trade via a single point hub — prices are assessed on a
production cost basis per regional geography. Three regional production cost
hubs are added to cover General Index's three-region hydrogen coverage.
No existing market hub covers hydrogen production regions.

Affected: General Index Hydrogen Price Indexes (product P08).

Pre-migration safety checks:
  - taxonomy_market_hubs: none of the 7 codes exist.
  - product_market_coverages: no rows reference these codes
    (FK would have rejected any such insert).
  - display_order range: 1640–1700 (max existing = 1630, NY_HARBOR from p169).

All INSERTs use ON CONFLICT (code) DO NOTHING for idempotency.
taxonomy_market_hubs is platform-scope — no RLS policies needed.

Revision ID: p173a1b2c3d4e5
Revises: p172a1b2c3d4e5
Create Date: 2026-06-20
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p173a1b2c3d4e5"
down_revision: str | tuple | None = "p172a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    # ── Gap 1: SOCAL_CITYGATE ─────────────────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_market_hubs
            (id, code, label, short_label, domain, sector, hub_type,
             region_code, description, display_order, is_active, created_at, updated_at)
        VALUES (
            gen_random_uuid(),
            'SOCAL_CITYGATE',
            'SoCal Citygate (Southern California Gas)',
            'SoCal CG',
            'Commodities',
            'Natural Gas',
            'Price Benchmark',
            'NORTH_AMERICA',
            'Southern California Gas (SoCalGas) citygate — the primary natural gas '
            'price reference point for the US West Coast and Pacific markets. '
            'Traded as a basis differential against Henry Hub. Key far-end '
            'location in North American natural gas basis pricing.',
            1640,
            true,
            now(),
            now()
        )
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Gap 2: ETF_ESTONIAN_GAS ───────────────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_market_hubs
            (id, code, label, short_label, domain, sector, hub_type,
             region_code, description, display_order, is_active, created_at, updated_at)
        VALUES (
            gen_random_uuid(),
            'ETF_ESTONIAN_GAS',
            'ETF (Estonian Gas Transfer Facility)',
            'ETF',
            'Commodities',
            'Natural Gas',
            'Trading Hub',
            'EUROPE',
            'Estonian Gas Transfer Facility (ETF) — the Baltic state virtual natural '
            'gas trading point. The easternmost European gas hub, distinct from TTF, '
            'NBP, THE, PEG, ZTP, and CEGH. Part of the Baltic Energy Market '
            'Interconnection Plan (BEMIP) gas integration initiative.',
            1650,
            true,
            now(),
            now()
        )
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Gap 3: UK_ETS ─────────────────────────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_market_hubs
            (id, code, label, short_label, domain, sector, hub_type,
             region_code, description, display_order, is_active, created_at, updated_at)
        VALUES (
            gen_random_uuid(),
            'UK_ETS',
            'UK Emissions Trading Scheme (UK ETS)',
            'UK ETS',
            'Commodities',
            'Carbon',
            'Market Zone',
            'EUROPE',
            'UK Emissions Trading Scheme — the UK domestic cap-and-trade carbon '
            'market launched post-Brexit as a replacement for UK participation in '
            'the EU ETS. Tradeable units are UK Allowances (UKA). Distinct from '
            'EU_ETS (which covers EU Allowances / EUA). Regulated by the UK '
            'Environment Agency and FCA.',
            1660,
            true,
            now(),
            now()
        )
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Gap 4: EUROPEAN_GO_MARKET ─────────────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_market_hubs
            (id, code, label, short_label, domain, sector, hub_type,
             region_code, description, display_order, is_active, created_at, updated_at)
        VALUES (
            gen_random_uuid(),
            'EUROPEAN_GO_MARKET',
            'European Guarantees of Origin Market',
            'EU GOs',
            'Commodities',
            'Power',
            'Market Zone',
            'EUROPE',
            'Pan-European market for Guarantees of Origin (GOs) — renewable energy '
            'certificates issued under the EU Renewable Energy Directive. Traded '
            'OTC in EUR/MWh across multiple technologies (hydro, wind, solar, nuclear, '
            'HWS, renewable) and vintage years. Distinct from carbon allowance markets '
            '(EU_ETS, UK_ETS). Primary reference market for European GO certificate '
            'pricing.',
            1670,
            true,
            now(),
            now()
        )
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Gap 5: HYDROGEN_EUROPE ────────────────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_market_hubs
            (id, code, label, short_label, domain, sector, hub_type,
             region_code, description, display_order, is_active, created_at, updated_at)
        VALUES (
            gen_random_uuid(),
            'HYDROGEN_EUROPE',
            'European Hydrogen Production Hubs',
            'H2 Europe',
            'Commodities',
            'Hydrogen',
            'Price Benchmark',
            'EUROPE',
            'European hydrogen production cost price reference region — covering '
            'green (electrolysis), blue (SMR + CCS), and grey (SMR) hydrogen '
            'production cost assessments across European production locations. '
            'Hydrogen is priced on a production cost basis rather than at a '
            'single physical trading point.',
            1680,
            true,
            now(),
            now()
        )
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Gap 6: HYDROGEN_ASIA ──────────────────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_market_hubs
            (id, code, label, short_label, domain, sector, hub_type,
             region_code, description, display_order, is_active, created_at, updated_at)
        VALUES (
            gen_random_uuid(),
            'HYDROGEN_ASIA',
            'Asian Hydrogen Production Hubs',
            'H2 Asia',
            'Commodities',
            'Hydrogen',
            'Price Benchmark',
            'ASIA_PACIFIC',
            'Asian hydrogen production cost price reference region — covering '
            'green, blue, and grey hydrogen production cost assessments across '
            'Asia-Pacific production locations including Japan, South Korea, '
            'Australia, and China. Hydrogen priced on a production cost basis.',
            1690,
            true,
            now(),
            now()
        )
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Gap 7: HYDROGEN_NORTH_AMERICA ─────────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_market_hubs
            (id, code, label, short_label, domain, sector, hub_type,
             region_code, description, display_order, is_active, created_at, updated_at)
        VALUES (
            gen_random_uuid(),
            'HYDROGEN_NORTH_AMERICA',
            'North America Hydrogen Production Hubs',
            'H2 N.America',
            'Commodities',
            'Hydrogen',
            'Price Benchmark',
            'NORTH_AMERICA',
            'North American hydrogen production cost price reference region — '
            'covering green, blue, and grey hydrogen production cost assessments '
            'across US and Canadian production locations. Includes Gulf Coast, '
            'Pacific Northwest, and mid-continent production hubs. Hydrogen '
            'priced on a production cost basis.',
            1700,
            true,
            now(),
            now()
        )
        ON CONFLICT (code) DO NOTHING
    """))


def downgrade() -> None:
    # Safe only if no product rows reference these codes.
    for hub_code in (
        'SOCAL_CITYGATE',
        'ETF_ESTONIAN_GAS',
        'UK_ETS',
        'EUROPEAN_GO_MARKET',
        'HYDROGEN_EUROPE',
        'HYDROGEN_ASIA',
        'HYDROGEN_NORTH_AMERICA',
    ):
        op.execute(sa.text(f"""
            DELETE FROM taxonomy_market_hubs
            WHERE code = '{hub_code}'
              AND NOT EXISTS (
                  SELECT 1 FROM product_market_coverages
                  WHERE market_hub_code = '{hub_code}'
              )
        """))
