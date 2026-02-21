"""Add deleted_at to five models that were missing SoftDeleteMixin.

Background:
  Five models performed hard deletes via session.delete() because they lacked
  SoftDeleteMixin and therefore had no deleted_at column. This violated the
  CLAUDE.md rule: "Never hard delete — use deleted_at timestamp".

  Affected tables:
    scenario_actions         — ScenarioAction (TenantScopedMixin, RLS already applied by p12)
    product_capabilities     — ProductCapability (TimestampMixin only, not tenant-scoped)
    subscription_dependencies — SubscriptionDependency (TenantScopedMixin, RLS already applied by p12)
    renewal_milestones       — RenewalMilestone (TenantScopedMixin, RLS already applied by p2/p7)
    approval_chains          — ApprovalChain (TenantScopedMixin, RLS already applied by p12)

  No new RLS policies are needed: all four TenantScopedMixin tables already
  have tenant_isolation_policy and superuser_bypass_policy from earlier migrations.
  product_capabilities is not tenant-scoped so RLS does not apply.

Revision ID: p13a1b2c3d4e5
Revises: p12a1b2c3d4e5
Create Date: 2026-02-21
"""

from typing import Union

import sqlalchemy as sa
from alembic import op

revision: str = "p13a1b2c3d4e5"
down_revision: Union[str, tuple, None] = "p12a1b2c3d4e5"
branch_labels = None
depends_on = None

TABLES = [
    "scenario_actions",
    "product_capabilities",
    "subscription_dependencies",
    "renewal_milestones",
    "approval_chains",
]


def upgrade() -> None:
    for table in TABLES:
        op.add_column(
            table,
            sa.Column(
                "deleted_at",
                sa.DateTime(timezone=True),
                nullable=True,
                server_default=None,
            ),
        )


def downgrade() -> None:
    for table in TABLES:
        op.drop_column(table, "deleted_at")
