"""Add attestation_campaign_recipients tracking table.

Creates the attestation_campaign_recipients table which tracks exactly who was
invited to each attestation campaign, whether they were emailed, and whether
they responded. Enables "who hasn't responded yet?" queries.

RLS applied in the same migration (TenantScopedMixin contract).

Revision ID: p35a1b2c3d4e5
Revises: p34a1b2c3d4e5
Create Date: 2026-03-11
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p35a1b2c3d4e5"
down_revision: str | tuple | None = "p34a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    op.create_table(
        "attestation_campaign_recipients",
        sa.Column("recipient_id", sa.Uuid(), primary_key=True),
        sa.Column("campaign_id", sa.Uuid(), sa.ForeignKey("attestation_campaigns.campaign_id"), nullable=False),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("user_accounts.user_id"), nullable=False),
        sa.Column("assignment_id", sa.Uuid(), sa.ForeignKey("subscription_user_assignments.assignment_id"), nullable=False),
        sa.Column("subscription_id", sa.Uuid(), sa.ForeignKey("subscriptions.subscription_id"), nullable=False),
        sa.Column("email_sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("responded_at", sa.DateTime(timezone=True), nullable=True),
        # TenantScopedMixin
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.tenant_id"), nullable=False),
        # TimestampMixin
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        # SoftDeleteMixin
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )

    op.create_index(
        "ix_attestation_campaign_recipients_campaign_id",
        "attestation_campaign_recipients",
        ["campaign_id"],
    )
    op.create_index(
        "ix_attestation_campaign_recipients_tenant_id",
        "attestation_campaign_recipients",
        ["tenant_id"],
    )

    # RLS — mandatory for every TenantScopedMixin table (backend/CLAUDE.md)
    for table in ["attestation_campaign_recipients"]:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY;")
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_policy ON {table};")
        op.execute(f"DROP POLICY IF EXISTS superuser_bypass_policy ON {table};")
        op.execute(f"""
            CREATE POLICY tenant_isolation_policy ON {table}
                USING (tenant_id = current_setting('app.current_tenant_id', true)::uuid)
                WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true)::uuid);
        """)
        op.execute(f"""
            CREATE POLICY superuser_bypass_policy ON {table}
                FOR ALL TO mktintel USING (true) WITH CHECK (true);
        """)


def downgrade() -> None:
    for table in ["attestation_campaign_recipients"]:
        op.execute(f"DROP POLICY IF EXISTS superuser_bypass_policy ON {table};")
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_policy ON {table};")
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY;")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY;")

    op.drop_index("ix_attestation_campaign_recipients_tenant_id", table_name="attestation_campaign_recipients")
    op.drop_index("ix_attestation_campaign_recipients_campaign_id", table_name="attestation_campaign_recipients")
    op.drop_table("attestation_campaign_recipients")
