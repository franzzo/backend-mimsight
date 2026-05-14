"""Add subscription_switching_scores, product_switching_scores tables and vendor_risk_scores.switching_difficulty_max.

Implements industry-standard 3-level switching difficulty score persistence:
  subscription_switching_scores — per-contract raw score (OCC/FFIEC activity-level requirement)
  product_switching_scores      — per-product spend-weighted avg + worst-case max (Kraljic Matrix level)
  vendor_risk_scores            — adds switching_difficulty_max compliance gate column;
                                  switching_difficulty now stores spend-weighted avg (primary metric)

Revision ID: p108a1b2c3d4e5
Revises: p107a1b2c3d4e5
Create Date: 2026-05-14
"""

from alembic import op
import sqlalchemy as sa

revision = "p108a1b2c3d4e5"
down_revision = "p107a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── 1. subscription_switching_scores ──────────────────────────────────────
    op.create_table(
        "subscription_switching_scores",
        sa.Column("score_id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("subscription_id", sa.Uuid(), nullable=False),
        sa.Column("switching_difficulty", sa.Numeric(5, 2), nullable=False),
        sa.Column("embed_score", sa.Numeric(5, 2), nullable=False),
        sa.Column("product_spend", sa.Numeric(15, 2), nullable=False),
        sa.Column("max_days", sa.Integer(), nullable=False),
        sa.Column("total_cost", sa.Numeric(15, 2), nullable=False),
        sa.Column("no_alt_count", sa.Integer(), nullable=False),
        sa.Column("total_deps", sa.Integer(), nullable=False),
        sa.Column("has_regulatory", sa.Boolean(), nullable=False),
        sa.Column("computed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.tenant_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["subscription_id"], ["subscriptions.subscription_id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("score_id"),
    )
    op.create_index(
        "ix_subscription_switching_scores_tenant_id",
        "subscription_switching_scores",
        ["tenant_id"],
    )
    op.create_index(
        "ix_subscription_switching_scores_subscription_id",
        "subscription_switching_scores",
        ["subscription_id"],
    )
    # Partial unique index: one active row per (tenant, subscription)
    op.execute(
        sa.text(
            "CREATE UNIQUE INDEX uq_sss_tenant_subscription_active "
            "ON subscription_switching_scores (tenant_id, subscription_id) "
            "WHERE deleted_at IS NULL"
        )
    )

    # RLS — mandatory for every TenantScopedMixin table (CLAUDE.md)
    for table in ["subscription_switching_scores"]:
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

    # ── 2. product_switching_scores ───────────────────────────────────────────
    op.create_table(
        "product_switching_scores",
        sa.Column("score_id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("vendor_id", sa.Uuid(), nullable=False),
        sa.Column("product_name", sa.String(255), nullable=False),
        sa.Column("switching_difficulty_avg", sa.Numeric(5, 2), nullable=False),
        sa.Column("switching_difficulty_max", sa.Numeric(5, 2), nullable=False),
        sa.Column("subscription_count", sa.Integer(), nullable=False),
        sa.Column("total_spend", sa.Numeric(15, 2), nullable=False),
        sa.Column("computed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.tenant_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["product_id"], ["vendor_products.product_id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["vendor_id"], ["vendors.vendor_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("score_id"),
    )
    op.create_index(
        "ix_product_switching_scores_tenant_id",
        "product_switching_scores",
        ["tenant_id"],
    )
    op.create_index(
        "ix_product_switching_scores_product_id",
        "product_switching_scores",
        ["product_id"],
    )
    op.create_index(
        "ix_product_switching_scores_vendor_id",
        "product_switching_scores",
        ["vendor_id"],
    )
    # Partial unique index: one active row per (tenant, product)
    op.execute(
        sa.text(
            "CREATE UNIQUE INDEX uq_pss_tenant_product_active "
            "ON product_switching_scores (tenant_id, product_id) "
            "WHERE deleted_at IS NULL"
        )
    )

    # RLS
    for table in ["product_switching_scores"]:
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

    # ── 3. vendor_risk_scores — add switching_difficulty_max column ───────────
    op.add_column(
        "vendor_risk_scores",
        sa.Column(
            "switching_difficulty_max",
            sa.Numeric(5, 2),
            nullable=False,
            server_default="0",
        ),
    )
    # Remove server_default after backfill (leave as 0 for existing rows)
    op.alter_column("vendor_risk_scores", "switching_difficulty_max", server_default=None)


def downgrade() -> None:
    # ── 3. vendor_risk_scores — drop column ───────────────────────────────────
    op.drop_column("vendor_risk_scores", "switching_difficulty_max")

    # ── 2. product_switching_scores ───────────────────────────────────────────
    for table in ["product_switching_scores"]:
        op.execute(f"DROP POLICY IF EXISTS superuser_bypass_policy ON {table};")
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_policy ON {table};")
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY;")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY;")
    op.drop_index("uq_pss_tenant_product_active", table_name="product_switching_scores")
    op.drop_index("ix_product_switching_scores_vendor_id", table_name="product_switching_scores")
    op.drop_index("ix_product_switching_scores_product_id", table_name="product_switching_scores")
    op.drop_index("ix_product_switching_scores_tenant_id", table_name="product_switching_scores")
    op.drop_table("product_switching_scores")

    # ── 1. subscription_switching_scores ──────────────────────────────────────
    for table in ["subscription_switching_scores"]:
        op.execute(f"DROP POLICY IF EXISTS superuser_bypass_policy ON {table};")
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_policy ON {table};")
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY;")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY;")
    op.drop_index("uq_sss_tenant_subscription_active", table_name="subscription_switching_scores")
    op.drop_index(
        "ix_subscription_switching_scores_subscription_id",
        table_name="subscription_switching_scores",
    )
    op.drop_index(
        "ix_subscription_switching_scores_tenant_id",
        table_name="subscription_switching_scores",
    )
    op.drop_table("subscription_switching_scores")
