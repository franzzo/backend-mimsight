"""Phase 11 — embeddedness profile (platform) + subscription embeddedness (tenant).

Revision ID: p66a1b2c3d4e5
Revises: p65a1b2c3d4e5
"""

import sqlalchemy as sa
from alembic import op

revision = "p66a1b2c3d4e5"
down_revision = "p65a1b2c3d4e5"

def upgrade() -> None:
    # Platform table — analyst-curated embeddedness baselines
    op.create_table(
        "product_embeddedness_profiles",
        sa.Column("profile_id", sa.Uuid, primary_key=True),
        sa.Column("product_id", sa.Uuid,
                  sa.ForeignKey("vendor_products.product_id", ondelete="CASCADE"),
                  nullable=False, index=True),
        sa.Column("usage_context", sa.String(100),
                  sa.ForeignKey("taxonomy_usage_contexts.code", ondelete="RESTRICT"),
                  nullable=True),  # NULL = product's default baseline
        sa.Column("api_integrated",        sa.String(20),
                  sa.ForeignKey("taxonomy_rating_levels.code", ondelete="RESTRICT"), nullable=False),
        sa.Column("used_in_model",         sa.String(20),
                  sa.ForeignKey("taxonomy_rating_levels.code", ondelete="RESTRICT"), nullable=False),
        sa.Column("benchmark_dependency", sa.String(20),
                  sa.ForeignKey("taxonomy_rating_levels.code", ondelete="RESTRICT"), nullable=False),
        sa.Column("reporting_dependency", sa.String(20),
                  sa.ForeignKey("taxonomy_rating_levels.code", ondelete="RESTRICT"), nullable=False),
        sa.Column("last_reviewed_at", sa.Date, nullable=False),
        sa.Column("last_reviewed_by", sa.Uuid, sa.ForeignKey("user_accounts.user_id"), nullable=True),
        sa.Column("notes", sa.Text, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.Uuid, sa.ForeignKey("user_accounts.user_id"), nullable=True),
        sa.Column("updated_by", sa.Uuid, sa.ForeignKey("user_accounts.user_id"), nullable=True),
    )
    # Partial unique index — NULLs aren't unique in PG by default, so enforce explicitly
    op.execute("""
        CREATE UNIQUE INDEX uq_pep_product_default
            ON product_embeddedness_profiles (product_id)
            WHERE usage_context IS NULL AND deleted_at IS NULL;
    """)
    op.execute("""
        CREATE UNIQUE INDEX uq_pep_product_context
            ON product_embeddedness_profiles (product_id, usage_context)
            WHERE usage_context IS NOT NULL AND deleted_at IS NULL;
    """)
    # No RLS — shared catalog (same pattern as vendor_products).

    # Tenant table — per-subscription resolved embeddedness
    op.create_table(
        "tenant_subscription_embeddedness",
        sa.Column("embeddedness_id", sa.Uuid, primary_key=True),
        sa.Column("tenant_id", sa.Uuid, nullable=False, index=True),
        sa.Column("subscription_id", sa.Uuid,
                  sa.ForeignKey("subscriptions.subscription_id", ondelete="CASCADE"),
                  nullable=False, index=True),
        sa.Column("usage_context", sa.String(100),
                  sa.ForeignKey("taxonomy_usage_contexts.code", ondelete="RESTRICT"),
                  nullable=False),  # tenant's declared usage context
        # Optional overrides (NULL = inherit from platform baseline)
        sa.Column("api_integrated_override",        sa.String(20),
                  sa.ForeignKey("taxonomy_rating_levels.code", ondelete="RESTRICT"), nullable=True),
        sa.Column("used_in_model_override",         sa.String(20),
                  sa.ForeignKey("taxonomy_rating_levels.code", ondelete="RESTRICT"), nullable=True),
        sa.Column("benchmark_dependency_override", sa.String(20),
                  sa.ForeignKey("taxonomy_rating_levels.code", ondelete="RESTRICT"), nullable=True),
        sa.Column("reporting_dependency_override", sa.String(20),
                  sa.ForeignKey("taxonomy_rating_levels.code", ondelete="RESTRICT"), nullable=True),
        # Resolved cached values (computed at write time)
        sa.Column("resolved_api_integrated",        sa.String(20), nullable=False),
        sa.Column("resolved_used_in_model",         sa.String(20), nullable=False),
        sa.Column("resolved_benchmark_dependency", sa.String(20), nullable=False),
        sa.Column("resolved_reporting_dependency", sa.String(20), nullable=False),
        sa.Column("embeddedness_score", sa.Numeric(5, 2), nullable=False),
        sa.Column("embeddedness_label", sa.String(20), nullable=False),
        sa.Column("last_reviewed_at", sa.Date, nullable=False),
        sa.Column("last_reviewed_by", sa.Uuid, sa.ForeignKey("user_accounts.user_id"), nullable=True),
        sa.Column("notes", sa.Text, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.Uuid, sa.ForeignKey("user_accounts.user_id"), nullable=True),
        sa.Column("updated_by", sa.Uuid, sa.ForeignKey("user_accounts.user_id"), nullable=True),
        sa.CheckConstraint(
            "embeddedness_label IN ('HIGH', 'MEDIUM', 'LOW')",
            name="ck_tse_label",
        ),
    )
    op.execute("""
        CREATE UNIQUE INDEX uq_tse_tenant_subscription
            ON tenant_subscription_embeddedness (tenant_id, subscription_id)
            WHERE deleted_at IS NULL;
    """)

    # RLS on tenant table
    op.execute("ALTER TABLE tenant_subscription_embeddedness ENABLE ROW LEVEL SECURITY;")
    op.execute("ALTER TABLE tenant_subscription_embeddedness FORCE ROW LEVEL SECURITY;")
    op.execute("DROP POLICY IF EXISTS tenant_isolation_policy ON tenant_subscription_embeddedness;")
    op.execute("DROP POLICY IF EXISTS superuser_bypass_policy ON tenant_subscription_embeddedness;")
    op.execute("""
        CREATE POLICY tenant_isolation_policy ON tenant_subscription_embeddedness
            USING (tenant_id = current_setting('app.current_tenant_id', true)::uuid)
            WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true)::uuid);
    """)
    op.execute("""
        CREATE POLICY superuser_bypass_policy ON tenant_subscription_embeddedness
            FOR ALL TO mktintel USING (true) WITH CHECK (true);
    """)

def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS superuser_bypass_policy ON tenant_subscription_embeddedness;")
    op.execute("DROP POLICY IF EXISTS tenant_isolation_policy ON tenant_subscription_embeddedness;")
    op.execute("ALTER TABLE tenant_subscription_embeddedness NO FORCE ROW LEVEL SECURITY;")
    op.execute("ALTER TABLE tenant_subscription_embeddedness DISABLE ROW LEVEL SECURITY;")
    op.drop_table("tenant_subscription_embeddedness")
    op.drop_table("product_embeddedness_profiles")
