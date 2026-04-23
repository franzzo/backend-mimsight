"""Phase 11 — tenant scoring configuration + industry-vertical presets.

Revision ID: p65a1b2c3d4e5
Revises: p64a1b2c3d4e5
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "p65a1b2c3d4e5"
down_revision = "p64a1b2c3d4e5"

def upgrade() -> None:
    # Platform-scope presets
    op.create_table(
        "scoring_presets",
        sa.Column("preset_code", sa.String(50), primary_key=True),
        sa.Column("preset_label", sa.String(100), nullable=False),
        sa.Column("preset_description", sa.Text, nullable=True),
        sa.Column("w_renewal",       sa.Numeric(4, 3), nullable=False),
        sa.Column("w_concentration", sa.Numeric(4, 3), nullable=False),
        sa.Column("w_overlap",       sa.Numeric(4, 3), nullable=False),
        sa.Column("w_pricing",       sa.Numeric(4, 3), nullable=False),
        sa.Column("w_usage",         sa.Numeric(4, 3), nullable=False),
        sa.Column("w_governance",    sa.Numeric(4, 3), nullable=False),
        sa.Column("threshold_high",     sa.Numeric(4, 1), nullable=False, server_default="70.0"),
        sa.Column("threshold_moderate", sa.Numeric(4, 1), nullable=False, server_default="40.0"),
        sa.Column("criticality_cutoff", sa.Numeric(4, 1), nullable=False, server_default="50.0"),
        sa.Column("switching_cutoff",   sa.Numeric(4, 1), nullable=False, server_default="50.0"),
        sa.Column("ew_cost",          sa.Numeric(4, 3), nullable=False, server_default="0.60"),
        sa.Column("ew_seat_count",    sa.Numeric(4, 3), nullable=False, server_default="0.25"),
        sa.Column("ew_criticality",   sa.Numeric(4, 3), nullable=False, server_default="0.15"),
        sa.Column("insight_cooldown_days", sa.Integer, nullable=False, server_default="7"),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "w_renewal + w_concentration + w_overlap + w_pricing + w_usage + w_governance = 1.000",
            name="ck_scoring_presets_weights_sum",
        ),
        sa.CheckConstraint(
            "ew_cost + ew_seat_count + ew_criticality = 1.000",
            name="ck_scoring_presets_embed_weights_sum",
        ),
        sa.CheckConstraint(
            "insight_cooldown_days BETWEEN 1 AND 90",
            name="ck_scoring_presets_cooldown",
        ),
    )

    # Seed 4 presets
    op.execute("""
        INSERT INTO scoring_presets (
            preset_code, preset_label, preset_description,
            w_renewal, w_concentration, w_overlap, w_pricing, w_usage, w_governance
        ) VALUES
            ('COMMODITIES_TRADING', 'Commodities Trading', 'Default weights tuned for commodities trading firms.',
             0.25, 0.20, 0.20, 0.15, 0.10, 0.10),
            ('FINANCIAL_SERVICES',  'Financial Services',  'Higher weight on governance/compliance.',
             0.20, 0.20, 0.15, 0.15, 0.10, 0.20),
            ('INSURANCE',           'Insurance',           'Higher weight on pricing and usage.',
             0.20, 0.15, 0.20, 0.20, 0.15, 0.10),
            ('GENERIC',             'Generic',             'Balanced PDF-default weights.',
             0.25, 0.20, 0.20, 0.15, 0.10, 0.10);
    """)

    # Tenant-scope configuration
    op.create_table(
        "tenant_scoring_configs",
        sa.Column("tenant_id", sa.Uuid, sa.ForeignKey("tenants.tenant_id"), primary_key=True),
        sa.Column("preset_code", sa.String(50), sa.ForeignKey("scoring_presets.preset_code", ondelete="RESTRICT"), nullable=False),
        sa.Column("w_renewal",       sa.Numeric(4, 3), nullable=False),
        sa.Column("w_concentration", sa.Numeric(4, 3), nullable=False),
        sa.Column("w_overlap",       sa.Numeric(4, 3), nullable=False),
        sa.Column("w_pricing",       sa.Numeric(4, 3), nullable=False),
        sa.Column("w_usage",         sa.Numeric(4, 3), nullable=False),
        sa.Column("w_governance",    sa.Numeric(4, 3), nullable=False),
        sa.Column("threshold_high",     sa.Numeric(4, 1), nullable=False),
        sa.Column("threshold_moderate", sa.Numeric(4, 1), nullable=False),
        sa.Column("criticality_cutoff", sa.Numeric(4, 1), nullable=False),
        sa.Column("switching_cutoff",   sa.Numeric(4, 1), nullable=False),
        sa.Column("ew_cost",          sa.Numeric(4, 3), nullable=False),
        sa.Column("ew_seat_count",    sa.Numeric(4, 3), nullable=False),
        sa.Column("ew_criticality",   sa.Numeric(4, 3), nullable=False),
        sa.Column("insight_cooldown_days", sa.Integer, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("created_by", sa.Uuid, sa.ForeignKey("user_accounts.user_id"), nullable=True),
        sa.Column("updated_by", sa.Uuid, sa.ForeignKey("user_accounts.user_id"), nullable=True),
        sa.CheckConstraint(
            "w_renewal + w_concentration + w_overlap + w_pricing + w_usage + w_governance = 1.000",
            name="ck_tenant_scoring_weights_sum",
        ),
        sa.CheckConstraint(
            "ew_cost + ew_seat_count + ew_criticality = 1.000",
            name="ck_tenant_scoring_embed_weights_sum",
        ),
        sa.CheckConstraint(
            "insight_cooldown_days BETWEEN 1 AND 90",
            name="ck_tenant_scoring_cooldown",
        ),
    )

    # Audit trail
    op.create_table(
        "tenant_scoring_config_history",
        sa.Column("history_id", sa.Uuid, primary_key=True),
        sa.Column("tenant_id", sa.Uuid, nullable=False, index=True),
        sa.Column("changed_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("changed_by", sa.Uuid, sa.ForeignKey("user_accounts.user_id"), nullable=False),
        sa.Column("previous_snapshot", JSONB, nullable=False),
        sa.Column("new_snapshot",      JSONB, nullable=False),
        sa.Column("change_reason", sa.Text, nullable=True),
    )

    # RLS — only the two tenant-scoped tables
    for table in ["tenant_scoring_configs", "tenant_scoring_config_history"]:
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
    for table in ["tenant_scoring_config_history", "tenant_scoring_configs"]:
        op.execute(f"DROP POLICY IF EXISTS superuser_bypass_policy ON {table};")
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_policy ON {table};")
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY;")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY;")
    op.drop_table("tenant_scoring_config_history")
    op.drop_table("tenant_scoring_configs")
    op.drop_table("scoring_presets")
