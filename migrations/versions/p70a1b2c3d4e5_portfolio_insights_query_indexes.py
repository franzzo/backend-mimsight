"""Portfolio Insights — query optimization indexes.

Hot-path analysis at realistic tenant scale (200 vendors, 800 subs, 5000 usage
records) identified five tables where the existing single-column tenant_id
index is insufficient: queries do secondary filtering (is_excluded, contract_status,
deleted_at) or join on subscription FK columns with no index.

Indexes added:
  1. overlap_analyses  — composite (tenant_id, is_excluded) WHERE deleted_at IS NULL
       All 7 portfolio endpoints touch this table; every query adds is_excluded=false.
  2. overlap_analyses  — (subscription_a_id), (subscription_b_id)
       The per-vendor recompute queries JOIN on these columns via ANY(array) —
       missing indexes cause sequential scans on the full overlap table.
  3. usage_records     — composite (tenant_id, subscription_id)
       Utilisation aggregation in get_subs_with_overlap_and_utilisation and
       load_tenant_analytics_context groups by subscription_id after filtering
       on tenant_id; composite is more selective than two single-column indexes.
  4. contracts         — composite (tenant_id, contract_status) WHERE deleted_at IS NULL
       Every spend / renewal / cluster query filters active contracts
       (contract_status NOT IN ('EXPIRED','TERMINATED') AND deleted_at IS NULL).
  5. subscriptions     — partial (contract_id) WHERE deleted_at IS NULL
       The existing contract_id index covers JOINs but not the common
       (contract_id, deleted_at IS NULL) predicate.  Partial index is ~50% smaller.
  6. vendor_risk_scores — partial (tenant_id) WHERE deleted_at IS NULL
       All dashboard reads filter deleted_at IS NULL; partial index eliminates
       soft-deleted rows from the index entirely.

Revision ID: p70a1b2c3d4e5
Revises:     p69a1b2c3d4e5
"""

import sqlalchemy as sa
from alembic import op

revision = "p70a1b2c3d4e5"
down_revision = "p69a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. overlap_analyses — composite tenant+is_excluded, active rows only
    op.create_index(
        "ix_oa_tenant_active",
        "overlap_analyses",
        ["tenant_id", "is_excluded"],
        postgresql_where=sa.text("deleted_at IS NULL"),
    )

    # 2. overlap_analyses — subscription FK join columns
    op.create_index("ix_oa_sub_a", "overlap_analyses", ["subscription_a_id"])
    op.create_index("ix_oa_sub_b", "overlap_analyses", ["subscription_b_id"])

    # 3. usage_records — composite (tenant_id, subscription_id)
    op.create_index(
        "ix_ur_tenant_sub",
        "usage_records",
        ["tenant_id", "subscription_id"],
    )

    # 4. contracts — composite (tenant_id, contract_status), active only
    op.create_index(
        "ix_contracts_tenant_status",
        "contracts",
        ["tenant_id", "contract_status"],
        postgresql_where=sa.text("deleted_at IS NULL"),
    )

    # 5. subscriptions — partial (contract_id), active only
    op.create_index(
        "ix_subs_contract_active",
        "subscriptions",
        ["contract_id"],
        postgresql_where=sa.text("deleted_at IS NULL"),
    )

    # 6. vendor_risk_scores — partial (tenant_id), active only
    op.create_index(
        "ix_vrs_tenant_active",
        "vendor_risk_scores",
        ["tenant_id"],
        postgresql_where=sa.text("deleted_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_vrs_tenant_active",         table_name="vendor_risk_scores")
    op.drop_index("ix_subs_contract_active",       table_name="subscriptions")
    op.drop_index("ix_contracts_tenant_status",    table_name="contracts")
    op.drop_index("ix_ur_tenant_sub",              table_name="usage_records")
    op.drop_index("ix_oa_sub_b",                   table_name="overlap_analyses")
    op.drop_index("ix_oa_sub_a",                   table_name="overlap_analyses")
    op.drop_index("ix_oa_tenant_active",           table_name="overlap_analyses")
