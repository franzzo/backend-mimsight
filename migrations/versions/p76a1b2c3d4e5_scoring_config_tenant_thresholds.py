"""Add tenant-configurable thresholds to scoring_presets and tenant_scoring_configs.

Moves hardcoded scoring module constants into DB-configurable columns so
Procurement Managers can adjust them per-tenant without a code deployment:

  concentration.py  CORE_OVERLAP_THRESHOLD  → concentration_overlap_threshold
  concentration.py  GREY_UTIL_THRESHOLD     → concentration_grey_util_threshold
  embeddedness.py   HIGH_BAND               → embed_high_band
  embeddedness.py   MEDIUM_BAND             → embed_medium_band
  insights.py       22 rule thresholds      → insight_rule_params (JSONB)

No new RLS: both tables already have RLS from migration p65.

Three-Tier Data Architecture compliance:
  Tier 1 (this migration) — DDL only (ADD COLUMN, ADD CONSTRAINT).
    + UPDATE scoring_presets: platform-scope config data seeded in p65, same
      nature as taxonomy seed data; backfilling a new column is legitimate here.
    tenant_scoring_configs UPDATE is intentionally absent — that table holds
    tenant operational data (Tier 3 scope).  Existing rows receive '{}'::jsonb
    via PostgreSQL's ALTER TABLE DEFAULT mechanism, which Python resolves to
    InsightRuleParams() with all canonical defaults at read time.

Revision ID: p76a1b2c3d4e5
Revises: p75a1b2c3d4e5
Create Date: 2026-04-28
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "p76a1b2c3d4e5"
down_revision = "p75a1b2c3d4e5"
branch_labels = None
depends_on = None

# Canonical defaults for scoring_presets backfill — mirrors the hardcoded
# constants they replace.  tenant_scoring_configs rows are intentionally left
# as '{}'::jsonb (see Three-Tier note in docstring above).
_CANONICAL_INSIGHT_PARAMS = """{
    "overlap_high_same_segment_threshold": 60,
    "overlap_benchmark_duplication_threshold": 50,
    "overlap_consolidation_threshold": 40,
    "renewal_imminent_days": 45,
    "renewal_critical_days": 90,
    "renewal_strategic_lockin_days": 90,
    "renewal_cluster_window_days": 30,
    "concentration_single_vendor_pct": 30,
    "concentration_segment_threshold": 55,
    "pricing_above_market_pct": 10,
    "pricing_discount_below_pct": 10,
    "usage_underutil_threshold": 50,
    "usage_low_embed_util_threshold": 40,
    "usage_low_embed_score_threshold": 7,
    "governance_attestation_threshold": 50,
    "governance_unowned_days": 180,
    "governance_majority_horizon_days": 365,
    "embed_lock_in_score": 8,
    "embed_lock_in_switch_difficulty": 65,
    "embed_double_jeopardy_score": 7,
    "seat_inflation_ratio": 2.0,
    "overlap_cross_segment_threshold": 45
}"""


def upgrade() -> None:
    for table in ("scoring_presets", "tenant_scoring_configs"):
        prefix = "scoring_presets" if table == "scoring_presets" else "tenant_scoring"

        op.add_column(table, sa.Column(
            "concentration_overlap_threshold",
            sa.Numeric(5, 1), nullable=False, server_default="40.0",
        ))
        op.add_column(table, sa.Column(
            "concentration_grey_util_threshold",
            sa.Numeric(5, 1), nullable=False, server_default="30.0",
        ))
        op.add_column(table, sa.Column(
            "embed_high_band",
            sa.Numeric(4, 1), nullable=False, server_default="9.0",
        ))
        op.add_column(table, sa.Column(
            "embed_medium_band",
            sa.Numeric(4, 1), nullable=False, server_default="6.0",
        ))
        op.add_column(table, sa.Column(
            "insight_rule_params",
            JSONB, nullable=False, server_default=sa.text("'{}'::jsonb"),
        ))

        op.create_check_constraint(
            f"ck_{prefix}_overlap_threshold", table,
            "concentration_overlap_threshold BETWEEN 0 AND 100",
        )
        op.create_check_constraint(
            f"ck_{prefix}_grey_util_threshold", table,
            "concentration_grey_util_threshold BETWEEN 0 AND 100",
        )
        op.create_check_constraint(
            f"ck_{prefix}_embed_high_band", table,
            "embed_high_band BETWEEN 0 AND 12",
        )
        op.create_check_constraint(
            f"ck_{prefix}_embed_medium_band", table,
            "embed_medium_band BETWEEN 0 AND 12",
        )
        op.create_check_constraint(
            f"ck_{prefix}_embed_band_order", table,
            "embed_high_band > embed_medium_band",
        )

    # Backfill insight_rule_params on scoring_presets only.
    # scoring_presets is platform-scope config seeded in this migration chain
    # (p65); updating it here is the same class of DML as taxonomy label fixes
    # in p55/p56.  tenant_scoring_configs is intentionally excluded — see
    # Three-Tier note in the module docstring.
    op.execute(f"""
        UPDATE scoring_presets
        SET insight_rule_params = $irp${_CANONICAL_INSIGHT_PARAMS}$irp$::jsonb
    """)


def downgrade() -> None:
    for table in ("scoring_presets", "tenant_scoring_configs"):
        prefix = "scoring_presets" if table == "scoring_presets" else "tenant_scoring"

        op.drop_constraint(f"ck_{prefix}_embed_band_order", table)
        op.drop_constraint(f"ck_{prefix}_embed_medium_band", table)
        op.drop_constraint(f"ck_{prefix}_embed_high_band", table)
        op.drop_constraint(f"ck_{prefix}_grey_util_threshold", table)
        op.drop_constraint(f"ck_{prefix}_overlap_threshold", table)

        op.drop_column(table, "insight_rule_params")
        op.drop_column(table, "embed_medium_band")
        op.drop_column(table, "embed_high_band")
        op.drop_column(table, "concentration_grey_util_threshold")
        op.drop_column(table, "concentration_overlap_threshold")
