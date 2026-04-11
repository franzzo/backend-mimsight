"""Add office_location columns to user_accounts and subscription_user_assignments

Revision ID: p61a1b2c3d4e5
Revises: p60a1b2c3d4e5
Create Date: 2026-04-11 00:00:00.000000

Changes:
1. Add office_location (VARCHAR 255, nullable) to user_accounts.
   Captures the tenant user's primary office location as a profile-level attribute,
   alongside existing job_title.

2. Add user_office_location (VARCHAR 255, nullable) to subscription_user_assignments.
   Captures the office location of the assigned user in the context of a subscription,
   alongside existing user_department.

Both columns are nullable with no server_default — existing rows get NULL which is
the correct semantic (unknown location). No RLS changes needed — both tables already
have row-level security configured.

Note: Both columns were pre-applied directly via ALTER TABLE during local dev.
This migration uses IF NOT EXISTS guards to be a safe no-op on that environment
while applying cleanly on Railway and any fresh environments.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "p61a1b2c3d4e5"
down_revision: Union[str, Sequence[str], None] = "p60a1b2c3d4e5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()

    # user_accounts.office_location
    exists = conn.execute(sa.text(
        "SELECT 1 FROM information_schema.columns "
        "WHERE table_name = 'user_accounts' AND column_name = 'office_location'"
    )).fetchone()
    if not exists:
        op.add_column(
            "user_accounts",
            sa.Column("office_location", sa.String(255), nullable=True),
        )

    # subscription_user_assignments.user_office_location
    exists = conn.execute(sa.text(
        "SELECT 1 FROM information_schema.columns "
        "WHERE table_name = 'subscription_user_assignments' "
        "AND column_name = 'user_office_location'"
    )).fetchone()
    if not exists:
        op.add_column(
            "subscription_user_assignments",
            sa.Column("user_office_location", sa.String(255), nullable=True),
        )


def downgrade() -> None:
    op.drop_column("subscription_user_assignments", "user_office_location")
    op.drop_column("user_accounts", "office_location")
