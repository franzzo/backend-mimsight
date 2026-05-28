"""Add pricing_model + license_structure snapshot columns to spend_forecasts;
add pricing_model + license_structure scoping dimensions to budget_allocations.

spend_forecasts:
  - pricing_model   VARCHAR(100) NULL FK → taxonomy_pricing_models(code) ON DELETE SET NULL
  - license_structure VARCHAR(100) NULL FK → taxonomy_license_structures(code) ON DELETE SET NULL
  These snapshot the effective (subscription override ?? product default) values at forecast-
  compute time so historical records stay meaningful after renegotiation.

budget_allocations:
  - pricing_model   VARCHAR(100) NULL FK → taxonomy_pricing_models(code) ON DELETE RESTRICT
  - license_structure VARCHAR(100) NULL FK → taxonomy_license_structures(code) ON DELETE RESTRICT
  Allow finance teams to allocate budget by pricing model / license structure class in addition
  to (or instead of) the existing BU-level total budget.

  Unique-index strategy (4-case partial indexes replacing the original 2):
    base cases   (PM IS NULL AND LS IS NULL): same columns as before, WHERE tightened
    segmented    (PM IS NOT NULL AND LS IS NOT NULL): new indexes including PM + LS columns

Revision ID: p134a1b2c3d4e5
Revises: p133a1b2c3d4e5
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p134a1b2c3d4e5"
down_revision: str | tuple | None = "p133a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    # ── spend_forecasts ───────────────────────────────────────────────────────
    op.add_column(
        "spend_forecasts",
        sa.Column(
            "pricing_model",
            sa.String(100),
            sa.ForeignKey("taxonomy_pricing_models.code", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "spend_forecasts",
        sa.Column(
            "license_structure",
            sa.String(100),
            sa.ForeignKey("taxonomy_license_structures.code", ondelete="SET NULL"),
            nullable=True,
        ),
    )

    # ── budget_allocations: new columns ───────────────────────────────────────
    op.add_column(
        "budget_allocations",
        sa.Column(
            "pricing_model",
            sa.String(100),
            sa.ForeignKey("taxonomy_pricing_models.code", ondelete="RESTRICT"),
            nullable=True,
        ),
    )
    op.add_column(
        "budget_allocations",
        sa.Column(
            "license_structure",
            sa.String(100),
            sa.ForeignKey("taxonomy_license_structures.code", ondelete="RESTRICT"),
            nullable=True,
        ),
    )

    # ── budget_allocations: replace uniqueness indexes ────────────────────────
    # Drop original 2-case indexes (uq_budget_alloc_company_wide, uq_budget_alloc_bu)
    op.drop_index("uq_budget_alloc_company_wide", table_name="budget_allocations")
    op.drop_index("uq_budget_alloc_bu", table_name="budget_allocations")

    # Base case: no PM/LS scoping — same uniqueness as before, WHERE tightened
    op.execute("""
        CREATE UNIQUE INDEX uq_budget_alloc_company_wide_base
        ON budget_allocations (tenant_id, fiscal_year)
        WHERE business_unit_id IS NULL
          AND pricing_model IS NULL
          AND license_structure IS NULL
          AND deleted_at IS NULL
    """)
    op.execute("""
        CREATE UNIQUE INDEX uq_budget_alloc_bu_base
        ON budget_allocations (tenant_id, fiscal_year, business_unit_id)
        WHERE business_unit_id IS NOT NULL
          AND pricing_model IS NULL
          AND license_structure IS NULL
          AND deleted_at IS NULL
    """)

    # Segmented case: both PM and LS set — scoped budget lines
    op.execute("""
        CREATE UNIQUE INDEX uq_budget_alloc_company_wide_segmented
        ON budget_allocations (tenant_id, fiscal_year, pricing_model, license_structure)
        WHERE business_unit_id IS NULL
          AND pricing_model IS NOT NULL
          AND license_structure IS NOT NULL
          AND deleted_at IS NULL
    """)
    op.execute("""
        CREATE UNIQUE INDEX uq_budget_alloc_bu_segmented
        ON budget_allocations (tenant_id, fiscal_year, business_unit_id, pricing_model, license_structure)
        WHERE business_unit_id IS NOT NULL
          AND pricing_model IS NOT NULL
          AND license_structure IS NOT NULL
          AND deleted_at IS NULL
    """)


def downgrade() -> None:
    # Restore original 2-case indexes
    op.drop_index("uq_budget_alloc_bu_segmented", table_name="budget_allocations")
    op.drop_index("uq_budget_alloc_company_wide_segmented", table_name="budget_allocations")
    op.drop_index("uq_budget_alloc_bu_base", table_name="budget_allocations")
    op.drop_index("uq_budget_alloc_company_wide_base", table_name="budget_allocations")

    op.execute("""
        CREATE UNIQUE INDEX uq_budget_alloc_company_wide
        ON budget_allocations (tenant_id, fiscal_year)
        WHERE business_unit_id IS NULL AND deleted_at IS NULL
    """)
    op.execute("""
        CREATE UNIQUE INDEX uq_budget_alloc_bu
        ON budget_allocations (tenant_id, fiscal_year, business_unit_id)
        WHERE business_unit_id IS NOT NULL AND deleted_at IS NULL
    """)

    op.drop_column("budget_allocations", "license_structure")
    op.drop_column("budget_allocations", "pricing_model")
    op.drop_column("spend_forecasts", "license_structure")
    op.drop_column("spend_forecasts", "pricing_model")
