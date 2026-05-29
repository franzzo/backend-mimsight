"""Add pricing_model + license_structure to benchmark_contributions and benchmark_aggregates.

benchmark_contributions:
  - pricing_model    VARCHAR(100) NULL FK → taxonomy_pricing_models(code)    ON DELETE SET NULL
  - license_structure VARCHAR(100) NULL FK → taxonomy_license_structures(code) ON DELETE SET NULL
  Snapshots the effective (subscription override ?? product catalog default) commercial terms
  at contribution time. Preserves historical accuracy even after subscription renegotiation.
  SET NULL (not RESTRICT) — benchmark data is archival evidence; a taxonomy code retirement
  must not block access to historical contribution rows.

benchmark_aggregates:
  - pricing_model    VARCHAR(100) NULL FK → taxonomy_pricing_models(code)    ON DELETE SET NULL
  - license_structure VARCHAR(100) NULL FK → taxonomy_license_structures(code) ON DELETE SET NULL
  Tags each aggregate with the product catalog's primary pricing structure (set during
  compute_aggregates). Enables filtering aggregates by pricing dimension without joining
  through vendor_products — corrects the get_aggregates_by_vendor_filtered proxy bug.
  SET NULL semantics match benchmark_contributions (archival, never block a query).

No unique-constraint change: benchmark_aggregates retains one aggregate per
(product_id, time_period) — the "all contributors" baseline. Contribution-level
pricing_model / license_structure fields enable future segmented aggregation without
requiring a schema change.

Revision ID: p135a1b2c3d4e5
Revises: p134a1b2c3d4e5
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p135a1b2c3d4e5"
down_revision: str | tuple | None = "p134a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    # ── benchmark_contributions ───────────────────────────────────────────────
    op.add_column(
        "benchmark_contributions",
        sa.Column(
            "pricing_model",
            sa.String(100),
            sa.ForeignKey("taxonomy_pricing_models.code", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "benchmark_contributions",
        sa.Column(
            "license_structure",
            sa.String(100),
            sa.ForeignKey("taxonomy_license_structures.code", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index(
        "ix_benchmark_contributions_pricing_model",
        "benchmark_contributions",
        ["pricing_model"],
    )
    op.create_index(
        "ix_benchmark_contributions_license_structure",
        "benchmark_contributions",
        ["license_structure"],
    )

    # ── benchmark_aggregates ─────────────────────────────────────────────────
    op.add_column(
        "benchmark_aggregates",
        sa.Column(
            "pricing_model",
            sa.String(100),
            sa.ForeignKey("taxonomy_pricing_models.code", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "benchmark_aggregates",
        sa.Column(
            "license_structure",
            sa.String(100),
            sa.ForeignKey("taxonomy_license_structures.code", ondelete="SET NULL"),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("benchmark_aggregates", "license_structure")
    op.drop_column("benchmark_aggregates", "pricing_model")

    op.drop_index(
        "ix_benchmark_contributions_license_structure",
        table_name="benchmark_contributions",
    )
    op.drop_index(
        "ix_benchmark_contributions_pricing_model",
        table_name="benchmark_contributions",
    )
    op.drop_column("benchmark_contributions", "license_structure")
    op.drop_column("benchmark_contributions", "pricing_model")
