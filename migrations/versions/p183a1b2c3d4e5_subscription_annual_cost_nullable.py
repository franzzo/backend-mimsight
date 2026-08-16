"""Make subscriptions.annual_cost nullable — itemized subscription fees are optional.

Root cause
──────────
The business rule for contract negotiation only requires a contract's own
Total Annual Value (contracts.annual_contract_value) to be known — breaking
that total down into per-subscription fees is a separate, optional exercise
that may never happen (e.g. a contract negotiated as a single bundled total
with per-product pricing never itemized). subscriptions.annual_cost was
NOT NULL everywhere (DB column, ORM model, create/update request schemas),
making it impossible to record a subscription that exists — product, dates,
seats — without a known individual fee.

This migration only relaxes the NOT NULL constraint. No data is modified;
no existing row has a NULL annual_cost before this migration runs.

Revision ID: p183a1b2c3d4e5
Revises: p182a1b2c3d4e5
"""

import sqlalchemy as sa
from alembic import op

revision = "p183a1b2c3d4e5"
down_revision = "p182a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column(
        "subscriptions",
        "annual_cost",
        existing_type=sa.Numeric(15, 2),
        nullable=True,
    )


def downgrade() -> None:
    op.alter_column(
        "subscriptions",
        "annual_cost",
        existing_type=sa.Numeric(15, 2),
        nullable=False,
    )
