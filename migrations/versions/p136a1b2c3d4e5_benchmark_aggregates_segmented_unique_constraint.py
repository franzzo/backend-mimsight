"""Extend benchmark_aggregates unique constraint + backfill pricing dimensions.

benchmark_aggregates unique constraint:
  OLD: UNIQUE (product_id, time_period)                           — one row per product per quarter
  NEW: UNIQUE NULLS NOT DISTINCT (product_id, time_period,        — one row per product × period ×
            pricing_model, license_structure)                        pricing-model × license-structure
                                                                     NULL/NULL = "all-models" baseline

Backfills:
  benchmark_contributions.pricing_model / .license_structure
    from subscriptions (override) → vendor_products (catalog default).
  benchmark_aggregates.pricing_model / .license_structure
    from vendor_products catalog so existing rows survive the new constraint as distinct rows.

NULLS NOT DISTINCT requires PostgreSQL 15+.
No RLS changes — benchmark_contributions and benchmark_aggregates are not tenant-scoped tables.

Revision ID: p136a1b2c3d4e5
Revises:     p135a1b2c3d4e5
"""

from __future__ import annotations

from alembic import op

revision: str = "p136a1b2c3d4e5"
down_revision: str | tuple | None = "p135a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    # ── Step 1: Backfill benchmark_contributions ─────────────────────────────
    # Effective value = subscription override (tenant-negotiated) OR product catalog default.
    # Correlated subquery picks the most-recently-created non-deleted subscription for
    # the same (tenant, product) pair so the COALESCE receives the authoritative override.
    op.execute("""
        UPDATE benchmark_contributions bc
        SET
            pricing_model = COALESCE(
                (
                    SELECT s.pricing_model
                    FROM subscriptions s
                    WHERE s.product_id  = bc.product_id
                      AND s.tenant_id   = bc.tenant_id
                      AND s.deleted_at IS NULL
                    ORDER BY s.created_at DESC
                    LIMIT 1
                ),
                (
                    SELECT vp.pricing_model
                    FROM vendor_products vp
                    WHERE vp.product_id = bc.product_id
                )
            ),
            license_structure = COALESCE(
                (
                    SELECT s.license_structure
                    FROM subscriptions s
                    WHERE s.product_id  = bc.product_id
                      AND s.tenant_id   = bc.tenant_id
                      AND s.deleted_at IS NULL
                    ORDER BY s.created_at DESC
                    LIMIT 1
                ),
                (
                    SELECT vp.license_structure
                    FROM vendor_products vp
                    WHERE vp.product_id = bc.product_id
                )
            )
        WHERE bc.pricing_model IS NULL OR bc.license_structure IS NULL
    """)

    # ── Step 2: Backfill benchmark_aggregates from vendor_products catalog ───
    # Aggregates are tagged with the product catalog's pricing structure at
    # compute time (see service.compute_aggregates). Existing seed rows were
    # written before p135 so their pricing_model / license_structure are NULL.
    # Backfilling from vendor_products matches the value compute_aggregates
    # would write on the next scheduled run.
    op.execute("""
        UPDATE benchmark_aggregates ba
        SET
            pricing_model     = vp.pricing_model,
            license_structure = vp.license_structure
        FROM vendor_products vp
        WHERE ba.product_id = vp.product_id
          AND (ba.pricing_model IS NULL OR ba.license_structure IS NULL)
    """)

    # ── Step 3: Drop old 2-column unique constraint ──────────────────────────
    op.drop_constraint(
        "uq_benchmark_aggregate_product_period",
        "benchmark_aggregates",
        type_="unique",
    )

    # ── Step 4: Create new 4-column constraint (NULLS NOT DISTINCT, PG 15+) ──
    # NULL in pricing_model or license_structure represents the "all-models"
    # aggregate. NULLS NOT DISTINCT treats two NULLs as equal, so only one
    # all-models row can exist per (product_id, time_period).
    op.execute("""
        ALTER TABLE benchmark_aggregates
        ADD CONSTRAINT uq_benchmark_aggregate_product_period
        UNIQUE NULLS NOT DISTINCT (product_id, time_period, pricing_model, license_structure)
    """)


def downgrade() -> None:
    op.drop_constraint(
        "uq_benchmark_aggregate_product_period",
        "benchmark_aggregates",
        type_="unique",
    )
    op.execute("""
        ALTER TABLE benchmark_aggregates
        ADD CONSTRAINT uq_benchmark_aggregate_product_period
        UNIQUE (product_id, time_period)
    """)
    # Backfilled pricing_model / license_structure data is intentionally retained
    # on downgrade — the columns remain; only the constraint scope changes.
