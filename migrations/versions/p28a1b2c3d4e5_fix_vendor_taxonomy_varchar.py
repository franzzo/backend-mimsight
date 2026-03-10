"""Convert vendor taxonomy enum columns to varchar + add missing columns.

Problems fixed:
  1. Migration drift — vendors.pricing_by_* and vendor_products.product_subsegment
     exist in Python models but were never added to the DB.
  2. Architectural fix — taxonomy classification columns (primary_segment,
     pricing_model, product_criticality) were stored as PostgreSQL native enum
     types. This means every new taxonomy value required an ALTER TYPE ... ADD VALUE
     migration AND a code deployment. Wrong design for taxonomy data.

     Fix: convert these columns to varchar(50). PostgreSQL enum types for taxonomy
     classifications are dropped. Python enums in enums.py remain as the validation
     whitelist at the Pydantic/API boundary — they just no longer create DB enum types.

     Adding a new taxonomy value in the future = edit enums.py only. No DB migration.
     This is the same pattern already used for delivery_method (ARRAY varchar) and
     secondary_segments (ARRAY varchar) which work correctly.

  3. New varchar columns added directly as varchar(50), consistent with the fix above.

Columns converted (enum → varchar):
  - vendors.primary_segment: marketsegment → varchar(50)
  - vendor_products.pricing_model: pricingmodel → varchar(50)
  - vendor_products.product_criticality: productcriticality → varchar(50)

Columns added (missing from DB, already in Python models):
  - vendors.pricing_by_market_data varchar(50) nullable
  - vendors.pricing_by_terminal varchar(50) nullable
  - vendors.pricing_by_region varchar(50) nullable
  - vendors.pricing_by_enterprise varchar(50) nullable
  - vendor_products.product_subsegment varchar(50) nullable

PostgreSQL enum types dropped (all columns converted, types now unused):
  - marketsegment
  - pricingmodel
  - productcriticality

No RLS changes — vendors and vendor_products are not tenant-scoped tables.

Revision ID: p28a1b2c3d4e5
Revises: p27a1b2c3d4e5
Create Date: 2026-03-08
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p28a1b2c3d4e5"
down_revision: str | tuple | None = "p27a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    # ── Step 1: Convert existing enum columns to varchar ──────────────────────
    # ALTER TABLE ... ALTER COLUMN TYPE runs inside a transaction — no COMMIT needed.
    # USING clause casts the existing enum value to its text representation.

    op.alter_column(
        "vendors",
        "primary_segment",
        type_=sa.String(50),
        postgresql_using="primary_segment::text",
        nullable=False,
    )

    op.alter_column(
        "vendor_products",
        "pricing_model",
        type_=sa.String(50),
        postgresql_using="pricing_model::text",
        nullable=True,
    )

    op.alter_column(
        "vendor_products",
        "product_criticality",
        type_=sa.String(50),
        postgresql_using="product_criticality::text",
        nullable=True,
    )

    # ── Step 2: Convert pricing_by_* and product_subsegment from enum to varchar ──
    # p25 added these columns as native PostgreSQL enum types (pricingmodel /
    # vendorsubsegment). Since p28 always runs after p25 in the migration chain,
    # we ALTER COLUMN to varchar instead of ADD COLUMN.
    for col in ("pricing_by_market_data", "pricing_by_terminal", "pricing_by_region", "pricing_by_enterprise"):
        op.alter_column(
            "vendors",
            col,
            type_=sa.String(50),
            postgresql_using=f"{col}::text",
            nullable=True,
        )

    op.alter_column(
        "vendor_products",
        "product_subsegment",
        type_=sa.String(50),
        postgresql_using="product_subsegment::text",
        nullable=True,
    )

    # ── Step 3: Drop now-unused PostgreSQL enum types ─────────────────────────
    # All columns that referenced these types have been converted to varchar above.
    # vendorsubsegment was created by p25 for product_subsegment — now also unused.
    op.execute(sa.text("DROP TYPE IF EXISTS marketsegment"))
    op.execute(sa.text("DROP TYPE IF EXISTS pricingmodel"))
    op.execute(sa.text("DROP TYPE IF EXISTS productcriticality"))
    op.execute(sa.text("DROP TYPE IF EXISTS vendorsubsegment"))


def downgrade() -> None:
    # ── Reverse Step 3: Recreate the enum types ───────────────────────────────
    # Values must match exactly what existed before this migration.
    # WARNING: downgrade will FAIL if the varchar columns contain any value
    # that was not in the original enum (e.g. a new taxonomy value added after
    # this migration ran). This is expected — adding new values is the whole
    # point of the upgrade.

    op.execute(sa.text("""
        CREATE TYPE marketsegment AS ENUM (
            'BENCHMARK_PRICE_REPORTING',
            'FUNDAMENTAL_ENERGY',
            'FINANCIAL_MULTI_ASSET',
            'FLOWS_PHYSICAL_INTELLIGENCE',
            'CHEMICALS_DOWNSTREAM',
            'SHIPPING_FREIGHT',
            'POWER_GAS',
            'ALTERNATIVE_SATELLITE',
            'DERIVATIVES_RISK_ANALYTICS',
            'NICHE_REGIONAL'
        )
    """))

    op.execute(sa.text("""
        CREATE TYPE pricingmodel AS ENUM (
            'PER_SEAT',
            'ENTERPRISE_LICENSE',
            'PER_DATASET',
            'PER_API_CALL',
            'TIERED',
            'BUNDLED'
        )
    """))

    op.execute(sa.text("""
        CREATE TYPE productcriticality AS ENUM (
            'CONTRACT_BENCHMARK',
            'OPERATIONAL_SIGNAL',
            'RESEARCH_ONLY',
            'STRATEGIC_PLANNING',
            'COMPLIANCE_REQUIRED',
            'NICE_TO_HAVE'
        )
    """))

    # ── Reverse Step 2: Drop the added columns ────────────────────────────────
    op.drop_column("vendors", "pricing_by_enterprise")
    op.drop_column("vendors", "pricing_by_region")
    op.drop_column("vendors", "pricing_by_terminal")
    op.drop_column("vendors", "pricing_by_market_data")
    op.drop_column("vendor_products", "product_subsegment")

    # ── Reverse Step 1: Convert varchar columns back to enum types ────────────
    op.alter_column(
        "vendors",
        "primary_segment",
        type_=sa.Enum(
            "BENCHMARK_PRICE_REPORTING", "FUNDAMENTAL_ENERGY", "FINANCIAL_MULTI_ASSET",
            "FLOWS_PHYSICAL_INTELLIGENCE", "CHEMICALS_DOWNSTREAM", "SHIPPING_FREIGHT",
            "POWER_GAS", "ALTERNATIVE_SATELLITE", "DERIVATIVES_RISK_ANALYTICS",
            "NICHE_REGIONAL",
            name="marketsegment",
        ),
        postgresql_using="primary_segment::marketsegment",
        nullable=False,
    )

    op.alter_column(
        "vendor_products",
        "pricing_model",
        type_=sa.Enum(
            "PER_SEAT", "ENTERPRISE_LICENSE", "PER_DATASET",
            "PER_API_CALL", "TIERED", "BUNDLED",
            name="pricingmodel",
        ),
        postgresql_using="pricing_model::pricingmodel",
        nullable=True,
    )

    op.alter_column(
        "vendor_products",
        "product_criticality",
        type_=sa.Enum(
            "CONTRACT_BENCHMARK", "OPERATIONAL_SIGNAL", "RESEARCH_ONLY",
            "STRATEGIC_PLANNING", "COMPLIANCE_REQUIRED", "NICE_TO_HAVE",
            name="productcriticality",
        ),
        postgresql_using="product_criticality::productcriticality",
        nullable=True,
    )
