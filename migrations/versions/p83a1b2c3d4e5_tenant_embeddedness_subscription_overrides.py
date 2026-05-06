"""Create tenant_embeddedness_subscription_overrides junction table (Phase 2c).

Replaces the 4 fixed override columns on tenant_subscription_embeddedness with a
proper junction table: one row per (tenant, subscription, indicator), each with
a rating_override FK → taxonomy_rating_levels.

The old 4-column format (api_integrated_override, etc.) stays alive on
tenant_subscription_embeddedness until Phase 5 drops it.  During the transition,
service.py writes to BOTH the new junction table and the old columns so that
existing reads remain unaffected.

Revision ID: p83a1b2c3d4e5
Revises: p82a1b2c3d4e5
"""

from alembic import op
import sqlalchemy as sa

revision = "p83a1b2c3d4e5"
down_revision = "p82a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "tenant_embeddedness_subscription_overrides",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("subscription_id", sa.Uuid(), nullable=False),
        sa.Column(
            "indicator_code",
            sa.String(100),
            sa.ForeignKey(
                "taxonomy_embeddedness_indicators.code",
                ondelete="RESTRICT",
                name="fk_teso_indicator_code",
            ),
            nullable=False,
        ),
        sa.Column(
            "rating_override",
            sa.String(20),
            sa.ForeignKey(
                "taxonomy_rating_levels.code",
                ondelete="RESTRICT",
                name="fk_teso_rating_override",
            ),
            nullable=False,
        ),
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
        sa.PrimaryKeyConstraint("id", name="pk_tenant_embeddedness_subscription_overrides"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.tenant_id"],
            ondelete="CASCADE",
            name="fk_teso_tenant_id",
        ),
        sa.ForeignKeyConstraint(
            ["subscription_id"],
            ["subscriptions.subscription_id"],
            ondelete="CASCADE",
            name="fk_teso_subscription_id",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["user_accounts.user_id"],
            ondelete="SET NULL",
            name="fk_teso_created_by",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["user_accounts.user_id"],
            ondelete="SET NULL",
            name="fk_teso_updated_by",
        ),
        sa.UniqueConstraint(
            "tenant_id", "subscription_id", "indicator_code",
            name="uq_teso_subscription_indicator",
        ),
    )

    # RLS — mandatory for TenantScopedMixin tables
    for table in ["tenant_embeddedness_subscription_overrides"]:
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
    for table in ["tenant_embeddedness_subscription_overrides"]:
        op.execute(f"DROP POLICY IF EXISTS superuser_bypass_policy ON {table};")
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_policy ON {table};")
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY;")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY;")

    op.drop_table("tenant_embeddedness_subscription_overrides")
