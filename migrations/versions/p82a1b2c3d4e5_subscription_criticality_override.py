"""Add criticality_override column to subscriptions table (Item 1e).

Nullable VARCHAR(100) FK → taxonomy_criticalities(code) ON DELETE SET NULL.
Allows per-subscription manual criticality override at the tenant level.

Revision ID: p82a1b2c3d4e5
Revises: p81a1b2c3d4e5
"""

import sqlalchemy as sa
from alembic import op

revision = "p82a1b2c3d4e5"
down_revision = "p81a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "subscriptions",
        sa.Column("criticality_override", sa.String(100), nullable=True),
    )
    op.create_foreign_key(
        "fk_subscription_criticality_override",
        "subscriptions",
        "taxonomy_criticalities",
        ["criticality_override"],
        ["code"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_subscription_criticality_override",
        "subscriptions",
        type_="foreignkey",
    )
    op.drop_column("subscriptions", "criticality_override")
