"""Rename taxonomy_pricing_markets to taxonomy_geographic_markets and swap FK type.

Changes:
  1. Rename table taxonomy_pricing_markets → taxonomy_geographic_markets
  2. Add geographic_market_code VARCHAR(100) to product_market_coverages
  3. Backfill geographic_market_code from taxonomy_geographic_markets.code via join
  4. Set NOT NULL on geographic_market_code
  5. Add FK constraint geographic_market_code → taxonomy_geographic_markets(code) ON DELETE RESTRICT
  6. Drop old FK constraint on pricing_market_id
  7. Drop partial unique index that referenced pricing_market_id
  8. Add partial unique index on (product_id, geographic_market_code) WHERE deleted_at IS NULL
  9. Drop pricing_market_id column from product_market_coverages

Must ship atomically with all code changes in the same PR.
"""

import sqlalchemy as sa
from alembic import op

revision = "p111a1b2c3d4e5"
down_revision = "p110a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. Rename the taxonomy table
    op.rename_table("taxonomy_pricing_markets", "taxonomy_geographic_markets")

    # 2. Add geographic_market_code column (nullable first, fill, then constrain)
    op.add_column(
        "product_market_coverages",
        sa.Column("geographic_market_code", sa.String(100), nullable=True),
    )

    # 3. Backfill — join to the now-renamed table to get code
    op.execute("""
        UPDATE product_market_coverages pmc
        SET geographic_market_code = tgm.code
        FROM taxonomy_geographic_markets tgm
        WHERE tgm.id = pmc.pricing_market_id
    """)

    # 4. Set NOT NULL now that every row has a value
    op.alter_column("product_market_coverages", "geographic_market_code", nullable=False)

    # 5a. Add btree index on geographic_market_code (model has index=True)
    op.create_index(
        "ix_product_market_coverages_geographic_market_code",
        "product_market_coverages",
        ["geographic_market_code"],
    )

    # 5b. Add FK → taxonomy_geographic_markets(code) ON DELETE RESTRICT
    op.create_foreign_key(
        "fk_pmc_geographic_market_code",
        "product_market_coverages",
        "taxonomy_geographic_markets",
        ["geographic_market_code"],
        ["code"],
        ondelete="RESTRICT",
    )

    # 6. Drop old UUID FK constraint on pricing_market_id
    op.drop_constraint(
        "fk_product_market_coverages_pricing_market_id",
        "product_market_coverages",
        type_="foreignkey",
    )

    # 7. Drop the partial unique index that referenced pricing_market_id (added in p109)
    op.execute(sa.text("DROP INDEX IF EXISTS uq_pmc_product_market_active"))

    # 8. Add replacement partial unique index on the new code column
    op.execute(sa.text(
        "CREATE UNIQUE INDEX uq_pmc_product_market_active "
        "ON product_market_coverages (product_id, geographic_market_code) "
        "WHERE deleted_at IS NULL"
    ))

    # 9. Drop the old UUID column
    op.drop_column("product_market_coverages", "pricing_market_id")


def downgrade() -> None:
    # Re-add UUID column
    op.add_column(
        "product_market_coverages",
        sa.Column("pricing_market_id", sa.UUID, nullable=True),
    )

    # Backfill UUID from code
    op.execute("""
        UPDATE product_market_coverages pmc
        SET pricing_market_id = tgm.id
        FROM taxonomy_geographic_markets tgm
        WHERE tgm.code = pmc.geographic_market_code
    """)

    op.alter_column("product_market_coverages", "pricing_market_id", nullable=False)

    # Restore old FK
    op.create_foreign_key(
        "fk_product_market_coverages_pricing_market_id",
        "product_market_coverages",
        "taxonomy_geographic_markets",
        ["pricing_market_id"],
        ["id"],
        ondelete="RESTRICT",
    )

    # Drop new code FK, btree index, and unique index
    op.drop_constraint("fk_pmc_geographic_market_code", "product_market_coverages", type_="foreignkey")
    op.drop_index("ix_product_market_coverages_geographic_market_code", table_name="product_market_coverages")
    op.execute(sa.text("DROP INDEX IF EXISTS uq_pmc_product_market_active"))

    # Restore original index
    op.execute(sa.text(
        "CREATE UNIQUE INDEX uq_pmc_product_market_active "
        "ON product_market_coverages (product_id, pricing_market_id) "
        "WHERE deleted_at IS NULL"
    ))

    op.drop_column("product_market_coverages", "geographic_market_code")

    # Rename table back
    op.rename_table("taxonomy_geographic_markets", "taxonomy_pricing_markets")
