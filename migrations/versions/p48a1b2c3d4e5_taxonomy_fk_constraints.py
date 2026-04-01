"""Add FK constraints from vendor/product taxonomy columns to taxonomy tables.

All 10 scalar taxonomy-backed columns across vendors, vendor_products, and
vendor_switching_difficulty_conditions now reference their respective taxonomy
tables with ON DELETE RESTRICT.

Pre-migration data verification confirmed zero orphaned codes across all
10 columns before this migration was applied.

Array columns (secondary_segments, delivery_method, embeddedness_indicators)
cannot have FK constraints — Postgres does not support FK on ARRAY columns.
Those three fields remain protected by service-layer validation and the
deactivation guard in app/shared/reference_checks.py.

Revision ID: p48a1b2c3d4e5
Revises: p47a1b2c3d4e5
Create Date: 2026-04-01
"""

from __future__ import annotations

from alembic import op


revision = "p48a1b2c3d4e5"
down_revision = "p47a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── vendors table ──────────────────────────────────────────────────────────

    op.create_foreign_key(
        "fk_vendors_vendor_type",
        "vendors", "taxonomy_vendor_types",
        ["vendor_type"], ["code"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_vendors_primary_segment",
        "vendors", "taxonomy_segments",
        ["primary_segment"], ["code"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_vendors_pricing_by_market_data",
        "vendors", "taxonomy_pricing_models",
        ["pricing_by_market_data"], ["code"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_vendors_pricing_by_terminal",
        "vendors", "taxonomy_pricing_models",
        ["pricing_by_terminal"], ["code"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_vendors_pricing_by_region",
        "vendors", "taxonomy_pricing_models",
        ["pricing_by_region"], ["code"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_vendors_pricing_by_enterprise",
        "vendors", "taxonomy_pricing_models",
        ["pricing_by_enterprise"], ["code"],
        ondelete="RESTRICT",
    )

    # ── vendor_products table ──────────────────────────────────────────────────

    op.create_foreign_key(
        "fk_products_product_category",
        "vendor_products", "taxonomy_product_categories",
        ["product_category"], ["code"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_products_product_subsegment",
        "vendor_products", "taxonomy_subsegments",
        ["product_subsegment"], ["code"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_products_product_criticality",
        "vendor_products", "taxonomy_criticalities",
        ["product_criticality"], ["code"],
        ondelete="RESTRICT",
    )

    # ── vendor_switching_difficulty_conditions table ───────────────────────────

    op.create_foreign_key(
        "fk_switching_conditions_usage_context",
        "vendor_switching_difficulty_conditions", "taxonomy_usage_contexts",
        ["usage_context"], ["code"],
        ondelete="RESTRICT",
    )


def downgrade() -> None:
    op.drop_constraint("fk_switching_conditions_usage_context", "vendor_switching_difficulty_conditions", type_="foreignkey")
    op.drop_constraint("fk_products_product_criticality", "vendor_products", type_="foreignkey")
    op.drop_constraint("fk_products_product_subsegment", "vendor_products", type_="foreignkey")
    op.drop_constraint("fk_products_product_category", "vendor_products", type_="foreignkey")
    op.drop_constraint("fk_vendors_pricing_by_enterprise", "vendors", type_="foreignkey")
    op.drop_constraint("fk_vendors_pricing_by_region", "vendors", type_="foreignkey")
    op.drop_constraint("fk_vendors_pricing_by_terminal", "vendors", type_="foreignkey")
    op.drop_constraint("fk_vendors_pricing_by_market_data", "vendors", type_="foreignkey")
    op.drop_constraint("fk_vendors_primary_segment", "vendors", type_="foreignkey")
    op.drop_constraint("fk_vendors_vendor_type", "vendors", type_="foreignkey")
