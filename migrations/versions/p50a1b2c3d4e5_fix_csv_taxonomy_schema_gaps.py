"""Fix CSV taxonomy schema gaps: missing values, FK constraints, varchar expansion,
   region bridge, data_types schema normalization.

Changes:
  Gap 1 — Missing taxonomy values defined in CSVs but absent from DB:
    1a. taxonomy_segments:              INSERT UPSTREAM (display_order 110)
    1b. taxonomy_delivery_methods:      INSERT TEXT_MESSAGE (display_order 11)
    1c. taxonomy_criticalities:         INSERT RISK_MANAGEMENT (display_order 7)
    1d. taxonomy_embeddedness_indicators: INSERT COUNTERPARTY_CONTRACT (display_order 7)
    1e. updatefrequency enum:           ADD VALUE BIWEEKLY (after WEEKLY)
                                        ADD VALUE YEARLY   (after QUARTERLY)

  Gap 2 — Missing FK constraints (scalar columns only — arrays cannot have FKs in Postgres,
           those remain service-layer validated per p48 design decision):
    2a. vendor_products.pricing_model  → taxonomy_pricing_models.code  ON DELETE RESTRICT
    2b. taxonomy_subsegments.segment_code → taxonomy_segments.code     ON DELETE RESTRICT

  Gap 3 — Region bridge (two parallel region systems, no schema link):
    3a. Add geography_regions.taxonomy_region_code varchar(100) nullable
        FK → taxonomy_regions.code ON DELETE SET NULL
        Back-fill 4 matching codes (AMERICAS has no taxonomy_regions equivalent → NULL).

  Gap 4 — Normalize data_types to standard taxonomy schema pattern:
    4a. Add is_active   boolean NOT NULL DEFAULT true
    4b. Add display_order integer NOT NULL DEFAULT 0
    4c. Add deleted_at  timestamptz nullable

  Gap 5 — Expand varchar(50) → varchar(100) on all taxonomy FK-referencing scalar columns
           (taxonomy code columns are varchar(100); referencing columns were varchar(50)):
    5a. vendors:        vendor_type, primary_segment, primary_region
    5b. vendor_products: product_category, product_criticality, product_subsegment, pricing_model
    Safe approach: drop affected FKs → ALTER TYPE → re-add FKs (including new pricing_model FK).

Pre-migration safety checks (all passed):
  - vendor_products.pricing_model:       3 valid codes + 1 NULL row  → FK safe (nullable)
  - taxonomy_subsegments.segment_code:   all 11 values valid          → FK safe
  - All varchar(50) column values ≤ 27 chars                          → expansion safe
  - No vendor_products rows use BIWEEKLY or YEARLY                    → enum extension safe
  - delivery_method[], secondary_segments[], embeddedness_indicators[]: all values valid;
    FK not applicable (Postgres ARRAY FK limitation) — by design per p48.

Revision ID: p50a1b2c3d4e5
Revises:     p49a1b2c3d4e5
Create Date: 2026-04-06
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p50a1b2c3d4e5"
down_revision: str | tuple | None = "p49a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    # ── Gap 1a: INSERT missing taxonomy_segments row — Upstream ───────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_segments
            (id, code, label, description, display_order, is_active, created_at, updated_at)
        VALUES (
            gen_random_uuid(),
            'UPSTREAM',
            'Upstream',
            'Upstream oil & gas production, asset valuation and economics.',
            110,
            true,
            now(), now()
        )
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Gap 1b: INSERT missing taxonomy_delivery_methods row — Text Message ───
    op.execute(sa.text("""
        INSERT INTO taxonomy_delivery_methods
            (id, code, label, description, display_order, is_active, created_at, updated_at)
        VALUES (
            gen_random_uuid(),
            'TEXT_MESSAGE',
            'Text Message',
            'Data or alerts delivered via SMS / text message.',
            11,
            true,
            now(), now()
        )
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Gap 1c: INSERT missing taxonomy_criticalities row — Risk Management ───
    op.execute(sa.text("""
        INSERT INTO taxonomy_criticalities
            (id, code, label, description, display_order, is_active, created_at, updated_at)
        VALUES (
            gen_random_uuid(),
            'RISK_MANAGEMENT',
            'Risk Management',
            'Used as an input to risk quantification, VaR models, or risk reporting workflows.',
            7,
            true,
            now(), now()
        )
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Gap 1d: INSERT missing taxonomy_embeddedness_indicators row ───────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_embeddedness_indicators
            (id, code, label, description, display_order, is_active, created_at, updated_at)
        VALUES (
            gen_random_uuid(),
            'COUNTERPARTY_CONTRACT',
            'Used in counterparty contract',
            'Vendor benchmark or index is referenced in a counterparty-facing contract or agreement.',
            7,
            true,
            now(), now()
        )
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Gap 1e: Extend updatefrequency enum with BIWEEKLY and YEARLY ──────────
    # ADD VALUE IF NOT EXISTS is idempotent (Postgres 9.3+).
    # New values are not used in this transaction — safe per Postgres 16 semantics.
    op.execute(sa.text("ALTER TYPE updatefrequency ADD VALUE IF NOT EXISTS 'BIWEEKLY' AFTER 'WEEKLY'"))
    op.execute(sa.text("ALTER TYPE updatefrequency ADD VALUE IF NOT EXISTS 'YEARLY' AFTER 'QUARTERLY'"))

    # ── Gap 2 + Gap 5: varchar expansion + FK fixes ───────────────────────────
    # Strategy: drop the 6 existing FKs on the varchar(50) columns, expand all 7
    # columns to varchar(100), then re-add those 6 FKs plus the new pricing_model FK.
    # Dropping + re-adding is required because Postgres may reject type changes on
    # FK-constrained columns depending on the planner path chosen.

    # 5a-drop: Drop 6 existing FKs on vendors columns
    op.drop_constraint("fk_vendors_vendor_type",    "vendors", type_="foreignkey")
    op.drop_constraint("fk_vendors_primary_segment", "vendors", type_="foreignkey")
    op.drop_constraint("fk_vendors_primary_region",  "vendors", type_="foreignkey")

    # 5b-drop: Drop 3 existing FKs on vendor_products columns
    op.drop_constraint("fk_products_product_category",   "vendor_products", type_="foreignkey")
    op.drop_constraint("fk_products_product_criticality", "vendor_products", type_="foreignkey")
    op.drop_constraint("fk_products_product_subsegment",  "vendor_products", type_="foreignkey")

    # 5a-alter: Expand vendors columns
    op.alter_column("vendors", "vendor_type",     type_=sa.String(100), existing_type=sa.String(50), existing_nullable=False)
    op.alter_column("vendors", "primary_segment", type_=sa.String(100), existing_type=sa.String(50), existing_nullable=False)
    op.alter_column("vendors", "primary_region",  type_=sa.String(100), existing_type=sa.String(50), existing_nullable=True)

    # 5b-alter: Expand vendor_products columns (including pricing_model which had no FK)
    op.alter_column("vendor_products", "product_category",   type_=sa.String(100), existing_type=sa.String(50), existing_nullable=False)
    op.alter_column("vendor_products", "product_criticality", type_=sa.String(100), existing_type=sa.String(50), existing_nullable=True)
    op.alter_column("vendor_products", "product_subsegment",  type_=sa.String(100), existing_type=sa.String(50), existing_nullable=True)
    op.alter_column("vendor_products", "pricing_model",       type_=sa.String(100), existing_type=sa.String(50), existing_nullable=True)

    # 5a-readd: Re-add 3 FKs on vendors
    op.create_foreign_key("fk_vendors_vendor_type",    "vendors", "taxonomy_vendor_types", ["vendor_type"],     ["code"], ondelete="RESTRICT")
    op.create_foreign_key("fk_vendors_primary_segment", "vendors", "taxonomy_segments",    ["primary_segment"], ["code"], ondelete="RESTRICT")
    op.create_foreign_key("fk_vendors_primary_region",  "vendors", "taxonomy_regions",     ["primary_region"],  ["code"], ondelete="RESTRICT")

    # 5b-readd: Re-add 3 FKs on vendor_products
    op.create_foreign_key("fk_products_product_category",    "vendor_products", "taxonomy_product_categories", ["product_category"],   ["code"], ondelete="RESTRICT")
    op.create_foreign_key("fk_products_product_criticality", "vendor_products", "taxonomy_criticalities",      ["product_criticality"], ["code"], ondelete="RESTRICT")
    op.create_foreign_key("fk_products_product_subsegment",  "vendor_products", "taxonomy_subsegments",        ["product_subsegment"],  ["code"], ondelete="RESTRICT")

    # Gap 2a: Add NEW FK on vendor_products.pricing_model (was unguarded before)
    op.create_foreign_key("fk_products_pricing_model", "vendor_products", "taxonomy_pricing_models", ["pricing_model"], ["code"], ondelete="RESTRICT")

    # ── Gap 2b: Add FK on taxonomy_subsegments.segment_code ───────────────────
    # All 11 existing segment_code values are valid taxonomy_segments.code references.
    op.create_foreign_key(
        "fk_subsegments_segment_code",
        "taxonomy_subsegments", "taxonomy_segments",
        ["segment_code"], ["code"],
        ondelete="RESTRICT",
    )

    # ── Gap 3: Add taxonomy_region_code bridge to geography_regions ───────────
    op.add_column(
        "geography_regions",
        sa.Column("taxonomy_region_code", sa.String(100), nullable=True),
    )
    op.create_foreign_key(
        "fk_geo_regions_taxonomy_region",
        "geography_regions", "taxonomy_regions",
        ["taxonomy_region_code"], ["code"],
        ondelete="SET NULL",
    )
    # Back-fill 4 matching codes; AMERICAS has no taxonomy_regions equivalent → stays NULL.
    op.execute(sa.text("""
        UPDATE geography_regions
        SET taxonomy_region_code = region_code
        WHERE region_code IN ('ASIA_PACIFIC', 'EUROPE', 'MIDDLE_EAST', 'NORTH_AMERICA', 'GLOBAL')
    """))

    # ── Gap 4: Normalize data_types to standard taxonomy schema pattern ────────
    op.add_column("data_types", sa.Column("is_active",     sa.Boolean(),                  nullable=False, server_default=sa.text("true")))
    op.add_column("data_types", sa.Column("display_order", sa.Integer(),                  nullable=False, server_default=sa.text("0")))
    op.add_column("data_types", sa.Column("deleted_at",    sa.DateTime(timezone=True),    nullable=True))


def downgrade() -> None:
    # ── Reverse Gap 4: Remove added columns from data_types ───────────────────
    op.drop_column("data_types", "deleted_at")
    op.drop_column("data_types", "display_order")
    op.drop_column("data_types", "is_active")

    # ── Reverse Gap 3: Remove geography_regions bridge column ─────────────────
    op.drop_constraint("fk_geo_regions_taxonomy_region", "geography_regions", type_="foreignkey")
    op.drop_column("geography_regions", "taxonomy_region_code")

    # ── Reverse Gap 2b: Drop FK on taxonomy_subsegments.segment_code ──────────
    op.drop_constraint("fk_subsegments_segment_code", "taxonomy_subsegments", type_="foreignkey")

    # ── Reverse Gap 2a + Gap 5: Drop FKs, shrink columns, re-add original FKs ─
    op.drop_constraint("fk_products_pricing_model",       "vendor_products", type_="foreignkey")
    op.drop_constraint("fk_products_product_category",    "vendor_products", type_="foreignkey")
    op.drop_constraint("fk_products_product_criticality", "vendor_products", type_="foreignkey")
    op.drop_constraint("fk_products_product_subsegment",  "vendor_products", type_="foreignkey")
    op.drop_constraint("fk_vendors_vendor_type",          "vendors",         type_="foreignkey")
    op.drop_constraint("fk_vendors_primary_segment",      "vendors",         type_="foreignkey")
    op.drop_constraint("fk_vendors_primary_region",       "vendors",         type_="foreignkey")

    op.alter_column("vendors", "vendor_type",      type_=sa.String(50), existing_type=sa.String(100), existing_nullable=False)
    op.alter_column("vendors", "primary_segment",  type_=sa.String(50), existing_type=sa.String(100), existing_nullable=False)
    op.alter_column("vendors", "primary_region",   type_=sa.String(50), existing_type=sa.String(100), existing_nullable=True)
    op.alter_column("vendor_products", "product_category",    type_=sa.String(50), existing_type=sa.String(100), existing_nullable=False)
    op.alter_column("vendor_products", "product_criticality", type_=sa.String(50), existing_type=sa.String(100), existing_nullable=True)
    op.alter_column("vendor_products", "product_subsegment",  type_=sa.String(50), existing_type=sa.String(100), existing_nullable=True)
    op.alter_column("vendor_products", "pricing_model",       type_=sa.String(50), existing_type=sa.String(100), existing_nullable=True)

    op.create_foreign_key("fk_vendors_vendor_type",    "vendors", "taxonomy_vendor_types", ["vendor_type"],     ["code"], ondelete="RESTRICT")
    op.create_foreign_key("fk_vendors_primary_segment", "vendors", "taxonomy_segments",    ["primary_segment"], ["code"], ondelete="RESTRICT")
    op.create_foreign_key("fk_vendors_primary_region",  "vendors", "taxonomy_regions",     ["primary_region"],  ["code"], ondelete="RESTRICT")
    op.create_foreign_key("fk_products_product_category",    "vendor_products", "taxonomy_product_categories", ["product_category"],   ["code"], ondelete="RESTRICT")
    op.create_foreign_key("fk_products_product_criticality", "vendor_products", "taxonomy_criticalities",      ["product_criticality"], ["code"], ondelete="RESTRICT")
    op.create_foreign_key("fk_products_product_subsegment",  "vendor_products", "taxonomy_subsegments",        ["product_subsegment"],  ["code"], ondelete="RESTRICT")

    # ── Reverse Gap 1e: Remove BIWEEKLY and YEARLY from updatefrequency enum ──
    # Postgres cannot remove enum values directly. Safe sequence:
    # cast column to text → drop type → recreate without new values → re-cast.
    # Any rows with BIWEEKLY/YEARLY (none exist) would be set to AD_HOC first.
    op.execute(sa.text("""
        UPDATE vendor_products
        SET update_frequency = 'AD_HOC'
        WHERE update_frequency::text IN ('BIWEEKLY', 'YEARLY')
    """))
    op.execute(sa.text("""
        ALTER TABLE vendor_products
        ALTER COLUMN update_frequency TYPE text USING update_frequency::text
    """))
    op.execute(sa.text("DROP TYPE updatefrequency"))
    op.execute(sa.text("""
        CREATE TYPE updatefrequency AS ENUM (
            'REAL_TIME', 'INTRADAY', 'DAILY', 'WEEKLY',
            'MONTHLY', 'QUARTERLY', 'AD_HOC'
        )
    """))
    op.execute(sa.text("""
        ALTER TABLE vendor_products
        ALTER COLUMN update_frequency TYPE updatefrequency
        USING update_frequency::updatefrequency
    """))

    # ── Reverse Gap 1a–1d: Remove inserted taxonomy rows ─────────────────────
    op.execute(sa.text("DELETE FROM taxonomy_embeddedness_indicators WHERE code = 'COUNTERPARTY_CONTRACT'"))
    op.execute(sa.text("DELETE FROM taxonomy_criticalities         WHERE code = 'RISK_MANAGEMENT'"))
    op.execute(sa.text("DELETE FROM taxonomy_delivery_methods      WHERE code = 'TEXT_MESSAGE'"))
    op.execute(sa.text("DELETE FROM taxonomy_segments              WHERE code = 'UPSTREAM'"))
