"""Cluster graph schema: nucleus columns, cluster-pair join table, GIN index.

Fixes:
  - Add cluster_market_ids, cluster_datatype_ids, nucleus_coverage to overlap_clusters
  - Create overlap_cluster_pairs join table (cluster ↔ overlap_analysis)
  - GIN index on overlap_clusters.subscription_ids for membership lookup
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID

revision = "p114a1b2c3d4e5"
down_revision = "p113a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. Add multi-dimensional nucleus columns to overlap_clusters
    op.add_column("overlap_clusters", sa.Column(
        "cluster_market_ids",
        ARRAY(sa.String(100)),
        nullable=False,
        server_default="{}",
    ))
    op.add_column("overlap_clusters", sa.Column(
        "cluster_datatype_ids",
        ARRAY(UUID(as_uuid=True)),
        nullable=False,
        server_default="{}",
    ))
    op.add_column("overlap_clusters", sa.Column(
        "nucleus_coverage",
        JSONB,
        nullable=False,
        server_default='{"commodities": [], "markets": [], "datatypes": []}',
    ))

    # 2. GIN index on subscription_ids for efficient membership queries
    op.create_index(
        "ix_overlap_clusters_subscription_ids_gin",
        "overlap_clusters",
        ["subscription_ids"],
        postgresql_using="gin",
    )

    # 3. Create overlap_cluster_pairs join table
    op.create_table(
        "overlap_cluster_pairs",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("cluster_id", UUID(as_uuid=True), sa.ForeignKey("overlap_clusters.cluster_id", ondelete="CASCADE"), nullable=False),
        sa.Column("overlap_id", UUID(as_uuid=True), sa.ForeignKey("overlap_analyses.overlap_id"), nullable=False),
        sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.tenant_id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("cluster_id", "overlap_id", name="uq_cluster_pair"),
    )
    op.create_index("ix_ocp_cluster_id", "overlap_cluster_pairs", ["cluster_id"])
    op.create_index("ix_ocp_overlap_id", "overlap_cluster_pairs", ["overlap_id"])
    op.create_index("ix_ocp_tenant_id", "overlap_cluster_pairs", ["tenant_id"])

    # 4. RLS on overlap_cluster_pairs
    for table in ["overlap_cluster_pairs"]:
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
    for table in ["overlap_cluster_pairs"]:
        op.execute(f"DROP POLICY IF EXISTS superuser_bypass_policy ON {table};")
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_policy ON {table};")
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY;")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY;")

    op.drop_table("overlap_cluster_pairs")
    op.drop_index("ix_overlap_clusters_subscription_ids_gin", table_name="overlap_clusters")
    op.drop_column("overlap_clusters", "nucleus_coverage")
    op.drop_column("overlap_clusters", "cluster_datatype_ids")
    op.drop_column("overlap_clusters", "cluster_market_ids")
