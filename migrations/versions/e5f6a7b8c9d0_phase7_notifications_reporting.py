"""phase7_notifications_reporting — notifications table, report_exports table, RLS policies

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
Create Date: 2026-02-10 10:00:00.000000

Phase 7: Dashboard, Reporting & Notifications
- notifications table with dedup unique constraint and RLS
- report_exports table with RLS
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

# revision identifiers, used by Alembic
revision: str = "e5f6a7b8c9d0"
down_revision: Union[str, None] = "d4e5f6a7b8c9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # --- notifications table ---
    op.create_table(
        "notifications",
        sa.Column("notification_id", sa.Uuid(), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.Uuid(),
            sa.ForeignKey("tenants.tenant_id"),
            nullable=False,
            index=True,
        ),
        sa.Column("notification_type", sa.String(60), nullable=False),
        sa.Column("priority", sa.String(10), nullable=False),
        sa.Column("entity_type", sa.String(60), nullable=False),
        sa.Column("entity_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column(
            "assigned_to",
            sa.Uuid(),
            sa.ForeignKey("user_accounts.user_id"),
            nullable=True,
            index=True,
        ),
        sa.Column(
            "status",
            sa.String(20),
            nullable=False,
            server_default="UNREAD",
        ),
        sa.Column(
            "channel",
            sa.String(10),
            nullable=False,
            server_default="IN_APP",
        ),
        sa.Column(
            "digest_schedule",
            sa.String(20),
            nullable=False,
            server_default="NONE",
        ),
        sa.Column("dedup_key", sa.String(255), nullable=True),
        sa.Column("snoozed_until", sa.Date(), nullable=True),
        sa.Column(
            "is_escalated",
            sa.Boolean(),
            nullable=False,
            server_default="false",
        ),
        sa.Column("escalated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "escalated_to",
            sa.Uuid(),
            sa.ForeignKey("user_accounts.user_id"),
            nullable=True,
        ),
        sa.Column("email_sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "acknowledged_by",
            sa.Uuid(),
            sa.ForeignKey("user_accounts.user_id"),
            nullable=True,
        ),
    )
    # BUG-3 fix: partial unique indexes that exclude DISMISSED rows, so a
    # dismissed notification no longer permanently blocks re-creation.
    # NEW-C fix: separate partial index for NULL dedup_key rows.
    op.create_index(
        "uq_notification_dedup_active",
        "notifications",
        ["tenant_id", "notification_type", "entity_id", "dedup_key"],
        unique=True,
        postgresql_where=sa.text("status != 'DISMISSED' AND dedup_key IS NOT NULL"),
    )
    op.create_index(
        "uq_notification_dedup_null_key",
        "notifications",
        ["tenant_id", "notification_type", "entity_id"],
        unique=True,
        postgresql_where=sa.text("status != 'DISMISSED' AND dedup_key IS NULL"),
    )
    op.create_index(
        "ix_notifications_status", "notifications", ["status"]
    )
    op.create_index(
        "ix_notifications_created_at", "notifications", ["created_at"]
    )
    op.create_index(
        "ix_notifications_entity",
        "notifications",
        ["entity_type", "entity_id"],
    )

    # --- report_exports table ---
    op.create_table(
        "report_exports",
        sa.Column("export_id", sa.Uuid(), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.Uuid(),
            sa.ForeignKey("tenants.tenant_id"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "requested_by",
            sa.Uuid(),
            sa.ForeignKey("user_accounts.user_id"),
            nullable=False,
        ),
        sa.Column("report_type", sa.String(30), nullable=False),
        sa.Column("report_format", sa.String(10), nullable=False),
        sa.Column(
            "status",
            sa.String(20),
            nullable=False,
            server_default="PENDING",
        ),
        sa.Column("file_path", sa.String(500), nullable=True),
        sa.Column("download_url", sa.String(1000), nullable=True),
        sa.Column("file_size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("parameters", JSONB, nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_report_exports_status", "report_exports", ["status"]
    )

    # --- RLS policies (canonical pattern) ---
    # DROP IF EXISTS first so this migration is idempotent on re-runs or fresh
    # deploys where a prior session may have partially applied policies.
    for table in ["notifications", "report_exports"]:
        op.execute(f"DROP POLICY IF EXISTS {table}_tenant_isolation ON {table};")
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_policy ON {table};")
        op.execute(f"DROP POLICY IF EXISTS superuser_bypass_policy ON {table};")
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY;")
        op.execute(f"""
            CREATE POLICY tenant_isolation_policy ON {table}
                USING (tenant_id = current_setting('app.current_tenant_id', true)::uuid)
                WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true)::uuid);
        """)
        op.execute(f"""
            CREATE POLICY superuser_bypass_policy ON {table}
                FOR ALL TO mktintel
                USING (true) WITH CHECK (true);
        """)


def downgrade() -> None:
    for table in ["report_exports", "notifications"]:
        op.execute(f"DROP POLICY IF EXISTS superuser_bypass_policy ON {table};")
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_policy ON {table};")
        op.execute(f"DROP POLICY IF EXISTS {table}_tenant_isolation ON {table};")
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY;")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY;")

    op.drop_index("uq_notification_dedup_active", table_name="notifications")
    op.drop_index("uq_notification_dedup_null_key", table_name="notifications")
    op.drop_table("report_exports")
    op.drop_table("notifications")
