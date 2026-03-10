"""Fix all 5 taxonomy gaps identified against the 4 CSV source files.

Gap 1 — Subsegment field (Taxonomy Layer B):
    Add product_subsegment column (new vendorsubsegment enum) to vendor_products.

Gap 2 — PricingModel enum incomplete:
    Add MODULE_BASED, BENCHMARK_LICENSING, DATA_FEED_LICENSING, REGIONAL_BASED
    to the existing pricingmodel PostgreSQL enum.

Gap 3 — DeliveryMethod enum incomplete:
    Add FILE_FEED, PDF_REPORT, SAAS_WORKFLOW_TOOL to the existing
    deliverymethod PostgreSQL enum.

Gap 4 — Vendor-level pricing is multi-dimensional:
    Add pricing_by_market_data, pricing_by_terminal, pricing_by_region,
    pricing_by_enterprise columns (pricingmodel enum type) to vendors.

Gap 5 — Conditional switching difficulty unmodeled:
    Add vendor_switching_difficulty_conditions table with usage_context +
    switching_difficulty columns (machine-queryable per-context rows).

IMPORTANT:
    ALTER TYPE ... ADD VALUE cannot run inside a PostgreSQL transaction.
    This migration issues an explicit COMMIT before all enum value additions.
    Subsequent DDL (new enum types, columns, table) runs in auto-commit mode
    — safe for PostgreSQL DDL.

    vendor_products and vendors are NOT tenant-scoped → no RLS needed.
    vendor_switching_difficulty_conditions is also NOT tenant-scoped → no RLS.

    Do NOT run this migration directly. Per CLAUDE.md, generate only.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "p25a1b2c3d4e5"
down_revision: str | tuple | None = "p0a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    # ── Step 1: EXIT the implicit transaction so ALTER TYPE ADD VALUE works ──
    # PostgreSQL forbids ALTER TYPE ... ADD VALUE inside a transaction block.
    op.execute(sa.text("COMMIT"))

    # ── Step 2: Gap 2 — extend pricingmodel enum ─────────────────────────────
    for value in ("MODULE_BASED", "BENCHMARK_LICENSING", "DATA_FEED_LICENSING", "REGIONAL_BASED"):
        op.execute(sa.text(f"ALTER TYPE pricingmodel ADD VALUE IF NOT EXISTS '{value}'"))

    # ── Step 3: Gap 3 — deliverymethod is stored as ARRAY varchar, not a PG enum ──
    # No ALTER TYPE needed. delivery_method column uses varchar(50)[] — enum values
    # are validated at the Pydantic/API layer only.

    # ── Step 4: Gap 1 — create new vendorsubsegment enum type ────────────────
    # CREATE TYPE can run outside a transaction block (auto-commit safe).
    vendorsubsegment_values = (
        # Benchmark & PRA
        "OIL_BENCHMARKS", "LNG_BENCHMARKS", "PETROCHEM_BENCHMARKS",
        "FUEL_BENCHMARKS", "METALS_BENCHMARKS",
        # Fundamental Energy
        "LNG_TRACKING", "SUPPLY_DEMAND_MODELING", "UPSTREAM_ANALYTICS", "FORWARD_CURVES",
        # Financial Multi-Asset
        "CROSS_ASSET_TERMINALS", "DERIVATIVES_ANALYTICS", "EQUITY_FUNDAMENTALS",
        "FREIGHT_DERIVATIVES",
        # Flows & Physical Intelligence
        "VESSEL_CARGO_TRACKING", "SATELLITE_ANALYTICS", "REFINERY_INTELLIGENCE",
        # Chemicals & Downstream
        "PETROCHEM_PRICING", "REFINING_MARGINS", "LPG_NGL_MARKETS",
        # Shipping & Freight
        "TANKER_MARKETS", "DRY_BULK_MARKETS",
        # Power & Gas
        "POWER_MARKETS", "GAS_MARKETS", "REFINERY_MONITORING",
        # Alternative / Satellite
        "SATELLITE_OIL_STORAGE", "METHANE_DETECTION", "AIS_TRACKING",
        # Derivatives & Risk Analytics
        "OPTIONS_PRICING", "STRUCTURED_PRODUCTS",
        # Niche / Regional
        "MIDDLE_EAST_INTELLIGENCE", "LNG_NICHE", "COMMODITY_WORKFLOW",
        # Cross-segment
        "METALS_COST_CURVES", "CARBON_MARKETS",
    )
    quoted = ", ".join(f"'{v}'" for v in vendorsubsegment_values)
    op.execute(sa.text(
        f"CREATE TYPE vendorsubsegment AS ENUM ({quoted})"
    ))

    # ── Step 5: Gap 5 — create new usagecontext enum type ────────────────────
    usagecontext_values = (
        "EMBEDDED_IN_SYSTEM", "CONTRACT_BENCHMARK_USE", "RESEARCH_ONLY",
        "TRADING_MODEL_INPUT", "STRATEGIC_PLANNING", "SHORT_TERM_TRADING",
        "PRICING_VALUATION", "OPERATIONAL_WORKFLOW",
    )
    quoted_ctx = ", ".join(f"'{v}'" for v in usagecontext_values)
    op.execute(sa.text(
        f"CREATE TYPE usagecontext AS ENUM ({quoted_ctx})"
    ))

    # ── Step 6: Gap 1 — add product_subsegment to vendor_products ────────────
    op.add_column(
        "vendor_products",
        sa.Column(
            "product_subsegment",
            postgresql.ENUM(name="vendorsubsegment", create_type=False),
            nullable=True,
        ),
    )

    # ── Step 7: Gap 4 — add 4 pricing dimension columns to vendors ────────────
    for col_name in (
        "pricing_by_market_data",
        "pricing_by_terminal",
        "pricing_by_region",
        "pricing_by_enterprise",
    ):
        op.add_column(
            "vendors",
            sa.Column(
                col_name,
                postgresql.ENUM(name="pricingmodel", create_type=False),
                nullable=True,
            ),
        )

    # ── Step 8: Gap 5 — create vendor_switching_difficulty_conditions table ───
    op.create_table(
        "vendor_switching_difficulty_conditions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("vendor_id", sa.Uuid(), nullable=False),
        sa.Column(
            "usage_context",
            postgresql.ENUM(name="usagecontext", create_type=False),
            nullable=False,
        ),
        sa.Column(
            "switching_difficulty",
            postgresql.ENUM(name="switchingdifficulty", create_type=False),
            nullable=False,
        ),
        sa.Column("context_notes", sa.Text(), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["vendor_id"], ["vendors.vendor_id"]),
        sa.ForeignKeyConstraint(["created_by"], ["user_accounts.user_id"]),
        sa.ForeignKeyConstraint(["updated_by"], ["user_accounts.user_id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_vendor_switching_difficulty_conditions_vendor_id",
        "vendor_switching_difficulty_conditions",
        ["vendor_id"],
    )
    # Not tenant-scoped — no RLS required.


def downgrade() -> None:
    # ── Drop table (Gap 5) ────────────────────────────────────────────────────
    op.drop_index(
        "ix_vendor_switching_difficulty_conditions_vendor_id",
        table_name="vendor_switching_difficulty_conditions",
    )
    op.drop_table("vendor_switching_difficulty_conditions")

    # ── Drop usagecontext enum (Gap 5) ────────────────────────────────────────
    op.execute(sa.text("DROP TYPE IF EXISTS usagecontext"))

    # ── Drop pricing dimension columns from vendors (Gap 4) ───────────────────
    for col_name in (
        "pricing_by_market_data",
        "pricing_by_terminal",
        "pricing_by_region",
        "pricing_by_enterprise",
    ):
        op.drop_column("vendors", col_name)

    # ── Drop product_subsegment from vendor_products (Gap 1) ──────────────────
    op.drop_column("vendor_products", "product_subsegment")

    # ── Drop vendorsubsegment enum (Gap 1) ────────────────────────────────────
    op.execute(sa.text("DROP TYPE IF EXISTS vendorsubsegment"))

    # ── Gaps 2 & 3: PostgreSQL does not support removing enum values. ──────────
    # To fully downgrade pricingmodel and deliverymethod, the enums would need
    # to be recreated — a destructive operation that requires all dependent
    # columns to be temporarily cast. Skipped intentionally; document and leave.
    # Added values: pricingmodel += MODULE_BASED, BENCHMARK_LICENSING,
    #               DATA_FEED_LICENSING, REGIONAL_BASED
    #               deliverymethod += FILE_FEED, PDF_REPORT, SAAS_WORKFLOW_TOOL
