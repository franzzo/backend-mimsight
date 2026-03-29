"""Add instantiated_playbooks and instantiated_playbook_steps tables.

Persists playbook instances applied to contracts with per-step completion
tracking, outcome recording, and timestamps for audit purposes.

Revision ID: p47a1b2c3d4e5
Revises: p46a1b2c3d4e5
Create Date: 2026-03-29
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "p47a1b2c3d4e5"
down_revision = "p46a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── Create enum types (idempotent raw SQL — matches project convention) ──
    op.execute("""
        DO $$ BEGIN
            CREATE TYPE playbookinstancestatus AS ENUM ('NOT_STARTED', 'IN_PROGRESS', 'COMPLETED');
        EXCEPTION WHEN duplicate_object THEN NULL;
        END $$;
    """)
    op.execute("""
        DO $$ BEGIN
            CREATE TYPE stepoutcomerating AS ENUM ('ACHIEVED', 'PARTIALLY_ACHIEVED', 'NOT_ACHIEVED', 'DEFERRED');
        EXCEPTION WHEN duplicate_object THEN NULL;
        END $$;
    """)

    # ── instantiated_playbooks ───────────────────────────────────────────────
    op.create_table(
        "instantiated_playbooks",
        sa.Column("instantiated_playbook_id", UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.tenant_id"), nullable=False, index=True),
        sa.Column("playbook_id", UUID(as_uuid=True), sa.ForeignKey("negotiation_playbooks.playbook_id"), nullable=False, index=True),
        sa.Column("contract_id", UUID(as_uuid=True), sa.ForeignKey("contracts.contract_id"), nullable=False, index=True),
        sa.Column("playbook_name", sa.String(255), nullable=False),
        sa.Column("scenario_type", sa.Text, nullable=False),
        sa.Column("contract_reference", sa.String(255), nullable=True),
        sa.Column("contract_end_date", sa.Date, nullable=True),
        sa.Column("status", sa.Text, nullable=False, server_default="NOT_STARTED"),
        sa.Column("created_by", UUID(as_uuid=True), sa.ForeignKey("user_accounts.user_id"), nullable=True),
        sa.Column("updated_by", UUID(as_uuid=True), sa.ForeignKey("user_accounts.user_id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )
    # Cast columns to their proper enum types after table creation
    op.execute("ALTER TABLE instantiated_playbooks ALTER COLUMN scenario_type TYPE playbookscenariotype USING scenario_type::playbookscenariotype")
    op.execute("ALTER TABLE instantiated_playbooks ALTER COLUMN status DROP DEFAULT")
    op.execute("ALTER TABLE instantiated_playbooks ALTER COLUMN status TYPE playbookinstancestatus USING status::playbookinstancestatus")
    op.execute("ALTER TABLE instantiated_playbooks ALTER COLUMN status SET DEFAULT 'NOT_STARTED'::playbookinstancestatus")

    # ── instantiated_playbook_steps ──────────────────────────────────────────
    op.create_table(
        "instantiated_playbook_steps",
        sa.Column("step_id", UUID(as_uuid=True), primary_key=True),
        sa.Column("instantiated_playbook_id", UUID(as_uuid=True), sa.ForeignKey("instantiated_playbooks.instantiated_playbook_id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.tenant_id"), nullable=False, index=True),
        sa.Column("step_order", sa.Integer, nullable=False),
        sa.Column("milestone_offset_days", sa.Integer, nullable=False),
        sa.Column("action_date", sa.Date, nullable=True),
        sa.Column("action", sa.Text, nullable=False),
        sa.Column("responsible_role", sa.String(100), nullable=False),
        sa.Column("deliverable", sa.String(500), nullable=True),
        sa.Column("notes", sa.Text, nullable=True),
        sa.Column("is_completed", sa.Boolean, nullable=False, server_default=sa.text("false")),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_by", UUID(as_uuid=True), sa.ForeignKey("user_accounts.user_id"), nullable=True),
        sa.Column("outcome", sa.Text, nullable=True),
        sa.Column("outcome_rating", sa.Text, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    # Cast column to proper enum type after table creation
    op.execute("ALTER TABLE instantiated_playbook_steps ALTER COLUMN outcome_rating TYPE stepoutcomerating USING outcome_rating::stepoutcomerating")

    # ── RLS for both tables ──────────────────────────────────────────────────
    for table in ["instantiated_playbooks", "instantiated_playbook_steps"]:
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
    for table in ["instantiated_playbook_steps", "instantiated_playbooks"]:
        op.execute(f"DROP POLICY IF EXISTS superuser_bypass_policy ON {table};")
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_policy ON {table};")
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY;")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY;")

    op.drop_table("instantiated_playbook_steps")
    op.drop_table("instantiated_playbooks")

    op.execute("DROP TYPE IF EXISTS stepoutcomerating")
    op.execute("DROP TYPE IF EXISTS playbookinstancestatus")
