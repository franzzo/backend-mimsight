"""Add created_by / updated_by audit fields to all business tables.

ERM §1.1: "Every mutable entity carries created_at, updated_at,
created_by, updated_by audit fields."

The DB audit found created_by missing on 43 of 46 checked tables and
updated_by missing on all 46.  The TimestampMixin in shared/models.py
was historically used without the user-tracking fields; AuditMixin
(which adds created_by + updated_by) exists but most models do not
inherit it.

Architecture decision (from audit report):
  - nullable=True — system-generated records (seeds, background jobs)
    have no user context.
  - FK to user_accounts.user_id — the FK is nullable so NULL values
    (system actions) don't violate the constraint.  This matches the
    existing AuditMixin definition and the pattern in
    optimisation_scenarios.created_by.
  - The service layer is responsible for populating these columns from
    the authenticated user context (FastAPI dependency injection via
    current_user).

Tables covered (grouped by domain):

  Core business entities:
    contracts, subscriptions, business_units

  Subscription management:
    subscription_user_assignments, subscription_dependencies,
    subscription_cost_components

  Contract intelligence:
    contract_escalation_terms, contract_clauses

  Renewal & milestones:
    renewal_milestones

  Usage:
    usage_records, usage_metrics

  Overlap analysis:
    overlap_analyses, overlap_clusters, overlap_coverage_details

  Scenarios:
    optimisation_scenarios (created_by already present; adds updated_by only),
    scenario_actions

  Negotiation:
    negotiation_events, negotiation_outcomes, negotiation_playbooks

  Vendor intelligence:
    vendor_contacts, vendor_relationship_scores

  Budget & forecast:
    budget_allocations, spend_forecasts

  Approvals & attestation:
    approval_chains, approval_requests, approval_decisions,
    attestation_campaigns, attestation_responses

  Notifications & ingestion:
    notifications, data_ingestion_batches

  Benchmarks:
    benchmark_contributions, benchmark_aggregates

  Reporting:
    report_exports

NOT applied to:
  subscription_cost_histories — append-only ledger; the CREATE event is
    the only relevant audit point; set created_by there only.
  audit_logs — is itself the audit trail; adding audit fields to it is
    circular.
  Reference/lookup tables (commodities, geographies, data_types, roles,
    vendors, vendor_products, product_*_coverages, product_capabilities) —
    system-managed; editable only by platform admins; minimal audit need.

Revision ID: p19a1b2c3d4e5
Revises: p18a1b2c3d4e5
Create Date: 2026-02-22
"""

from typing import Union

import sqlalchemy as sa
from alembic import op

revision: str = "p19a1b2c3d4e5"
down_revision: Union[str, tuple, None] = "p18a1b2c3d4e5"
branch_labels = None
depends_on = None

# Tables that need BOTH created_by and updated_by
_BOTH_FIELDS = [
    # Core business entities
    "contracts",
    "subscriptions",
    "business_units",
    # Subscription management
    "subscription_user_assignments",
    "subscription_dependencies",
    "subscription_cost_components",
    # Contract intelligence
    "contract_escalation_terms",
    "contract_clauses",
    # Renewal
    "renewal_milestones",
    # Usage
    "usage_records",
    "usage_metrics",
    # Overlap
    "overlap_analyses",
    "overlap_clusters",
    "overlap_coverage_details",
    # Scenario actions (scenario itself already has created_by; add updated_by via _UPDATED_BY_ONLY)
    "scenario_actions",
    # Negotiation
    "negotiation_events",
    "negotiation_outcomes",
    "negotiation_playbooks",
    # Vendor intelligence
    "vendor_contacts",
    "vendor_relationship_scores",
    # Budget & forecast
    "budget_allocations",
    "spend_forecasts",
    # Approvals & attestation
    "approval_chains",
    "approval_requests",
    "approval_decisions",
    "attestation_responses",
    # Notifications & ingestion
    "notifications",
    "data_ingestion_batches",
    # Benchmarks
    "benchmark_contributions",
    "benchmark_aggregates",
    # Reporting
    "report_exports",
    # Cost history (created_by only useful; add both for consistency)
    "subscription_cost_histories",
    # Tenant config
    "tenant_configurations",
    "tenant_fx_rates",
]

# Tables that already have created_by — add only updated_by
_UPDATED_BY_ONLY = [
    "optimisation_scenarios",  # created_by added in original migration
    "attestation_campaigns",   # created_by added in original migration
    "tenant_vendor_notes",     # created_by added in original migration (nullable=False)
]

# Column definition factory
def _created_by_col() -> sa.Column:
    return sa.Column(
        "created_by",
        sa.Uuid(),
        sa.ForeignKey("user_accounts.user_id"),
        nullable=True,
        comment="User who created this record. NULL for system-generated records.",
    )


def _updated_by_col() -> sa.Column:
    return sa.Column(
        "updated_by",
        sa.Uuid(),
        sa.ForeignKey("user_accounts.user_id"),
        nullable=True,
        comment="User who last updated this record. NULL for system-generated records.",
    )


def upgrade() -> None:
    for table in _BOTH_FIELDS:
        op.add_column(table, _created_by_col())
        op.add_column(table, _updated_by_col())

    for table in _UPDATED_BY_ONLY:
        op.add_column(table, _updated_by_col())


def downgrade() -> None:
    for table in reversed(_UPDATED_BY_ONLY):
        op.drop_column(table, "updated_by")

    for table in reversed(_BOTH_FIELDS):
        op.drop_column(table, "updated_by")
        op.drop_column(table, "created_by")
