"""Add pricing_model and license_structure FK columns to negotiation_events and negotiation_outcomes.

negotiation_events gains:
  - pricing_model_code  VARCHAR(100) NULL → taxonomy_pricing_models(code) ON DELETE SET NULL
  - license_structure_code VARCHAR(100) NULL → taxonomy_license_structures(code) ON DELETE SET NULL

negotiation_outcomes gains:
  - pricing_model_at_start   VARCHAR(100) NULL → taxonomy_pricing_models(code) ON DELETE SET NULL
  - pricing_model_agreed     VARCHAR(100) NULL → taxonomy_pricing_models(code) ON DELETE SET NULL
  - license_structure_at_start VARCHAR(100) NULL → taxonomy_license_structures(code) ON DELETE SET NULL
  - license_structure_agreed   VARCHAR(100) NULL → taxonomy_license_structures(code) ON DELETE SET NULL

FK delete rule is SET NULL on all 6 columns — these are historical negotiation records;
nullifying a taxonomy reference when a code is deactivated is correct behaviour,
consistent with subscription_cost_histories.

Both tables already have RLS enabled — no new RLS policies are added.

Revision ID: p128a1b2c3d4e5
Revises: p127a1b2c3d4e5
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p128a1b2c3d4e5"
down_revision: str | tuple | None = "p127a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    # ── negotiation_events ────────────────────────────────────────────────────
    op.add_column(
        "negotiation_events",
        sa.Column("pricing_model_code", sa.String(100), nullable=True),
    )
    op.add_column(
        "negotiation_events",
        sa.Column("license_structure_code", sa.String(100), nullable=True),
    )
    op.create_foreign_key(
        "fk_neg_events_pricing_model_code",
        "negotiation_events",
        "taxonomy_pricing_models",
        ["pricing_model_code"],
        ["code"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_neg_events_license_structure_code",
        "negotiation_events",
        "taxonomy_license_structures",
        ["license_structure_code"],
        ["code"],
        ondelete="SET NULL",
    )

    # ── negotiation_outcomes ──────────────────────────────────────────────────
    op.add_column(
        "negotiation_outcomes",
        sa.Column("pricing_model_at_start", sa.String(100), nullable=True),
    )
    op.add_column(
        "negotiation_outcomes",
        sa.Column("pricing_model_agreed", sa.String(100), nullable=True),
    )
    op.add_column(
        "negotiation_outcomes",
        sa.Column("license_structure_at_start", sa.String(100), nullable=True),
    )
    op.add_column(
        "negotiation_outcomes",
        sa.Column("license_structure_agreed", sa.String(100), nullable=True),
    )
    op.create_foreign_key(
        "fk_neg_outcomes_pricing_model_at_start",
        "negotiation_outcomes",
        "taxonomy_pricing_models",
        ["pricing_model_at_start"],
        ["code"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_neg_outcomes_pricing_model_agreed",
        "negotiation_outcomes",
        "taxonomy_pricing_models",
        ["pricing_model_agreed"],
        ["code"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_neg_outcomes_license_structure_at_start",
        "negotiation_outcomes",
        "taxonomy_license_structures",
        ["license_structure_at_start"],
        ["code"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_neg_outcomes_license_structure_agreed",
        "negotiation_outcomes",
        "taxonomy_license_structures",
        ["license_structure_agreed"],
        ["code"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    # ── negotiation_outcomes ──────────────────────────────────────────────────
    op.drop_constraint("fk_neg_outcomes_license_structure_agreed", "negotiation_outcomes", type_="foreignkey")
    op.drop_constraint("fk_neg_outcomes_license_structure_at_start", "negotiation_outcomes", type_="foreignkey")
    op.drop_constraint("fk_neg_outcomes_pricing_model_agreed", "negotiation_outcomes", type_="foreignkey")
    op.drop_constraint("fk_neg_outcomes_pricing_model_at_start", "negotiation_outcomes", type_="foreignkey")
    op.drop_column("negotiation_outcomes", "license_structure_agreed")
    op.drop_column("negotiation_outcomes", "license_structure_at_start")
    op.drop_column("negotiation_outcomes", "pricing_model_agreed")
    op.drop_column("negotiation_outcomes", "pricing_model_at_start")

    # ── negotiation_events ────────────────────────────────────────────────────
    op.drop_constraint("fk_neg_events_license_structure_code", "negotiation_events", type_="foreignkey")
    op.drop_constraint("fk_neg_events_pricing_model_code", "negotiation_events", type_="foreignkey")
    op.drop_column("negotiation_events", "license_structure_code")
    op.drop_column("negotiation_events", "pricing_model_code")
