"""Phase 3 fix: Add soft-delete support and fix description nullability

- Add deleted_at column to contract_escalation_terms, contract_clauses,
  subscription_cost_components (CLAUDE.md: never hard delete)
- Make subscription_cost_components.description NOT NULL per plan spec

Revision ID: p3fix01
Revises: p3a1b2c3d4e5
Create Date: 2026-02-16 14:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic
revision: str = 'p3fix01'
down_revision: Union[str, None] = 'p3a1b2c3d4e5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ── Add deleted_at to all three Phase 3 tables ────────────────────────
    # Use IF NOT EXISTS — p3a1b2c3d4e5 already creates these tables with the
    # column included, so this is a no-op on fresh deployments.
    for table in (
        "contract_escalation_terms",
        "contract_clauses",
        "subscription_cost_components",
    ):
        op.execute(
            f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS"
            " deleted_at TIMESTAMP WITH TIME ZONE"
        )

    # ── Make description NOT NULL on subscription_cost_components ─────────
    # First, backfill any existing NULL values with a sensible default
    op.execute(
        "UPDATE subscription_cost_components "
        "SET description = component_type::text "
        "WHERE description IS NULL"
    )
    op.alter_column(
        "subscription_cost_components",
        "description",
        existing_type=sa.String(500),
        nullable=False,
    )


def downgrade() -> None:
    # ── Revert description back to nullable ──────────────────────────────
    op.alter_column(
        "subscription_cost_components",
        "description",
        existing_type=sa.String(500),
        nullable=True,
    )

    # ── Drop deleted_at from all three Phase 3 tables ────────────────────
    for table in (
        "subscription_cost_components",
        "contract_clauses",
        "contract_escalation_terms",
    ):
        op.execute(f"ALTER TABLE {table} DROP COLUMN IF EXISTS deleted_at")
