"""Phase 11 — actionable insights / key insight engine output.

Revision ID: p68a1b2c3d4e5
Revises: p67a1b2c3d4e5
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY, JSONB

revision = "p68a1b2c3d4e5"
down_revision = "p67a1b2c3d4e5"

def upgrade() -> None:
    op.create_table(
        "actionable_insights",
        sa.Column("insight_id", sa.Uuid, primary_key=True),
        sa.Column("tenant_id", sa.Uuid, nullable=False, index=True),
        sa.Column("rule_code", sa.String(100), nullable=False),  # e.g. 'OVERLAP_HIGH_SAME_SEGMENT'
        sa.Column("insight_type", sa.String(50), nullable=False),
        sa.Column("severity", sa.String(20), nullable=False),
        sa.Column("vendor_ids", ARRAY(sa.Uuid), nullable=False, server_default="{}"),
        sa.Column("subscription_ids", ARRAY(sa.Uuid), nullable=False, server_default="{}"),
        sa.Column("message", sa.Text, nullable=False),
        sa.Column("suggested_action", sa.Text, nullable=True),
        sa.Column("metric_json", JSONB, nullable=False),  # structured numeric evidence
        sa.Column("confidence_score", sa.Numeric(5, 2), nullable=False),  # 0-100
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("acknowledged_by", sa.Uuid, sa.ForeignKey("user_accounts.user_id"), nullable=True),
        sa.Column("dismissed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("dismissed_by", sa.Uuid, sa.ForeignKey("user_accounts.user_id"), nullable=True),
        sa.Column("dismissed_reason", sa.Text, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "severity IN ('HIGH', 'MEDIUM', 'LOW')",
            name="ck_ai_severity",
        ),
        sa.CheckConstraint(
            "insight_type IN ('MARKET_PRICING','OVERLAP_ALERT','HIGH_RISK_RENEWAL',"
            "'EMBEDDEDNESS_ALERT','CONCENTRATION_RISK','GOVERNANCE_GAP','USAGE_WASTE')",
            name="ck_ai_insight_type",
        ),
    )
    op.create_index("ix_ai_tenant_rule", "actionable_insights", ["tenant_id", "rule_code"])
    op.create_index("ix_ai_tenant_active", "actionable_insights", ["tenant_id", "generated_at"],
                    postgresql_where=sa.text("dismissed_at IS NULL AND deleted_at IS NULL"))

    # RLS
    op.execute("ALTER TABLE actionable_insights ENABLE ROW LEVEL SECURITY;")
    op.execute("ALTER TABLE actionable_insights FORCE ROW LEVEL SECURITY;")
    op.execute("DROP POLICY IF EXISTS tenant_isolation_policy ON actionable_insights;")
    op.execute("DROP POLICY IF EXISTS superuser_bypass_policy ON actionable_insights;")
    op.execute("""
        CREATE POLICY tenant_isolation_policy ON actionable_insights
            USING (tenant_id = current_setting('app.current_tenant_id', true)::uuid)
            WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true)::uuid);
    """)
    op.execute("""
        CREATE POLICY superuser_bypass_policy ON actionable_insights
            FOR ALL TO mktintel USING (true) WITH CHECK (true);
    """)

def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS superuser_bypass_policy ON actionable_insights;")
    op.execute("DROP POLICY IF EXISTS tenant_isolation_policy ON actionable_insights;")
    op.execute("ALTER TABLE actionable_insights NO FORCE ROW LEVEL SECURITY;")
    op.execute("ALTER TABLE actionable_insights DISABLE ROW LEVEL SECURITY;")
    op.drop_table("actionable_insights")
