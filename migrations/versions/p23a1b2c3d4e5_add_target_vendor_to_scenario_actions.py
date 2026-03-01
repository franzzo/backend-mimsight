"""Add target_vendor_id and target_subscription_id to scenario_actions.

Session 02 — CONSOLIDATE_VENDOR target vendor gap.

A CONSOLIDATE_VENDOR action records which subscription to cancel (source)
but had no structured way to capture which vendor absorbs it (destination).
This migration adds two nullable FK columns to close that gap.

- target_vendor_id: the vendor the tenant is consolidating ONTO
- target_subscription_id: (optional) the specific existing subscription
  on the target vendor that will expand to absorb the cancelled one

Both columns are nullable so all existing rows remain valid without
a data migration.

RLS NOTE: scenario_actions already has RLS enabled (p12a1b2c3d4e5).
Adding columns to an existing table does not require new policies.
"""

from __future__ import annotations

from typing import Union

import sqlalchemy as sa
from alembic import op

revision: str = "p23a1b2c3d4e5"
down_revision: Union[str, None] = "p22a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "scenario_actions",
        sa.Column(
            "target_vendor_id",
            sa.Uuid(),
            sa.ForeignKey("vendors.vendor_id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "scenario_actions",
        sa.Column(
            "target_subscription_id",
            sa.Uuid(),
            sa.ForeignKey("subscriptions.subscription_id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index(
        "ix_scenario_actions_target_vendor_id",
        "scenario_actions",
        ["target_vendor_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_scenario_actions_target_vendor_id", table_name="scenario_actions")
    op.drop_column("scenario_actions", "target_subscription_id")
    op.drop_column("scenario_actions", "target_vendor_id")
