"""Replace subscription_user_assignments unique constraint with a partial index.

Same defect as p177a1b2c3d4e5: UNIQUE(tenant_id, subscription_id, user_identifier) with
no WHERE clause counts soft-deleted rows, so unassigning a user then reassigning that
same user to the same subscription hits a UniqueViolation on INSERT. Scope uniqueness
to active rows.

Schema-only change. Does not touch existing row data.

Revision ID: p181a1b2c3d4e5
Revises: p180a1b2c3d4e5
Create Date: 2026-07-16
"""

import sqlalchemy as sa
from alembic import op

revision = "p181a1b2c3d4e5"
down_revision = "p180a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint(
        "uq_subscription_user_assignment",
        "subscription_user_assignments",
        type_="unique",
    )
    op.create_index(
        "uq_subscription_user_assignment",
        "subscription_user_assignments",
        ["tenant_id", "subscription_id", "user_identifier"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_subscription_user_assignment",
        table_name="subscription_user_assignments",
    )
    op.create_unique_constraint(
        "uq_subscription_user_assignment",
        "subscription_user_assignments",
        ["tenant_id", "subscription_id", "user_identifier"],
    )
