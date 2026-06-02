"""Add entity snapshot fields (entity_name, entity_estimated_savings, deadline, urgency)
to approval_requests to surface scenario context on every approval card.
Fixes GAP-BR-1 (deadline), GAP-BR-2 (scenario-context fields), GAP-CL-1 (Yr1 net basis).

Revision ID: p139a1b2c3d4e5
Revises: p138a1b2c3d4e5
Create Date: 2026-06-02
"""
from alembic import op
import sqlalchemy as sa

revision = "p139a1b2c3d4e5"
down_revision = "p138a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "approval_requests",
        sa.Column("entity_name", sa.String(255), nullable=True),
    )
    op.add_column(
        "approval_requests",
        sa.Column("entity_estimated_savings", sa.Numeric(15, 2), nullable=True),
    )
    op.add_column(
        "approval_requests",
        sa.Column("entity_switching_cost", sa.Numeric(15, 2), nullable=True),
    )
    op.add_column(
        "approval_requests",
        sa.Column("deadline", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "approval_requests",
        sa.Column("urgency", sa.String(30), nullable=True),
    )
    # Add WITHDRAWN to approvalstatus enum if not already present (it already exists in DB)
    # The enum was created with WITHDRAWN in the original migration so no change needed here.


def downgrade() -> None:
    op.drop_column("approval_requests", "urgency")
    op.drop_column("approval_requests", "deadline")
    op.drop_column("approval_requests", "entity_switching_cost")
    op.drop_column("approval_requests", "entity_estimated_savings")
    op.drop_column("approval_requests", "entity_name")
