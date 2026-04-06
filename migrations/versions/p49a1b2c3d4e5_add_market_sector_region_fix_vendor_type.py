"""Add market_sector and primary_region to vendors; rename ANALYTICS_PLATFORM vendor type; drop ghost vendortype enum.

Changes:
  1. Create taxonomy_market_sectors table — seeded with 19 values from Vendor Taxonomy CSV (Layer C).
  2. Create taxonomy_regions table — seeded with 5 values from Vendor Taxonomy CSV (Layer D).
  3. Add vendors.market_sector varchar(100) nullable, FK → taxonomy_market_sectors.code ON DELETE RESTRICT.
  4. Add vendors.primary_region varchar(50) nullable, FK → taxonomy_regions.code ON DELETE RESTRICT.
  5. Rename ANALYTICS_PLATFORM → BROKERS_AND_ANALYTICS in taxonomy_vendor_types and vendor rows.
     FK fk_vendors_vendor_type (ON DELETE RESTRICT) requires 3-step safe sequence:
       a. INSERT taxonomy_vendor_types row with code='BROKERS_AND_ANALYTICS'
       b. UPDATE vendors.vendor_type → 'BROKERS_AND_ANALYTICS' (now references a valid code)
       c. DELETE taxonomy_vendor_types WHERE code='ANALYTICS_PLATFORM' (no vendor references it)
  6. DROP TYPE IF EXISTS vendortype — orphaned ghost PG enum (no column uses it since p28).

Taxonomy tables follow the same schema as all other taxonomy_* tables:
  id UUID PK, code varchar(100) UNIQUE NOT NULL, label varchar(255) NOT NULL,
  description text nullable, display_order integer NOT NULL, is_active boolean NOT NULL,
  created_at timestamptz NOT NULL, updated_at timestamptz NOT NULL, deleted_at timestamptz nullable.

vendors and vendor_products are NOT tenant-scoped — no RLS required.
taxonomy_market_sectors and taxonomy_regions are platform-wide — no RLS required.

Revision ID: p49a1b2c3d4e5
Revises: p48a1b2c3d4e5
Create Date: 2026-04-06
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p49a1b2c3d4e5"
down_revision: str | tuple | None = "p48a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None

# ── Seed data from Vendor Taxonomy CSV (Layer C — Market Sector) ──────────────
_MARKET_SECTORS = [
    ("CRUDE_PRODUCTS",      "Crude / Products",       1),
    ("NGL_LPG",             "NGL / LPG",              2),
    ("PETCHEMS_CHEMICALS",  "Petchems / Chemicals",   3),
    ("LNG",                 "LNG",                    4),
    ("NATURAL_GAS",         "Natural Gas",            5),
    ("POWER",               "Power",                  6),
    ("PRECIOUS_METALS",     "Precious Metals",        7),
    ("BASE_METALS",         "Base Metals",            8),
    ("IRON_ORE",            "Iron Ore",               9),
    ("COAL",                "Coal",                   10),
    ("CARBON",              "Carbon",                 11),
    ("AGRICULTURE",         "Agriculture",            12),
    ("SHIPPING",            "Shipping",               13),
    ("RENEWABLES",          "Renewables",             14),
    ("FIXED_INCOME",        "Fixed Income",           15),
    ("EQUITIES",            "Equities",               16),
    ("CRYPTOCURRENCIES",    "Cryptocurrencies",       17),
    ("DERIVATIVES",         "Derivatives",            18),
    ("FOREX",               "Forex",                  19),
]

# ── Seed data from Vendor Taxonomy CSV (Layer D — Region) ────────────────────
_REGIONS = [
    ("ASIA_PACIFIC",    "Asia Pacific",   1),
    ("EUROPE",          "Europe",         2),
    ("MIDDLE_EAST",     "Middle East",    3),
    ("NORTH_AMERICA",   "North America",  4),
    ("GLOBAL",          "Global",         5),
]


def upgrade() -> None:
    # ── Step 1: Create taxonomy_market_sectors ────────────────────────────────
    op.create_table(
        "taxonomy_market_sectors",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(100), nullable=False),
        sa.Column("label", sa.String(255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("display_order", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
    )
    op.execute(sa.text("""
        INSERT INTO taxonomy_market_sectors (id, code, label, display_order, is_active, created_at, updated_at)
        VALUES
            (gen_random_uuid(), 'CRUDE_PRODUCTS',     'Crude / Products',      1,  true, now(), now()),
            (gen_random_uuid(), 'NGL_LPG',            'NGL / LPG',             2,  true, now(), now()),
            (gen_random_uuid(), 'PETCHEMS_CHEMICALS', 'Petchems / Chemicals',  3,  true, now(), now()),
            (gen_random_uuid(), 'LNG',                'LNG',                   4,  true, now(), now()),
            (gen_random_uuid(), 'NATURAL_GAS',        'Natural Gas',           5,  true, now(), now()),
            (gen_random_uuid(), 'POWER',              'Power',                 6,  true, now(), now()),
            (gen_random_uuid(), 'PRECIOUS_METALS',    'Precious Metals',       7,  true, now(), now()),
            (gen_random_uuid(), 'BASE_METALS',        'Base Metals',           8,  true, now(), now()),
            (gen_random_uuid(), 'IRON_ORE',           'Iron Ore',              9,  true, now(), now()),
            (gen_random_uuid(), 'COAL',               'Coal',                  10, true, now(), now()),
            (gen_random_uuid(), 'CARBON',             'Carbon',                11, true, now(), now()),
            (gen_random_uuid(), 'AGRICULTURE',        'Agriculture',           12, true, now(), now()),
            (gen_random_uuid(), 'SHIPPING',           'Shipping',              13, true, now(), now()),
            (gen_random_uuid(), 'RENEWABLES',         'Renewables',            14, true, now(), now()),
            (gen_random_uuid(), 'FIXED_INCOME',       'Fixed Income',          15, true, now(), now()),
            (gen_random_uuid(), 'EQUITIES',           'Equities',              16, true, now(), now()),
            (gen_random_uuid(), 'CRYPTOCURRENCIES',   'Cryptocurrencies',      17, true, now(), now()),
            (gen_random_uuid(), 'DERIVATIVES',        'Derivatives',           18, true, now(), now()),
            (gen_random_uuid(), 'FOREX',              'Forex',                 19, true, now(), now())
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Step 2: Create taxonomy_regions ──────────────────────────────────────
    op.create_table(
        "taxonomy_regions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(100), nullable=False),
        sa.Column("label", sa.String(255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("display_order", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
    )
    op.execute(sa.text("""
        INSERT INTO taxonomy_regions (id, code, label, display_order, is_active, created_at, updated_at)
        VALUES
            (gen_random_uuid(), 'ASIA_PACIFIC',  'Asia Pacific',  1, true, now(), now()),
            (gen_random_uuid(), 'EUROPE',        'Europe',        2, true, now(), now()),
            (gen_random_uuid(), 'MIDDLE_EAST',   'Middle East',   3, true, now(), now()),
            (gen_random_uuid(), 'NORTH_AMERICA', 'North America', 4, true, now(), now()),
            (gen_random_uuid(), 'GLOBAL',        'Global',        5, true, now(), now())
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Step 3: Add vendors.market_sector + FK ────────────────────────────────
    op.add_column(
        "vendors",
        sa.Column("market_sector", sa.String(100), nullable=True),
    )
    op.create_foreign_key(
        "fk_vendors_market_sector",
        "vendors", "taxonomy_market_sectors",
        ["market_sector"], ["code"],
        ondelete="RESTRICT",
    )

    # ── Step 4: Add vendors.primary_region + FK ───────────────────────────────
    op.add_column(
        "vendors",
        sa.Column("primary_region", sa.String(50), nullable=True),
    )
    op.create_foreign_key(
        "fk_vendors_primary_region",
        "vendors", "taxonomy_regions",
        ["primary_region"], ["code"],
        ondelete="RESTRICT",
    )

    # ── Step 5: Rename ANALYTICS_PLATFORM → BROKERS_AND_ANALYTICS ────────────
    # FK fk_vendors_vendor_type (ON DELETE RESTRICT) is live.
    # Safe 3-step sequence keeps the constraint valid at all times.

    # 5a. Insert the new taxonomy row (BROKERS_AND_ANALYTICS)
    op.execute(sa.text("""
        INSERT INTO taxonomy_vendor_types (id, code, label, description, display_order, is_active, created_at, updated_at)
        VALUES (
            gen_random_uuid(),
            'BROKERS_AND_ANALYTICS',
            'Brokers & Analytics',
            'Broker-affiliated data providers and analytics platform vendors.',
            6,
            true,
            now(),
            now()
        )
        ON CONFLICT (code) DO NOTHING
    """))

    # 5b. Migrate vendor rows — references the new valid code
    op.execute(sa.text("""
        UPDATE vendors
        SET vendor_type = 'BROKERS_AND_ANALYTICS', updated_at = now()
        WHERE vendor_type = 'ANALYTICS_PLATFORM'
    """))

    # 5c. Remove the old taxonomy row — no vendor references it now
    op.execute(sa.text("""
        DELETE FROM taxonomy_vendor_types WHERE code = 'ANALYTICS_PLATFORM'
    """))

    # ── Step 6: Drop orphaned ghost vendortype PG enum ────────────────────────
    # Created in an earlier migration; no column has used this type since p28
    # converted vendors.vendor_type to varchar(50).
    op.execute(sa.text("DROP TYPE IF EXISTS vendortype"))


def downgrade() -> None:
    # ── Reverse Step 6: Recreate vendortype ghost enum ────────────────────────
    op.execute(sa.text("""
        CREATE TYPE vendortype AS ENUM (
            'PURE_PLAY_COMMODITY',
            'PURE_PLAY_FINANCIAL',
            'MULTI_ASSET',
            'NICHE_SPECIALIST',
            'EXCHANGE',
            'ANALYTICS_PLATFORM'
        )
    """))

    # ── Reverse Step 5: Rename BROKERS_AND_ANALYTICS back ────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_vendor_types (id, code, label, display_order, is_active, created_at, updated_at)
        VALUES (gen_random_uuid(), 'ANALYTICS_PLATFORM', 'Analytics Platform', 6, true, now(), now())
        ON CONFLICT (code) DO NOTHING
    """))
    op.execute(sa.text("""
        UPDATE vendors
        SET vendor_type = 'ANALYTICS_PLATFORM', updated_at = now()
        WHERE vendor_type = 'BROKERS_AND_ANALYTICS'
    """))
    op.execute(sa.text("""
        DELETE FROM taxonomy_vendor_types WHERE code = 'BROKERS_AND_ANALYTICS'
    """))

    # ── Reverse Step 4 ────────────────────────────────────────────────────────
    op.drop_constraint("fk_vendors_primary_region", "vendors", type_="foreignkey")
    op.drop_column("vendors", "primary_region")

    # ── Reverse Step 3 ────────────────────────────────────────────────────────
    op.drop_constraint("fk_vendors_market_sector", "vendors", type_="foreignkey")
    op.drop_column("vendors", "market_sector")

    # ── Reverse Step 2 ────────────────────────────────────────────────────────
    op.drop_table("taxonomy_regions")

    # ── Reverse Step 1 ────────────────────────────────────────────────────────
    op.drop_table("taxonomy_market_sectors")
