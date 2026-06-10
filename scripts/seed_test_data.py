"""
GETC demo tenant seed — wipe and reseed test tenant + users.

Tier 3 of the Three-Tier Data Architecture. Safe to run as many times as needed.
Does NOT touch Tier 1 (schema/bootstrap) or Tier 2 (vendor/product catalogue).

Creates:
  • 1  GETC tenant
  • 1  tenant_configuration (required for app to function)
  • 6  user accounts (one per role)

Usage:
  Local:   DATABASE_URL=... APP_ENV=development uv run python scripts/seed_test_data.py
  Railway: DATABASE_URL=... APP_ENV=staging     uv run python scripts/seed_test_data.py

Credentials seeded:
  admin@getc.internal             password123   TENANT_ADMIN
  david.chen@getc.internal        password123   PROCUREMENT_MANAGER
  emily.rodriguez@getc.internal   password123   PROCUREMENT_ANALYST
  john.matthews@getc.internal     password123   FINANCE_REVIEWER
  sarah.kim@getc.internal         password123   EXECUTIVE_VIEWER
  mike.thompson@getc.internal     password123   DATA_USER
"""

import os
import sys

from sqlalchemy import create_engine, text

# ── Environment guard ─────────────────────────────────────────────────────────
ALLOWED_ENVS = {"development", "staging", "demo"}
APP_ENV = os.getenv("APP_ENV", "development")
if APP_ENV not in ALLOWED_ENVS:
    print(f"REFUSED: APP_ENV='{APP_ENV}' is not a seed-allowed environment.")
    sys.exit(1)

DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL is not set.")

# Railway injects postgresql:// but only psycopg (v3) is installed — normalise driver
if DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg://", 1)

# ── Deterministic UUIDs — 'ce' prefix, no collision with 'cc' platform or '1d' load-test
GETC_TENANT_ID = "ce000000-0000-0000-0000-000000000001"
USER_ADMIN     = "ce000000-0000-0000-0000-000000000010"
USER_DAVID     = "ce000000-0000-0000-0000-000000000011"
USER_EMILY     = "ce000000-0000-0000-0000-000000000012"
USER_JOHN      = "ce000000-0000-0000-0000-000000000013"
USER_SARAH     = "ce000000-0000-0000-0000-000000000014"
USER_MIKE      = "ce000000-0000-0000-0000-000000000015"

# bcrypt hash of "password123" — generated via app.core.security.hash_password
PASSWORD_HASH = "$2b$12$RfbNRigKKSAGWY9AEXI2K.lxFfv8TVg5iAv7dV9xK.DSRn3MkGGve"


def _wipe(conn) -> None:
    """Delete all GETC tenant data in FK-safe order."""
    print("Wiping GETC tenant data...")

    # overlap_coverage_details has no tenant_id — delete via parent FK
    conn.execute(text(f"""
        DELETE FROM overlap_coverage_details
        WHERE overlap_id IN (
            SELECT overlap_id FROM overlap_analyses
            WHERE tenant_id = '{GETC_TENANT_ID}'
        )
    """))

    # Leaf tables first
    for table in [
        "actionable_insights",
        "vendor_risk_scores",
        "subscription_switching_scores",
        "product_switching_scores",
        "tenant_scoring_config_history",
        "tenant_scoring_configs",
        "tenant_embeddedness_subscription_overrides",
        "tenant_subscription_embeddedness",
        "tenant_embeddedness_weight_overrides",
        "tenant_criticality_weight_overrides",
        "scheduled_jobs",
        "job_runs",
        "report_exports",
        "notifications",
        "audit_logs",
        "data_ingestion_batches",
        "approval_decisions",
        "attestation_responses",
        "attestation_campaign_recipients",
        "attestation_campaigns",
        "approval_requests",
        "approval_chains",
        "instantiated_playbook_steps",
        "instantiated_playbooks",
        "scenario_actions",
        "optimisation_scenarios",
        "negotiation_outcomes",
        "negotiation_events",
        "negotiation_playbooks",
        "renewal_milestones",
        "spend_forecasts",
        "budget_allocations",
        "subscription_cost_components",
        "subscription_cost_histories",
        "usage_metrics",
        "subscription_user_assignments",
        "subscription_dependencies",
        "usage_records",
        "tenant_vendor_notes",
        "vendor_relationship_scores",
        "vendor_contacts",
        "overlap_cluster_pairs",
        "overlap_clusters",
        "overlap_analyses",
        "benchmark_contributions",
        "tenant_benchmark_profiles",
        "tenant_fx_rates",
        "contract_escalation_terms",
        "contract_clauses",
        "subscriptions",
        "contracts",
        "business_units",
        "user_accounts",
        "tenant_configurations",
    ]:
        conn.execute(text(f"DELETE FROM {table} WHERE tenant_id = '{GETC_TENANT_ID}'"))

    conn.execute(text(f"DELETE FROM tenants WHERE tenant_id = '{GETC_TENANT_ID}'"))
    print("Wipe complete.")


