"""Add partial unique indexes to product coverage tables.

Deduplicates existing rows (keeps earliest-inserted per pair) then adds
WHERE-deleted_at-IS-NULL unique indexes to prevent future duplicates.

All three tables were missing compound uniqueness on their business keys:
  product_commodity_coverages(product_id, commodity_id)
  product_market_coverages(product_id, pricing_market_id)
  product_datatype_coverages(product_id, data_type_id)

Root cause: the ingestion validator cache was point-in-time — within-batch
duplicate rows both saw existing_coverage_id=None and were both inserted.

Revision ID: p109a1b2c3d4e5
Revises: p108a1b2c3d4e5
Create Date: 2026-05-14
"""

import sqlalchemy as sa
from alembic import op

revision = "p109a1b2c3d4e5"
down_revision = "p108a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── Step 1: remove duplicate active rows, keeping the oldest per pair ─────
    # All duplicates are identical in coverage_depth (same-batch inserts).
    # MIN(id) among rows sharing the same created_at is deterministic enough;
    # using MIN(created_at) then MIN(id) as tiebreaker is unambiguous.

    op.execute(sa.text("""
        DELETE FROM product_commodity_coverages
        WHERE deleted_at IS NULL
          AND id NOT IN (
              SELECT DISTINCT ON (product_id, commodity_id) id
              FROM product_commodity_coverages
              WHERE deleted_at IS NULL
              ORDER BY product_id, commodity_id, created_at ASC, id ASC
          )
    """))

    op.execute(sa.text("""
        DELETE FROM product_market_coverages
        WHERE deleted_at IS NULL
          AND id NOT IN (
              SELECT DISTINCT ON (product_id, pricing_market_id) id
              FROM product_market_coverages
              WHERE deleted_at IS NULL
              ORDER BY product_id, pricing_market_id, created_at ASC, id ASC
          )
    """))

    op.execute(sa.text("""
        DELETE FROM product_datatype_coverages
        WHERE deleted_at IS NULL
          AND id NOT IN (
              SELECT DISTINCT ON (product_id, data_type_id) id
              FROM product_datatype_coverages
              WHERE deleted_at IS NULL
              ORDER BY product_id, data_type_id, created_at ASC, id ASC
          )
    """))

    # ── Step 2: add partial unique indexes (soft-delete aware) ─────────────────
    op.execute(sa.text(
        "CREATE UNIQUE INDEX uq_pcc_product_commodity_active "
        "ON product_commodity_coverages (product_id, commodity_id) "
        "WHERE deleted_at IS NULL"
    ))
    op.execute(sa.text(
        "CREATE UNIQUE INDEX uq_pmc_product_market_active "
        "ON product_market_coverages (product_id, pricing_market_id) "
        "WHERE deleted_at IS NULL"
    ))
    op.execute(sa.text(
        "CREATE UNIQUE INDEX uq_pdc_product_datatype_active "
        "ON product_datatype_coverages (product_id, data_type_id) "
        "WHERE deleted_at IS NULL"
    ))


def downgrade() -> None:
    op.execute(sa.text("DROP INDEX IF EXISTS uq_pcc_product_commodity_active"))
    op.execute(sa.text("DROP INDEX IF EXISTS uq_pmc_product_market_active"))
    op.execute(sa.text("DROP INDEX IF EXISTS uq_pdc_product_datatype_active"))
