"""Apply RLS to all Phase 9+ tenant-scoped tables that were missing it.

Background:
  The Phase 2 migration established the canonical RLS pattern for the original
  tenant-scoped tables (subscriptions, contracts, overlap_analyses, etc.).
  Every migration phase after that added tables but did not apply RLS, leaving
  22 tenant-scoped tables with application-level filtering only.

  The doc standard: "TenantScopedMixin + RLS policies is the correct pattern
  for B2B SaaS in this domain. Commodity procurement data is highly
  confidential; tenant isolation at the database level (not just application
  level) is essential."

Pattern (canonical Phase 2):
  - ENABLE ROW LEVEL SECURITY
  - FORCE ROW LEVEL SECURITY  (blocks the table owner unless a matching policy
                               permits access, so migrations use the bypass)
  - tenant_isolation_policy   (USING + WITH CHECK on tenant_id session var;
                               current_setting(..., true) returns NULL when the
                               var is not set → zero rows visible, safe default)
  - superuser_bypass_policy   (FOR ALL TO mktintel; needed because FORCE RLS
                               would otherwise block the migration role itself)

Idempotency:
  Each policy is dropped with IF EXISTS before being re-created, so this
  migration is safe to re-run if it was partially applied.

Tables covered (22):
  Attestation:   attestation_campaigns, attestation_responses
  Approvals:     approval_chains, approval_requests, approval_decisions
  Subscription:  subscription_user_assignments, subscription_dependencies,
                 subscription_cost_components
  Contract:      contract_escalation_terms, contract_clauses
  Budget:        budget_allocations, spend_forecasts
  Usage:         usage_metrics
  Negotiation:   negotiation_events, negotiation_outcomes, negotiation_playbooks
  Vendor:        vendor_contacts, vendor_relationship_scores
  Benchmark:     benchmark_contributions, tenant_benchmark_profiles
  Overlap:       overlap_clusters
  FX:            tenant_fx_rates  (may have been missed in Phase 5)

Revision ID: p12a1b2c3d4e5
Revises: p11a1b2c3d4e5
Create Date: 2026-02-21
"""

from typing import Union

from alembic import op

revision: str = "p12a1b2c3d4e5"
down_revision: Union[str, tuple, None] = "p11a1b2c3d4e5"
branch_labels = None
depends_on = None

# ── Tables to secure ──────────────────────────────────────────────────────────
# All carry a tenant_id column and were created without RLS after Phase 2.
# Ordered by domain for readability; order does not affect correctness.
TABLES_TO_SECURE = [
    # Phase 9A — attestation workflow
    "attestation_campaigns",
    "attestation_responses",
    # Phase 9A — multi-party approval routing
    "approval_chains",
    "approval_requests",
    "approval_decisions",
    # Phase 9A — subscription-level management
    "subscription_user_assignments",
    "subscription_dependencies",
    "subscription_cost_components",
    # Phase 9A — contract intelligence
    "contract_escalation_terms",
    "contract_clauses",
    # Phase 9A — budget & forecasting
    "budget_allocations",
    "spend_forecasts",
    # Phase 9A — granular usage analytics
    "usage_metrics",
    # Phase 9A — negotiation intelligence
    "negotiation_events",
    "negotiation_outcomes",
    "negotiation_playbooks",
    # Phase 9A — vendor relationship
    "vendor_contacts",
    "vendor_relationship_scores",
    # Phase 10 — anonymised benchmark network
    "benchmark_contributions",
    "tenant_benchmark_profiles",
    # Phase 10 — multi-product overlap clusters
    "overlap_clusters",
    # Phase 5 — FX rates (missed in original Phase 5 migration)
    "tenant_fx_rates",
]


def upgrade() -> None:
    for table in TABLES_TO_SECURE:
        # ── Enable + force RLS ────────────────────────────────────────────
        # ENABLE is idempotent; FORCE ensures even the table owner (mktintel)
        # goes through RLS — the superuser_bypass_policy below grants it back
        # explicitly so migrations and seeds are not blocked.
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY;")

        # ── Drop then recreate policies (idempotent) ──────────────────────
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_policy ON {table};")
        op.execute(f"DROP POLICY IF EXISTS superuser_bypass_policy ON {table};")

        # Tenant isolation: rows visible only when tenant_id matches the
        # session-level variable set by the application before each query.
        # current_setting(..., true) returns NULL (not an error) when the
        # variable is absent → zero rows returned, safe default.
        op.execute(f"""
            CREATE POLICY tenant_isolation_policy ON {table}
                USING (tenant_id = current_setting('app.current_tenant_id', true)::uuid)
                WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true)::uuid);
        """)

        # Superuser bypass: the mktintel role runs migrations and seed scripts.
        # Without this, FORCE ROW LEVEL SECURITY would block even the table
        # owner, breaking every migration that touches these tables.
        op.execute(f"""
            CREATE POLICY superuser_bypass_policy ON {table}
                FOR ALL
                TO mktintel
                USING (true)
                WITH CHECK (true);
        """)


def downgrade() -> None:
    # Reverse order is not required for RLS (no dependencies between tables),
    # but we mirror upgrade order for clarity.
    for table in TABLES_TO_SECURE:
        op.execute(f"DROP POLICY IF EXISTS superuser_bypass_policy ON {table};")
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_policy ON {table};")
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY;")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY;")
