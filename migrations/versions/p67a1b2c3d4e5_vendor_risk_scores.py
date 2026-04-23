"""Phase 11 — tenant-scoped vendor risk scores + quadrant classification (cached).

Revision ID: p67a1b2c3d4e5
Revises: p66a1b2c3d4e5
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "p67a1b2c3d4e5"
down_revision = "p66a1b2c3d4e5"

def upgrade() -> None:
    op.create_table(
        "vendor_risk_scores",
        sa.Column("score_id", sa.Uuid, primary_key=True),
        sa.Column("tenant_id", sa.Uuid, nullable=False, index=True),
        sa.Column("vendor_id", sa.Uuid, sa.ForeignKey("vendors.vendor_id", ondelete="CASCADE"),
                  nullable=False, index=True),
        sa.Column("computed_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        # 6 factor sub-scores (0-100)
        sa.Column("renewal_factor",       sa.Numeric(5, 2), nullable=False),
        sa.Column("concentration_factor", sa.Numeric(5, 2), nullable=False),
        sa.Column("overlap_factor",       sa.Numeric(5, 2), nullable=False),
        sa.Column("pricing_factor",       sa.Numeric(5, 2), nullable=False),
        sa.Column("usage_factor",         sa.Numeric(5, 2), nullable=False),
        sa.Column("governance_factor",    sa.Numeric(5, 2), nullable=False),
        sa.Column("final_score",          sa.Numeric(5, 2), nullable=False),
        sa.Column("risk_level",           sa.String(20), nullable=False),
        # Dependency-matrix axes (0-100)
        sa.Column("business_criticality", sa.Numeric(5, 2), nullable=False),
        sa.Column("switching_difficulty", sa.Numeric(5, 2), nullable=False),
        sa.Column("embeddedness_rollup",  sa.Numeric(5, 2), nullable=False),
        # Quadrant classification
        sa.Column("quadrant", sa.String(40), nullable=False),
        # Total tenant spend with this vendor (denormalized for matrix bubble size)
        sa.Column("tenant_spend",   sa.Numeric(15, 2), nullable=False),
        sa.Column("currency_code",  sa.String(3), nullable=False, server_default="USD"),
        sa.Column("spend_share_pct", sa.Numeric(5, 2), nullable=False),  # % of total tenant spend
        # Explainability
        sa.Column("rationale_json", JSONB, nullable=False),  # {"renewal": {"inputs": {...}, "note": "..."}}
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "risk_level IN ('HIGH', 'MODERATE', 'LOW')",
            name="ck_vrs_risk_level",
        ),
        sa.CheckConstraint(
            "quadrant IN ('STRATEGIC_LOCKIN', 'REPLACEABLE_CRITICAL', 'LOW_PRIORITY', 'NON_CRITICAL')",
            name="ck_vrs_quadrant",
        ),
    )
    op.execute("""
        CREATE UNIQUE INDEX uq_vrs_tenant_vendor
            ON vendor_risk_scores (tenant_id, vendor_id)
            WHERE deleted_at IS NULL;
    """)

    # RLS
    op.execute("ALTER TABLE vendor_risk_scores ENABLE ROW LEVEL SECURITY;")
    op.execute("ALTER TABLE vendor_risk_scores FORCE ROW LEVEL SECURITY;")
    op.execute("DROP POLICY IF EXISTS tenant_isolation_policy ON vendor_risk_scores;")
    op.execute("DROP POLICY IF EXISTS superuser_bypass_policy ON vendor_risk_scores;")
    op.execute("""
        CREATE POLICY tenant_isolation_policy ON vendor_risk_scores
            USING (tenant_id = current_setting('app.current_tenant_id', true)::uuid)
            WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true)::uuid);
    """)
    op.execute("""
        CREATE POLICY superuser_bypass_policy ON vendor_risk_scores
            FOR ALL TO mktintel USING (true) WITH CHECK (true);
    """)

def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS superuser_bypass_policy ON vendor_risk_scores;")
    op.execute("DROP POLICY IF EXISTS tenant_isolation_policy ON vendor_risk_scores;")
    op.execute("ALTER TABLE vendor_risk_scores NO FORCE ROW LEVEL SECURITY;")
    op.execute("ALTER TABLE vendor_risk_scores DISABLE ROW LEVEL SECURITY;")
    op.drop_table("vendor_risk_scores")
