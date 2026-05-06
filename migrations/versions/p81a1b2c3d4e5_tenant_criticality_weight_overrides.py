"""Add tenant_criticality_weight_overrides table (Item 1d).

Tenant-scope (RLS): sparse tenant-level overrides for criticality scoring
weights. Same two-tier pattern as tenant_embeddedness_weight_overrides.

Revision ID: p81a1b2c3d4e5
Revises: p80a1b2c3d4e5
"""

import sqlalchemy as sa
from alembic import op

revision = "p81a1b2c3d4e5"
down_revision = "p80a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "tenant_criticality_weight_overrides",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("criticality_code", sa.String(100), nullable=False),
        sa.Column("numeric_value", sa.Numeric(5, 2), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "numeric_value >= 0 AND numeric_value <= 100",
            name="ck_tenant_crit_weight_range",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.tenant_id"],
            name="fk_tenant_crit_weight_tenant_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["criticality_code"],
            ["taxonomy_criticalities.code"],
            name="fk_tenant_crit_weight_criticality_code",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["user_accounts.user_id"],
            name="fk_tenant_crit_weight_created_by",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["user_accounts.user_id"],
            name="fk_tenant_crit_weight_updated_by",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_tenant_criticality_weight_overrides"),
        sa.UniqueConstraint(
            "tenant_id", "criticality_code",
            name="uq_tenant_criticality_weight_active",
        ),
    )

    # ── RLS — MANDATORY for TenantScopedMixin tables ─────────────────────────
    for table in ["tenant_criticality_weight_overrides"]:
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
    for table in ["tenant_criticality_weight_overrides"]:
        op.execute(f"DROP POLICY IF EXISTS superuser_bypass_policy ON {table};")
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_policy ON {table};")
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY;")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY;")

    op.drop_table("tenant_criticality_weight_overrides")
