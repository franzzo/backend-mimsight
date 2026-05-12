"""Phase 3: rename stale geography columns to market across benchmarks and tenants.

Renames the three DB columns deferred from Phases 1 and 2 because they required
a coordinated backend + frontend update:
  benchmark_contributions.per_geography_cost       → per_market_cost
  benchmark_aggregates.median_per_geography_cost   → median_per_market_cost
  tenant_configurations.overlap_geography_weight   → overlap_market_weight

All downstream Python models, schemas, services, and TypeScript types/schemas
are updated in the same changeset (Schema Change Checklist, backend/CLAUDE.md).

Revision ID: p101a1b2c3d4e5
Revises: p100a1b2c3d4e5
"""

from alembic import op

revision = "p101a1b2c3d4e5"
down_revision = "p100a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column(
        "benchmark_contributions",
        "per_geography_cost",
        new_column_name="per_market_cost",
    )
    op.alter_column(
        "benchmark_aggregates",
        "median_per_geography_cost",
        new_column_name="median_per_market_cost",
    )
    op.alter_column(
        "tenant_configurations",
        "overlap_geography_weight",
        new_column_name="overlap_market_weight",
    )


def downgrade() -> None:
    op.alter_column(
        "tenant_configurations",
        "overlap_market_weight",
        new_column_name="overlap_geography_weight",
    )
    op.alter_column(
        "benchmark_aggregates",
        "median_per_market_cost",
        new_column_name="median_per_geography_cost",
    )
    op.alter_column(
        "benchmark_contributions",
        "per_market_cost",
        new_column_name="per_geography_cost",
    )
