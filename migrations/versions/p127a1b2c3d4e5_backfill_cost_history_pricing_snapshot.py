"""Backfill pricing_model / license_structure on pre-p125 cost history rows.

p125 added pricing_model and license_structure columns to subscription_cost_histories
but did not populate existing rows. Those rows have NULL in both columns, making
audit reconstruction of "what pricing model were we on when we paid $X" impossible
for any cost change that occurred before the columns existed.

This migration performs a one-time UPDATE that copies each subscription's current
pricing_model and license_structure into its orphaned cost history rows. This is
accurate because all existing subscriptions still carry the same values they had
when the cost history entries were originally created — no tenant-negotiated
renegotiations have occurred yet (all 9 subscriptions remain SAME_AS_PRODUCT per
the p122 verification query).

The UPDATE is scoped to rows where BOTH columns are NULL (i.e. definitely pre-p125)
to avoid overwriting any rows that were already correctly populated.

Revision ID: p127a1b2c3d4e5
Revises: p126a1b2c3d4e5
"""

from __future__ import annotations

from alembic import op

revision: str = "p127a1b2c3d4e5"
down_revision: str | tuple | None = "p126a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    op.execute("""
        UPDATE subscription_cost_histories sch
        SET
            pricing_model    = s.pricing_model,
            license_structure = s.license_structure
        FROM subscriptions s
        WHERE sch.subscription_id = s.subscription_id
          AND sch.pricing_model    IS NULL
          AND sch.license_structure IS NULL
          AND s.pricing_model      IS NOT NULL
    """)


def downgrade() -> None:
    # The backfill is a best-effort data correction. Reversing it would mean
    # setting the columns back to NULL, which is worse than leaving the data in
    # place. No-op downgrade is intentional.
    pass
