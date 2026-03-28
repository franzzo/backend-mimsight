"""Seed commodities, data_types, geographies reference data.

These system-managed reference tables are required by the PRODUCT_COVERAGE
ingestion template (Tier 2). The validator checks item_name against these
tables — empty tables cause 100% row rejection.

Like taxonomy, these are Tier 1 bootstrap reference data: small, infrequently
changed, and needed before Tier 2 ingestion can run.

Tables seeded:
  - commodity_categories (5 categories)
  - commodities (22 commodities)
  - geography_regions (5 regions)
  - geographies (9 geographies)
  - data_types (11 data types)

All INSERTs use ON CONFLICT DO NOTHING for idempotency.

Revision ID: p46a1b2c3d4e5
Revises: p45a1b2c3d4e5
Create Date: 2026-03-28
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p46a1b2c3d4e5"
down_revision: str | tuple | None = "p45a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    # ── Commodity categories ─────────────────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO commodity_categories (category_id, category_code, category_name)
        VALUES
            (gen_random_uuid(), 'CRUDE_OIL',       'Crude Oil'),
            (gen_random_uuid(), 'REFINED_PRODUCTS', 'Refined Products'),
            (gen_random_uuid(), 'NATURAL_GAS',     'Natural Gas'),
            (gen_random_uuid(), 'BASE_METALS',     'Base Metals'),
            (gen_random_uuid(), 'PRECIOUS_METALS', 'Precious Metals'),
            (gen_random_uuid(), 'AGRICULTURE',     'Agriculture'),
            (gen_random_uuid(), 'PETROCHEMICALS',  'Petrochemicals'),
            (gen_random_uuid(), 'FERTILIZERS',     'Fertilizers'),
            (gen_random_uuid(), 'STEEL',           'Steel'),
            (gen_random_uuid(), 'COAL',            'Coal')
        ON CONFLICT (category_code) DO NOTHING
    """))

    # ── Commodities (22) — grouped by category ──────────────────────────────
    commodities = [
        # (code, name, category_code)
        # Crude Oil
        ('BRENT',         'Brent',         'CRUDE_OIL'),
        ('WTI',           'WTI',           'CRUDE_OIL'),
        ('URALS',         'Urals',         'CRUDE_OIL'),
        # Refined Products
        ('DIESEL_GASOIL', 'Diesel/Gasoil', 'REFINED_PRODUCTS'),
        ('GASOLINE',      'Gasoline',      'REFINED_PRODUCTS'),
        # Natural Gas
        ('HENRY_HUB',     'Henry Hub',     'NATURAL_GAS'),
        ('TTF',           'TTF',           'NATURAL_GAS'),
        ('JKM_LNG',       'JKM LNG',      'NATURAL_GAS'),
        # Base Metals
        ('ALUMINIUM',     'Aluminium',     'BASE_METALS'),
        ('COPPER',        'Copper',        'BASE_METALS'),
        ('NICKEL',        'Nickel',        'BASE_METALS'),
        ('ZINC',          'Zinc',          'BASE_METALS'),
        # Precious Metals
        ('GOLD',          'Gold',          'PRECIOUS_METALS'),
        # Agriculture
        ('WHEAT',         'Wheat',         'AGRICULTURE'),
        # Petrochemicals
        ('ETHYLENE',      'Ethylene',      'PETROCHEMICALS'),
        ('POLYETHYLENE',  'Polyethylene',  'PETROCHEMICALS'),
        ('PROPYLENE',     'Propylene',     'PETROCHEMICALS'),
        # Fertilizers
        ('DAP',           'DAP',           'FERTILIZERS'),
        ('UREA',          'Urea',          'FERTILIZERS'),
        # Steel
        ('HRC',           'HRC',           'STEEL'),
        ('IRON_ORE',      'Iron Ore',      'STEEL'),
        # Coal
        ('NEWCASTLE',     'Newcastle',     'COAL'),
    ]

    for code, name, cat_code in commodities:
        op.execute(
            sa.text("""
                INSERT INTO commodities (commodity_id, category_id, commodity_name, commodity_code, is_system_managed)
                SELECT gen_random_uuid(), cc.category_id, :name, :code, true
                FROM commodity_categories cc
                WHERE cc.category_code = :cat_code
                AND NOT EXISTS (
                    SELECT 1 FROM commodities WHERE commodity_code = :code
                )
            """).bindparams(code=code, name=name, cat_code=cat_code)
        )

    # ── Geography regions ────────────────────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO geography_regions (region_id, region_code, region_name)
        VALUES
            (gen_random_uuid(), 'EUROPE',       'Europe'),
            (gen_random_uuid(), 'ASIA_PACIFIC', 'Asia Pacific'),
            (gen_random_uuid(), 'MIDDLE_EAST',  'Middle East'),
            (gen_random_uuid(), 'AMERICAS',     'Americas'),
            (gen_random_uuid(), 'NORTH_AMERICA','North America')
        ON CONFLICT (region_code) DO NOTHING
    """))

    # ── Geographies (9) — grouped by region ──────────────────────────────────
    geographies = [
        # (code, name, region_code)
        ('UK',          'UK',          'EUROPE'),
        ('GERMANY',     'Germany',     'EUROPE'),
        ('NETHERLANDS', 'Netherlands', 'EUROPE'),
        ('CHINA',       'China',       'ASIA_PACIFIC'),
        ('INDIA',       'India',       'ASIA_PACIFIC'),
        ('SINGAPORE',   'Singapore',   'ASIA_PACIFIC'),
        ('UAE',         'UAE',         'MIDDLE_EAST'),
        ('BRAZIL',      'Brazil',      'AMERICAS'),
        ('US_MIDWEST',  'US Midwest',  'NORTH_AMERICA'),
    ]

    for code, name, region_code in geographies:
        op.execute(
            sa.text("""
                INSERT INTO geographies (geography_id, region_id, geography_name, geography_code)
                SELECT gen_random_uuid(), gr.region_id, :name, :code
                FROM geography_regions gr
                WHERE gr.region_code = :region_code
                AND NOT EXISTS (
                    SELECT 1 FROM geographies WHERE geography_code = :code
                )
            """).bindparams(code=code, name=name, region_code=region_code)
        )

    # ── Data types (11) ──────────────────────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO data_types (data_type_id, type_code, type_name, type_description)
        VALUES
            (gen_random_uuid(), 'PRICE_ASSESSMENTS',           'Price Assessments',           'Benchmark and spot price assessments'),
            (gen_random_uuid(), 'SUPPLY_DEMAND_FUNDAMENTALS',  'Supply/Demand Fundamentals',  'Supply, demand, and inventory analysis'),
            (gen_random_uuid(), 'MARKET_NEWS_COMMENTARY',      'Market News & Commentary',    'Market news, analysis, and expert commentary'),
            (gen_random_uuid(), 'HISTORICAL_DATA',             'Historical Data',             'Historical price and market data series'),
            (gen_random_uuid(), 'REAL_TIME_FEEDS',             'Real-Time Feeds',             'Real-time streaming price and market data'),
            (gen_random_uuid(), 'REFERENCE_DATA',              'Reference Data',              'Static reference and master data'),
            (gen_random_uuid(), 'ANALYTICS_TOOLS',             'Analytics & Tools',           'Analytical tools, models, and visualization'),
            (gen_random_uuid(), 'PRICE_MARKET_FORECASTS',      'Price & Market Forecasts',    'Forward-looking price and market forecasts'),
            (gen_random_uuid(), 'PRICE_INDICES',               'Price Indices',               'Composite price indices and benchmarks'),
            (gen_random_uuid(), 'CARGO_VESSEL_TRACKING',       'Cargo & Vessel Tracking',     'Physical cargo and vessel movement tracking'),
            (gen_random_uuid(), 'RESEARCH_REPORTS',            'Research & Reports',          'In-depth research reports and white papers')
        ON CONFLICT (type_code) DO NOTHING
    """))


def downgrade() -> None:
    op.execute(sa.text("DELETE FROM commodities WHERE is_system_managed = true"))
    op.execute(sa.text("DELETE FROM commodity_categories"))
    op.execute(sa.text("DELETE FROM geographies"))
    op.execute(sa.text("DELETE FROM geography_regions"))
    op.execute(sa.text("""
        DELETE FROM data_types WHERE type_code IN (
            'PRICE_ASSESSMENTS', 'SUPPLY_DEMAND_FUNDAMENTALS', 'MARKET_NEWS_COMMENTARY',
            'HISTORICAL_DATA', 'REAL_TIME_FEEDS', 'REFERENCE_DATA', 'ANALYTICS_TOOLS',
            'PRICE_MARKET_FORECASTS', 'PRICE_INDICES', 'CARGO_VESSEL_TRACKING', 'RESEARCH_REPORTS'
        )
    """))
