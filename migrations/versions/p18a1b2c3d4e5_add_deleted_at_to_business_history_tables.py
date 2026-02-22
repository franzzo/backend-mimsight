"""Add deleted_at (soft-delete) to business history and event tables.

ERM §1.1: "Soft-delete (deleted_at timestamp) on all business entities;
hard-delete only on expired audit logs per retention policy."

The DB audit found 25 tables missing deleted_at. This migration applies
soft-delete selectively per the recommended architecture pattern:

  Business history / event tables — soft-delete (institutional memory must
    be permanent; hard-delete destroys negotiation history and audit trails):
      negotiation_events, negotiation_outcomes, negotiation_playbooks,
      vendor_relationship_scores

  Analytical snapshot tables — soft-delete (superseded, not destroyed;
    old overlaps must be archived for trending, not deleted):
      optimisation_scenarios, overlap_analyses, overlap_clusters

  Approval & attestation tables — soft-delete (approval audit trail and
    business-user feedback loops must be indestructible):
      approval_requests, approval_decisions,
      attestation_campaigns, attestation_responses

  Configuration history — soft-delete (tenant FX rates and spend forecasts
    have audit value; deleting them corrupts historical cost analysis):
      spend_forecasts, tenant_fx_rates

  Benchmark tables — soft-delete (a tenant's contributed pricing data must
    not be hard-deleted; it would corrupt cross-tenant aggregate computations):
      benchmark_contributions, benchmark_aggregates

NOT applied (append-only / immutable records):
  usage_records            — immutable operational log; archive, don't delete
  subscription_cost_histories  — immutable cost ledger; archive, don't delete
  audit_logs               — retention policy governs, not application delete

Revision ID: p18a1b2c3d4e5
Revises: p17a1b2c3d4e5
Create Date: 2026-02-22
"""

from typing import Union

import sqlalchemy as sa
from alembic import op

revision: str = "p18a1b2c3d4e5"
down_revision: Union[str, tuple, None] = "p17a1b2c3d4e5"
branch_labels = None
depends_on = None

# Tables that receive soft-delete
_SOFT_DELETE_TABLES = [
    # Business history / event
    "negotiation_events",
    "negotiation_outcomes",
    "negotiation_playbooks",
    "vendor_relationship_scores",
    # Analytical snapshots
    "optimisation_scenarios",
    "overlap_analyses",
    "overlap_clusters",
    # Approval & attestation
    "approval_requests",
    "approval_decisions",
    "attestation_campaigns",
    "attestation_responses",
    # Configuration history
    "spend_forecasts",
    "tenant_fx_rates",
    # Benchmark data
    "benchmark_contributions",
    "benchmark_aggregates",
]


def upgrade() -> None:
    for table in _SOFT_DELETE_TABLES:
        op.add_column(
            table,
            sa.Column(
                "deleted_at",
                sa.DateTime(timezone=True),
                nullable=True,
                comment=(
                    "Soft-delete timestamp. NULL = active record. "
                    "ERM §1.1: hard-delete is forbidden on business entities."
                ),
            ),
        )
        # Index to make the common .where(deleted_at.is_(None)) filter efficient
        op.create_index(
            f"ix_{table}_deleted_at",
            table,
            ["deleted_at"],
            postgresql_where=sa.text("deleted_at IS NULL"),
        )


def downgrade() -> None:
    for table in reversed(_SOFT_DELETE_TABLES):
        op.drop_index(f"ix_{table}_deleted_at", table_name=table)
        op.drop_column(table, "deleted_at")
