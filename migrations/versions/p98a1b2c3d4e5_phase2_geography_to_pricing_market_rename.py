"""Phase 2: complete rename sweep — geography → pricing_market.

Renames tables, columns, indexes, FK constraints, and the Postgres
overlapdimension enum value GEOGRAPHY → MARKET.

Changes:
  geographies                      → taxonomy_pricing_markets
  geographies.geography_id         → taxonomy_pricing_markets.id
  geographies.geography_code       → taxonomy_pricing_markets.code
  geographies.geography_name       → taxonomy_pricing_markets.label
  product_geography_coverages      → product_market_coverages
  product_geography_coverages.geography_id → product_market_coverages.pricing_market_id
  overlap_analyses.geography_overlap_pct  → overlap_analyses.market_overlap_pct
  overlapdimension enum GEOGRAPHY  → MARKET (ADD VALUE; existing rows migrated)
  overlap_coverage_details rows with dimension=GEOGRAPHY updated to MARKET

Revision ID: p98a1b2c3d4e5
Revises: p97a1b2c3d4e5
"""

import sqlalchemy as sa
from alembic import op

revision = "p98a1b2c3d4e5"
down_revision = "p97a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── Step 1: extend overlapdimension enum with MARKET ──────────────────────
    # ALTER TYPE ... ADD VALUE must be committed before the new value can be used
    # in the same connection. Use autocommit_block() to run it outside the
    # transaction so the value is visible to subsequent DML in Step 2.
    with op.get_context().autocommit_block():
        op.execute(sa.text("ALTER TYPE overlapdimension ADD VALUE IF NOT EXISTS 'MARKET'"))

    # ── Step 2: migrate GEOGRAPHY rows to MARKET ──────────────────────────────
    op.execute(sa.text(
        "UPDATE overlap_coverage_details "
        "SET dimension = 'MARKET'::overlapdimension "
        "WHERE dimension = 'GEOGRAPHY'::overlapdimension"
    ))

    # ── Step 3: rename overlap_analyses.geography_overlap_pct ─────────────────
    op.alter_column(
        "overlap_analyses", "geography_overlap_pct",
        new_column_name="market_overlap_pct",
    )

    # ── Step 4: product_geography_coverages → product_market_coverages ────────
    # Drop FK before column rename
    op.drop_constraint(
        "product_geography_coverages_geography_id_fkey",
        "product_geography_coverages", type_="foreignkey",
    )
    # Drop old index
    op.drop_index(
        "ix_product_geography_coverages_geography_id",
        table_name="product_geography_coverages",
    )
    # Rename column
    op.alter_column(
        "product_geography_coverages", "geography_id",
        new_column_name="pricing_market_id",
    )
    # Rename table
    op.rename_table("product_geography_coverages", "product_market_coverages")
    # Recreate index on renamed column/table
    op.create_index(
        "ix_product_market_coverages_pricing_market_id",
        "product_market_coverages", ["pricing_market_id"],
    )

    # ── Step 5: geographies → taxonomy_pricing_markets ────────────────────────
    # Must drop FK on region_code before renaming table (FK name references table)
    op.drop_constraint("fk_geographies_region_code", "geographies", type_="foreignkey")
    # Rename columns
    op.alter_column("geographies", "geography_id", new_column_name="id")
    op.alter_column("geographies", "geography_code", new_column_name="code")
    op.alter_column("geographies", "geography_name", new_column_name="label")
    # Rename table
    op.rename_table("geographies", "taxonomy_pricing_markets")
    # Recreate FK on new table/column names
    op.create_foreign_key(
        "fk_taxonomy_pricing_markets_region_code",
        "taxonomy_pricing_markets", "taxonomy_regions",
        ["region_code"], ["code"],
        ondelete="RESTRICT",
    )
    # Recreate FK from product_market_coverages to taxonomy_pricing_markets
    op.create_foreign_key(
        "fk_product_market_coverages_pricing_market_id",
        "product_market_coverages", "taxonomy_pricing_markets",
        ["pricing_market_id"], ["id"],
        ondelete="RESTRICT",
    )


def downgrade() -> None:
    # Reverse Step 5
    op.drop_constraint(
        "fk_product_market_coverages_pricing_market_id",
        "product_market_coverages", type_="foreignkey",
    )
    op.drop_constraint(
        "fk_taxonomy_pricing_markets_region_code",
        "taxonomy_pricing_markets", type_="foreignkey",
    )
    op.rename_table("taxonomy_pricing_markets", "geographies")
    op.alter_column("geographies", "id", new_column_name="geography_id")
    op.alter_column("geographies", "code", new_column_name="geography_code")
    op.alter_column("geographies", "label", new_column_name="geography_name")
    op.create_foreign_key(
        "fk_geographies_region_code",
        "geographies", "taxonomy_regions",
        ["region_code"], ["code"],
        ondelete="RESTRICT",
    )

    # Reverse Step 4
    op.drop_index(
        "ix_product_market_coverages_pricing_market_id",
        table_name="product_market_coverages",
    )
    op.rename_table("product_market_coverages", "product_geography_coverages")
    op.alter_column(
        "product_geography_coverages", "pricing_market_id",
        new_column_name="geography_id",
    )
    op.create_index(
        "ix_product_geography_coverages_geography_id",
        "product_geography_coverages", ["geography_id"],
    )
    op.create_foreign_key(
        "product_geography_coverages_geography_id_fkey",
        "product_geography_coverages", "geographies",
        ["geography_id"], ["geography_id"],
        ondelete="RESTRICT",
    )

    # Reverse Step 3
    op.alter_column(
        "overlap_analyses", "market_overlap_pct",
        new_column_name="geography_overlap_pct",
    )

    # Reverse Step 2 — restore GEOGRAPHY rows
    op.execute(sa.text(
        "UPDATE overlap_coverage_details "
        "SET dimension = 'GEOGRAPHY'::overlapdimension "
        "WHERE dimension = 'MARKET'::overlapdimension"
    ))

    # Note: Postgres does not support removing enum values.
    # MARKET remains in the overlapdimension type after downgrade.
