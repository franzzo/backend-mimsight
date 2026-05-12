"""Rename stale geography* constraint and index names left by p97/p98 table renames.

When Postgres renames a table, constraint and index names do not automatically
update — they retain the old table name as a prefix. This migration corrects
the 7 stale names on taxonomy_pricing_markets and product_market_coverages.

Also renames vendor_catalog ingestion template description for geography-based
pricing model (comment-only context — no schema change needed there).

Stale → Correct:
  taxonomy_pricing_markets:
    geographies_pkey                  → taxonomy_pricing_markets_pkey
    geographies_geography_code_key    → taxonomy_pricing_markets_code_key

  product_market_coverages:
    product_geography_coverages_pkey           → product_market_coverages_pkey
    product_geography_coverages_product_id_fkey → product_market_coverages_product_id_fkey
    fk_product_geography_coverages_created_by  → fk_product_market_coverages_created_by
    fk_product_geography_coverages_updated_by  → fk_product_market_coverages_updated_by
    ix_product_geography_coverages_product_id  → ix_product_market_coverages_product_id

Note: overlapdimension.GEOGRAPHY enum value cannot be removed — Postgres does not
support dropping enum values. It is dead code (no rows reference it after p98)
and has no functional impact.

Note: benchmark_aggregates.median_per_geography_cost,
benchmark_contributions.per_geography_cost, and
tenant_configurations.overlap_geography_weight are intentionally deferred to
Phase 3 — they require a coordinated backend + frontend rename sweep.

Revision ID: p100a1b2c3d4e5
Revises: p99a1b2c3d4e5
"""

import sqlalchemy as sa
from alembic import op

revision = "p100a1b2c3d4e5"
down_revision = "p99a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── taxonomy_pricing_markets constraints ──────────────────────────────────
    op.execute(sa.text(
        "ALTER INDEX IF EXISTS geographies_pkey "
        "RENAME TO taxonomy_pricing_markets_pkey"
    ))
    op.execute(sa.text(
        "ALTER INDEX IF EXISTS geographies_geography_code_key "
        "RENAME TO taxonomy_pricing_markets_code_key"
    ))

    # ── product_market_coverages constraints ──────────────────────────────────
    op.execute(sa.text(
        "ALTER INDEX IF EXISTS product_geography_coverages_pkey "
        "RENAME TO product_market_coverages_pkey"
    ))
    op.execute(sa.text(
        "ALTER TABLE product_market_coverages "
        "RENAME CONSTRAINT product_geography_coverages_product_id_fkey "
        "TO product_market_coverages_product_id_fkey"
    ))
    op.execute(sa.text(
        "ALTER TABLE product_market_coverages "
        "RENAME CONSTRAINT fk_product_geography_coverages_created_by "
        "TO fk_product_market_coverages_created_by"
    ))
    op.execute(sa.text(
        "ALTER TABLE product_market_coverages "
        "RENAME CONSTRAINT fk_product_geography_coverages_updated_by "
        "TO fk_product_market_coverages_updated_by"
    ))
    op.execute(sa.text(
        "ALTER INDEX IF EXISTS ix_product_geography_coverages_product_id "
        "RENAME TO ix_product_market_coverages_product_id"
    ))


def downgrade() -> None:
    op.execute(sa.text(
        "ALTER INDEX IF EXISTS taxonomy_pricing_markets_pkey "
        "RENAME TO geographies_pkey"
    ))
    op.execute(sa.text(
        "ALTER INDEX IF EXISTS taxonomy_pricing_markets_code_key "
        "RENAME TO geographies_geography_code_key"
    ))
    op.execute(sa.text(
        "ALTER INDEX IF EXISTS product_market_coverages_pkey "
        "RENAME TO product_geography_coverages_pkey"
    ))
    op.execute(sa.text(
        "ALTER TABLE product_market_coverages "
        "RENAME CONSTRAINT product_market_coverages_product_id_fkey "
        "TO product_geography_coverages_product_id_fkey"
    ))
    op.execute(sa.text(
        "ALTER TABLE product_market_coverages "
        "RENAME CONSTRAINT fk_product_market_coverages_created_by "
        "TO fk_product_geography_coverages_created_by"
    ))
    op.execute(sa.text(
        "ALTER TABLE product_market_coverages "
        "RENAME CONSTRAINT fk_product_market_coverages_updated_by "
        "TO fk_product_geography_coverages_updated_by"
    ))
    op.execute(sa.text(
        "ALTER INDEX IF EXISTS ix_product_market_coverages_product_id "
        "RENAME TO ix_product_geography_coverages_product_id"
    ))