def _seed_tenant(conn) -> None:
    conn.execute(text(f"""
        INSERT INTO tenants (
            tenant_id, tenant_name, display_name,
            reporting_currency, timezone,
            subscription_tier, max_users, data_retention_months,
            onboarding_status, contract_start_date, contract_end_date,
            created_at, updated_at
        ) VALUES (
            '{GETC_TENANT_ID}',
            'Global Energy Trading Company',
            'GETC',
            'USD',
            'Europe/London',
            'ENTERPRISE',
            50,
            36,
            'ACTIVE',
            '2026-01-01',
            '2029-12-31',
            NOW(), NOW()
        )
        ON CONFLICT (tenant_id) DO NOTHING
    """))


def _seed_tenant_configuration(conn) -> None:
    conn.execute(text(f"""
        INSERT INTO tenant_configurations (
            tenant_id,
            renewal_window_days,
            notice_deadline_alert_days,
            alert_channel,
            alert_assignee_strategy,
            under_utilised_threshold_pct,
            dormant_threshold_months,
            usage_decline_alert_pct,
            overlap_commodity_weight,
            overlap_market_weight,
            overlap_datatype_weight,
            overlap_critical_threshold,
            overlap_high_threshold,
            overlap_high_cost_threshold,
            overlap_critical_cost_threshold,
            overlap_medium_threshold,
            risk_weight_value,
            risk_weight_urgency,
            risk_weight_notice,
            risk_weight_dependency,
            risk_weight_alternative,
            volume_discount_impact_factor,
            escalation_days,
            fx_rate_source,
            cost_visibility_executive,
            data_ingestion_default_mode
        ) VALUES (
            '{GETC_TENANT_ID}',
            ARRAY[90, 60, 30],
            ARRAY[30, 14, 7, 0],
            'IN_APP',
            'CONTRACT_OWNER',
            50,
            3,
            25,
            0.45,
            0.30,
            0.25,
            75,
            60,
            100000.00,
            50000.00,
            40,
            0.25,
            0.25,
            0.20,
            0.15,
            0.15,
            0.85,
            7,
            'SYSTEM',
            'SUMMARY_ONLY',
            'APPEND'
        )
        ON CONFLICT (tenant_id) DO NOTHING
    """))


def _seed_users(conn) -> None:
    users = [
        (USER_ADMIN, "admin@getc.internal",           "GETC Admin",          "Tenant Administrator",  "TENANT_ADMIN"),
        (USER_DAVID, "david.chen@getc.internal",      "David Chen",          "Procurement Manager",   "PROCUREMENT_MANAGER"),
        (USER_EMILY, "emily.rodriguez@getc.internal", "Emily Rodriguez",     "Procurement Analyst",   "PROCUREMENT_ANALYST"),
        (USER_JOHN,  "john.matthews@getc.internal",   "John Matthews",       "Finance Reviewer",      "FINANCE_REVIEWER"),
        (USER_SARAH, "sarah.kim@getc.internal",       "Sarah Kim",           "Executive Viewer",      "EXECUTIVE_VIEWER"),
        (USER_MIKE,  "mike.thompson@getc.internal",   "Mike Thompson",       "Data User",             "DATA_USER"),
    ]
    for user_id, email, full_name, job_title, role_name in users:
        conn.execute(text(f"""
            INSERT INTO user_accounts (
                user_id, tenant_id, email, full_name, job_title,
                role_id, password_hash, is_active, created_at, updated_at
            )
            SELECT
                '{user_id}'::uuid,
                '{GETC_TENANT_ID}'::uuid,
                '{email}',
                '{full_name}',
                '{job_title}',
                r.role_id,
                '{PASSWORD_HASH}',
                true,
                NOW(), NOW()
            FROM roles r
            WHERE r.role_name = '{role_name}'
            ON CONFLICT (user_id) DO NOTHING
        """))


def run() -> None:
    engine = create_engine(DATABASE_URL)
    with engine.begin() as conn:
        conn.execute(text(f"SET LOCAL app.current_tenant_id = '{GETC_TENANT_ID}'"))
        _wipe(conn)
        _seed_tenant(conn)
        _seed_tenant_configuration(conn)
        _seed_users(conn)
        print(f"Seed complete — {APP_ENV} / GETC tenant {GETC_TENANT_ID}")
        print()
        print("Login credentials:")
        print("  admin@getc.internal             password123   TENANT_ADMIN")
        print("  david.chen@getc.internal        password123   PROCUREMENT_MANAGER")
        print("  emily.rodriguez@getc.internal   password123   PROCUREMENT_ANALYST")
        print("  john.matthews@getc.internal     password123   FINANCE_REVIEWER")
        print("  sarah.kim@getc.internal         password123   EXECUTIVE_VIEWER")
        print("  mike.thompson@getc.internal     password123   DATA_USER")


if __name__ == "__main__":
    run()
