"""
Master transactional test data seed — GETC demo/test tenant.

Architecture tier: tenant-scope test/demo data only.
  - Does NOT touch Alembic bootstrap rows (platform tenant, platform-admin, roles).
  - Does NOT touch vendor/product/taxonomy catalogue (ingestion owns those).
  - Pre-requisite: `alembic upgrade heads` AND ingestion pipeline have both run.

Usage:
  Local:   uv run python scripts/seed_test_data.py
  Railway: railway run python scripts/seed_test_data.py

Behaviour:
  - Wipes all GETC data (tenant + users + BUs + all transactional rows), then re-seeds.
  - Fully idempotent: safe to run as many times as needed.
  - APP_ENV guard prevents accidental execution in production.
"""

import hashlib
import json
import os
import sys
import uuid
from datetime import date, timedelta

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


# ── Deterministic UUID helper ─────────────────────────────────────────────────
# Private namespace for this application's seed data — fixed, never changed.
_SEED_NS = uuid.UUID("a1b2c3d4-e5f6-7890-abcd-ef1234567890")


def _uid(domain: int, seq: int) -> str:
    """Deterministic, RFC 4122-compliant seed UUID via UUID v5 (namespace + name → SHA-1).

    UUID v5 is the RFC 4122 standard mechanism for deterministic UUIDs.  Same
    inputs always produce the same output; the private namespace guarantees no
    collision with ingestion-generated (uuid4) or platform-bootstrap UUIDs.
    """
    return str(uuid.uuid5(_SEED_NS, f"{domain}:{seq}"))


# ── GETC tenant ───────────────────────────────────────────────────────────────
T = _uid(0, 1)  # Global Energy Trading Corporation (GETC) tenant UUID

# ── Users ─────────────────────────────────────────────────────────────────────
GETC_ADMIN = _uid(1, 1)  # Alice Tan — Tenant Admin
DAVID      = _uid(1, 2)  # David Chen — Procurement Manager
EMILY      = _uid(1, 3)  # Emily Rodriguez — Procurement Analyst
JOHN       = _uid(1, 4)  # John Matthews — Finance Reviewer
SARAH      = _uid(1, 5)  # Sarah Kim — Executive Viewer
MIKE       = _uid(1, 6)  # Mike Thompson — Data User

# ── Business Units ────────────────────────────────────────────────────────────
BU_COMMODITIES = _uid(2, 1)  # Global Commodities  (DIVISION, root)
BU_ENERGY      = _uid(2, 2)  # Energy Trading Desk (DESK, child of COMMODITIES)
BU_METALS      = _uid(2, 3)  # Metals & Mining     (DESK, child of COMMODITIES)
BU_FINANCE     = _uid(2, 4)  # Finance & Control   (DIVISION, root)
BU_FIN_REP     = _uid(2, 5)  # Financial Reporting (DEPARTMENT, child of FINANCE)
BU_RISK        = _uid(2, 6)  # Risk & Compliance   (DEPARTMENT, root)

# ── Contracts ─────────────────────────────────────────────────────────────────
CTR_BBG    = _uid(3, 1)
CTR_SPG    = _uid(3, 2)
CTR_PLATTS = _uid(3, 3)
CTR_WMAC   = _uid(3, 4)
CTR_KPLER  = _uid(3, 5)
CTR_ICIS   = _uid(3, 6)
CTR_ARGUS  = _uid(3, 7)

# ── Subscriptions ─────────────────────────────────────────────────────────────
SUB_BBG_TERM    = _uid(4, 1)   # Bloomberg Terminal
SUB_BBG_DATA    = _uid(4, 2)   # Bloomberg Data License
SUB_SPG         = _uid(4, 3)   # S&P Global Market Intelligence
SUB_PLATTS_OIL  = _uid(4, 4)   # Platts Oil Price Assessment
SUB_PLATTS_GAS  = _uid(4, 5)   # Platts Gas Assessment
SUB_WMAC        = _uid(4, 6)   # Wood Mackenzie Lens
SUB_KPLER       = _uid(4, 7)   # Kpler Commodities Tracker
SUB_ICIS        = _uid(4, 8)   # ICIS Chemical Business
SUB_ARGUS       = _uid(4, 9)   # Argus Crude Report

# ── Subscription User Assignments (referenced by attestation_campaign_recipients)
ASGN_DAVID_BBG    = _uid(6, 1)
ASGN_EMILY_BBG    = _uid(6, 2)
ASGN_MIKE_BBG     = _uid(6, 3)
ASGN_EMILY_PLATTS = _uid(6, 4)
ASGN_MIKE_PLATTS  = _uid(6, 5)
ASGN_DAVID_SPG        = _uid(6, 6)
ASGN_EMILY_PLATTS_GAS = _uid(6, 7)   # Emily Rodriguez — Platts Gas Assessment
ASGN_DAVID_ARGUS      = _uid(6, 8)   # David Chen — Argus Crude Report
ASGN_MIKE_ARGUS       = _uid(6, 9)   # Mike Thompson — Argus Crude Report

# ── Approval chains + requests (referenced by decisions)
CHAIN_SCENARIO = _uid(23, 1)
CHAIN_BUDGET   = _uid(23, 2)
CHAIN_CONTRACT = _uid(23, 3)
REQ_SCENARIO   = _uid(24, 1)
REQ_BUDGET     = _uid(24, 2)
REQ_SCENARIO2  = _uid(24, 3)   # APPROVED scenario request (Bloomberg renegotiation)
REQ_CONTRACT   = _uid(24, 4)   # IN_PROGRESS contract renewal approval (Platts)

# ── Scenario + playbooks ──────────────────────────────────────────────────────
SCEN_PLATTS       = _uid(21, 1)
SCEN_SPG_SEATS    = _uid(21, 2)   # DRAFT — Reduce S&P Global seat count 20 → 15
SCEN_BBG_RENEG    = _uid(21, 3)   # APPROVED — Bloomberg renewal renegotiation
SCEN_WMAC_CONSOL  = _uid(21, 6)   # DRAFT — Wood Mackenzie → consolidate onto S&P Global (Domain 2 validation)
PB_CONSOL   = _uid(26, 1)
PB_RENEWAL  = _uid(26, 2)
PB_COMPET   = _uid(26, 3)

# ── Vendor contacts (referenced by negotiation events)
CONTACT_BBG_AM    = _uid(29, 1)
CONTACT_PLATTS_AM = _uid(29, 2)
CONTACT_ARGUS_AM  = _uid(29, 3)

# ── Attestation campaigns
CAMP_Q1       = _uid(32, 1)
CAMP_PRERENEW = _uid(32, 2)
CAMP_DRAFT    = _uid(32, 3)   # DRAFT campaign (Wood Mackenzie + Kpler)

# ── Overlap analyses (referenced by overlap_coverage_details)
OVL_BBG_PLATTS   = _uid(18, 1)
OVL_SPG_KPLER    = _uid(18, 2)
OVL_PLATTS_ARGUS = _uid(18, 3)
OVL_WMAC_ICIS    = _uid(18, 4)   # LOW severity — Wood Mackenzie vs ICIS

# ── Benchmark aggregate IDs (platform-global, no tenant_id)
BA_BBG_TERM      = _uid(20, 1)
BA_SPG           = _uid(20, 2)
BA_PLATTS_OIL    = _uid(20, 3)

# ── Additional approval requests (status coverage) ────────────────────────────
REQ_PENDING  = _uid(24, 5)   # PENDING  — S&P Global Seat Reduction (awaiting step-1 decision)
REQ_REJECTED = _uid(24, 6)   # REJECTED — FY2025 budget amendment (rejected by Finance)

# ── Additional attestation campaign (lifecycle coverage) ─────────────────────
CAMP_CLOSED  = _uid(32, 4)   # CLOSED   — Q4 2025 Bloomberg + Platts usage review (100% complete)

# ── Historical contracts (ContractStatus full-spectrum coverage) ──────────────
CTR_SPG_OLD  = _uid(3, 8)    # EXPIRED   — S&P Global 2022-2023 (superseded by CTR_SPG)
CTR_BBG_OLD  = _uid(3, 9)    # RENEWED   — Bloomberg 2020-2022 (auto-renewed into CTR_BBG)
CTR_ICIS_OLD = _uid(3, 10)   # TERMINATED — ICIS early-terminated 2021-2022

# ── Implemented scenario (ScenarioStatus full-spectrum coverage) ──────────────
SCEN_ICIS_SEATS = _uid(21, 4)  # IMPLEMENTED — ICIS seat reduction 5→3 (realised $28K savings)

# ── Instantiated playbooks ────────────────────────────────────────────────────
INST_BBG_RENEWAL   = _uid(40, 1)   # Standard Renewal vs Bloomberg   — IN_PROGRESS (4/7 steps done)
INST_PLATTS_CONSOL = _uid(40, 2)   # Vendor Consolidation vs Platts  — COMPLETED   (10/10 steps done)
INST_ARGUS_COMPET  = _uid(40, 3)   # Competitive Bid vs Argus Media  — NOT_STARTED (0/10 steps, several past-due)
INST_ICIS_RENEWAL  = _uid(40, 4)   # Standard Renewal vs ICIS        — IN_PROGRESS (1/7 steps done)


# ── Vendor + product names expected from ingestion ────────────────────────────
_VENDOR_NAMES = [
    "Bloomberg", "S&P Global", "Platts", "Wood Mackenzie",
    "Kpler", "ICIS", "Argus Media",
]

_PRODUCT_LOOKUPS = [
    ("Bloomberg",      "Bloomberg Terminal"),
    ("Bloomberg",      "Bloomberg Data License"),
    ("S&P Global",     "S&P Global Market Intelligence"),
    ("Platts",         "Platts Oil Price Assessment"),
    ("Platts",         "Platts Gas Assessment"),
    ("Wood Mackenzie", "Wood Mackenzie Lens"),
    ("Kpler",          "Kpler Commodities Tracker"),
    ("ICIS",           "ICIS Chemical Business"),
    ("Argus Media",    "Argus Crude Report"),
]


# ── Catalogue lookup ──────────────────────────────────────────────────────────

def _lookup_catalogue(conn) -> tuple[dict, dict]:
    """
    Query vendor and product UUIDs from ingestion-managed catalogue tables.
    Returns:
        vendors:  {vendor_name: uuid_str}
        products: {"VendorName/ProductName": uuid_str}
    Fails fast with a descriptive error if any name is missing.
    """
    rows = conn.execute(
        text("SELECT vendor_id::text, vendor_name FROM vendors WHERE vendor_name = ANY(:names)"),
        {"names": _VENDOR_NAMES},
    ).fetchall()

    vendors = {row[1]: row[0] for row in rows}
    missing = [n for n in _VENDOR_NAMES if n not in vendors]
    if missing:
        raise RuntimeError(
            "Vendor catalogue is incomplete — run ingestion before seeding.\n"
            "Missing vendors:\n" + "\n".join(f"  - {n}" for n in missing)
        )

    products: dict[str, str] = {}
    for vname, pname in _PRODUCT_LOOKUPS:
        row = conn.execute(
            text(
                "SELECT product_id::text FROM vendor_products "
                "WHERE vendor_id = CAST(:vid AS uuid) AND product_name = :pname"
            ),
            {"vid": vendors[vname], "pname": pname},
        ).fetchone()
        if row is None:
            raise RuntimeError(
                f"Product not found — run ingestion before seeding.\n"
                f"Missing: '{pname}' for vendor '{vname}'"
            )
        products[f"{vname}/{pname}"] = row[0]

    return vendors, products


def _lookup_roles(conn) -> dict[str, str]:
    """Return {role_name: role_id_str} for all system roles."""
    rows = conn.execute(
        text("SELECT role_id::text, role_name FROM roles WHERE is_system_role = true")
    ).fetchall()
    return {row[1]: row[0] for row in rows}


# ── Wipe ──────────────────────────────────────────────────────────────────────

def _wipe(conn, products: dict[str, str]) -> None:
    """
    Delete all GETC transactional data in FK-safe order (leaf tables first).
    Includes the GETC tenant entity itself, users, and business units.
    Does NOT touch Alembic bootstrap rows or the ingestion catalogue.

    Resolves the live GETC tenant UUID dynamically (by tenant_name) so that
    re-seeding is safe even when the _uid() helper produces a different UUID
    than what was previously stored (e.g. after a UUID generation algorithm change).
    """
    # Resolve the live UUID for the GETC tenant — may differ from the module-level
    # T constant if the seed UUID algorithm has changed since the last seed run.
    row = conn.execute(
        text("SELECT tenant_id FROM tenants WHERE tenant_name = 'GETC'")
    ).fetchone()
    live_tid = str(row[0]) if row else T

    # Step A — tables without tenant_id (scoped by FK to GETC-owned parent rows)
    # overlap_cluster_pairs has no tenant_id and its overlap_id FK has no CASCADE;
    # must be deleted before overlap_analyses (and overlap_clusters).
    conn.execute(text(f"""
        DELETE FROM overlap_cluster_pairs
        WHERE overlap_id IN (
            SELECT overlap_id FROM overlap_analyses
            WHERE tenant_id = '{live_tid}'
        )
    """))
    conn.execute(text(f"""
        DELETE FROM overlap_coverage_details
        WHERE overlap_id IN (
            SELECT overlap_id FROM overlap_analyses
            WHERE tenant_id = '{live_tid}'
        )
    """))

    # Wipe benchmark_aggregates only for products GETC contributed to
    _contributed_products = [
        products["Bloomberg/Bloomberg Terminal"],
        products["Bloomberg/Bloomberg Data License"],
        products["S&P Global/S&P Global Market Intelligence"],
        products["Platts/Platts Oil Price Assessment"],
    ]
    for pid in _contributed_products:
        conn.execute(
            text("DELETE FROM benchmark_aggregates WHERE product_id = CAST(:pid AS uuid)"),
            {"pid": pid},
        )

    # Step B — all tenant-scoped tables, leaf → root
    for table in [
        # Job infrastructure (no tenant FK — delete all rows safely)
        "job_runs",
        "scheduled_jobs",
        # Phase 11 portfolio insights (leaf — no FKs from other tenant tables)
        "actionable_insights",
        "vendor_risk_scores",
        "tenant_subscription_embeddedness",
        "tenant_scoring_config_history",
        "tenant_scoring_configs",
        "tenant_embeddedness_weight_overrides",
        "tenant_criticality_weight_overrides",
        "approval_decisions",
        "attestation_campaign_recipients",
        "attestation_responses",
        "attestation_campaigns",
        "approval_requests",
        "approval_chains",
        "scenario_actions",
        "negotiation_outcomes",
        "negotiation_events",
        "instantiated_playbook_steps",
        "instantiated_playbooks",
        "negotiation_playbooks",
        "overlap_analyses",
        "overlap_clusters",
        "renewal_milestones",
        "spend_forecasts",
        "budget_allocations",
        "subscription_cost_components",
        "subscription_cost_histories",
        "usage_metrics",
        "usage_records",
        "subscription_user_assignments",
        "subscription_dependencies",
        "benchmark_contributions",
        "tenant_benchmark_profiles",
        "tenant_fx_rates",
        "contract_escalation_terms",
        "contract_clauses",
        "optimisation_scenarios",
    ]:
        conn.execute(text(f"DELETE FROM {table} WHERE tenant_id = '{live_tid}'"))

    # spend_forecasts FK is on subscription_id — delete by subquery before subscriptions.
    # The tenant_id filter alone may not catch all rows on Railway (schema version differences).
    conn.execute(text(f"""
        DELETE FROM spend_forecasts
        WHERE subscription_id IN (
            SELECT subscription_id FROM subscriptions WHERE tenant_id = '{live_tid}'
        )
    """))

    for table in ["subscriptions", "contracts"]:
        conn.execute(text(f"DELETE FROM {table} WHERE tenant_id = '{live_tid}'"))

    # Step C — operational tables
    for table in [
        "vendor_contacts",
        "vendor_relationship_scores",
        "tenant_vendor_notes",
        "audit_logs",
        "notifications",
        "report_exports",
        "data_ingestion_batches",
    ]:
        conn.execute(text(f"DELETE FROM {table} WHERE tenant_id = '{live_tid}'"))

    # Step D — tenant configuration (PK = tenant_id)
    conn.execute(text(f"DELETE FROM tenant_configurations WHERE tenant_id = '{live_tid}'"))

    # Step E — business units: children first (FK parent_unit_id would block root delete)
    conn.execute(text(f"DELETE FROM business_units WHERE tenant_id = '{live_tid}' AND parent_unit_id IS NOT NULL"))
    conn.execute(text(f"DELETE FROM business_units WHERE tenant_id = '{live_tid}'"))

    # Step E2 — catch notifications cross-assigned to this tenant's users from other tenants
    conn.execute(text(f"""
        DELETE FROM notifications
        WHERE assigned_to IN (
            SELECT user_id FROM user_accounts WHERE tenant_id = '{live_tid}'
        )
    """))

    # Step F — users
    conn.execute(text(f"DELETE FROM user_accounts WHERE tenant_id = '{live_tid}'"))

    # Step G — GETC tenant row itself
    conn.execute(text(f"DELETE FROM tenants WHERE tenant_id = '{live_tid}'"))


# ── Seed functions ────────────────────────────────────────────────────────────

def _seed_tenant(conn) -> None:
    conn.execute(text(f"""
        INSERT INTO tenants (
            tenant_id, tenant_name, display_name, industry_sector,
            reporting_currency, timezone, subscription_tier,
            max_users, max_tracked_subscriptions, onboarding_status,
            contract_start_date, contract_end_date, billing_email,
            data_retention_months, created_at, updated_at
        ) VALUES (
            '{T}',
            'GETC', 'Global Energy Trading Corporation', 'Energy & Commodities',
            'USD', 'Asia/Singapore', 'ENTERPRISE',
            50, 100, 'ACTIVE',
            '2024-01-01', '2027-12-31', 'procurement@getc.internal',
            60, NOW(), NOW()
        ) ON CONFLICT DO NOTHING
    """))


def _seed_users(conn, roles: dict[str, str]) -> None:
    # bcrypt hash for "password123" — shared dev password for all seed users.
    # Same hash as other demo tenants (Acme, Globex) so the dev experience is consistent.
    _DEV_PW = "$2b$12$FO3.UhqU41nik8NaCFJR0u9pLjXz1FgGlANl/VQb94A40K2.Vm6ki"
    rows = [
        (GETC_ADMIN, "admin@getc.internal",          "Alice Tan",         "Tenant Administrator",   "TENANT_ADMIN",        "Mitsui & Co. (Malaysia) Sdn. Bhd."),
        (DAVID,      "david.chen@getc.internal",      "David Chen",        "Procurement Manager",    "PROCUREMENT_MANAGER", "MITSUI & CO. (AUSTRALIA) LTD., Melbourne Office"),
        (EMILY,      "emily.rodriguez@getc.internal", "Emily Rodriguez",   "Procurement Analyst",    "PROCUREMENT_ANALYST", "P T. MITSUI INDONESIA Surabaya Branch"),
        (JOHN,       "john.matthews@getc.internal",   "John Matthews",     "Finance Reviewer",       "FINANCE_REVIEWER",    "Mitsui & Co.(Asia Pacific) Pte. Ltd."),
        (SARAH,      "sarah.kim@getc.internal",       "Sarah Kim",         "VP Commodities Trading", "EXECUTIVE_VIEWER",    "Mitsui & Co. (Malaysia) Sdn. Bhd."),
        (MIKE,       "mike.thompson@getc.internal",   "Mike Thompson",     "Senior Trader",          "DATA_USER",           "MITSUI & CO. (AUSTRALIA) LTD., Melbourne Office"),
    ]
    for uid, email, name, title, role_name, office in rows:
        role_id = roles[role_name]
        conn.execute(text(f"""
            INSERT INTO user_accounts (
                user_id, tenant_id, email, full_name, job_title,
                role_id, password_hash, is_active, office_location, created_at, updated_at
            ) VALUES (
                '{uid}', '{T}', :email, :name, :title,
                CAST(:role_id AS uuid), :pw, true, :office, NOW(), NOW()
            ) ON CONFLICT DO NOTHING
        """), {"email": email, "name": name, "title": title, "role_id": role_id, "pw": _DEV_PW, "office": office})


def _seed_business_units(conn) -> None:
    # Roots first (parent_unit_id IS NULL)
    roots = [
        (BU_COMMODITIES, None,           "Global Commodities",   "COMM",   "DIVISION"),
        (BU_FINANCE,     None,           "Finance & Control",    "FIN",    "DIVISION"),
        (BU_RISK,        None,           "Risk & Compliance",    "RISK",   "DEPARTMENT"),
    ]
    for uid, parent, name, code, utype in roots:
        conn.execute(text(f"""
            INSERT INTO business_units (
                business_unit_id, tenant_id, parent_unit_id, unit_name,
                unit_code, unit_type, is_active, created_at, updated_at
            ) VALUES (
                '{uid}', '{T}', NULL, :name, :code, :utype, true, NOW(), NOW()
            ) ON CONFLICT DO NOTHING
        """), {"name": name, "code": code, "utype": utype})

    # Children (parent_unit_id IS NOT NULL)
    children = [
        (BU_ENERGY,  BU_COMMODITIES, "Energy Trading Desk",  "ENERGY", "DESK"),
        (BU_METALS,  BU_COMMODITIES, "Metals & Mining Desk", "METALS", "DESK"),
        (BU_FIN_REP, BU_FINANCE,     "Financial Reporting",  "FINREP", "DEPARTMENT"),
    ]
    for uid, parent, name, code, utype in children:
        conn.execute(text(f"""
            INSERT INTO business_units (
                business_unit_id, tenant_id, parent_unit_id, unit_name,
                unit_code, unit_type, is_active, created_at, updated_at
            ) VALUES (
                '{uid}', '{T}', '{parent}', :name, :code, :utype, true, NOW(), NOW()
            ) ON CONFLICT DO NOTHING
        """), {"name": name, "code": code, "utype": utype})


def _seed_tenant_config(conn) -> None:
    conn.execute(text(f"""
        INSERT INTO tenant_configurations (
            tenant_id,
            renewal_window_days, notice_deadline_alert_days,
            alert_channel, alert_assignee_strategy,
            under_utilised_threshold_pct, dormant_threshold_months, usage_decline_alert_pct,
            overlap_commodity_weight, overlap_market_weight, overlap_datatype_weight,
            overlap_critical_threshold, overlap_high_threshold, overlap_medium_threshold,
            overlap_high_cost_threshold, overlap_critical_cost_threshold,
            risk_weight_value, risk_weight_urgency, risk_weight_notice,
            risk_weight_dependency, risk_weight_alternative,
            volume_discount_impact_factor, escalation_days,
            tco_retraining_pct, tco_expansion_premium_pct, cpi_estimate_pct,
            fx_rate_source, cost_visibility_executive, data_ingestion_default_mode,
            survey_notification_channel,
            created_at, updated_at
        ) VALUES (
            '{T}',
            '{{90,60,30}}', '{{30,14,7,0}}',
            'IN_APP', 'CONTRACT_OWNER',
            50, 3, 25,
            0.45, 0.30, 0.25,
            75, 60, 40,
            400000.00, 200000.00,
            0.25, 0.25, 0.20, 0.15, 0.15,
            0.85, 7,
            0.100, 0.150, 2.50,
            'SYSTEM', 'SUMMARY_ONLY', 'APPEND',
            'IN_APP',
            NOW(), NOW()
        ) ON CONFLICT (tenant_id) DO NOTHING
    """))


def _seed_vendor_contacts(conn, vendors: dict) -> None:
    contacts = [
        (CONTACT_BBG_AM,    "Bloomberg",    "James Wu",        "Account Manager",    "james.wu@bloomberg.net",    "ACCOUNT_MANAGER", True),
        (CONTACT_PLATTS_AM, "Platts",       "Sandra Okafor",   "Account Manager",    "sokafor@platts.com",        "ACCOUNT_MANAGER", True),
        (CONTACT_ARGUS_AM,  "Argus Media",  "Tom Eriksson",    "Sales Director",     "t.eriksson@argusmedia.com", "SALES_DIRECTOR",  True),
        (_uid(29, 4),       "S&P Global",   "Lisa Park",       "Account Manager",    "lisa.park@spglobal.com",    "ACCOUNT_MANAGER", True),
        (_uid(29, 5),       "Wood Mackenzie","Oliver Reid",     "Account Director",   "o.reid@woodmac.com",        "ACCOUNT_MANAGER", True),
        (_uid(29, 6),       "Kpler",        "Fatima Nour",     "Customer Success",   "f.nour@kpler.com",          "SUPPORT",         False),
        (_uid(29, 7),       "ICIS",         "Barry Simmons",   "Account Manager",    "b.simmons@icis.com",        "ACCOUNT_MANAGER", True),
    ]
    for cid, vname, name, title, email, role, is_primary in contacts:
        vid = vendors[vname]
        conn.execute(text(f"""
            INSERT INTO vendor_contacts (
                contact_id, tenant_id, vendor_id, contact_name, contact_title,
                contact_email, contact_role, is_primary, is_active,
                created_at, updated_at
            ) VALUES (
                '{cid}', '{T}', CAST(:vid AS uuid), :name, :title,
                :email, :role, :is_primary, true,
                NOW(), NOW()
            ) ON CONFLICT DO NOTHING
        """), {"vid": vid, "name": name, "title": title, "email": email,
               "role": role, "is_primary": is_primary})


def _seed_vendor_relationship_scores(conn, vendors: dict) -> None:
    scores = [
        (_uid(30, 1), "Bloomberg",      "2025-11-15", DAVID, 4, 4, 3, 5, 4, "CRITICAL"),
        (_uid(30, 2), "S&P Global",     "2025-11-15", DAVID, 4, 4, 4, 4, 4, "CRITICAL"),
        (_uid(30, 3), "Platts",         "2025-10-01", EMILY, 3, 3, 4, 4, 3, "IMPORTANT"),
        (_uid(30, 4), "Wood Mackenzie", "2025-10-01", EMILY, 4, 4, 5, 4, 4, "IMPORTANT"),
        (_uid(30, 5), "Kpler",          "2025-09-01", EMILY, 4, 5, 4, 4, 4, "STANDARD"),
        (_uid(30, 6), "ICIS",           "2025-09-01", EMILY, 3, 3, 4, 3, 3, "STANDARD"),
        (_uid(30, 7), "Argus Media",    "2025-10-01", EMILY, 4, 4, 4, 4, 4, "STANDARD"),
    ]
    for sid, vname, adate, assessor, overall, resp, flex, qual, val, importance in scores:
        vid = vendors[vname]
        conn.execute(text(f"""
            INSERT INTO vendor_relationship_scores (
                score_id, tenant_id, vendor_id, assessment_date, assessed_by,
                overall_score, responsiveness_score, flexibility_score,
                product_quality_score, value_for_money_score, strategic_importance,
                created_at, updated_at
            ) VALUES (
                '{sid}', '{T}', CAST(:vid AS uuid), :adate, '{assessor}',
                :overall, :resp, :flex, :qual, :val, :importance,
                NOW(), NOW()
            ) ON CONFLICT DO NOTHING
        """), {"vid": vid, "adate": adate, "overall": overall, "resp": resp,
               "flex": flex, "qual": qual, "val": val, "importance": importance})


def _seed_tenant_vendor_notes(conn, vendors: dict) -> None:
    notes = [
        (_uid(31, 1), "Bloomberg",   "NEGOTIATION_HISTORY",
         "Achieved 8% discount in 2024 renewal by presenting Refinitiv Eikon as BATNA. "
         "Bloomberg AM James Wu has approval authority up to 10% without escalation."),
        (_uid(31, 2), "Bloomberg",   "RELATIONSHIP_QUALITY",
         "Dedicated account team highly responsive. Annual exec briefing scheduled Q1."),
        (_uid(31, 3), "Platts",      "NEGOTIATION_HISTORY",
         "2023 renewal was difficult — vendor refused to budge on list price. "
         "Leverage: consolidation risk if Argus + BBG Terminal covers all use cases."),
        (_uid(31, 4), "Platts",      "INTERNAL_RATING",
         "Usage declining in Energy Desk since Bloomberg Terminal coverage improved. "
         "Consider non-renewal of gas assessment subscription at next cycle."),
        (_uid(31, 5), "Wood Mackenzie", "GENERAL",
         "Strong upstream & midstream analytics. No viable alternative for M&A screening."),
    ]
    for nid, vname, ntype, content in notes:
        vid = vendors[vname]
        conn.execute(text(f"""
            INSERT INTO tenant_vendor_notes (
                note_id, tenant_id, vendor_id, note_type, note_content,
                created_by, created_at, updated_at
            ) VALUES (
                '{nid}', '{T}', CAST(:vid AS uuid), :ntype, :content,
                '{DAVID}', NOW(), NOW()
            ) ON CONFLICT DO NOTHING
        """), {"vid": vid, "ntype": ntype, "content": content})


def _seed_contracts(conn, vendors: dict) -> None:
    rows = [
        # (cid, vname, ref, status, start, end, acv, total, currency, payment_freq,
        #  auto_renew, arm_months, notice_days, notice_deadline, owner_id)
        (CTR_BBG,    "Bloomberg",      "GETC-BBG-2023",   "EXPIRING",  "2023-01-01", "2026-06-30",
         450000, 1350000, "USD", "ANNUAL",    True,  12,   90, "2026-04-01", DAVID),
        (CTR_SPG,    "S&P Global",     "GETC-SPG-2024",   "ACTIVE",    "2024-01-01", "2026-12-31",
         280000, 560000,  "USD", "ANNUAL",    False, None, 60, None,       EMILY),
        (CTR_PLATTS, "Platts",         "GETC-PLT-2023",   "EXPIRING",  "2023-06-01", "2026-08-01",
         180000, 540000,  "USD", "ANNUAL",    True,  12,   60, "2026-06-02", EMILY),
        (CTR_WMAC,   "Wood Mackenzie", "GETC-WMAC-2024",  "ACTIVE",    "2024-03-01", "2027-02-28",
         220000, 660000,  "USD", "ANNUAL",    False, None, 90, None,       DAVID),
        (CTR_KPLER,  "Kpler",          "GETC-KPL-2025",   "ACTIVE",    "2025-01-01", "2027-12-31",
         95000,  190000,  "USD", "SEMI_ANNUAL", False, None, 60, None,    EMILY),
        (CTR_ICIS,   "ICIS",           "GETC-ICIS-2023",  "EXPIRING",  "2023-09-01", "2026-07-15",
         75000,  225000,  "USD", "ANNUAL",    False, None, 60, "2026-05-16", EMILY),
        (CTR_ARGUS,  "Argus Media",    "GETC-ARG-2024",   "EXPIRING",  "2024-06-01", "2026-06-30",
         85000,  170000,  "USD", "ANNUAL",    True,  12,   60, "2026-04-30", EMILY),
        # Historical contracts — status coverage (no active subscriptions)
        (CTR_SPG_OLD,  "S&P Global",  "GETC-SPG-2022",   "EXPIRED",   "2022-01-01", "2023-12-31",
         260000, 520000,  "USD", "ANNUAL",    False, None, 60, None,         EMILY),
        (CTR_BBG_OLD,  "Bloomberg",   "GETC-BBG-2020",   "RENEWED",   "2020-01-01", "2022-12-31",
         380000, 1140000, "USD", "ANNUAL",    True,  12,   90, None,         DAVID),
        (CTR_ICIS_OLD, "ICIS",        "GETC-ICIS-2021",  "TERMINATED","2021-03-01", "2023-02-28",
         65000,  130000,  "USD", "ANNUAL",    False, None, 60, None,         EMILY),
    ]
    for (cid, vname, ref, status, start, end,
         acv, total, currency, pfreq, auto_renew,
         arm, notice, notice_dl, owner) in rows:
        vid = vendors[vname]
        notice_dl_sql = f"'{notice_dl}'" if notice_dl else "NULL"
        arm_sql = str(arm) if arm else "NULL"
        notice_sql = str(notice) if notice else "NULL"
        conn.execute(text(f"""
            INSERT INTO contracts (
                contract_id, tenant_id, vendor_id, contract_reference,
                contract_status, contract_start_date, contract_end_date,
                total_contract_value, annual_contract_value, currency_code,
                payment_frequency, auto_renewal, auto_renewal_term_months,
                notice_period_days, notice_deadline_date,
                ownership_role, internal_owner_id,
                created_at, updated_at
            ) VALUES (
                '{cid}', '{T}', CAST(:vid AS uuid), :ref,
                :status, :start, :end,
                {total}, {acv}, :currency,
                :pfreq, :auto_renew, {arm_sql},
                {notice_sql}, {notice_dl_sql},
                'RESPONSIBLE', '{owner}',
                NOW(), NOW()
            ) ON CONFLICT DO NOTHING
        """), {"vid": vid, "ref": ref, "status": status, "start": start,
               "end": end, "currency": currency, "pfreq": pfreq,
               "auto_renew": auto_renew})


def _seed_escalation_terms(conn) -> None:
    rows = [
        (_uid(8, 1), CTR_BBG,    "FIXED_PERCENTAGE", 4.00, None, 7.00, None),
        (_uid(8, 2), CTR_SPG,    "CPI_PLUS",         None, 1.50, 6.00, 0.00),
        (_uid(8, 3), CTR_PLATTS, "FIXED_PERCENTAGE", 5.00, None, 8.00, None),
        (_uid(8, 4), CTR_WMAC,   "NEGOTIATED",       None, None, 5.00, None),
        (_uid(8, 5), CTR_ARGUS,  "FIXED_PERCENTAGE", 4.50, None, 7.00, None),
        (_uid(8, 6), CTR_KPLER,  "FIXED_PERCENTAGE", 3.50, None, 6.00, None),
        (_uid(8, 7), CTR_ICIS,   "FIXED_PERCENTAGE", 3.00, None, 5.00, None),
    ]
    for eid, cid, etype, fixed, cpi_spread, cap, floor in rows:
        fixed_sql  = str(fixed)      if fixed      is not None else "NULL"
        cpi_sql    = str(cpi_spread) if cpi_spread is not None else "NULL"
        cap_sql    = str(cap)        if cap        is not None else "NULL"
        floor_sql  = str(floor)      if floor      is not None else "NULL"
        conn.execute(text(f"""
            INSERT INTO contract_escalation_terms (
                escalation_term_id, tenant_id, contract_id,
                escalation_type, fixed_rate_pct, cpi_spread_pct, cap_pct, floor_pct,
                applies_from_year, created_at, updated_at
            ) VALUES (
                '{eid}', '{T}', '{cid}',
                :etype, {fixed_sql}, {cpi_sql}, {cap_sql}, {floor_sql},
                2, NOW(), NOW()
            ) ON CONFLICT DO NOTHING
        """), {"etype": etype})


def _seed_clauses(conn) -> None:
    rows = [
        (_uid(9, 1),  CTR_BBG,    "TERMINATION_FOR_CONVENIENCE",
         "90-day written notice required to terminate without penalty.", True,  "CRITICAL"),
        (_uid(9, 2),  CTR_BBG,    "DATA_RIGHTS",
         "Derived data and models built on Bloomberg data permitted for internal use only.",
         False, "IMPORTANT"),
        (_uid(9, 3),  CTR_SPG,    "AUDIT_RIGHTS",
         "GETC has right to audit seat usage with 30-day notice.", True,  "INFORMATIONAL"),
        (_uid(9, 4),  CTR_PLATTS, "AUTO_RENEWAL",
         "Contract auto-renews for 12 months if notice not given by 30 April.", False, "CRITICAL"),
        (_uid(9, 5),  CTR_PLATTS, "PRICE_PROTECTION",
         "No MFN clause. Vendor retains full list-price increase rights.", False, "IMPORTANT"),
        (_uid(9, 6),  CTR_WMAC,   "MFN",
         "Most-favoured-nation pricing clause applies to renewal — vendor must match "
         "any lower price offered to comparable firm in same quarter.", True, "CRITICAL"),
        (_uid(9, 7),  CTR_ARGUS,  "TERMINATION_FOR_CONVENIENCE",
         "60-day written notice required to terminate without penalty.", True, "CRITICAL"),
        (_uid(9, 8),  CTR_ICIS,   "AUTO_RENEWAL",
         "Contract auto-renews for 12 months if notice not given by 31 May.", False, "CRITICAL"),
        (_uid(9, 9),  CTR_KPLER,  "DATA_RIGHTS",
         "Kpler flow data may be used for internal analytics and trading only; "
         "no redistribution or resale permitted.", False, "IMPORTANT"),
    ]
    for cid, contract_id, ctype, summary, favorable, relevance in rows:
        conn.execute(text(f"""
            INSERT INTO contract_clauses (
                clause_id, tenant_id, contract_id,
                clause_type, clause_summary, is_favorable, renewal_relevance,
                created_at, updated_at
            ) VALUES (
                '{cid}', '{T}', '{contract_id}',
                :ctype, :summary, :favorable, :relevance,
                NOW(), NOW()
            ) ON CONFLICT DO NOTHING
        """), {"ctype": ctype, "summary": summary,
               "favorable": favorable, "relevance": relevance})


def _seed_subscriptions(conn, products: dict) -> None:
    p = products  # alias
    rows = [
        # (sub_id, ctr_id, prod_key, bu_id, status, seats, actual_users, acv, currency, method, per_seat, start_date, end_date, pricing_model, license_structure)
        # pricing_model / license_structure = tenant-negotiated actuals (p122); NULL = inherit product catalog default.
        # start_date / end_date must sit within the parent contract's span.
        (SUB_BBG_TERM,   CTR_BBG,    "Bloomberg/Bloomberg Terminal",
         BU_ENERGY,   "ACTIVE",         15, 13, 300000, "USD", "DIRECT",    20000.00, "2024-01-01", "2026-06-30", "PER_SEAT",    "NAMED_USER"),
        (SUB_BBG_DATA,   CTR_BBG,    "Bloomberg/Bloomberg Data License",
         BU_FIN_REP,  "ACTIVE",         None, None, 150000, "USD", "SHARED", None,     "2024-01-01", "2026-06-30", "TIERED",      "ENTERPRISE_WIDE"),
        (SUB_SPG,        CTR_SPG,    "S&P Global/S&P Global Market Intelligence",
         BU_COMMODITIES, "ACTIVE",   20, 17, 280000, "USD", "DIRECT",  14000.00,       "2024-01-01", "2026-12-31", "PER_SEAT",    "NAMED_USER"),
        (SUB_PLATTS_OIL, CTR_PLATTS, "Platts/Platts Oil Price Assessment",
         BU_ENERGY,   "PENDING_RENEWAL", 10, 7,  120000, "USD", "DIRECT", 12000.00,   "2024-01-01", "2026-08-01", "PER_DATASET", "INTERNAL_USE_ONLY"),
        (SUB_PLATTS_GAS, CTR_PLATTS, "Platts/Platts Gas Assessment",
         BU_METALS,   "PENDING_RENEWAL", 5, 4,   60000, "USD", "DIRECT", 12000.00,    "2024-01-01", "2026-08-01", "PER_DATASET", "INTERNAL_USE_ONLY"),
        (SUB_WMAC,       CTR_WMAC,   "Wood Mackenzie/Wood Mackenzie Lens",
         BU_COMMODITIES, "ACTIVE",   10, 9,  220000, "USD", "DIRECT",  22000.00,       "2024-03-01", "2026-12-31", "MODULE_BASED","ENTERPRISE_WIDE"),
        (SUB_KPLER,      CTR_KPLER,  "Kpler/Kpler Commodities Tracker",
         BU_ENERGY,   "ACTIVE",         None, None, 95000, "USD", "ENTERPRISE", None, "2025-01-01", "2026-12-31", "TIERED",      "INTERNAL_USE_ONLY"),
        (SUB_ICIS,       CTR_ICIS,   "ICIS/ICIS Chemical Business",
         BU_METALS,   "PENDING_RENEWAL", 5, 3,   75000, "EUR", "DIRECT", 15000.00,    "2024-01-01", "2026-07-15", "MODULE_BASED","INTERNAL_USE_ONLY"),
        (SUB_ARGUS,      CTR_ARGUS,  "Argus Media/Argus Crude Report",
         BU_RISK,     "ACTIVE",         None, None, 85000, "USD", "ENTERPRISE", None, "2024-06-01", "2026-06-30", "PER_DATASET", "INTERNAL_USE_ONLY"),
    ]
    for (sid, cid, prod_key, bu_id, status,
         seats, actual, acv, currency, method, per_seat, sdate, edate,
         pricing_model, license_structure) in rows:
        prod_id = p[prod_key]
        seats_sql   = str(seats)    if seats    is not None else "NULL"
        actual_sql  = str(actual)   if actual   is not None else "NULL"
        per_seat_sql = str(per_seat) if per_seat is not None else "NULL"
        conn.execute(text(f"""
            INSERT INTO subscriptions (
                subscription_id, tenant_id, contract_id, product_id, business_unit_id,
                vendor_id,
                subscription_status, licensed_seats, actual_users,
                annual_cost, currency_code, cost_allocation_method, per_seat_cost,
                start_date, end_date,
                pricing_model, license_structure,
                internal_owner_id, created_at, updated_at
            ) VALUES (
                '{sid}', '{T}', '{cid}', CAST(:prod_id AS uuid), '{bu_id}',
                (SELECT vendor_id FROM vendor_products WHERE product_id = CAST(:prod_id AS uuid)),
                :status, {seats_sql}, {actual_sql},
                {acv}, :currency, :method, {per_seat_sql},
                :sdate, :edate,
                :pricing_model, :license_structure,
                '{DAVID}', NOW(), NOW()
            ) ON CONFLICT DO NOTHING
        """), {"prod_id": prod_id, "status": status, "currency": currency, "method": method,
               "sdate": sdate, "edate": edate,
               "pricing_model": pricing_model, "license_structure": license_structure})


def _seed_cost_histories(conn) -> None:
    # All dates computed relative to today so entries always fall inside the
    # backend's 12-month rolling window. Monthly granularity.

    def _ms(offset: int) -> date:
        """First day of month `offset` months from today. offset=0 = current month."""
        today = date.today()
        total = today.year * 12 + (today.month - 1) + offset
        y, m = divmod(total, 12)
        return date(y, m + 1, 1)

    def _me(ms: date) -> date:
        """Last day of the month starting on ms."""
        nm = ms.month % 12 + 1
        ny = ms.year + (1 if ms.month == 12 else 0)
        return date(ny, nm, 1) - timedelta(days=1)

    def _row(uid_domain, uid_n, sub_id, mo, cost, curr, reason, pct, flag):
        ms = _ms(mo)
        return (uid_n, sub_id, ms, _me(ms), cost, curr, reason, pct, flag)

    # Each tuple: (uid_serial, sub_id, month_offset, annual_cost, currency,
    #              change_reason, change_pct, escalation_flag)
    # Only the FIRST month of a new cost tier carries change_reason / change_pct / flag;
    # all other months within that tier have reason=None, pct=None, flag=None.
    # (renewals/service.py filters .isnot(None) on change_percentage.)

    spec = [
        # Bloomberg Terminal: M-11→M-4 $285K NEW; M-3→M0 $300K ESCALATION 5.26
        *[_row(5,  1 + i, SUB_BBG_TERM,   -11 + i, 285000, "USD", "NEW" if i == 0 else None, None if i > 0 else None, None) for i in range(8)],
        *[_row(5,  9 + i, SUB_BBG_TERM,    -3 + i, 300000, "USD", "ESCALATION" if i == 0 else None, 5.26 if i == 0 else None, "ABOVE_MARKET" if i == 0 else None) for i in range(4)],

        # Bloomberg Data: M-11→M-7 $140K NEW; M-6→M0 $150K ESCALATION 7.14
        *[_row(5, 13 + i, SUB_BBG_DATA,   -11 + i, 140000, "USD", "NEW" if i == 0 else None, None, None) for i in range(5)],
        *[_row(5, 18 + i, SUB_BBG_DATA,    -6 + i, 150000, "USD", "ESCALATION" if i == 0 else None, 7.14 if i == 0 else None, "ABOVE_MARKET" if i == 0 else None) for i in range(7)],

        # S&P Global: M-11→M-4 $265K NEW; M-3→M0 $280K RENEWAL 5.66
        *[_row(5, 25 + i, SUB_SPG,        -11 + i, 265000, "USD", "NEW" if i == 0 else None, None, None) for i in range(8)],
        *[_row(5, 33 + i, SUB_SPG,         -3 + i, 280000, "USD", "RENEWAL" if i == 0 else None, 5.66 if i == 0 else None, "ABOVE_MARKET" if i == 0 else None) for i in range(4)],

        # Platts Oil: M-11→M-7 $112K NEW; M-6→M0 $120K ESCALATION 7.14
        *[_row(5, 37 + i, SUB_PLATTS_OIL, -11 + i, 112000, "USD", "NEW" if i == 0 else None, None, None) for i in range(5)],
        *[_row(5, 42 + i, SUB_PLATTS_OIL,  -6 + i, 120000, "USD", "ESCALATION" if i == 0 else None, 7.14 if i == 0 else None, "ABOVE_MARKET" if i == 0 else None) for i in range(7)],

        # Platts Gas: M-11→M-7 $56K NEW; M-6→M0 $60K ESCALATION 7.14
        *[_row(5, 49 + i, SUB_PLATTS_GAS, -11 + i,  56000, "USD", "NEW" if i == 0 else None, None, None) for i in range(5)],
        *[_row(5, 54 + i, SUB_PLATTS_GAS,  -6 + i,  60000, "USD", "ESCALATION" if i == 0 else None, 7.14 if i == 0 else None, "ABOVE_MARKET" if i == 0 else None) for i in range(7)],

        # Wood Mac: M-11→M-4 $210K NEW; M-3→M0 $220K RENEWAL 4.76
        *[_row(5, 61 + i, SUB_WMAC,       -11 + i, 210000, "USD", "NEW" if i == 0 else None, None, None) for i in range(8)],
        *[_row(5, 69 + i, SUB_WMAC,        -3 + i, 220000, "USD", "RENEWAL" if i == 0 else None, 4.76 if i == 0 else None, "NONE" if i == 0 else None) for i in range(4)],

        # Kpler: M-8→M0 $95K NEW only (9 months)
        *[_row(5, 73 + i, SUB_KPLER,       -8 + i,  95000, "USD", "NEW" if i == 0 else None, None, None) for i in range(9)],

        # ICIS: M-11→M-7 €70K NEW; M-6→M0 €75K RENEWAL 7.14
        *[_row(5, 82 + i, SUB_ICIS,        -11 + i,  70000, "EUR", "NEW" if i == 0 else None, None, None) for i in range(5)],
        *[_row(5, 87 + i, SUB_ICIS,         -6 + i,  75000, "EUR", "RENEWAL" if i == 0 else None, 7.14 if i == 0 else None, "ABOVE_MARKET" if i == 0 else None) for i in range(7)],

        # Argus: M-11→M-1 $82K NEW; M-0→M0 $85K ESCALATION 3.66
        *[_row(5, 94 + i, SUB_ARGUS,       -11 + i,  82000, "USD", "NEW" if i == 0 else None, None, None) for i in range(11)],
        *[_row(5, 105,    SUB_ARGUS,          0,     85000, "USD", "ESCALATION", 3.66, "NONE")],
    ]

    for (uid_n, sid, pstart, pend, acost, curr, reason, pct, flag) in spec:
        chid = _uid(5, uid_n)
        pct_sql  = str(pct)  if pct  is not None else "NULL"
        flag_sql = f"'{flag}'" if flag is not None else "NULL"
        reason_val = reason if reason is not None else None
        conn.execute(text(f"""
            INSERT INTO subscription_cost_histories (
                cost_history_id, tenant_id, subscription_id,
                period_start, period_end, annual_cost, currency_code,
                change_reason, change_percentage, escalation_flag, created_at
            ) VALUES (
                '{chid}', '{T}', '{sid}',
                :pstart, :pend, {acost}, :curr,
                :reason, {pct_sql}, {flag_sql}, NOW()
            ) ON CONFLICT DO NOTHING
        """), {"pstart": pstart, "pend": pend, "curr": curr, "reason": reason_val})


def _seed_user_assignments(conn) -> None:
    """
    Subscription user assignments — referenced by attestation_campaign_recipients,
    so specific assignment UUIDs are hardcoded as constants.
    """
    rows = [
        # (assignment_id, sub_id, identifier, name, email, dept, bu_id, adate, freq, primary, office_location)
        (ASGN_DAVID_BBG,    SUB_BBG_TERM,   "dchen",    "David Chen",        "david.chen@getc.internal",
         "Procurement", BU_ENERGY,   "2023-01-15", "DAILY",   True,  "Mitsui & Co.(Asia Pacific) Pte. Ltd."),
        (ASGN_EMILY_BBG,    SUB_BBG_TERM,   "erodriguez","Emily Rodriguez",  "emily.rodriguez@getc.internal",
         "Procurement", BU_ENERGY,   "2023-02-01", "WEEKLY",  False, "Mitsui & Co. (Malaysia) Sdn. Bhd."),
        (ASGN_MIKE_BBG,     SUB_BBG_TERM,   "mthompson", "Mike Thompson",    "mike.thompson@getc.internal",
         "Trading",     BU_ENERGY,   "2023-03-01", "DAILY",   False, "MITSUI & CO. (AUSTRALIA) LTD., Melbourne Office"),
        (ASGN_EMILY_PLATTS, SUB_PLATTS_OIL, "erodriguez","Emily Rodriguez",  "emily.rodriguez@getc.internal",
         "Procurement", BU_ENERGY,   "2023-06-15", "WEEKLY",  True,  "P T. MITSUI INDONESIA Surabaya Branch"),
        (ASGN_MIKE_PLATTS,  SUB_PLATTS_OIL, "mthompson", "Mike Thompson",    "mike.thompson@getc.internal",
         "Trading",     BU_ENERGY,   "2023-07-01", "MONTHLY", False, "Mitsui & Co.(Asia Pacific) Pte. Ltd."),
        (ASGN_DAVID_SPG,        SUB_SPG,        "dchen",     "David Chen",        "david.chen@getc.internal",
         "Procurement", BU_COMMODITIES, "2024-01-15", "WEEKLY",  True,  "Mitsui & Co. (Malaysia) Sdn. Bhd."),
        (ASGN_EMILY_PLATTS_GAS, SUB_PLATTS_GAS, "erodriguez","Emily Rodriguez",  "emily.rodriguez@getc.internal",
         "Procurement", BU_METALS,      "2023-06-15", "WEEKLY",  True,  "MITSUI & CO. (AUSTRALIA) LTD., Melbourne Office"),
        (ASGN_DAVID_ARGUS,      SUB_ARGUS,      "dchen",     "David Chen",        "david.chen@getc.internal",
         "Procurement", BU_RISK,         "2024-06-15", "MONTHLY", True,  "P T. MITSUI INDONESIA Surabaya Branch"),
        (ASGN_MIKE_ARGUS,       SUB_ARGUS,      "mthompson", "Mike Thompson",     "mike.thompson@getc.internal",
         "Trading",     BU_RISK,         "2024-07-01", "MONTHLY", False, "Mitsui & Co.(Asia Pacific) Pte. Ltd."),
    ]
    for (aid, sid, ident, name, email, dept, bu_id, adate, freq, is_primary, office_loc) in rows:
        conn.execute(text(f"""
            INSERT INTO subscription_user_assignments (
                assignment_id, tenant_id, subscription_id,
                user_identifier, user_name, user_email, user_department,
                business_unit_id, assigned_date, access_frequency, is_primary_user,
                last_access_date, user_office_location, created_at, updated_at
            ) VALUES (
                '{aid}', '{T}', '{sid}',
                :ident, :name, :email, :dept,
                '{bu_id}', :adate, :freq, :is_primary,
                '2026-03-20', :office_loc, NOW(), NOW()
            ) ON CONFLICT ON CONSTRAINT uq_subscription_user_assignment DO NOTHING
        """), {"ident": ident, "name": name, "email": email, "dept": dept,
               "adate": adate, "freq": freq, "is_primary": is_primary, "office_loc": office_loc})


def _seed_cost_components(conn) -> None:
    rows = [
        # (comp_id, sub_id, comp_type, desc, amount, currency, recurring, list_price, discount_pct, eff_from)
        (_uid(7, 1), SUB_BBG_TERM,   "BASE_LICENSE",
         "Bloomberg Terminal base licence (15 seats)", 255000, "USD", True, 300000, 15.00, "2024-01-01"),
        (_uid(7, 2), SUB_BBG_TERM,   "SUPPORT",
         "Bloomberg 24/7 dedicated support",            45000, "USD", True,  45000,  0.00, "2024-01-01"),
        (_uid(7, 3), SUB_BBG_DATA,   "DATA_FEED",
         "Bloomberg Data License – fixed income + FX", 150000, "USD", True, 175000, 14.29, "2024-01-01"),
        (_uid(7, 4), SUB_SPG,        "BASE_LICENSE",
         "S&P Global MI Platform (20 users)",          250000, "USD", True, 280000, 10.71, "2024-01-01"),
        (_uid(7, 5), SUB_SPG,        "PER_SEAT",
         "Additional analyst seats (5 overage)",        30000, "USD", True,  35000, 14.29, "2024-01-01"),
        (_uid(7, 6), SUB_PLATTS_OIL, "DATA_FEED",
         "Platts crude & products daily assessment",   110000, "USD", True, 130000, 15.38, "2024-06-01"),
        (_uid(7, 7), SUB_PLATTS_OIL, "SUPPORT",
         "Platts support & training bundle",            10000, "USD", True,  12000, 16.67, "2024-06-01"),
        (_uid(7, 8), SUB_WMAC,       "BASE_LICENSE",
         "Wood Mackenzie Lens – upstream module",      200000, "USD", True, 240000, 16.67, "2025-03-01"),
        (_uid(7, 9),  SUB_WMAC,       "DATA_FEED",
         "Wood Mackenzie LNG and refining data feed",      20000, "USD", True,  25000, 20.00, "2025-03-01"),
        (_uid(7, 10), SUB_PLATTS_GAS, "DATA_FEED",
         "Platts natural gas & LNG price assessments",     58000, "USD", True,  68000, 14.71, "2024-06-01"),
        (_uid(7, 11), SUB_KPLER,      "DATA_FEED",
         "Kpler commodity flow intelligence (API access)", 95000, "USD", True, 110000, 13.64, "2025-01-01"),
        (_uid(7, 12), SUB_ICIS,       "BASE_LICENSE",
         "ICIS Chemical Business — 5 user licences",      75000, "EUR", True,  90000, 16.67, "2024-09-01"),
        (_uid(7, 13), SUB_ARGUS,      "DATA_FEED",
         "Argus Crude Report — global enterprise licence", 85000, "USD", True, 100000, 15.00, "2025-06-01"),
    ]
    for (cid, sid, ctype, desc, amount, currency, recurring, list_price, disc, eff_from) in rows:
        conn.execute(text(f"""
            INSERT INTO subscription_cost_components (
                component_id, tenant_id, subscription_id,
                component_type, description, amount, currency_code,
                is_recurring, list_price, discount_pct, effective_from,
                created_at, updated_at
            ) VALUES (
                '{cid}', '{T}', '{sid}',
                :ctype, :desc, {amount}, :currency,
                :recurring, {list_price}, {disc}, :eff_from,
                NOW(), NOW()
            ) ON CONFLICT DO NOTHING
        """), {"ctype": ctype, "desc": desc, "currency": currency,
               "recurring": recurring, "eff_from": eff_from})


def _seed_dependencies(conn) -> None:
    rows = [
        # (did, sid, dtype, criticality, process, bu_id, sw_days, sw_cost, adate, assessor, alt_sub_id)
        (_uid(10, 1), SUB_BBG_TERM,   "PRICING_BENCHMARK",    "MISSION_CRITICAL",
         "Real-time commodity price feeds for daily P&L mark-to-market",
         BU_ENERGY,  90, None,   "2025-10-01", DAVID, None),
        (_uid(10, 2), SUB_BBG_TERM,   "TRADING_WORKFLOW",     "MISSION_CRITICAL",
         "Bloomberg execution management integration with trading desk OMS",
         BU_ENERGY, 180, 250000, "2025-10-01", DAVID, None),
        (_uid(10, 3), SUB_PLATTS_OIL, "REGULATORY_REQUIREMENT", "IMPORTANT",
         "Platts dated Brent assessment used in ISDA contractual benchmarks",
         BU_RISK,    60, 80000,  "2025-11-01", EMILY, SUB_ARGUS),  # Argus covers dated Brent
        (_uid(10, 4), SUB_WMAC,       "VALUATION_SOURCE",     "IMPORTANT",
         "Wood Mackenzie long-term price deck for asset valuation models",
         BU_FIN_REP, 120, 150000, "2025-10-01", EMILY, None),
        (_uid(10, 5), SUB_SPG,        "REPORTING_REQUIREMENT", "NICE_TO_HAVE",
         "S&P Global ESG scores used in sustainability reporting",
         BU_RISK,    30, None,   "2025-09-01", DAVID, None),
    ]
    for (did, sid, dtype, criticality, process, bu_id, sw_days, sw_cost, adate, assessor, alt_sub) in rows:
        sw_cost_sql = str(sw_cost) if sw_cost is not None else "NULL"
        alt_sub_sql = f"'{alt_sub}'" if alt_sub else "NULL"
        conn.execute(text(f"""
            INSERT INTO subscription_dependencies (
                dependency_id, tenant_id, subscription_id,
                dependency_type, criticality, dependent_process,
                dependent_business_unit_id, switchover_time_days, switchover_cost_estimate,
                alternative_subscription_id,
                last_assessed_date, assessed_by,
                created_at, updated_at
            ) VALUES (
                '{did}', '{T}', '{sid}',
                :dtype, :criticality, :process,
                '{bu_id}', {sw_days}, {sw_cost_sql},
                {alt_sub_sql},
                :adate, '{assessor}',
                NOW(), NOW()
            ) ON CONFLICT DO NOTHING
        """), {"dtype": dtype, "criticality": criticality, "process": process, "adate": adate})


def _seed_usage_records(conn) -> None:
    # Monthly records for M-5 to M0 (last 6 months) using relative date helpers.
    # ICIS must decline from ~40% (M-5→M-3) to ~20% (M-2→M0) to preserve the
    # decline alert in notifications/service.py.
    # Bloomberg Terminal: ~80% utilisation M-5→M-3, ~73% M-2→M0.

    def _ms(offset: int) -> date:
        today = date.today()
        total = today.year * 12 + (today.month - 1) + offset
        y, m = divmod(total, 12)
        return date(y, m + 1, 1)

    def _me(ms: date) -> date:
        nm = ms.month % 12 + 1
        ny = ms.year + (1 if ms.month == 12 else 0)
        return date(ny, nm, 1) - timedelta(days=1)

    rows = []
    serial = 1

    # Bloomberg Terminal — M-5→M-3: 80%, M-2→M0: 73.33%
    for i, mo in enumerate(range(-5, -2)):
        ms = _ms(mo)
        rows.append((_uid(11, serial), SUB_BBG_TERM, ms, _me(ms), "ACTIVE_USERS", 12, 15, 80.00, "VENDOR_REPORT"))
        serial += 1
    for mo in range(-2, 1):
        ms = _ms(mo)
        rows.append((_uid(11, serial), SUB_BBG_TERM, ms, _me(ms), "ACTIVE_USERS", 11, 15, 73.33, "VENDOR_REPORT"))
        serial += 1

    # ICIS — M-5→M-3: 40%, M-2→M0: 20% (decline triggers alert)
    for mo in range(-5, -2):
        ms = _ms(mo)
        rows.append((_uid(11, serial), SUB_ICIS, ms, _me(ms), "ACTIVE_USERS", 2, 5, 40.00, "VENDOR_REPORT"))
        serial += 1
    for mo in range(-2, 1):
        ms = _ms(mo)
        rows.append((_uid(11, serial), SUB_ICIS, ms, _me(ms), "ACTIVE_USERS", 1, 5, 20.00, "VENDOR_REPORT"))
        serial += 1

    # Other subscriptions — one record per month, M-2→M0
    others = [
        (SUB_BBG_DATA,   "API_CALLS",      4500000, None, None, "SYSTEM_TRACKED"),
        (SUB_SPG,        "ACTIVE_USERS",        15,   20, 75.00, "VENDOR_REPORT"),
        (SUB_PLATTS_OIL, "ACTIVE_USERS",         5,   10, 50.00, "VENDOR_REPORT"),
        (SUB_PLATTS_GAS, "ACTIVE_USERS",         3,    5, 60.00, "VENDOR_REPORT"),
        (SUB_WMAC,       "ACTIVE_USERS",         9,   10, 90.00, "VENDOR_REPORT"),
        (SUB_KPLER,      "API_CALLS",       820000, None, None, "SYSTEM_TRACKED"),
        (SUB_ARGUS,      "DATA_DOWNLOADS",     350, None, None, "VENDOR_REPORT"),
    ]
    for (sid, utype, val, lic, util, source) in others:
        for mo in range(-2, 1):
            ms = _ms(mo)
            rows.append((_uid(11, serial), sid, ms, _me(ms), utype, val, lic, util, source))
            serial += 1

    for (uid, sid, pstart, pend, utype, val, lic, util, source) in rows:
        lic_sql  = str(lic)  if lic  is not None else "NULL"
        util_sql = str(util) if util is not None else "NULL"
        conn.execute(text(f"""
            INSERT INTO usage_records (
                usage_record_id, tenant_id, subscription_id,
                period_start, period_end, usage_type, usage_value,
                licensed_capacity, utilisation_pct,
                data_source, confidence_level, created_at
            ) VALUES (
                '{uid}', '{T}', '{sid}',
                :pstart, :pend, :utype, {val},
                {lic_sql}, {util_sql},
                :source, 'HIGH', NOW()
            ) ON CONFLICT DO NOTHING
        """), {"pstart": pstart, "pend": pend, "utype": utype, "source": source})


def _seed_usage_metrics(conn) -> None:
    rows = [
        # (mid, sub_id, asgn_id, metric_type, period_type, period_date, value, source, bdim, bval)
        (_uid(12, 1), SUB_BBG_TERM, ASGN_DAVID_BBG,    "LOGIN_COUNT", "MONTHLY", "2026-02-28", 22, "SYSTEM_TRACKED", None, None),
        (_uid(12, 2), SUB_BBG_TERM, ASGN_EMILY_BBG,    "LOGIN_COUNT", "MONTHLY", "2026-02-28",  8, "SYSTEM_TRACKED", None, None),
        (_uid(12, 3), SUB_BBG_TERM, ASGN_MIKE_BBG,     "LOGIN_COUNT", "MONTHLY", "2026-02-28", 20, "SYSTEM_TRACKED", None, None),
        (_uid(12, 4), SUB_PLATTS_OIL, ASGN_EMILY_PLATTS, "LOGIN_COUNT", "MONTHLY", "2026-02-28", 4, "VENDOR_REPORT", None, None),
        (_uid(12, 5), SUB_PLATTS_OIL, ASGN_MIKE_PLATTS,  "LOGIN_COUNT", "MONTHLY", "2026-02-28", 6, "VENDOR_REPORT", None, None),
        (_uid(12, 6), SUB_SPG, ASGN_DAVID_SPG, "LOGIN_COUNT", "MONTHLY", "2026-02-28", 12, "VENDOR_REPORT", None, None),
        # PAGE_VIEWS with COMMODITY breakdown — populates the usage breakdown drill-down panel
        (_uid(12, 7),  SUB_BBG_TERM, ASGN_DAVID_BBG, "PAGE_VIEWS", "MONTHLY", "2026-02-28", 180, "SYSTEM_TRACKED", "COMMODITY", "Crude Oil"),
        (_uid(12, 8),  SUB_BBG_TERM, ASGN_DAVID_BBG, "PAGE_VIEWS", "MONTHLY", "2026-02-28",  85, "SYSTEM_TRACKED", "COMMODITY", "FX Rates"),
        (_uid(12, 9),  SUB_BBG_TERM, ASGN_MIKE_BBG,  "PAGE_VIEWS", "MONTHLY", "2026-02-28", 210, "SYSTEM_TRACKED", "COMMODITY", "Crude Oil"),
        (_uid(12, 10), SUB_SPG, ASGN_DAVID_SPG, "PAGE_VIEWS", "MONTHLY", "2026-02-28",  95, "SYSTEM_TRACKED", "ASSET_CLASS", "Equities"),
        (_uid(12, 11), SUB_SPG, ASGN_DAVID_SPG, "PAGE_VIEWS", "MONTHLY", "2026-02-28",  40, "SYSTEM_TRACKED", "ASSET_CLASS", "Fixed Income"),
        # Weekly login cadence for high-frequency users (LOGIN_COUNT, WEEKLY period)
        (_uid(12, 12), SUB_BBG_TERM, ASGN_DAVID_BBG, "LOGIN_COUNT", "WEEKLY", "2026-03-14",  6, "SYSTEM_TRACKED", None, None),
        (_uid(12, 13), SUB_BBG_TERM, ASGN_MIKE_BBG,  "LOGIN_COUNT", "WEEKLY", "2026-03-14",  5, "SYSTEM_TRACKED", None, None),
    ]
    for (mid, sid, asgn_id, mtype, ptype, pdate, val, source, bdim, bval) in rows:
        asgn_sql = f"'{asgn_id}'" if asgn_id else "NULL"
        conn.execute(text(f"""
            INSERT INTO usage_metrics (
                metric_id, tenant_id, subscription_id, user_assignment_id,
                metric_type, period_type, period_date, metric_value,
                data_source, confidence_level,
                breakdown_dimension, breakdown_value,
                created_at, updated_at
            ) VALUES (
                '{mid}', '{T}', '{sid}', {asgn_sql},
                :mtype, :ptype, :pdate, {val},
                :source, 'HIGH',
                :bdim, :bval,
                NOW(), NOW()
            ) ON CONFLICT DO NOTHING
        """), {"mtype": mtype, "ptype": ptype, "pdate": pdate,
               "source": source, "bdim": bdim, "bval": bval})


def _seed_renewal_milestones(conn) -> None:
    rows = [
        # (mid, ctr_id, mtype, mdate, window_days, alert_status, assigned_to, risk_level)
        # Bloomberg — expiring Dec 2026
        (_uid(13, 1), CTR_BBG, "RENEWAL_WINDOW", "2026-04-01", 90,  "ACTIONED",    DAVID, "HIGH"),
        (_uid(13, 2), CTR_BBG, "RENEWAL_WINDOW", "2026-05-01", 60,  "SENT",        DAVID, "HIGH"),
        (_uid(13, 3), CTR_BBG, "CONTRACT_EXPIRY","2026-06-30", None,"PENDING",     DAVID, "HIGH"),
        # Platts — EXPIRING, end 2026-08-01 (86 days), notice deadline 2026-06-02 (26 days)
        (_uid(13, 4), CTR_PLATTS,"NOTICE_DEADLINE","2026-06-02",None,"PENDING",    EMILY, "CRITICAL"),
        (_uid(13, 5), CTR_PLATTS,"RENEWAL_WINDOW","2026-05-03", 90,  "ACKNOWLEDGED",EMILY,"CRITICAL"),
        (_uid(13, 6), CTR_PLATTS,"CONTRACT_EXPIRY","2026-08-01",None,"PENDING",    EMILY, "CRITICAL"),
        # Argus — EXPIRING, end 2026-06-30 (54 days), notice deadline 2026-04-30 (already past)
        (_uid(13, 7), CTR_ARGUS, "NOTICE_DEADLINE","2026-04-30",None,"PENDING",    EMILY, "CRITICAL"),
        (_uid(13, 8), CTR_ARGUS, "CONTRACT_EXPIRY","2026-06-30",None,"PENDING",    EMILY, "CRITICAL"),
        # ICIS — EXPIRING, end 2026-07-15 (69 days), notice deadline 2026-05-16 (9 days)
        (_uid(13, 9), CTR_ICIS, "RENEWAL_WINDOW",  "2026-04-16", 90,  "ACKNOWLEDGED", EMILY, "HIGH"),
        (_uid(13,10), CTR_ICIS, "CONTRACT_EXPIRY", "2026-07-15", None,"PENDING",       EMILY, "HIGH"),
        (_uid(13,14), CTR_ICIS, "NOTICE_DEADLINE", "2026-05-16", None,"PENDING",       EMILY, "HIGH"),
        # S&P Global — expires Dec 2026
        (_uid(13,11), CTR_SPG,  "RENEWAL_WINDOW",  "2026-10-02", 90,  "PENDING",   DAVID, "MEDIUM"),
        (_uid(13,12), CTR_SPG,  "CONTRACT_EXPIRY", "2026-12-31", None,"PENDING",   DAVID, "LOW"),
        # Bloomberg — historical ACTIONED window (demonstrates ACTIONED status)
        (_uid(13,13), CTR_BBG,  "RENEWAL_WINDOW",  "2024-10-02", 90,  "ACTIONED", DAVID, "LOW"),
    ]
    for (mid, cid, mtype, mdate, window_days, alert_status, assigned_to, risk_level) in rows:
        wd_sql     = str(window_days) if window_days is not None else "NULL"
        # Populate acknowledged fields for ACKNOWLEDGED rows (data-integrity fix)
        ack_at_sql = "'2026-03-02 09:00:00+00'" if alert_status == "ACKNOWLEDGED" else "NULL"
        ack_by_sql = f"'{assigned_to}'"          if alert_status == "ACKNOWLEDGED" else "NULL"
        conn.execute(text(f"""
            INSERT INTO renewal_milestones (
                milestone_id, tenant_id, contract_id,
                milestone_type, milestone_date, window_days,
                alert_status, assigned_to, risk_level,
                acknowledged_at, acknowledged_by,
                created_at, updated_at
            ) VALUES (
                '{mid}', '{T}', '{cid}',
                :mtype, :mdate, {wd_sql},
                :alert_status, '{assigned_to}', :risk_level,
                {ack_at_sql}, {ack_by_sql},
                NOW(), NOW()
            ) ON CONFLICT ON CONSTRAINT uq_milestone_contract_type_date_window DO NOTHING
        """), {"mtype": mtype, "mdate": mdate, "alert_status": alert_status, "risk_level": risk_level})


def _seed_spend_forecasts(conn) -> None:
    rows = [
        # ── FY2025 — historical actuals / early-year estimates ────────────────
        # Amounts derived by reversing each contract's escalation term from FY2026:
        #   BBG 4% fixed · SPG CPI+1.5%≈4% · Platts 5% · WMac negotiated≈4.5%
        #   Kpler 3.5% · ICIS 3% · Argus 4.5%
        # (fid, sub_id, fiscal_year, amount, currency, basis, confidence)
        (_uid(14, 10), SUB_BBG_TERM,   2025, 303000, "USD", "CONTRACTUAL", "HIGH"),
        (_uid(14, 11), SUB_BBG_DATA,   2025, 151500, "USD", "CONTRACTUAL", "HIGH"),
        (_uid(14, 12), SUB_SPG,        2025, 284000, "USD", "CONTRACTUAL", "HIGH"),
        (_uid(14, 13), SUB_PLATTS_OIL, 2025, 114500, "USD", "ESTIMATED",   "MEDIUM"),
        (_uid(14, 14), SUB_PLATTS_GAS, 2025,  57000, "USD", "ESTIMATED",   "MEDIUM"),
        (_uid(14, 15), SUB_WMAC,       2025, 221000, "USD", "CONTRACTUAL", "HIGH"),
        (_uid(14, 16), SUB_KPLER,      2025,  97000, "USD", "ESTIMATED",   "MEDIUM"),  # first contract year
        (_uid(14, 17), SUB_ICIS,       2025,  77500, "USD", "ESTIMATED",   "MEDIUM"),
        (_uid(14, 18), SUB_ARGUS,      2025,  81500, "USD", "ESTIMATED",   "LOW"),

        # ── FY2026 — current contracted / in-flight estimates ─────────────────
        (_uid(14, 1), SUB_BBG_TERM,   2026, 315000, "USD", "CONTRACTUAL", "HIGH"),
        (_uid(14, 2), SUB_BBG_DATA,   2026, 157500, "USD", "CONTRACTUAL", "HIGH"),
        (_uid(14, 3), SUB_SPG,        2026, 295000, "USD", "CONTRACTUAL", "HIGH"),
        (_uid(14, 4), SUB_PLATTS_OIL, 2026, 120000, "USD", "ESTIMATED",   "LOW"),   # non-renewal likely
        (_uid(14, 5), SUB_PLATTS_GAS, 2026,  60000, "USD", "ESTIMATED",   "LOW"),
        (_uid(14, 6), SUB_WMAC,       2026, 231000, "USD", "CONTRACTUAL", "HIGH"),
        (_uid(14, 7), SUB_KPLER,      2026, 100000, "USD", "ESTIMATED",   "MEDIUM"),
        (_uid(14, 8), SUB_ICIS,       2026,  80000, "USD", "ESTIMATED",   "MEDIUM"),
        (_uid(14, 9), SUB_ARGUS,      2026,  85000, "USD", "ESTIMATED",   "LOW"),   # non-renewal likely

        # ── FY2027 — forward projections applying escalation terms ────────────
        # BBG 4% · SPG 4% · Platts 5% · WMac 4.5% · Kpler 3.5% · ICIS 3% · Argus 4.5%
        (_uid(14, 19), SUB_BBG_TERM,   2027, 328000, "USD", "CONTRACTUAL", "MEDIUM"),
        (_uid(14, 20), SUB_BBG_DATA,   2027, 163800, "USD", "CONTRACTUAL", "MEDIUM"),
        (_uid(14, 21), SUB_SPG,        2027, 307000, "USD", "CONTRACTUAL", "MEDIUM"),
        (_uid(14, 22), SUB_PLATTS_OIL, 2027, 126000, "USD", "ESTIMATED",   "LOW"),
        (_uid(14, 23), SUB_PLATTS_GAS, 2027,  63000, "USD", "ESTIMATED",   "LOW"),
        (_uid(14, 24), SUB_WMAC,       2027, 241500, "USD", "CONTRACTUAL", "MEDIUM"),
        (_uid(14, 25), SUB_KPLER,      2027, 103500, "USD", "ESTIMATED",   "MEDIUM"),
        (_uid(14, 26), SUB_ICIS,       2027,  82400, "USD", "ESTIMATED",   "LOW"),
        (_uid(14, 27), SUB_ARGUS,      2027,  88800, "USD", "ESTIMATED",   "LOW"),
    ]
    for (fid, sid, fy, amount, currency, basis, confidence) in rows:
        amount_sql = str(amount)
        conn.execute(text(f"""
            INSERT INTO spend_forecasts (
                forecast_id, tenant_id, subscription_id,
                fiscal_year, forecast_amount, currency_code,
                forecast_basis, confidence, computed_at,
                created_at, updated_at
            ) VALUES (
                '{fid}', '{T}', '{sid}',
                {fy}, {amount_sql}, :currency,
                :basis, :confidence, NOW(),
                NOW(), NOW()
            ) ON CONFLICT ON CONSTRAINT uq_spend_forecast_tenant_sub_year DO NOTHING
        """), {"currency": currency, "basis": basis, "confidence": confidence})


def _seed_fx_rates(conn) -> None:
    rows = [
        (_uid(15, 1), "EUR", "USD", 1.085000, "2026-01-01", "BUDGET"),
        (_uid(15, 2), "GBP", "USD", 1.270000, "2026-01-01", "BUDGET"),
        (_uid(15, 3), "SGD", "USD", 0.745000, "2026-01-01", "BUDGET"),
        (_uid(15, 4), "JPY", "USD", 0.006700, "2026-01-01", "BUDGET"),
    ]
    for (fxid, from_c, to_c, rate, eff_date, source) in rows:
        conn.execute(text(f"""
            INSERT INTO tenant_fx_rates (
                fx_rate_id, tenant_id, from_currency, to_currency,
                rate, effective_date, source, is_locked, created_at
            ) VALUES (
                '{fxid}', '{T}', :from_c, :to_c,
                {rate}, :eff_date, :source, false, NOW()
            ) ON CONFLICT DO NOTHING
        """), {"from_c": from_c, "to_c": to_c, "eff_date": eff_date, "source": source})


def _seed_benchmark_profiles(conn) -> None:
    conn.execute(text(f"""
        INSERT INTO tenant_benchmark_profiles (
            profile_id, tenant_id, is_contributor,
            industry_sector, company_size_band, primary_region,
            contribution_consent_at, last_contribution_at,
            created_at, updated_at
        ) VALUES (
            '{_uid(16, 1)}', '{T}', true,
            'Energy & Commodities', 'ENTERPRISE', 'Asia-Pacific',
            '2025-06-01 00:00:00+00', '2025-12-01 00:00:00+00',
            NOW(), NOW()
        ) ON CONFLICT ON CONSTRAINT uq_tenant_benchmark_profile DO NOTHING
    """))


def _seed_benchmark_contributions(conn, products: dict) -> None:
    rows = [
        # (prod_key, annual_usd, per_seat, seats, duration_months, discount, escalation)
        ("Bloomberg/Bloomberg Terminal",             300000, 20000, 15, 36, 15.00, 4.00),
        ("Bloomberg/Bloomberg Data License",         150000,  None, None, 12,  0.00, 5.00),
        ("S&P Global/S&P Global Market Intelligence",280000, 14000, 20, 24, 10.71, 5.66),
        ("Platts/Platts Oil Price Assessment",       120000, 12000, 10, 12,  0.00, 7.14),
    ]
    for i, (prod_key, annual, per_seat, seats, duration, discount, escalation) in enumerate(rows, 1):
        pid = products[prod_key]
        per_seat_sql = str(per_seat) if per_seat is not None else "NULL"
        seats_sql    = str(seats)    if seats    is not None else "NULL"
        conn.execute(text(f"""
            INSERT INTO benchmark_contributions (
                contribution_id, tenant_id, product_id,
                annual_cost_normalised, per_seat_cost, seat_count,
                industry_sector, company_size_band, region,
                is_active, is_opted_in,
                contract_duration_months, discount_from_list, escalation_rate,
                contributed_at, created_at, updated_at
            ) VALUES (
                '{_uid(17, i)}', '{T}', CAST(:pid AS uuid),
                {annual}, {per_seat_sql}, {seats_sql},
                'Energy & Commodities', 'ENTERPRISE', 'Asia-Pacific',
                true, true,
                {duration}, {discount}, {escalation},
                '2025-12-01 00:00:00+00', NOW(), NOW()
            ) ON CONFLICT ON CONSTRAINT uq_benchmark_contribution_tenant_product DO NOTHING
        """), {"pid": pid})


def _seed_benchmark_aggregates(conn, products: dict) -> None:
    bbg_terms = json.dumps({
        "typical_contract_length_months": 36,
        "auto_renewal_common": True,
        "notice_period_days": 90,
        "volume_discount_available": True,
        "mfn_clause_prevalence_pct": 15,
    })
    spg_terms = json.dumps({
        "typical_contract_length_months": 24,
        "auto_renewal_common": False,
        "notice_period_days": 60,
        "volume_discount_available": True,
        "mfn_clause_prevalence_pct": 22,
    })
    platts_terms = json.dumps({
        "typical_contract_length_months": 12,
        "auto_renewal_common": True,
        "notice_period_days": 60,
        "volume_discount_available": False,
        "mfn_clause_prevalence_pct": 5,
    })
    rows = [
        # (agg_id, prod_key, period, count, med_ann, med_seat, p25, p75,
        #  avg_disc, avg_esc, med_per_commodity, med_per_geo, common_terms)
        (BA_BBG_TERM,   "Bloomberg/Bloomberg Terminal",
         "2025-Q4", 12, 295000, 19200, 16500, 22000, 12.00, 4.20,
         18500, 24000, bbg_terms),
        (BA_SPG,        "S&P Global/S&P Global Market Intelligence",
         "2025-Q4",  8, 265000, 13500, 12000, 15500,  9.50, 5.10,
         14000, 18000, spg_terms),
        (BA_PLATTS_OIL, "Platts/Platts Oil Price Assessment",
         "2025-Q4",  7, 115000, 11500, 10000, 13500,  2.00, 6.80,
         12000, 16000, platts_terms),
    ]
    for (agg_id, prod_key, period, count, med_ann, med_seat, p25, p75,
         avg_disc, avg_esc, med_per_comm, med_per_geo, terms) in rows:
        pid = products[prod_key]
        conn.execute(text(f"""
            INSERT INTO benchmark_aggregates (
                aggregate_id, product_id, time_period, contributor_count,
                median_annual_cost, median_per_seat_cost,
                p25_per_seat_cost, p75_per_seat_cost,
                avg_discount_from_list, avg_escalation_rate,
                median_per_commodity_cost, median_per_market_cost,
                common_contract_terms,
                computed_at, created_at, updated_at
            ) VALUES (
                '{agg_id}',
                CAST(:pid AS uuid), :period, {count},
                {med_ann}, {med_seat}, {p25}, {p75},
                {avg_disc}, {avg_esc},
                {med_per_comm}, {med_per_geo},
                :terms,
                NOW(), NOW(), NOW()
            ) ON CONFLICT ON CONSTRAINT uq_benchmark_aggregate_product_period DO NOTHING
        """), {"pid": pid, "period": period, "terms": terms})


def _seed_budget_allocations(conn) -> None:
    rows = [
        # (bid, fiscal_year, bu_id, amount, currency, status, approved_by)
        # FY2026 allocations
        (_uid(19, 1), 2026, None,           1800000, "USD", "APPROVED", JOHN),
        (_uid(19, 2), 2026, BU_ENERGY,       650000, "USD", "APPROVED", JOHN),
        (_uid(19, 3), 2026, BU_COMMODITIES,  450000, "USD", "DRAFT",    None),
        (_uid(19, 6), 2026, BU_RISK,         120000, "USD", "LOCKED",   JOHN),   # LOCKED — no further changes
        # FY2025 historical allocations (enables year-over-year comparison in budget page)
        (_uid(19, 4), 2025, None,           1700000, "USD", "APPROVED", JOHN),
        (_uid(19, 5), 2025, BU_ENERGY,       600000, "USD", "APPROVED", JOHN),
    ]
    for (bid, fy, bu_id, amount, currency, status, approved_by) in rows:
        bu_sql       = f"'{bu_id}'" if bu_id       else "NULL"
        approved_sql = f"'{approved_by}'" if approved_by else "NULL"
        approved_at_sql = "NOW()" if approved_by else "NULL"
        conn.execute(text(f"""
            INSERT INTO budget_allocations (
                budget_id, tenant_id, fiscal_year,
                business_unit_id, budget_amount, currency_code,
                budget_status, approved_by, approved_at,
                created_at, updated_at
            ) VALUES (
                '{bid}', '{T}', {fy},
                {bu_sql}, {amount}, :currency,
                :status, {approved_sql}, {approved_at_sql},
                NOW(), NOW()
            ) ON CONFLICT DO NOTHING
        """), {"currency": currency, "status": status})


def _seed_overlap_analyses(conn, products: dict) -> None:
    bbg_term   = products["Bloomberg/Bloomberg Terminal"]
    platts_oil = products["Platts/Platts Oil Price Assessment"]
    spg        = products["S&P Global/S&P Global Market Intelligence"]
    kpler      = products["Kpler/Kpler Commodities Tracker"]
    argus      = products["Argus Media/Argus Crude Report"]
    wmac       = products["Wood Mackenzie/Wood Mackenzie Lens"]
    icis       = products["ICIS/ICIS Chemical Business"]

    # Composites: 0.45×comm + 0.30×geo + 0.25×dt  (rounded to 2dp, ROUND_HALF_UP)
    # Savings: only when composite >= 60; low = min(cost_a,cost_b)×(comp/100)×0.50
    #                                     high = min(cost_a,cost_b)×(comp/100)×0.85
    # ICIS annual_cost = EUR 75,000 × EUR/USD 1.085 = USD 81,375  (from tenant_fx_rates)
    # combined_cost and currency_code are always in the tenant's reporting currency (USD).
    rows = [
        # (ovl_id, prod_a, prod_b, sub_a, sub_b, comm_pct, geo_pct, dt_pct, composite, severity,
        #  combined_cost, sav_low, sav_high, currency, is_excluded, exclusion_reason, exclusion_reason_type)
        #
        # 0.45×72 + 0.30×68 + 0.25×55 = 66.55  |  min(300K,120K)=120K → 39,930 / 67,881
        (OVL_BBG_PLATTS,   bbg_term,  platts_oil, SUB_BBG_TERM,   SUB_PLATTS_OIL,
         72.0, 68.0, 55.0, 66.55, "HIGH",   420000.00, 39930.00, 67881.00, "USD", False, None, None),
        #
        # 0.45×55 + 0.30×48 + 0.25×42 = 49.65  |  composite < 60 → savings NULL
        (OVL_SPG_KPLER,    spg,       kpler,      SUB_SPG,        SUB_KPLER,
         55.0, 48.0, 42.0, 49.65, "MEDIUM", 375000.00, None, None, "USD", True,
         "S&P Global MI covers company fundamentals and credit; Kpler covers physical commodity flows. "
         "Different user groups with no functional overlap in daily workflows.",
         "DIFFERENT_USER_GROUPS"),
        #
        # 0.45×85 + 0.30×78 + 0.25×65 = 77.90  |  min(120K,85K)=85K → 33,107.50 / 56,282.75
        (OVL_PLATTS_ARGUS, platts_oil, argus,     SUB_PLATTS_OIL, SUB_ARGUS,
         85.0, 78.0, 65.0, 77.90, "CRITICAL", 205000.00, 33107.50, 56282.75, "USD", False, None, None),
        #
        # 0.45×22 + 0.30×18 + 0.25×20 = 20.30  |  composite < 60 → savings NULL
        # ICIS EUR 75,000 × 1.085 = USD 81,375; combined = 220,000 + 81,375 = 301,375
        (OVL_WMAC_ICIS,    wmac,      icis,       SUB_WMAC,       SUB_ICIS,
         22.0, 18.0, 20.0, 20.30, "LOW",    301375.00, None, None, "USD", False, None, None),
    ]
    for (oid, pa, pb, sa, sb, comm, geo, dt, comp, severity,
         combined, sav_lo, sav_hi, currency, is_excluded,
         excl_reason, excl_type) in rows:
        excl_reason_sql = ":excl_reason" if excl_reason else "NULL"
        excl_type_sql   = f"'{excl_type}'" if excl_type else "NULL"
        sav_lo_sql      = str(sav_lo) if sav_lo is not None else "NULL"
        sav_hi_sql      = str(sav_hi) if sav_hi is not None else "NULL"
        conn.execute(text(f"""
            INSERT INTO overlap_analyses (
                overlap_id, tenant_id, product_a_id, product_b_id,
                subscription_a_id, subscription_b_id,
                commodity_overlap_pct, market_overlap_pct, datatype_overlap_pct,
                composite_overlap_score, overlap_severity,
                combined_annual_cost, potential_savings_low, potential_savings_high,
                is_excluded, exclusion_reason, exclusion_reason_type,
                currency_code, last_computed_at, created_at, updated_at
            ) VALUES (
                '{oid}', '{T}', CAST(:pa AS uuid), CAST(:pb AS uuid),
                '{sa}', '{sb}',
                {comm}, {geo}, {dt},
                {comp}, :severity,
                {combined}, {sav_lo_sql}, {sav_hi_sql},
                {str(is_excluded).lower()}, {excl_reason_sql}, {excl_type_sql},
                :currency, NOW(), NOW(), NOW()
            ) ON CONFLICT DO NOTHING
        """), {"pa": pa, "pb": pb, "severity": severity, "currency": currency,
               "excl_reason": excl_reason})


def _seed_overlap_coverage_details(conn) -> None:
    # COMMODITY and MARKET rows: depth_product_a/b are NULL, depth_comparison = NOT_COMPARABLE.
    # The compute function (_store_overlap_details) only stores depth for DATATYPE items —
    # commodity and market coverage depth is per-product metadata, not a pairwise comparison.
    #
    # DATATYPE rows: depth values use DatatypeCoverageDepth (BASIC/STANDARD/ADVANCED/COMPREHENSIVE).
    # These simulate what the compute function stores for shared datatypes.
    #   BBG "Spot Price": STANDARD (daily settlement) vs Platts COMPREHENSIVE (full methodology)
    #   Platts "Price Assessment": COMPREHENSIVE vs Argus ADVANCED (deep but less methodology detail)
    crude_item = _uid(99, 1)   # placeholder — real item_id from taxonomy, ok for demo
    rows = [
        # (detail_id, overlap_id, dimension, item_id, item_name, depth_a, depth_b, comparison)
        (_uid(25, 1), OVL_BBG_PLATTS,   "COMMODITY", crude_item,    "Crude Oil (Dated Brent)", None, None, "NOT_COMPARABLE"),
        (_uid(25, 2), OVL_BBG_PLATTS,   "MARKET",    _uid(99, 2),   "North Sea",               None, None, "NOT_COMPARABLE"),
        (_uid(25, 3), OVL_BBG_PLATTS,   "DATATYPE",  _uid(99, 8),   "Spot Price",              "STANDARD", "COMPREHENSIVE", "B_DEEPER"),
        (_uid(25, 4), OVL_PLATTS_ARGUS, "COMMODITY", crude_item,    "Crude Oil (Dated Brent)", None, None, "NOT_COMPARABLE"),
        (_uid(25, 5), OVL_PLATTS_ARGUS, "COMMODITY", _uid(99, 3),   "Crude Oil (WTI)",         None, None, "NOT_COMPARABLE"),
        (_uid(25, 6), OVL_PLATTS_ARGUS, "DATATYPE",  _uid(99, 9),   "Price Assessment",        "COMPREHENSIVE", "ADVANCED", "A_DEEPER"),
        (_uid(25, 7), OVL_SPG_KPLER,    "COMMODITY", _uid(99, 4),   "LNG Flows",               None, None, "NOT_COMPARABLE"),
        (_uid(25, 8), OVL_SPG_KPLER,    "MARKET",    _uid(99, 5),   "Asia-Pacific",            None, None, "NOT_COMPARABLE"),
        (_uid(25, 9), OVL_WMAC_ICIS,    "COMMODITY", _uid(99, 6),   "LNG & Gas Liquids",       None, None, "NOT_COMPARABLE"),
        (_uid(25, 10), OVL_WMAC_ICIS,   "COMMODITY", _uid(99, 7),   "Petrochemicals",          None, None, "NOT_COMPARABLE"),
    ]
    for (did, ovl_id, dim, item_id, item_name, depth_a, depth_b, comparison) in rows:
        conn.execute(text(f"""
            INSERT INTO overlap_coverage_details (
                detail_id, overlap_id, dimension, item_id, item_name,
                depth_product_a, depth_product_b, depth_comparison,
                created_at, updated_at
            ) VALUES (
                '{did}', '{ovl_id}', :dim, '{item_id}', :item_name,
                :depth_a, :depth_b, :comparison,
                NOW(), NOW()
            ) ON CONFLICT DO NOTHING
        """), {"dim": dim, "item_name": item_name,
               "depth_a": depth_a, "depth_b": depth_b, "comparison": comparison})


def _seed_overlap_clusters(conn) -> None:
    # BBG Terminal + Platts Oil + Argus crude oil cluster
    # unique_coverage_by_subscription must be {sub_id: {commodities: [...], markets: [...], datatypes: [...]}}
    # BBG covers all 3 plus many more, so Argus/Platts have zero unique coverage.
    # BBG unique = its commodities/markets/datatypes minus those Argus and Platts also cover.
    bbg_unique_commodities = conn.execute(text("""
        SELECT c.commodity_name
        FROM product_commodity_coverages pcc
        JOIN commodities c ON pcc.commodity_id = c.commodity_id
        WHERE pcc.product_id = (SELECT product_id FROM subscriptions WHERE subscription_id = :sub_id AND deleted_at IS NULL)
          AND pcc.deleted_at IS NULL
          AND c.commodity_id NOT IN (
              SELECT pcc2.commodity_id FROM product_commodity_coverages pcc2
              WHERE pcc2.product_id IN (
                  SELECT product_id FROM subscriptions
                  WHERE subscription_id IN (:platts, :argus) AND deleted_at IS NULL
              ) AND pcc2.deleted_at IS NULL
          )
    """), {"sub_id": SUB_BBG_TERM, "platts": SUB_PLATTS_OIL, "argus": SUB_ARGUS}).scalars().all()

    bbg_unique_markets = conn.execute(text("""
        SELECT tgm.label
        FROM product_market_coverages pmc
        JOIN taxonomy_geographic_markets tgm ON pmc.geographic_market_code = tgm.code
        WHERE pmc.product_id = (SELECT product_id FROM subscriptions WHERE subscription_id = :sub_id AND deleted_at IS NULL)
          AND pmc.deleted_at IS NULL
          AND pmc.geographic_market_code NOT IN (
              SELECT pmc2.geographic_market_code FROM product_market_coverages pmc2
              WHERE pmc2.product_id IN (
                  SELECT product_id FROM subscriptions
                  WHERE subscription_id IN (:platts, :argus) AND deleted_at IS NULL
              ) AND pmc2.deleted_at IS NULL
          )
    """), {"sub_id": SUB_BBG_TERM, "platts": SUB_PLATTS_OIL, "argus": SUB_ARGUS}).scalars().all()

    bbg_unique_datatypes = conn.execute(text("""
        SELECT dt.label
        FROM product_datatype_coverages pdc
        JOIN taxonomy_data_types dt ON pdc.data_type_id = dt.data_type_id
        WHERE pdc.product_id = (SELECT product_id FROM subscriptions WHERE subscription_id = :sub_id AND deleted_at IS NULL)
          AND pdc.deleted_at IS NULL
          AND pdc.data_type_id NOT IN (
              SELECT pdc2.data_type_id FROM product_datatype_coverages pdc2
              WHERE pdc2.product_id IN (
                  SELECT product_id FROM subscriptions
                  WHERE subscription_id IN (:platts, :argus) AND deleted_at IS NULL
              ) AND pdc2.deleted_at IS NULL
          )
    """), {"sub_id": SUB_BBG_TERM, "platts": SUB_PLATTS_OIL, "argus": SUB_ARGUS}).scalars().all()

    coverage = json.dumps({
        SUB_BBG_TERM: {
            "commodities": list(bbg_unique_commodities),
            "markets":     list(bbg_unique_markets),
            "datatypes":   list(bbg_unique_datatypes),
        },
        SUB_PLATTS_OIL: {"commodities": [], "markets": [], "datatypes": []},
        SUB_ARGUS:      {"commodities": [], "markets": [], "datatypes": []},
    })

    # Nucleus: coverage points shared by >=2 subscriptions in this cluster.
    # BBG+Platts+Argus all share Brent/Urals/WTI and UK/UAE/NETHERLANDS markets.
    # Datatypes: only BBG has coverage — nothing shared by >=2 subs.
    nucleus_commodities = conn.execute(text("""
        SELECT DISTINCT c.commodity_id::text
        FROM product_commodity_coverages pcc
        JOIN commodities c ON pcc.commodity_id = c.commodity_id
        WHERE pcc.product_id IN (
            SELECT product_id FROM subscriptions
            WHERE subscription_id IN (:bbg, :platts, :argus) AND deleted_at IS NULL
        ) AND pcc.deleted_at IS NULL
        GROUP BY c.commodity_id
        HAVING COUNT(DISTINCT pcc.product_id) >= 2
    """), {"bbg": SUB_BBG_TERM, "platts": SUB_PLATTS_OIL, "argus": SUB_ARGUS}).scalars().all()

    nucleus_markets = conn.execute(text("""
        SELECT DISTINCT pmc.geographic_market_code
        FROM product_market_coverages pmc
        WHERE pmc.product_id IN (
            SELECT product_id FROM subscriptions
            WHERE subscription_id IN (:bbg, :platts, :argus) AND deleted_at IS NULL
        ) AND pmc.deleted_at IS NULL
        GROUP BY pmc.geographic_market_code
        HAVING COUNT(DISTINCT pmc.product_id) >= 2
    """), {"bbg": SUB_BBG_TERM, "platts": SUB_PLATTS_OIL, "argus": SUB_ARGUS}).scalars().all()

    nucleus_commodity_names = conn.execute(text("""
        SELECT c.commodity_name
        FROM commodities c
        WHERE c.commodity_id IN (
            SELECT DISTINCT pcc.commodity_id
            FROM product_commodity_coverages pcc
            WHERE pcc.product_id IN (
                SELECT product_id FROM subscriptions
                WHERE subscription_id IN (:bbg, :platts, :argus) AND deleted_at IS NULL
            ) AND pcc.deleted_at IS NULL
            GROUP BY pcc.commodity_id HAVING COUNT(DISTINCT pcc.product_id) >= 2
        )
    """), {"bbg": SUB_BBG_TERM, "platts": SUB_PLATTS_OIL, "argus": SUB_ARGUS}).scalars().all()

    nucleus_market_names = conn.execute(text("""
        SELECT tgm.label
        FROM taxonomy_geographic_markets tgm
        WHERE tgm.code IN (
            SELECT DISTINCT pmc.geographic_market_code
            FROM product_market_coverages pmc
            WHERE pmc.product_id IN (
                SELECT product_id FROM subscriptions
                WHERE subscription_id IN (:bbg, :platts, :argus) AND deleted_at IS NULL
            ) AND pmc.deleted_at IS NULL
            GROUP BY pmc.geographic_market_code HAVING COUNT(DISTINCT pmc.product_id) >= 2
        )
    """), {"bbg": SUB_BBG_TERM, "platts": SUB_PLATTS_OIL, "argus": SUB_ARGUS}).scalars().all()

    nucleus_cov = json.dumps({
        "commodities": list(nucleus_commodity_names),
        "markets":     list(nucleus_market_names),
        "datatypes":   [],
    })

    nucleus_commodity_ids_arr = "ARRAY[" + ",".join(f"'{c}'" for c in nucleus_commodities) + "]::uuid[]" if nucleus_commodities else "ARRAY[]::uuid[]"
    nucleus_market_ids_arr = "ARRAY[" + ",".join(f"'{m}'" for m in nucleus_markets) + "]::varchar[]" if nucleus_markets else "ARRAY[]::varchar[]"

    conn.execute(text(f"""
        INSERT INTO overlap_clusters (
            cluster_id, tenant_id, cluster_name,
            cluster_commodity_ids, cluster_market_ids, cluster_datatype_ids,
            subscription_ids,
            unique_coverage_by_subscription, nucleus_coverage,
            full_redundancy_pct, partial_redundancy_pct,
            total_combined_cost, minimum_cost_to_maintain_coverage,
            currency_code, computed_at, created_at, updated_at
        ) VALUES (
            '{_uid(22, 1)}', '{T}', 'Crude Oil Pricing Cluster',
            {nucleus_commodity_ids_arr},
            {nucleus_market_ids_arr},
            ARRAY[]::uuid[],
            ARRAY['{SUB_BBG_TERM}', '{SUB_PLATTS_OIL}', '{SUB_ARGUS}']::uuid[],
            :coverage, :nucleus_cov,
            45.50, 32.20,
            505000, 385000,
            'USD', NOW(), NOW(), NOW()
        ) ON CONFLICT DO NOTHING
    """), {"coverage": coverage, "nucleus_cov": nucleus_cov})


def _seed_optimisation_scenarios(conn) -> None:
    # Scenario 1 — UNDER_REVIEW: Platts consolidation (existing)
    conn.execute(text(f"""
        INSERT INTO optimisation_scenarios (
            scenario_id, tenant_id, scenario_name, scenario_description,
            scenario_status, scenario_type, created_by,
            current_annual_cost, projected_annual_cost, estimated_annual_savings,
            savings_confidence, implementation_risk, implementation_notes,
            currency_code, created_at, updated_at
        ) VALUES (
            '{SCEN_PLATTS}', '{T}',
            'Platts Replacement — Consolidate onto BBG Terminal + Argus',
            'Bloomberg Terminal now covers ~80% of Platts crude oil use cases. '
            'Argus covers the remaining dated Brent assessment. '
            'Non-renewing both Platts subscriptions saves $180K/year.',
            'UNDER_REVIEW', 'VENDOR_CONSOLIDATION', '{DAVID}',
            1285000, 1105000, 180000,
            'ESTIMATED', 'MEDIUM',
            'Energy Desk to validate: (1) ISDA contract references — Platts Brent benchmark may need '
            'amendment. (2) Gas desk has no current Argus coverage for TTF/NBP gas benchmarks.',
            'USD', NOW(), NOW()
        ) ON CONFLICT DO NOTHING
    """))

    # Scenario 2 — DRAFT: Reduce S&P Global seat count 20 → 15
    conn.execute(text(f"""
        INSERT INTO optimisation_scenarios (
            scenario_id, tenant_id, scenario_name, scenario_description,
            scenario_status, scenario_type, created_by,
            current_annual_cost, projected_annual_cost, estimated_annual_savings,
            savings_confidence, implementation_risk, implementation_notes,
            currency_code, created_at, updated_at
        ) VALUES (
            '{SCEN_SPG_SEATS}', '{T}',
            'S&P Global Seat Reduction — 20 to 15 Users',
            'Attestation data shows 3 of 20 S&P Global MI users have not logged in for 90+ days. '
            'Reducing to 15 seats saves 5 × $14,000 = $70,000/year at renewal.',
            'DRAFT', 'SEAT_REDUCTION', '{EMILY}',
            280000, 210000, 70000,
            'ESTIMATED', 'LOW',
            'Confirm inactive users with David Chen before submitting. Check if any seasonal access pattern.',
            'USD', NOW(), NOW()
        ) ON CONFLICT DO NOTHING
    """))

    # Scenario 4 — IMPLEMENTED: ICIS seat reduction 5→3 (realised savings)
    conn.execute(text(f"""
        INSERT INTO optimisation_scenarios (
            scenario_id, tenant_id, scenario_name, scenario_description,
            scenario_status, scenario_type, created_by,
            current_annual_cost, projected_annual_cost, estimated_annual_savings,
            savings_confidence, implementation_risk, implementation_notes,
            currency_code, created_at, updated_at
        ) VALUES (
            '{SCEN_ICIS_SEATS}', '{T}',
            'ICIS Seat Reduction — 5 to 3 Users',
            'Attestation data confirmed 2 of 5 ICIS Chemical Business users had not logged in for '
            '6+ months. Seat count reduced from 5 to 3 at renewal, saving $32,550/year (EUR converted at 1.085).',
            'IMPLEMENTED', 'SEAT_REDUCTION', '{EMILY}',
            81375, 48825, 32550,
            'VALIDATED', 'LOW',
            'Implemented at Aug 2025 renewal. Confirmed with Metals Desk — 2 removed users '
            'transferred to read-only ICIS newsletter access at no charge.',
            'USD', '2025-06-01 00:00:00+00', '2025-09-01 00:00:00+00'
        ) ON CONFLICT DO NOTHING
    """))

    # Scenario 5 — DRAFT: Wood Mackenzie → Consolidate onto S&P Global (CONSOLIDATE_VENDOR validation)
    # Wood Mackenzie switching_difficulty = 72.73 → 20% multiplier → $44k switching cost
    # Year 1 net = $220k savings − $44k switching cost = $176k (validates Domain 2 signal)
    conn.execute(text(f"""
        INSERT INTO optimisation_scenarios (
            scenario_id, tenant_id, scenario_name, scenario_description,
            scenario_status, scenario_type, created_by,
            current_annual_cost, projected_annual_cost, estimated_annual_savings,
            savings_confidence, implementation_risk, implementation_notes,
            currency_code, created_at, updated_at
        ) VALUES (
            '{SCEN_WMAC_CONSOL}', '{T}',
            'Wood Mackenzie → Consolidate onto S&P Global Market Intelligence',
            'S&P Global MI now covers 75%+ of Wood Mackenzie strategic planning use cases at lower cost. '
            'Consolidating eliminates $220K/year Wood Mackenzie spend. '
            'One-time migration includes model rebuild and 90-day parallel run. '
            'Wood Mackenzie switching difficulty is HIGH (72.7/100) — budget $44K for transition.',
            'DRAFT', 'VENDOR_CONSOLIDATION', '{DAVID}',
            220000, 0, 220000,
            'ESTIMATED', 'HIGH',
            'Asset valuation team must rebuild price deck models in S&P Global before cutover. '
            '90-day parallel run recommended. Confirm S&P Global covers APAC LNG pricing.',
            'USD', NOW(), NOW()
        ) ON CONFLICT DO NOTHING
    """))

    # Scenario 3 — APPROVED: Bloomberg renewal renegotiation
    conn.execute(text(f"""
        INSERT INTO optimisation_scenarios (
            scenario_id, tenant_id, scenario_name, scenario_description,
            scenario_status, scenario_type, created_by,
            current_annual_cost, projected_annual_cost, estimated_annual_savings,
            savings_confidence, implementation_risk, implementation_notes,
            currency_code, created_at, updated_at
        ) VALUES (
            '{SCEN_BBG_RENEG}', '{T}',
            'Bloomberg Terminal Renewal — 10% Discount Target',
            'BATNA: Refinitiv Eikon PoC completed Q3 2025 — viable alternative for 8 of 15 seats. '
            'Benchmark data shows GETC paying 5% above median. Target 10% discount at Dec 2026 renewal.',
            'APPROVED', 'CONTRACT_RENEGOTIATION', '{DAVID}',
            300000, 270000, 30000,
            'ESTIMATED', 'LOW',
            'James Wu (Bloomberg AM) confirmed approval authority up to 10% without escalation. '
            'Present Refinitiv PoC results as opening leverage.',
            'USD', '2025-10-01 00:00:00+00', '2025-10-10 00:00:00+00'
        ) ON CONFLICT DO NOTHING
    """))


def _seed_scenario_actions(conn) -> None:
    rows = [
        # (aid, scen_id, atype, sid, curr_cost, prop_cost, savings, curr_seats, prop_seats,
        #  notes, currency, status, actual_savings, implemented_date)
        (_uid(26, 1), SCEN_PLATTS,    "CANCEL_SUBSCRIPTION", SUB_PLATTS_OIL,
         120000, 0, 120000, None, None,
         "Energy Desk — replace with BBG Terminal crude oil page + Argus", "USD", "PENDING",
         None, None),
        (_uid(26, 2), SCEN_PLATTS,    "CANCEL_SUBSCRIPTION", SUB_PLATTS_GAS,
          60000, 0,  60000, None, None,
         "Metals Desk — natural gas benchmark coverage review needed first", "USD", "PENDING",
         None, None),
        (_uid(26, 3), SCEN_SPG_SEATS, "REDUCE_SEATS",        SUB_SPG,
         280000, 210000, 70000, 20, 15,
         "Reduce to 15 seats — 3 inactive users identified by Q1 attestation", "USD", "PENDING",
         None, None),
        (_uid(26, 4), SCEN_BBG_RENEG, "RENEGOTIATE_PRICE",   SUB_BBG_TERM,
         300000, 270000, 30000, None, None,
         "Target 10% discount at Dec 2026 renewal — present Refinitiv Eikon PoC as BATNA", "USD", "IN_PROGRESS",
         None, None),
        # IMPLEMENTED action — actual_savings shows $30,380 realised (vs $32,550 estimated; minor variance)
        # Amounts converted from EUR at 1.085 to match GETC reporting_currency (USD) per Rule 4.
        (_uid(26, 5), SCEN_ICIS_SEATS, "REDUCE_SEATS",       SUB_ICIS,
          81375,  48825, 32550, 5, 3,
         "Reduced ICIS Chemical Business from 5 to 3 seats at Aug 2025 renewal.", "USD", "COMPLETED",
         30380, "2025-09-01"),
    ]
    for (aid, scen_id, atype, sid, curr_cost, prop_cost, savings,
         curr_seats, prop_seats, notes, currency, status,
         actual_savings, implemented_date) in rows:
        curr_seats_sql    = str(curr_seats)    if curr_seats    is not None else "NULL"
        prop_seats_sql    = str(prop_seats)    if prop_seats    is not None else "NULL"
        actual_sav_sql    = str(actual_savings) if actual_savings is not None else "NULL"
        impl_date_sql     = f"'{implemented_date}'" if implemented_date else "NULL"
        impl_by_sql       = f"'{EMILY}'" if implemented_date else "NULL"
        conn.execute(text(f"""
            INSERT INTO scenario_actions (
                action_id, tenant_id, scenario_id, action_type, subscription_id,
                current_cost, proposed_cost, savings_amount,
                current_seats, proposed_seats,
                action_notes, action_status, currency_code,
                actual_savings, implemented_date, implemented_by,
                created_at, updated_at
            ) VALUES (
                '{aid}', '{T}', '{scen_id}', :atype, '{sid}',
                {curr_cost}, {prop_cost}, {savings},
                {curr_seats_sql}, {prop_seats_sql},
                :notes, :status, :currency,
                {actual_sav_sql}, {impl_date_sql}, {impl_by_sql},
                NOW(), NOW()
            ) ON CONFLICT DO NOTHING
        """), {"atype": atype, "notes": notes, "currency": currency, "status": status})

    # CONSOLIDATE_VENDOR action — Wood Mackenzie → S&P Global
    # target_vendor_id resolved via subquery (vendor IDs come from ingestion, not hardcoded)
    # switching_difficulty = 72.73 → 20% multiplier → $44k one-time cost → Year 1 net = $176k
    conn.execute(text(f"""
        INSERT INTO scenario_actions (
            action_id, tenant_id, scenario_id, action_type, subscription_id,
            current_cost, proposed_cost, savings_amount,
            target_vendor_id,
            action_notes, action_status, currency_code,
            created_at, updated_at
        ) VALUES (
            '{_uid(26, 6)}', '{T}', '{SCEN_WMAC_CONSOL}', 'CONSOLIDATE_VENDOR', '{SUB_WMAC}',
            220000, 0, 220000,
            (SELECT vendor_id FROM vendors WHERE vendor_name = 'S&P Global' AND deleted_at IS NULL LIMIT 1),
            'Exit Wood Mackenzie Lens — consolidate strategic planning onto S&P Global MI. '
            '90-day parallel run required. Asset valuation price deck rebuild estimated 6 weeks.',
            'PENDING', 'USD',
            NOW(), NOW()
        ) ON CONFLICT DO NOTHING
    """))


def _seed_negotiation_playbooks(conn) -> None:
    # Steps mirror SYSTEM_PLAYBOOK_TEMPLATES in negotiation/service.py (the
    # authoritative source).  Field names must match PlaybookStepSchema:
    #   milestone_offset_days, action, responsible_role, deliverable, notes
    steps_consolidation = json.dumps([
        {"milestone_offset_days": -270, "action": "Run overlap analysis and identify consolidation candidates", "responsible_role": "PROCUREMENT_ANALYST", "deliverable": "Overlap analysis report with consolidation shortlist", "notes": "Use the platform overlap dashboard to pull current scores"},
        {"milestone_offset_days": -240, "action": "Assess subscription dependencies and switching costs", "responsible_role": "PROCUREMENT_ANALYST", "deliverable": "Dependency impact assessment per subscription", "notes": "Focus on MISSION_CRITICAL and IMPORTANT dependencies"},
        {"milestone_offset_days": -210, "action": "Issue RFI to 2\u20133 alternative vendors", "responsible_role": "PROCUREMENT_MANAGER", "deliverable": "RFI document and vendor responses", "notes": "Use product comparison data to frame RFI questions"},
        {"milestone_offset_days": -180, "action": "Present consolidation scenario to business units", "responsible_role": "PROCUREMENT_MANAGER", "deliverable": "Stakeholder sign-off document", "notes": "Address coverage gaps and transition timelines"},
        {"milestone_offset_days": -150, "action": "Issue formal RFP to shortlisted vendors", "responsible_role": "PROCUREMENT_MANAGER", "deliverable": "RFP responses and scoring matrix", "notes": None},
        {"milestone_offset_days": -120, "action": "Open negotiations with preferred vendor using volume commitment leverage", "responsible_role": "PROCUREMENT_MANAGER", "deliverable": "Initial negotiation position paper", "notes": "Leverage consolidated volume; target 15\u201325% discount vs. current split spend"},
        {"milestone_offset_days": -90, "action": "Finalise contract terms and SLA commitments", "responsible_role": "LEGAL", "deliverable": "Redlined contract draft", "notes": "Ensure MFN, termination-for-convenience, and audit rights clauses"},
        {"milestone_offset_days": -60, "action": "Plan parallel run period and transition timeline", "responsible_role": "PROCUREMENT_ANALYST", "deliverable": "Transition plan with cutover dates", "notes": None},
        {"milestone_offset_days": -30, "action": "Serve notice on cancelled subscriptions", "responsible_role": "PROCUREMENT_MANAGER", "deliverable": "Notice letters to discontinued vendors", "notes": "Verify notice period obligations per contract clauses"},
        {"milestone_offset_days": 0, "action": "Execute new consolidated contract and document lessons learned", "responsible_role": "PROCUREMENT_MANAGER", "deliverable": "Signed contract; negotiation outcome record", "notes": None},
    ])
    steps_renewal = json.dumps([
        {"milestone_offset_days": -180, "action": "Review current contract terms and usage data", "responsible_role": "PROCUREMENT_ANALYST", "deliverable": "Contract review summary", "notes": "Check usage trends for underutilised seats"},
        {"milestone_offset_days": -150, "action": "Assess relationship score and vendor satisfaction", "responsible_role": "PROCUREMENT_ANALYST", "deliverable": "Relationship score update", "notes": "Log latest vendor relationship score in the platform"},
        {"milestone_offset_days": -120, "action": "Benchmark vendor pricing against market alternatives", "responsible_role": "PROCUREMENT_ANALYST", "deliverable": "Pricing benchmark report", "notes": "Use MARKET_BENCHMARK leverage tactic in negotiations"},
        {"milestone_offset_days": -90, "action": "Open renewal discussions with vendor account manager", "responsible_role": "PROCUREMENT_MANAGER", "deliverable": "Initial renewal proposal from vendor", "notes": None},
        {"milestone_offset_days": -60, "action": "Counter-propose pricing using usage data and benchmark evidence", "responsible_role": "PROCUREMENT_MANAGER", "deliverable": "Counter-proposal document", "notes": "Use USAGE_DATA and BUDGET_CONSTRAINT leverage tactics"},
        {"milestone_offset_days": -30, "action": "Finalise renewal terms and legal review", "responsible_role": "LEGAL", "deliverable": "Approved renewal amendment", "notes": None},
        {"milestone_offset_days": 0, "action": "Sign renewal; record outcome and lessons learned", "responsible_role": "PROCUREMENT_MANAGER", "deliverable": "Signed renewal; negotiation outcome record", "notes": None},
    ])
    steps_competitive = json.dumps([
        {"milestone_offset_days": -270, "action": "Confirm BATNA: validate alternative products can meet requirements", "responsible_role": "PROCUREMENT_ANALYST", "deliverable": "BATNA assessment report", "notes": "Use the platform BATNA score endpoint to confirm strength"},
        {"milestone_offset_days": -240, "action": "Notify incumbent of intent to run competitive process", "responsible_role": "PROCUREMENT_MANAGER", "deliverable": "Intent-to-bid letter", "notes": "Use INTENT_TO_NOT_RENEW leverage tactic"},
        {"milestone_offset_days": -210, "action": "Issue RFP to 3\u20134 alternative vendors", "responsible_role": "PROCUREMENT_MANAGER", "deliverable": "RFP with detailed scoring criteria", "notes": "Include coverage, SLA, pricing, and support criteria"},
        {"milestone_offset_days": -180, "action": "Evaluate RFP responses and shortlist to 2 finalists", "responsible_role": "PROCUREMENT_ANALYST", "deliverable": "Vendor evaluation scorecard", "notes": None},
        {"milestone_offset_days": -150, "action": "Present competitive alternatives to incumbent; request best offer", "responsible_role": "PROCUREMENT_MANAGER", "deliverable": "Incumbent best-and-final offer", "notes": "Use COMPETITIVE_ALTERNATIVE leverage tactic"},
        {"milestone_offset_days": -120, "action": "Run finalist negotiations in parallel", "responsible_role": "PROCUREMENT_MANAGER", "deliverable": "Final bid comparison matrix", "notes": None},
        {"milestone_offset_days": -90, "action": "Select preferred vendor; notify unsuccessful bidders", "responsible_role": "PROCUREMENT_MANAGER", "deliverable": "Award decision memo", "notes": None},
        {"milestone_offset_days": -60, "action": "Legal contract negotiation with preferred vendor", "responsible_role": "LEGAL", "deliverable": "Executed contract draft", "notes": "Insist on MFN, termination-for-convenience, and price-protection clauses"},
        {"milestone_offset_days": -30, "action": "Plan parallel run and transition; serve notice on incumbent if switching", "responsible_role": "PROCUREMENT_ANALYST", "deliverable": "Transition plan", "notes": None},
        {"milestone_offset_days": 0, "action": "Execute new contract; document outcome and lessons learned", "responsible_role": "PROCUREMENT_MANAGER", "deliverable": "Signed contract; negotiation outcome record", "notes": None},
    ])
    conn.execute(text(f"""
        INSERT INTO negotiation_playbooks (
            playbook_id, tenant_id, vendor_id, scenario_type, playbook_name,
            description, is_template, steps, is_active, created_at, updated_at
        ) VALUES
        (
            '{PB_CONSOL}', '{T}', NULL, 'VENDOR_CONSOLIDATION',
            'Vendor Consolidation Playbook',
            'Systematic approach for consolidating overlapping vendor subscriptions. Use when overlap analysis reveals >60% coverage duplication.',
            true, :steps_consolidation, true, NOW(), NOW()
        ),
        (
            '{PB_RENEWAL}', '{T}', NULL, 'STANDARD_RENEWAL',
            'Standard Renewal Playbook',
            'Standard 6-month renewal process for existing vendor contracts. Suitable for STANDARD and IMPORTANT strategic importance vendors.',
            true, :steps_renewal, true, NOW(), NOW()
        ),
        (
            '{PB_COMPET}', '{T}', NULL, 'COMPETITIVE_BID',
            'Competitive Bid Playbook',
            'Full competitive bid process when incumbent vendor is not delivering value or when BATNA strength is STRONG. Targets 20\u201335% cost reduction.',
            true, :steps_competitive, true, NOW(), NOW()
        )
        ON CONFLICT DO NOTHING
    """), {"steps_consolidation": steps_consolidation, "steps_renewal": steps_renewal, "steps_competitive": steps_competitive})


def _seed_instantiated_playbooks(conn) -> None:
    # Four instances covering all three status states.  Each demos a different
    # stage of the playbook execution lifecycle:
    #
    #   INST_BBG_RENEWAL   — Standard Renewal vs Bloomberg  (IN_PROGRESS, 4/7 steps)
    #   INST_PLATTS_CONSOL — Vendor Consolidation vs Platts (COMPLETED, 10/10 steps)
    #   INST_ARGUS_COMPET  — Competitive Bid vs Argus       (NOT_STARTED, 0/10 steps — several past-due)
    #   INST_ICIS_RENEWAL  — Standard Renewal vs ICIS       (IN_PROGRESS, 1/7 steps)
    #
    # Action dates are computed as: contract_end_date + milestone_offset_days.
    # Completed-at timestamps are deliberate past dates so the audit trail reads
    # naturally relative to today (2026-05-07).

    # ── Parent instances ──────────────────────────────────────────────────────
    instances = [
        # (iid, pb_id, ctr_id, pb_name, scenario_type, ctr_ref, ctr_end,
        #  status, creator, created_at, updated_at)
        (INST_BBG_RENEWAL, PB_RENEWAL, CTR_BBG,
         'Standard Renewal Playbook', 'STANDARD_RENEWAL', 'GETC-BBG-2023', '2026-06-30',
         'IN_PROGRESS', DAVID, '2026-01-10T09:00:00+00:00', '2026-03-05T16:30:00+00:00'),
        (INST_PLATTS_CONSOL, PB_CONSOL, CTR_PLATTS,
         'Vendor Consolidation Playbook', 'VENDOR_CONSOLIDATION', 'GETC-PLT-2023', '2026-09-30',
         'COMPLETED', EMILY, '2025-08-25T10:00:00+00:00', '2026-03-28T15:00:00+00:00'),
        (INST_ARGUS_COMPET, PB_COMPET, CTR_ARGUS,
         'Competitive Bid Playbook', 'COMPETITIVE_BID', 'GETC-ARG-2024', '2026-09-30',
         'NOT_STARTED', EMILY, '2026-03-28T14:00:00+00:00', '2026-03-28T14:00:00+00:00'),
        (INST_ICIS_RENEWAL, PB_RENEWAL, CTR_ICIS,
         'Standard Renewal Playbook', 'STANDARD_RENEWAL', 'GETC-ICIS-2023', '2026-08-31',
         'IN_PROGRESS', EMILY, '2026-02-20T11:00:00+00:00', '2026-03-10T14:45:00+00:00'),
    ]
    for (iid, pb_id, ctr_id, pb_name, scen_type, ctr_ref, ctr_end,
         status, creator, created_at, updated_at) in instances:
        conn.execute(text(f"""
            INSERT INTO instantiated_playbooks (
                instantiated_playbook_id, tenant_id, playbook_id, contract_id,
                playbook_name, scenario_type, contract_reference, contract_end_date,
                status, created_by, updated_by, created_at, updated_at
            ) VALUES (
                '{iid}', '{T}', '{pb_id}', '{ctr_id}',
                :pb_name, :scen_type, :ctr_ref, :ctr_end,
                :status, '{creator}', '{creator}', :created_at, :updated_at
            ) ON CONFLICT DO NOTHING
        """), {"pb_name": pb_name, "scen_type": scen_type, "ctr_ref": ctr_ref,
               "ctr_end": ctr_end, "status": status,
               "created_at": created_at, "updated_at": updated_at})

    # ── Steps ─────────────────────────────────────────────────────────────────
    # Tuple: (step_uuid, inst_id, step_order, offset_days, action_date,
    #         action, role, deliverable, notes,
    #         is_completed, completed_at, completed_by,
    #         outcome, outcome_rating)
    _steps = [

        # ── INST_BBG_RENEWAL — Standard Renewal vs Bloomberg (IN_PROGRESS 4/7) ──
        # Contract end: 2026-06-30.  Steps completed early, ahead of action_dates.
        (_uid(41,  1), INST_BBG_RENEWAL, 0, -180, '2026-07-04',
         'Review current contract terms and usage data', 'PROCUREMENT_ANALYST',
         'Contract review summary', 'Check usage trends for underutilised seats',
         True, '2026-01-15T10:30:00+00:00', EMILY,
         'Full contract audit complete. Bloomberg Terminal at 85% utilisation; '
         'Data License at 62% — flagged for renegotiation. CPI cap clause '
         'identified as primary leverage point.',
         'ACHIEVED'),

        (_uid(41,  2), INST_BBG_RENEWAL, 1, -150, '2026-08-03',
         'Assess relationship score and vendor satisfaction', 'PROCUREMENT_ANALYST',
         'Relationship score update', 'Log latest vendor relationship score in the platform',
         True, '2026-01-22T09:15:00+00:00', EMILY,
         'Relationship score logged at 72/100. Bloomberg AM responsive and keen '
         'to retain GETC as a multi-year customer. No service incidents in 2025.',
         'ACHIEVED'),

        (_uid(41,  3), INST_BBG_RENEWAL, 2, -120, '2026-09-02',
         'Benchmark vendor pricing against market alternatives', 'PROCUREMENT_ANALYST',
         'Pricing benchmark report', 'Use MARKET_BENCHMARK leverage tactic in negotiations',
         True, '2026-02-10T14:00:00+00:00', EMILY,
         'Benchmark complete. Bloomberg priced 12% above market median. '
         'FactSet and Refinitiv confirmed as viable alternatives but lack '
         'commodity depth for Energy Trading Desk requirements.',
         'PARTIALLY_ACHIEVED'),

        (_uid(41,  4), INST_BBG_RENEWAL, 3, -90, '2026-04-01',
         'Open renewal discussions with vendor account manager', 'PROCUREMENT_MANAGER',
         'Initial renewal proposal from vendor', None,
         True, '2026-03-05T11:00:00+00:00', DAVID,
         'Bloomberg AM presented 4.5% uplift proposal. David countered citing '
         '12% premium vs market median and 62% Data License utilisation. '
         'Vendor acknowledged data and agreed to escalate internally for approval.',
         'ACHIEVED'),

        (_uid(41,  5), INST_BBG_RENEWAL, 4, -60, '2026-05-01',
         'Counter-propose pricing using usage data and benchmark evidence', 'PROCUREMENT_MANAGER',
         'Counter-proposal document', 'Use USAGE_DATA and BUDGET_CONSTRAINT leverage tactics',
         False, None, None, None, None),

        (_uid(41,  6), INST_BBG_RENEWAL, 5, -30, '2026-12-01',
         'Finalise renewal terms and legal review', 'LEGAL',
         'Approved renewal amendment', None,
         False, None, None, None, None),

        (_uid(41,  7), INST_BBG_RENEWAL, 6, 0, '2026-06-30',
         'Sign renewal; record outcome and lessons learned', 'PROCUREMENT_MANAGER',
         'Signed renewal; negotiation outcome record', None,
         False, None, None, None, None),

        # ── INST_PLATTS_CONSOL — Vendor Consolidation vs Platts (COMPLETED 10/10) ──
        # Contract end: 2026-09-30.  All 10 steps completed; last 3 done ahead of schedule.
        (_uid(41, 11), INST_PLATTS_CONSOL, 0, -270, '2026-01-03',
         'Run overlap analysis and identify consolidation candidates', 'PROCUREMENT_ANALYST',
         'Overlap analysis report with consolidation shortlist',
         'Use the platform overlap dashboard to pull current scores',
         True, '2025-09-08T09:00:00+00:00', EMILY,
         'Overlap analysis run. Platts Oil and Argus Crude show 71% coverage '
         'overlap. Both shortlisted for consolidation review.',
         'ACHIEVED'),

        (_uid(41, 12), INST_PLATTS_CONSOL, 1, -240, '2026-02-02',
         'Assess subscription dependencies and switching costs', 'PROCUREMENT_ANALYST',
         'Dependency impact assessment per subscription',
         'Focus on MISSION_CRITICAL and IMPORTANT dependencies',
         True, '2025-10-10T10:30:00+00:00', EMILY,
         'Energy Desk confirmed Argus Crude covers 90% of Platts Oil use cases. '
         'Switching cost estimated at 3 months parallel run (~$45K one-off).',
         'ACHIEVED'),

        (_uid(41, 13), INST_PLATTS_CONSOL, 2, -210, '2026-03-04',
         'Issue RFI to 2\u20133 alternative vendors', 'PROCUREMENT_MANAGER',
         'RFI document and vendor responses',
         'Use product comparison data to frame RFI questions',
         True, '2025-11-07T14:00:00+00:00', DAVID,
         'RFI issued to Argus, OPIS, and S&P Global Commodity Insights. '
         'Argus and OPIS responded with full coverage maps; S&P declined to respond.',
         'PARTIALLY_ACHIEVED'),

        (_uid(41, 14), INST_PLATTS_CONSOL, 3, -180, '2026-04-03',
         'Present consolidation scenario to business units', 'PROCUREMENT_MANAGER',
         'Stakeholder sign-off document',
         'Address coverage gaps and transition timelines',
         True, '2025-12-09T11:00:00+00:00', DAVID,
         'Commodities Desk and Energy Trading signed off on consolidation plan. '
         'Risk & Compliance requested 90-day parallel run as a coverage risk mitigation.',
         'ACHIEVED'),

        (_uid(41, 15), INST_PLATTS_CONSOL, 4, -150, '2026-05-03',
         'Issue formal RFP to shortlisted vendors', 'PROCUREMENT_MANAGER',
         'RFP responses and scoring matrix', None,
         True, '2026-01-08T10:00:00+00:00', EMILY,
         'RFP issued to Argus and OPIS. Argus scored 88/100 on evaluation matrix; '
         'OPIS 71/100. Argus selected as preferred vendor on coverage and support SLAs.',
         'ACHIEVED'),

        (_uid(41, 16), INST_PLATTS_CONSOL, 5, -120, '2026-06-02',
         'Open negotiations with preferred vendor using volume commitment leverage',
         'PROCUREMENT_MANAGER',
         'Initial negotiation position paper',
         'Leverage consolidated volume; target 15\u201325% discount vs. current split spend',
         True, '2026-02-05T15:30:00+00:00', DAVID,
         'Negotiation opened. Argus offered 14% volume discount on consolidated '
         'Crude + Gas bundle. David pushed for 18% citing 3-year commitment intent.',
         'ACHIEVED'),

        (_uid(41, 17), INST_PLATTS_CONSOL, 6, -90, '2026-07-02',
         'Finalise contract terms and SLA commitments', 'LEGAL',
         'Redlined contract draft',
         'Ensure MFN, termination-for-convenience, and audit rights clauses',
         True, '2026-03-10T13:00:00+00:00', DAVID,
         'Contract finalised at 16% discount on consolidated volume. '
         'MFN clause, 90-day termination-for-convenience, and annual audit rights all secured.',
         'ACHIEVED'),

        (_uid(41, 18), INST_PLATTS_CONSOL, 7, -60, '2026-08-01',
         'Plan parallel run period and transition timeline', 'PROCUREMENT_ANALYST',
         'Transition plan with cutover dates', None,
         True, '2026-03-20T10:00:00+00:00', EMILY,
         '60-day parallel run plan drafted and agreed with Energy Desk: '
         '2026-08-01 to 2026-09-30. Completed ahead of schedule.',
         'ACHIEVED'),

        (_uid(41, 19), INST_PLATTS_CONSOL, 8, -30, '2026-08-31',
         'Serve notice on cancelled subscriptions', 'PROCUREMENT_MANAGER',
         'Notice letters to discontinued vendors',
         'Verify notice period obligations per contract clauses',
         True, '2026-03-25T09:30:00+00:00', EMILY,
         'Formal notice served to Platts on 25 Mar 2026. 60-day contractual notice '
         'period satisfied. Platts Gas Assessment retained separately under existing terms.',
         'ACHIEVED'),

        (_uid(41, 20), INST_PLATTS_CONSOL, 9, 0, '2026-09-30',
         'Execute new consolidated contract and document lessons learned',
         'PROCUREMENT_MANAGER',
         'Signed contract; negotiation outcome record', None,
         True, '2026-03-28T15:00:00+00:00', DAVID,
         'Argus contract executed early (28 Mar 2026). Net saving: 16% vs prior '
         'Platts Oil spend (~$29K p.a.). Consolidation completed 2 months ahead of '
         'schedule. Key lesson: strong Argus onboarding support shortened parallel run.',
         'ACHIEVED'),

        # ── INST_ARGUS_COMPET — Competitive Bid vs Argus (NOT_STARTED 0/10) ──
        # Contract end: 2026-09-30.  Instantiated 2026-03-28; steps 0-4 are past-due.
        # Demos urgency: procurement manager needs to catch up immediately.
        (_uid(41, 21), INST_ARGUS_COMPET, 0, -270, '2026-01-03',
         'Confirm BATNA: validate alternative products can meet requirements',
         'PROCUREMENT_ANALYST',
         'BATNA assessment report',
         'Use the platform BATNA score endpoint to confirm strength',
         False, None, None, None, None),

        (_uid(41, 22), INST_ARGUS_COMPET, 1, -240, '2026-02-02',
         'Notify incumbent of intent to run competitive process', 'PROCUREMENT_MANAGER',
         'Intent-to-bid letter', 'Use INTENT_TO_NOT_RENEW leverage tactic',
         False, None, None, None, None),

        (_uid(41, 23), INST_ARGUS_COMPET, 2, -210, '2026-03-04',
         'Issue RFP to 3\u20134 alternative vendors', 'PROCUREMENT_MANAGER',
         'RFP with detailed scoring criteria',
         'Include coverage, SLA, pricing, and support criteria',
         False, None, None, None, None),

        (_uid(41, 24), INST_ARGUS_COMPET, 3, -180, '2026-04-03',
         'Evaluate RFP responses and shortlist to 2 finalists', 'PROCUREMENT_ANALYST',
         'Vendor evaluation scorecard', None,
         False, None, None, None, None),

        (_uid(41, 25), INST_ARGUS_COMPET, 4, -150, '2026-05-03',
         'Present competitive alternatives to incumbent; request best offer',
         'PROCUREMENT_MANAGER',
         'Incumbent best-and-final offer', 'Use COMPETITIVE_ALTERNATIVE leverage tactic',
         False, None, None, None, None),

        (_uid(41, 26), INST_ARGUS_COMPET, 5, -120, '2026-06-02',
         'Run finalist negotiations in parallel', 'PROCUREMENT_MANAGER',
         'Final bid comparison matrix', None,
         False, None, None, None, None),

        (_uid(41, 27), INST_ARGUS_COMPET, 6, -90, '2026-07-02',
         'Select preferred vendor; notify unsuccessful bidders', 'PROCUREMENT_MANAGER',
         'Award decision memo', None,
         False, None, None, None, None),

        (_uid(41, 28), INST_ARGUS_COMPET, 7, -60, '2026-08-01',
         'Legal contract negotiation with preferred vendor', 'LEGAL',
         'Executed contract draft',
         'Insist on MFN, termination-for-convenience, and price-protection clauses',
         False, None, None, None, None),

        (_uid(41, 29), INST_ARGUS_COMPET, 8, -30, '2026-08-31',
         'Plan parallel run and transition; serve notice on incumbent if switching',
         'PROCUREMENT_ANALYST',
         'Transition plan', None,
         False, None, None, None, None),

        (_uid(41, 30), INST_ARGUS_COMPET, 9, 0, '2026-09-30',
         'Execute new contract; document outcome and lessons learned',
         'PROCUREMENT_MANAGER',
         'Signed contract; negotiation outcome record', None,
         False, None, None, None, None),

        # ── INST_ICIS_RENEWAL — Standard Renewal vs ICIS (IN_PROGRESS 1/7) ──
        # Contract end: 2026-08-31.  Step 0 action_date 2026-03-04 was past-due;
        # completed on 2026-03-10 (6 days late).  Remaining steps are upcoming.
        (_uid(41, 31), INST_ICIS_RENEWAL, 0, -180, '2026-03-04',
         'Review current contract terms and usage data', 'PROCUREMENT_ANALYST',
         'Contract review summary', 'Check usage trends for underutilised seats',
         True, '2026-03-10T11:00:00+00:00', EMILY,
         'ICIS contract reviewed. 3 of 5 seats actively utilised. Chemical Business '
         'coverage rated essential by Commodities Desk. No strong direct alternative '
         'identified — BATNA is WEAK, noted for negotiation strategy.',
         'ACHIEVED'),

        (_uid(41, 32), INST_ICIS_RENEWAL, 1, -150, '2026-04-03',
         'Assess relationship score and vendor satisfaction', 'PROCUREMENT_ANALYST',
         'Relationship score update', 'Log latest vendor relationship score in the platform',
         False, None, None, None, None),

        (_uid(41, 33), INST_ICIS_RENEWAL, 2, -120, '2026-05-03',
         'Benchmark vendor pricing against market alternatives', 'PROCUREMENT_ANALYST',
         'Pricing benchmark report', 'Use MARKET_BENCHMARK leverage tactic in negotiations',
         False, None, None, None, None),

        (_uid(41, 34), INST_ICIS_RENEWAL, 3, -90, '2026-06-02',
         'Open renewal discussions with vendor account manager', 'PROCUREMENT_MANAGER',
         'Initial renewal proposal from vendor', None,
         False, None, None, None, None),

        (_uid(41, 35), INST_ICIS_RENEWAL, 4, -60, '2026-07-02',
         'Counter-propose pricing using usage data and benchmark evidence',
         'PROCUREMENT_MANAGER',
         'Counter-proposal document', 'Use USAGE_DATA and BUDGET_CONSTRAINT leverage tactics',
         False, None, None, None, None),

        (_uid(41, 36), INST_ICIS_RENEWAL, 5, -30, '2026-08-01',
         'Finalise renewal terms and legal review', 'LEGAL',
         'Approved renewal amendment', None,
         False, None, None, None, None),

        (_uid(41, 37), INST_ICIS_RENEWAL, 6, 0, '2026-08-31',
         'Sign renewal; record outcome and lessons learned', 'PROCUREMENT_MANAGER',
         'Signed renewal; negotiation outcome record', None,
         False, None, None, None, None),
    ]

    for row in _steps:
        (step_id, inst_id, step_order, offset_days, action_date,
         action, role, deliverable, notes,
         is_completed, completed_at, completed_by,
         outcome, outcome_rating) = row

        completed_at_sql  = f"'{completed_at}'"  if completed_at  else "NULL"
        completed_by_sql  = f"'{completed_by}'"  if completed_by  else "NULL"
        outcome_rating_sql = f"'{outcome_rating}'" if outcome_rating else "NULL"
        is_completed_sql  = "true" if is_completed else "false"

        conn.execute(text(f"""
            INSERT INTO instantiated_playbook_steps (
                step_id, instantiated_playbook_id, tenant_id, step_order,
                milestone_offset_days, action_date, action, responsible_role,
                deliverable, notes, is_completed, completed_at, completed_by,
                outcome, outcome_rating, created_at, updated_at
            ) VALUES (
                '{step_id}', '{inst_id}', '{T}', {step_order},
                {offset_days}, :action_date, :action, :role,
                :deliverable, :notes, {is_completed_sql},
                {completed_at_sql}, {completed_by_sql},
                :outcome, {outcome_rating_sql}, NOW(), NOW()
            ) ON CONFLICT DO NOTHING
        """), {
            "action_date":  action_date,
            "action":       action,
            "role":         role,
            "deliverable":  deliverable,
            "notes":        notes,
            "outcome":      outcome,
        })


def _seed_negotiation_outcomes(conn, vendors: dict) -> None:
    # p128: rows extended with currency + 4 taxonomy fields:
    #   pricing_model_at_start, pricing_model_agreed,
    #   license_structure_at_start, license_structure_agreed
    #
    # Pricing model alignment with subscriptions (for avg_discount_by_pricing_model validation):
    #   Bloomberg    → PER_SEAT   (Terminal focus; BBG Data License is TIERED but Terminal drove the negotiation)
    #   S&P Global   → PER_SEAT   (single PER_SEAT subscription)
    #   Platts       → PER_DATASET (both Oil + Gas subs are PER_DATASET — uniform)
    #   Wood Mac     → MODULE_BASED (single MODULE_BASED subscription)
    #   Argus        → PER_DATASET (enterprise PER_DATASET)
    #   ICIS         → MODULE_BASED (single MODULE_BASED subscription, EUR-denominated)
    #   Kpler        → TIERED      (single TIERED subscription)
    #
    # E2E check for avg_discount_by_pricing_model:
    #   PER_SEAT:    Bloomberg 10.94% + S&P Global 8.62% → avg 9.8%
    #   PER_DATASET: Platts 2.61%    + Argus 7.61%       → avg 5.1%
    #   MODULE_BASED:Wood Mac 6.38%  + ICIS 6.25%        → avg 6.3%
    #   TIERED:      Kpler 6.86%                         → avg 6.9%
    rows = [
        # (oid, ctr_id, vname, year, start, target, final, disc_ask, disc_list,
        #  tactics, concessions, duration, batna, rating, conductor, playbook, currency,
        #  pm_at_start, pm_agreed, ls_at_start, ls_agreed)
        (_uid(27, 1), CTR_BBG, "Bloomberg", 2023,
         320000, 285000, 285000, 10.94, 20.00,
         ["ALTERNATIVE_PRESENTED", "VOLUME_COMMITMENT"], "Extended support contract to 3 years.",
         45, "MODERATE", "GOOD", DAVID, PB_RENEWAL, "USD",
         "PER_SEAT", "PER_SEAT", "NAMED_USER", "NAMED_USER"),
        (_uid(27, 2), CTR_SPG, "S&P Global", 2024,
         290000, 265000, 265000,  8.62, 12.50,
         ["ALTERNATIVE_PRESENTED", "SEAT_REDUCTION"], "Added ESG module at no extra charge.",
         30, "MODERATE", "GOOD", EMILY, PB_RENEWAL, "USD",
         "PER_SEAT", "PER_SEAT", "NAMED_USER", "NAMED_USER"),
        (_uid(27, 3), CTR_PLATTS, "Platts", 2023,
         115000, 110000, 112000,  2.61,  5.00,
         ["VOLUME_COMMITMENT"], "No concessions from vendor.",
         20, "WEAK", "ACCEPTABLE", EMILY, None, "USD",
         "PER_DATASET", "PER_DATASET", "INTERNAL_USE_ONLY", "INTERNAL_USE_ONLY"),
        (_uid(27, 4), CTR_WMAC, "Wood Mackenzie", 2024,
         235000, 220000, 220000,  6.38, 17.00,
         ["ALTERNATIVE_PRESENTED", "VOLUME_COMMITMENT"],
         "Added LNG module at no extra charge for Year 1.",
         35, "MODERATE", "GOOD", EMILY, PB_RENEWAL, "USD",
         "MODULE_BASED", "MODULE_BASED", "ENTERPRISE_WIDE", "ENTERPRISE_WIDE"),
        (_uid(27, 5), CTR_ARGUS, "Argus Media", 2024,
          92000,  85000,  85000,  7.61, 15.00,
         ["REDUCE_SEATS"], "No additional concessions from Argus.",
         14, "WEAK", "ACCEPTABLE", EMILY, None, "USD",
         "PER_DATASET", "PER_DATASET", "INTERNAL_USE_ONLY", "INTERNAL_USE_ONLY"),
        # p128 — ICIS: MODULE_BASED / EUR — adds second data point for MODULE_BASED group
        (_uid(27, 6), CTR_ICIS, "ICIS", 2023,
          80000,  72000,  75000,  6.25, 16.67,
         ["ALTERNATIVE_PRESENTED"],
         "No additional concessions. Vendor cited editorial cost increases.",
         25, "WEAK", "ACCEPTABLE", EMILY, None, "EUR",
         "MODULE_BASED", "MODULE_BASED", "INTERNAL_USE_ONLY", "INTERNAL_USE_ONLY"),
        # p128 — Kpler: TIERED / USD — sole representative of TIERED pricing model group
        (_uid(27, 7), CTR_KPLER, "Kpler", 2025,
         102000,  92000,  95000,  6.86, 13.64,
         ["ALTERNATIVE_PRESENTED", "VOLUME_COMMITMENT"],
         "Added two additional commodity verticals at no extra cost.",
         18, "MODERATE", "GOOD", EMILY, None, "USD",
         "TIERED", "TIERED", "INTERNAL_USE_ONLY", "INTERNAL_USE_ONLY"),
    ]
    for (oid, ctr_id, vname, year, start, target, final, disc_ask, disc_list,
         tactics, concessions, duration, batna, rating, conductor, pb, currency,
         pm_at_start, pm_agreed, ls_at_start, ls_agreed) in rows:
        vid = vendors[vname]
        pb_sql = f"'{pb}'" if pb else "NULL"
        conn.execute(text(f"""
            INSERT INTO negotiation_outcomes (
                outcome_id, tenant_id, contract_id, vendor_id, negotiation_year,
                starting_position, target_position, final_outcome,
                discount_from_ask_pct, discount_from_list_pct,
                tactics_used, vendor_concessions, duration_days,
                batna_strength_at_start, outcome_rating,
                conducted_by, playbook_id, currency_code,
                pricing_model_at_start, pricing_model_agreed,
                license_structure_at_start, license_structure_agreed,
                created_at, updated_at
            ) VALUES (
                '{oid}', '{T}', '{ctr_id}', CAST(:vid AS uuid), {year},
                {start}, {target}, {final},
                {disc_ask}, {disc_list},
                :tactics, :concessions, {duration},
                :batna, :rating,
                '{conductor}', {pb_sql}, :currency,
                :pm_at_start, :pm_agreed,
                :ls_at_start, :ls_agreed,
                NOW(), NOW()
            ) ON CONFLICT DO NOTHING
        """), {"vid": vid, "tactics": tactics, "concessions": concessions,
               "batna": batna, "rating": rating, "currency": currency,
               "pm_at_start": pm_at_start, "pm_agreed": pm_agreed,
               "ls_at_start": ls_at_start, "ls_agreed": ls_agreed})


def _seed_negotiation_events(conn) -> None:
    # p128: rows extended with pricing_model_code and license_structure_code.
    #
    # Auto-inject logic (service layer 5a) behaviour reflected in seed data:
    #   Platts events   → PER_DATASET / INTERNAL_USE_ONLY — both Platts subs share the same
    #                     pricing model; 5a would auto-inject these on any new event created
    #                     via API. Seeded explicitly here to show the expected final state.
    #   Bloomberg event → NULL / NULL — CTR_BBG has two subs with DIFFERENT pricing models
    #                     (PER_SEAT Terminal + TIERED Data License). 5a detects >1 distinct
    #                     value and correctly leaves both fields NULL. New events via API
    #                     will also receive NULL for this contract.
    #   S&P Global event→ PER_SEAT / NAMED_USER — single uniform subscription; 5a would
    #                     auto-inject. Seeded explicitly to match auto-inject output.
    rows = [
        # (eid, ctr_id, etype, edate, conductor, contact_id,
        #  vendor_ask, our_target, agreed, disc_pct, leverage, outcome, notes, currency,
        #  linked_scenario_id, pricing_model_code, license_structure_code)
        (_uid(28, 1), CTR_PLATTS, "INITIAL_OFFER",       "2026-01-15",
         EMILY, CONTACT_PLATTS_AM, 196000, 160000, None, None,
         ["SEAT_REDUCTION"], None,
         "Platts proposed 9% uplift citing CPI. We countered with usage data showing 50% utilisation.",
         "USD", None,
         "PER_DATASET", "INTERNAL_USE_ONLY"),
        (_uid(28, 2), CTR_PLATTS, "COUNTER_OFFER",       "2026-02-10",
         EMILY, CONTACT_PLATTS_AM, 192000, 165000, None, None,
         ["ALTERNATIVE_PRESENTED"], None,
         "Presented Argus Crude Report as direct substitute. Vendor softened but not enough.",
         "USD", None,
         "PER_DATASET", "INTERNAL_USE_ONLY"),
        (_uid(28, 3), CTR_PLATTS, "INTENT_TO_NOT_RENEW", "2026-03-05",
         DAVID, CONTACT_PLATTS_AM, None, None, None, None,
         ["ALTERNATIVE_PRESENTED", "VOLUME_COMMITMENT"], None,
         "Formally notified vendor of non-renewal intent pending Energy Desk validation of BBG+Argus coverage.",
         "USD", None,
         "PER_DATASET", "INTERNAL_USE_ONLY"),
        # Bloomberg — initial offer linked to the APPROVED renegotiation scenario.
        # CTR_BBG has PER_SEAT (Terminal) + TIERED (Data License) — two distinct pricing
        # models. 5a does NOT auto-inject; pricing_model_code remains NULL.
        (_uid(28, 4), CTR_BBG, "INITIAL_OFFER",          "2025-09-20",
         DAVID, CONTACT_BBG_AM, 490000, 450000, None, None,
         ["VOLUME_COMMITMENT"], None,
         "Bloomberg proposed 4% uplift. We pre-presented usage metrics and committed to 3-year term.",
         "USD", SCEN_BBG_RENEG,
         None, None),
        # S&P Global 2024 — concluded negotiation (demonstrates FINAL_AGREEMENT with agreed_amount).
        # CTR_SPG has a single PER_SEAT subscription; 5a would auto-inject PER_SEAT/NAMED_USER.
        (_uid(28, 5), CTR_SPG, "FINAL_AGREEMENT",        "2024-01-10",
         EMILY, _uid(29, 4), 290000, 265000, 265000, 8.62,
         ["ALTERNATIVE_PRESENTED", "REDUCE_SEATS"], "GOOD",
         "S&P Global agreed 8.6% discount from initial ask. Added ESG module at no extra charge for Year 1.",
         "USD", None,
         "PER_SEAT", "NAMED_USER"),
    ]
    for (eid, ctr_id, etype, edate, conductor, contact_id,
         vendor_ask, our_target, agreed, disc_pct,
         leverage, outcome, notes, currency, linked_scen,
         pm_code, ls_code) in rows:
        vendor_ask_sql = str(vendor_ask) if vendor_ask is not None else "NULL"
        our_target_sql = str(our_target) if our_target is not None else "NULL"
        agreed_sql     = str(agreed)     if agreed     is not None else "NULL"
        disc_sql       = str(disc_pct)   if disc_pct   is not None else "NULL"
        outcome_sql    = f"'{outcome}'"  if outcome    else "NULL"
        linked_sql     = f"'{linked_scen}'" if linked_scen else "NULL"
        conn.execute(text(f"""
            INSERT INTO negotiation_events (
                event_id, tenant_id, contract_id, event_type, event_date,
                conducted_by, vendor_contact_id,
                vendor_initial_ask, our_target, agreed_amount,
                discount_achieved_pct, leverage_used,
                outcome_assessment, notes, currency_code,
                linked_scenario_id,
                pricing_model_code, license_structure_code,
                created_at, updated_at
            ) VALUES (
                '{eid}', '{T}', '{ctr_id}', :etype, :edate,
                '{conductor}', '{contact_id}',
                {vendor_ask_sql}, {our_target_sql}, {agreed_sql},
                {disc_sql}, :leverage,
                {outcome_sql}, :notes, :currency,
                {linked_sql},
                :pm_code, :ls_code,
                NOW(), NOW()
            ) ON CONFLICT DO NOTHING
        """), {"etype": etype, "edate": edate, "leverage": leverage,
               "notes": notes, "currency": currency,
               "pm_code": pm_code, "ls_code": ls_code})


def _seed_approval_chains(conn) -> None:
    steps_two = json.dumps([
        {"step_order": 1, "approver_role": "PROCUREMENT_MANAGER", "is_required": True},
        {"step_order": 2, "approver_role": "FINANCE_REVIEWER",    "is_required": True},
    ])
    steps_one = json.dumps([
        {"step_order": 1, "approver_role": "FINANCE_REVIEWER", "is_required": True},
    ])
    conn.execute(text(f"""
        INSERT INTO approval_chains (
            chain_id, tenant_id, chain_name, entity_type,
            value_threshold_min, is_active, steps, threshold_currency,
            created_at, updated_at
        ) VALUES
        ('{CHAIN_SCENARIO}', '{T}', 'Scenario Approval — High Value', 'SCENARIO',
         100000, true, :steps_two, 'USD', NOW(), NOW()),
        ('{CHAIN_BUDGET}',   '{T}', 'Budget Approval',                 'BUDGET',
         0,      true, :steps_one, 'USD', NOW(), NOW()),
        ('{CHAIN_CONTRACT}', '{T}', 'Contract Renewal Approval',       'CONTRACT',
         50000,  true, :steps_two, 'USD', NOW(), NOW())
        ON CONFLICT DO NOTHING
    """), {"steps_two": steps_two, "steps_one": steps_one})


def _seed_approval_requests(conn) -> None:
    conn.execute(text(f"""
        INSERT INTO approval_requests (
            request_id, tenant_id, chain_id, entity_type, entity_id,
            requested_by, current_step, overall_status, submitted_at,
            entity_name,
            created_at, updated_at
        ) VALUES
        ('{REQ_SCENARIO}',  '{T}', '{CHAIN_SCENARIO}', 'SCENARIO', '{SCEN_PLATTS}',
         '{EMILY}', 1, 'IN_PROGRESS', NOW(),
         'Platts Replacement — Consolidate onto BBG Terminal + Argus',
         NOW(), NOW()),
        ('{REQ_BUDGET}',    '{T}', '{CHAIN_BUDGET}',   'BUDGET',   '{_uid(19,1)}',
         '{DAVID}', 1, 'APPROVED',    '2025-11-01 00:00:00+00',
         'FY2026 — Company-Wide',
         NOW(), NOW()),
        ('{REQ_SCENARIO2}', '{T}', '{CHAIN_SCENARIO}', 'SCENARIO', '{SCEN_BBG_RENEG}',
         '{EMILY}', 2, 'APPROVED',    '2025-10-01 00:00:00+00',
         'Bloomberg Terminal Renewal — 10% Discount Target',
         NOW(), NOW()),
        ('{REQ_CONTRACT}',  '{T}', '{CHAIN_CONTRACT}', 'CONTRACT', '{CTR_PLATTS}',
         '{EMILY}', 2, 'IN_PROGRESS', '2026-03-20 09:00:00+00',
         'Platts — GETC-PLT-2023',
         NOW(), NOW()),
        -- PENDING: S&P Global seat reduction scenario awaiting first approver
        ('{REQ_PENDING}',   '{T}', '{CHAIN_SCENARIO}', 'SCENARIO', '{SCEN_SPG_SEATS}',
         '{EMILY}', 1, 'PENDING',     '2026-03-25 14:00:00+00',
         'S&P Global Seat Reduction — 20 to 15 Users',
         NOW(), NOW()),
        -- REJECTED: FY2026 Global Commodities budget rejected at Finance step
        ('{REQ_REJECTED}',  '{T}', '{CHAIN_BUDGET}',   'BUDGET',   '{_uid(19,3)}',
         '{DAVID}', 1, 'REJECTED',    '2025-08-01 09:00:00+00',
         'FY2026 — Global Commodities',
         NOW(), NOW())
        ON CONFLICT DO NOTHING
    """))


def _seed_approval_decisions(conn) -> None:
    conn.execute(text(f"""
        INSERT INTO approval_decisions (
            decision_id, tenant_id, request_id, step_order,
            approver_id, decision, comments, decided_at,
            created_at, updated_at
        ) VALUES
        ('{_uid(33, 1)}', '{T}', '{REQ_BUDGET}',    1,
         '{JOHN}',  'APPROVED',
         'FY2026 data budget approved. Company-wide allocation locked.',
         '2025-11-05 00:00:00+00', NOW(), NOW()),
        ('{_uid(33, 2)}', '{T}', '{REQ_SCENARIO}',  1,
         '{DAVID}', 'APPROVED',
         'Scenario approved at procurement level. Pending finance sign-off.',
         NOW(), NOW(), NOW()),
        ('{_uid(33, 3)}', '{T}', '{REQ_SCENARIO2}', 1,
         '{DAVID}', 'APPROVED',
         'Bloomberg renewal strategy approved at procurement level.',
         '2025-10-05 00:00:00+00', NOW(), NOW()),
        ('{_uid(33, 4)}', '{T}', '{REQ_SCENARIO2}', 2,
         '{JOHN}',  'APPROVED',
         'Approved. Bloomberg is mission-critical; 10% discount target is achievable based on benchmark data.',
         '2025-10-10 00:00:00+00', NOW(), NOW()),
        ('{_uid(33, 5)}', '{T}', '{REQ_CONTRACT}',  1,
         '{DAVID}', 'APPROVED',
         'Platts renewal approved at procurement level. Recommending non-renewal pending Energy Desk validation.',
         '2026-03-21 00:00:00+00', NOW(), NOW()),
        -- REJECTED decision for REQ_REJECTED (FY2025 budget amendment)
        ('{_uid(33, 6)}', '{T}', '{REQ_REJECTED}',  1,
         '{JOHN}',  'REJECTED',
         'FY2025 budget amendment rejected. Global Commodities BU already at 105% of approved budget. '
         'Resubmit at FY2026 planning cycle with full business case.',
         '2025-08-05 00:00:00+00', NOW(), NOW())
        ON CONFLICT DO NOTHING
    """))


def _seed_scheduled_jobs(conn) -> None:
    """Seed scheduled_jobs for the GETC demo tenant (Pattern 1 — DB-driven dispatcher).

    Two nightly jobs per tenant:
      02:00 UTC — portfolio_insights.recompute_all_tenant
      03:00 UTC — portfolio_insights.regenerate_insights

    priority_queue = 'default' (GETC is STANDARD tier → maps to default queue).
    next_run_at set to tomorrow's slot so the dispatcher doesn't fire immediately
    on first seed.
    """
    conn.execute(text(f"""
        INSERT INTO scheduled_jobs (
            task_name, tenant_id, priority_queue,
            cron_expression, next_run_at, is_active, created_at, updated_at
        ) VALUES
        (
            'recompute_all_tenant_task',
            '{T}', 'default',
            '0 2 * * *',
            (NOW() AT TIME ZONE 'UTC')::date + INTERVAL '1 day' + INTERVAL '2 hours',
            true, NOW(), NOW()
        ),
        (
            'regenerate_insights_task',
            '{T}', 'default',
            '0 3 * * *',
            (NOW() AT TIME ZONE 'UTC')::date + INTERVAL '1 day' + INTERVAL '3 hours',
            true, NOW(), NOW()
        )
        ON CONFLICT DO NOTHING
    """))


def _seed_attestation_campaigns(conn) -> None:
    sub_array = f"ARRAY['{SUB_BBG_TERM}', '{SUB_PLATTS_OIL}', '{SUB_SPG}']::varchar[]"
    sub_prerenew = f"ARRAY['{SUB_PLATTS_OIL}', '{SUB_PLATTS_GAS}', '{SUB_ARGUS}']::varchar[]"
    bu_array = f"ARRAY['{BU_ENERGY}', '{BU_COMMODITIES}']::varchar[]"
    conn.execute(text(f"""
        INSERT INTO attestation_campaigns (
            campaign_id, tenant_id, campaign_name, campaign_type,
            created_by, target_subscriptions, target_business_units,
            due_date, status, response_count, total_recipients,
            notes, activated_at, created_at, updated_at
        ) VALUES
        (
            '{CAMP_Q1}', '{T}', 'Q1 2026 Quarterly Usage Review',
            'QUARTERLY_REVIEW', '{DAVID}',
            {sub_array}, {bu_array},
            '2026-04-15', 'ACTIVE', 3, 6,
            'Quarterly usage attestation for core Bloomberg and S&P Global subscriptions.',
            '2026-03-01 09:00:00+00', NOW(), NOW()
        ),
        (
            '{CAMP_PRERENEW}', '{T}', 'Platts & Argus Pre-Renewal Attestation',
            'PRE_RENEWAL', '{EMILY}',
            {sub_prerenew}, NULL,
            '2026-07-31', 'ACTIVE', 2, 5,
            'Pre-renewal attestation for Platts and Argus ahead of September 2026 contract expiry.',
            '2026-03-10 09:00:00+00', NOW(), NOW()
        ),
        (
            '{CAMP_DRAFT}', '{T}', 'Wood Mackenzie & Kpler Annual Value Review',
            'AD_HOC', '{DAVID}',
            ARRAY['{SUB_WMAC}', '{SUB_KPLER}']::varchar[], ARRAY['{BU_COMMODITIES}', '{BU_ENERGY}']::varchar[],
            '2026-05-01', 'DRAFT', 0, 0,
            'Ad-hoc attestation to validate continued business justification for WoodMac and Kpler ahead of budget planning.',
            NULL, NOW(), NOW()
        ),
        -- CLOSED campaign — Q4 2025 review (100% completion, demonstrates lifecycle end-state)
        (
            '{CAMP_CLOSED}', '{T}', 'Q4 2025 Bloomberg & Platts Usage Review',
            'QUARTERLY_REVIEW', '{DAVID}',
            ARRAY['{SUB_BBG_TERM}', '{SUB_PLATTS_OIL}']::varchar[],
            ARRAY['{BU_ENERGY}']::varchar[],
            '2025-12-15', 'CLOSED', 4, 4,
            'Q4 2025 quarterly usage attestation. All 4 recipients responded. Results fed into Platts non-renewal decision.',
            '2025-11-15 09:00:00+00', NOW(), NOW()
        )
        ON CONFLICT DO NOTHING
    """))


def _seed_attestation_responses(conn) -> None:
    rows = [
        # (resp_id, camp_id, sub_id, respondent, freq, criticality, recommendation, comments)
        (_uid(34, 1), CAMP_Q1, SUB_BBG_TERM, DAVID,
         "DAILY",   "MISSION_CRITICAL", "RENEW",
         "Bloomberg Terminal is essential for daily P&L, cannot operate without it."),
        (_uid(34, 2), CAMP_Q1, SUB_BBG_TERM, MIKE,
         "DAILY",   "MISSION_CRITICAL", "RENEW",
         "Use it every day for crude pricing and FX. Core to trading workflow."),
        (_uid(34, 3), CAMP_Q1, SUB_PLATTS_OIL, EMILY,
         "WEEKLY",  "IMPORTANT",        "RENEGOTIATE",
         "We use Platts Brent for some contractual benchmarks but Bloomberg covers most of it now."),
        (_uid(34, 4), CAMP_PRERENEW, SUB_PLATTS_OIL, MIKE,
         "MONTHLY", "NICE_TO_HAVE",     "CANCEL",
         "Bloomberg Terminal covers all crude price benchmarks I need. "
         "Platts feels redundant since the Bloomberg Terminal coverage improved."),
        (_uid(34, 5), CAMP_PRERENEW, SUB_ARGUS, EMILY,
         "WEEKLY",  "IMPORTANT",        "RENEGOTIATE",
         "Argus Crude is valuable but expensive. Need 20%+ discount to justify renewal."),
        # CAMP_CLOSED — Q4 2025 (all 4 responded; informs the Platts non-renewal decision)
        (_uid(34, 6), CAMP_CLOSED, SUB_BBG_TERM,   DAVID,
         "DAILY",  "MISSION_CRITICAL",  "RENEW",
         "Bloomberg Terminal indispensable. Use it for every trade and pricing decision."),
        (_uid(34, 7), CAMP_CLOSED, SUB_BBG_TERM,   MIKE,
         "DAILY",  "MISSION_CRITICAL",  "RENEW",
         "Cannot function without Bloomberg. Real-time crude prices are essential."),
        (_uid(34, 8), CAMP_CLOSED, SUB_PLATTS_OIL, EMILY,
         "WEEKLY", "NICE_TO_HAVE",      "CANCEL",
         "Bloomberg now covers all our Platts use cases. Recommend non-renewal to save $120K."),
        (_uid(34, 9), CAMP_CLOSED, SUB_PLATTS_OIL, MIKE,
         "MONTHLY","NICE_TO_HAVE",      "CANCEL",
         "Haven't used Platts in 3 months. Bloomberg Terminal covers crude pricing completely."),
    ]
    for (rid, cid, sid, respondent, freq, criticality, recommendation, comments) in rows:
        conn.execute(text(f"""
            INSERT INTO attestation_responses (
                response_id, tenant_id, campaign_id, subscription_id,
                respondent_id, usage_frequency, criticality_assessment,
                renewal_recommendation, comments, responded_at,
                created_at, updated_at
            ) VALUES (
                '{rid}', '{T}', '{cid}', '{sid}',
                '{respondent}', :freq, :criticality,
                :recommendation, :comments, NOW(),
                NOW(), NOW()
            ) ON CONFLICT DO NOTHING
        """), {"freq": freq, "criticality": criticality,
               "recommendation": recommendation, "comments": comments})


def _seed_attestation_recipients(conn) -> None:
    """
    attestation_campaign_recipients.assignment_id is NOT NULL FK →
    subscription_user_assignments. Must run after _seed_user_assignments.

    CAMP_Q1    (total_recipients=6, response_count=3):
      responded:     David+BBG, Mike+BBG, Emily+PLATTS_OIL
      not responded: Emily+BBG, Mike+PLATTS_OIL, David+SPG

    CAMP_PRERENEW (total_recipients=5, response_count=2):
      responded:     Emily+PLATTS_OIL, Mike+PLATTS_OIL
      not responded: Emily+PLATTS_GAS, David+ARGUS, Mike+ARGUS

    CAMP_DRAFT has no recipients yet (status=DRAFT, not activated).
    """
    now_ts = "NOW()"
    rows = [
        # ── CAMP_Q1 ───────────────────────────────────────────────────────────
        # (recip_id, camp_id,       user_id, assignment_id,       sub_id,          email_sent, responded)
        (_uid(35, 1), CAMP_Q1, DAVID, ASGN_DAVID_BBG,        SUB_BBG_TERM,    now_ts, now_ts),  # responded ✓ (34-1)
        (_uid(35, 2), CAMP_Q1, EMILY, ASGN_EMILY_BBG,        SUB_BBG_TERM,    now_ts, None),    # NOT responded
        (_uid(35, 3), CAMP_Q1, MIKE,  ASGN_MIKE_BBG,         SUB_BBG_TERM,    now_ts, now_ts),  # responded ✓ (34-2)
        (_uid(35, 6), CAMP_Q1, EMILY, ASGN_EMILY_PLATTS,     SUB_PLATTS_OIL,  now_ts, now_ts),  # responded ✓ (34-3)
        (_uid(35, 7), CAMP_Q1, MIKE,  ASGN_MIKE_PLATTS,      SUB_PLATTS_OIL,  now_ts, None),    # NOT responded
        (_uid(35, 8), CAMP_Q1, DAVID, ASGN_DAVID_SPG,        SUB_SPG,         now_ts, None),    # NOT responded
        # ── CAMP_PRERENEW ─────────────────────────────────────────────────────
        (_uid(35, 4), CAMP_PRERENEW, EMILY, ASGN_EMILY_PLATTS,     SUB_PLATTS_OIL,  now_ts, now_ts),  # responded ✓ (34-4)
        (_uid(35, 5), CAMP_PRERENEW, MIKE,  ASGN_MIKE_PLATTS,      SUB_PLATTS_OIL,  now_ts, now_ts),  # responded ✓ (34-5)
        (_uid(35, 9), CAMP_PRERENEW, EMILY, ASGN_EMILY_PLATTS_GAS, SUB_PLATTS_GAS,  now_ts, None),    # NOT responded
        (_uid(35,10), CAMP_PRERENEW, DAVID, ASGN_DAVID_ARGUS,      SUB_ARGUS,       now_ts, None),    # NOT responded
        (_uid(35,11), CAMP_PRERENEW, MIKE,  ASGN_MIKE_ARGUS,       SUB_ARGUS,       now_ts, None),    # NOT responded
        # ── CAMP_CLOSED — Q4 2025 (all 4 responded = 100% completion) ─────────
        (_uid(35,12), CAMP_CLOSED, DAVID, ASGN_DAVID_BBG,        SUB_BBG_TERM,    now_ts, now_ts),  # responded ✓ (34-6)
        (_uid(35,13), CAMP_CLOSED, MIKE,  ASGN_MIKE_BBG,         SUB_BBG_TERM,    now_ts, now_ts),  # responded ✓ (34-7)
        (_uid(35,14), CAMP_CLOSED, EMILY, ASGN_EMILY_PLATTS,     SUB_PLATTS_OIL,  now_ts, now_ts),  # responded ✓ (34-8)
        (_uid(35,15), CAMP_CLOSED, MIKE,  ASGN_MIKE_PLATTS,      SUB_PLATTS_OIL,  now_ts, now_ts),  # responded ✓ (34-9)
    ]
    for (rid, camp_id, user_id, asgn_id, sub_id, email_sent_at, responded_at) in rows:
        responded_sql = responded_at if responded_at else "NULL"
        conn.execute(text(f"""
            INSERT INTO attestation_campaign_recipients (
                recipient_id, tenant_id, campaign_id, user_id,
                assignment_id, subscription_id,
                email_sent_at, responded_at,
                created_at, updated_at
            ) VALUES (
                '{rid}', '{T}', '{camp_id}', '{user_id}',
                '{asgn_id}', '{sub_id}',
                {email_sent_at}, {responded_sql},
                NOW(), NOW()
            ) ON CONFLICT DO NOTHING
        """))


# ── Orchestration ─────────────────────────────────────────────────────────────

def run(*, wipe_first: bool = True) -> None:
    import re
    sync_url = re.sub(r'^postgres(ql)?(\+\w+)?://', 'postgresql+psycopg://', DATABASE_URL)
    engine = create_engine(sync_url)

    with engine.begin() as conn:
        # Superuser (mktintel role) bypass policy covers all RLS-protected tables.
        # SET LOCAL is belt-and-suspenders for any policy checking the session setting.
        conn.execute(text(f"SET LOCAL app.current_tenant_id = '{T}'"))

        # Step 0: Catalogue lookup — fail fast if ingestion has not run.
        vendors, products = _lookup_catalogue(conn)
        roles = _lookup_roles(conn)
        print(f"Catalogue: {len(vendors)} vendors, {len(products)} products.")
        print(f"Roles: {list(roles.keys())}")

        # Step 1: Wipe
        if wipe_first:
            _wipe(conn, products)
            print("Wipe complete.")

        # Step 2: Seed — order matches FK dependency graph (Domain_Analysis_Report.md §1)

        # Tenant tier
        _seed_tenant(conn)
        _seed_users(conn, roles)
        _seed_business_units(conn)
        _seed_tenant_config(conn)

        # Vendor relationship data (tenant-scoped, no subscription FK)
        _seed_vendor_contacts(conn, vendors)
        _seed_vendor_relationship_scores(conn, vendors)
        _seed_tenant_vendor_notes(conn, vendors)

        # Contracts → subscriptions → cost chains
        _seed_contracts(conn, vendors)
        _seed_escalation_terms(conn)
        _seed_clauses(conn)
        _seed_subscriptions(conn, products)
        _seed_cost_histories(conn)
        _seed_user_assignments(conn)   # must precede attestation_recipients
        _seed_cost_components(conn)
        _seed_dependencies(conn)
        _seed_usage_records(conn)
        _seed_usage_metrics(conn)       # must follow user_assignments

        # Renewal & budget
        _seed_renewal_milestones(conn)
        _seed_spend_forecasts(conn)
        _seed_budget_allocations(conn)

        # FX + benchmarks
        _seed_fx_rates(conn)
        _seed_benchmark_profiles(conn)
        _seed_benchmark_contributions(conn, products)
        _seed_benchmark_aggregates(conn, products)

        # Overlap intelligence
        _seed_overlap_analyses(conn, products)
        _seed_overlap_coverage_details(conn)  # no tenant_id — must follow analyses
        _seed_overlap_clusters(conn)

        # Scenarios
        _seed_optimisation_scenarios(conn)
        _seed_scenario_actions(conn)

        # Negotiation
        _seed_negotiation_playbooks(conn)
        _seed_negotiation_outcomes(conn, vendors)
        _seed_negotiation_events(conn)   # must follow vendor_contacts
        _seed_instantiated_playbooks(conn)   # must follow negotiation_playbooks + contracts

        # Approvals
        _seed_approval_chains(conn)
        _seed_approval_requests(conn)    # must follow chains + scenarios
        _seed_approval_decisions(conn)   # must follow requests

        # Job infrastructure: scheduled_jobs rows for the demo tenant (Pattern 1)
        _seed_scheduled_jobs(conn)

        # Attestations — recipients MUST follow user_assignments
        _seed_attestation_campaigns(conn)
        _seed_attestation_responses(conn)
        _seed_attestation_recipients(conn)  # NOT NULL FK → subscription_user_assignments

        # Platform-scope: product embeddedness ratings (no tenant_id — survives wipe).
        # Must run before _compute_portfolio_insights() so all 8 indicator ratings exist.
        _seed_product_embeddedness_ratings(conn)

    # Portfolio Insights computed data — runs after the sync psycopg block closes
    # so all source data (subscriptions, overlaps, benchmarks) is committed first.
    _compute_portfolio_insights()

    print(f"Seed complete — APP_ENV={APP_ENV} / tenant GETC ({T})")


def _seed_product_embeddedness_ratings(conn) -> None:
    """Platform-scope: seed H/M/L embeddedness ratings for all active products.

    Ratings are managed by PLATFORM_ADMIN and have no tenant_id, so they survive
    the tenant wipe-and-reseed cycle. ON CONFLICT DO NOTHING makes this idempotent;
    existing ratings from prior admin API writes are preserved.

    Ratings are grounded in real-world commodity/financial data industry usage:
    - API_INTEGRATED, USED_IN_TRADING_MODEL, COUNTERPARTY_CONTRACT, USED_IN_RISK_REPORTING
      were seeded during initial platform setup via the admin API.
    - USED_IN_ERP, USED_IN_BOARD_REPORTING, USED_IN_DAILY_OPERATIONS, USED_AS_REFERENCE
      are Phase 1a additions — this function ensures all 8 × 18 = 144 rows exist.
    """
    ratings = [
        # fmt: off
        # (product_name, vendor_name, indicator_code, rating_code)
        # ── API_INTEGRATED: product exposes a machine-readable data API ─────────────
        ("Argus Crude",                             "Argus Media",                   "API_INTEGRATED",           "MEDIUM"),
        ("Argus Crude Report",                      "Argus Media",                   "API_INTEGRATED",           "MEDIUM"),
        ("Argus Fertilizer",                        "Argus Media",                   "API_INTEGRATED",           "MEDIUM"),
        ("Bloomberg Data License",                  "Bloomberg",                     "API_INTEGRATED",           "HIGH"),
        ("Bloomberg Terminal",                      "Bloomberg",                     "API_INTEGRATED",           "MEDIUM"),
        ("Uranium SEA",                             "Energy Aspects",                "API_INTEGRATED",           "MEDIUM"),
        ("Fastmarkets Base Metals",                 "Fastmarkets",                   "API_INTEGRATED",           "MEDIUM"),
        ("ICIS Chemical Business",                  "ICIS",                          "API_INTEGRATED",           "MEDIUM"),
        ("ICIS Petrochemicals",                     "ICIS",                          "API_INTEGRATED",           "MEDIUM"),
        ("Kpler Commodities",                       "Kpler",                         "API_INTEGRATED",           "MEDIUM"),
        ("Kpler Commodities Tracker",               "Kpler",                         "API_INTEGRATED",           "MEDIUM"),
        ("Platts Gas Assessment",                   "Platts",                        "API_INTEGRATED",           "MEDIUM"),
        ("Platts Oil Price Assessment",             "Platts",                        "API_INTEGRATED",           "MEDIUM"),
        ("S&P Global Market Intelligence",          "S&P Global",                    "API_INTEGRATED",           "MEDIUM"),
        ("Platts Metals",                           "S&P Global Commodity Insights", "API_INTEGRATED",           "MEDIUM"),
        ("Platts Oil Benchmarks",                   "S&P Global Commodity Insights", "API_INTEGRATED",           "MEDIUM"),
        ("S&P Global Market Intelligence Platform", "S&P Global Commodity Insights", "API_INTEGRATED",           "MEDIUM"),
        ("Wood Mackenzie Lens",                     "Wood Mackenzie",                "API_INTEGRATED",           "MEDIUM"),
        # ── USED_IN_TRADING_MODEL: data feeds quantitative or algo trading models ───
        ("Argus Crude",                             "Argus Media",                   "USED_IN_TRADING_MODEL",    "MEDIUM"),
        ("Argus Crude Report",                      "Argus Media",                   "USED_IN_TRADING_MODEL",    "MEDIUM"),
        ("Argus Fertilizer",                        "Argus Media",                   "USED_IN_TRADING_MODEL",    "MEDIUM"),
        ("Bloomberg Data License",                  "Bloomberg",                     "USED_IN_TRADING_MODEL",    "MEDIUM"),
        ("Bloomberg Terminal",                      "Bloomberg",                     "USED_IN_TRADING_MODEL",    "HIGH"),
        ("Uranium SEA",                             "Energy Aspects",                "USED_IN_TRADING_MODEL",    "MEDIUM"),
        ("Fastmarkets Base Metals",                 "Fastmarkets",                   "USED_IN_TRADING_MODEL",    "MEDIUM"),
        ("ICIS Chemical Business",                  "ICIS",                          "USED_IN_TRADING_MODEL",    "MEDIUM"),
        ("ICIS Petrochemicals",                     "ICIS",                          "USED_IN_TRADING_MODEL",    "MEDIUM"),
        ("Kpler Commodities",                       "Kpler",                         "USED_IN_TRADING_MODEL",    "MEDIUM"),
        ("Kpler Commodities Tracker",               "Kpler",                         "USED_IN_TRADING_MODEL",    "MEDIUM"),
        ("Platts Gas Assessment",                   "Platts",                        "USED_IN_TRADING_MODEL",    "MEDIUM"),
        ("Platts Oil Price Assessment",             "Platts",                        "USED_IN_TRADING_MODEL",    "MEDIUM"),
        ("S&P Global Market Intelligence",          "S&P Global",                    "USED_IN_TRADING_MODEL",    "MEDIUM"),
        ("Platts Metals",                           "S&P Global Commodity Insights", "USED_IN_TRADING_MODEL",    "MEDIUM"),
        ("Platts Oil Benchmarks",                   "S&P Global Commodity Insights", "USED_IN_TRADING_MODEL",    "MEDIUM"),
        ("S&P Global Market Intelligence Platform", "S&P Global Commodity Insights", "USED_IN_TRADING_MODEL",    "MEDIUM"),
        ("Wood Mackenzie Lens",                     "Wood Mackenzie",                "USED_IN_TRADING_MODEL",    "MEDIUM"),
        # ── COUNTERPARTY_CONTRACT: referenced in legal contracts with counterparties ─
        ("Argus Crude",                             "Argus Media",                   "COUNTERPARTY_CONTRACT",    "MEDIUM"),
        ("Argus Crude Report",                      "Argus Media",                   "COUNTERPARTY_CONTRACT",    "MEDIUM"),
        ("Argus Fertilizer",                        "Argus Media",                   "COUNTERPARTY_CONTRACT",    "MEDIUM"),
        ("Bloomberg Data License",                  "Bloomberg",                     "COUNTERPARTY_CONTRACT",    "MEDIUM"),
        ("Bloomberg Terminal",                      "Bloomberg",                     "COUNTERPARTY_CONTRACT",    "MEDIUM"),
        ("Uranium SEA",                             "Energy Aspects",                "COUNTERPARTY_CONTRACT",    "MEDIUM"),
        ("Fastmarkets Base Metals",                 "Fastmarkets",                   "COUNTERPARTY_CONTRACT",    "MEDIUM"),
        ("ICIS Chemical Business",                  "ICIS",                          "COUNTERPARTY_CONTRACT",    "MEDIUM"),
        ("ICIS Petrochemicals",                     "ICIS",                          "COUNTERPARTY_CONTRACT",    "MEDIUM"),
        ("Kpler Commodities",                       "Kpler",                         "COUNTERPARTY_CONTRACT",    "MEDIUM"),
        ("Kpler Commodities Tracker",               "Kpler",                         "COUNTERPARTY_CONTRACT",    "MEDIUM"),
        ("Platts Gas Assessment",                   "Platts",                        "COUNTERPARTY_CONTRACT",    "MEDIUM"),
        ("Platts Oil Price Assessment",             "Platts",                        "COUNTERPARTY_CONTRACT",    "MEDIUM"),
        ("S&P Global Market Intelligence",          "S&P Global",                    "COUNTERPARTY_CONTRACT",    "MEDIUM"),
        ("Platts Metals",                           "S&P Global Commodity Insights", "COUNTERPARTY_CONTRACT",    "MEDIUM"),
        ("Platts Oil Benchmarks",                   "S&P Global Commodity Insights", "COUNTERPARTY_CONTRACT",    "MEDIUM"),
        ("S&P Global Market Intelligence Platform", "S&P Global Commodity Insights", "COUNTERPARTY_CONTRACT",    "MEDIUM"),
        ("Wood Mackenzie Lens",                     "Wood Mackenzie",                "COUNTERPARTY_CONTRACT",    "MEDIUM"),
        # ── USED_IN_RISK_REPORTING: feeds regulatory or internal risk reports ───────
        ("Argus Crude",                             "Argus Media",                   "USED_IN_RISK_REPORTING",   "MEDIUM"),
        ("Argus Crude Report",                      "Argus Media",                   "USED_IN_RISK_REPORTING",   "HIGH"),
        ("Argus Fertilizer",                        "Argus Media",                   "USED_IN_RISK_REPORTING",   "MEDIUM"),
        ("Bloomberg Data License",                  "Bloomberg",                     "USED_IN_RISK_REPORTING",   "MEDIUM"),
        ("Bloomberg Terminal",                      "Bloomberg",                     "USED_IN_RISK_REPORTING",   "MEDIUM"),
        ("Uranium SEA",                             "Energy Aspects",                "USED_IN_RISK_REPORTING",   "MEDIUM"),
        ("Fastmarkets Base Metals",                 "Fastmarkets",                   "USED_IN_RISK_REPORTING",   "MEDIUM"),
        ("ICIS Chemical Business",                  "ICIS",                          "USED_IN_RISK_REPORTING",   "MEDIUM"),
        ("ICIS Petrochemicals",                     "ICIS",                          "USED_IN_RISK_REPORTING",   "MEDIUM"),
        ("Kpler Commodities",                       "Kpler",                         "USED_IN_RISK_REPORTING",   "MEDIUM"),
        ("Kpler Commodities Tracker",               "Kpler",                         "USED_IN_RISK_REPORTING",   "MEDIUM"),
        ("Platts Gas Assessment",                   "Platts",                        "USED_IN_RISK_REPORTING",   "MEDIUM"),
        ("Platts Oil Price Assessment",             "Platts",                        "USED_IN_RISK_REPORTING",   "MEDIUM"),
        ("S&P Global Market Intelligence",          "S&P Global",                    "USED_IN_RISK_REPORTING",   "MEDIUM"),
        ("Platts Metals",                           "S&P Global Commodity Insights", "USED_IN_RISK_REPORTING",   "MEDIUM"),
        ("Platts Oil Benchmarks",                   "S&P Global Commodity Insights", "USED_IN_RISK_REPORTING",   "MEDIUM"),
        ("S&P Global Market Intelligence Platform", "S&P Global Commodity Insights", "USED_IN_RISK_REPORTING",   "MEDIUM"),
        ("Wood Mackenzie Lens",                     "Wood Mackenzie",                "USED_IN_RISK_REPORTING",   "MEDIUM"),
        # ── USED_IN_ERP: data feed into ERP / treasury / risk management systems ────
        ("Argus Crude",                             "Argus Media",                   "USED_IN_ERP",              "LOW"),
        ("Argus Crude Report",                      "Argus Media",                   "USED_IN_ERP",              "LOW"),
        ("Argus Fertilizer",                        "Argus Media",                   "USED_IN_ERP",              "LOW"),
        ("Bloomberg Data License",                  "Bloomberg",                     "USED_IN_ERP",              "HIGH"),
        ("Bloomberg Terminal",                      "Bloomberg",                     "USED_IN_ERP",              "MEDIUM"),
        ("Uranium SEA",                             "Energy Aspects",                "USED_IN_ERP",              "LOW"),
        ("Fastmarkets Base Metals",                 "Fastmarkets",                   "USED_IN_ERP",              "LOW"),
        ("ICIS Chemical Business",                  "ICIS",                          "USED_IN_ERP",              "LOW"),
        ("ICIS Petrochemicals",                     "ICIS",                          "USED_IN_ERP",              "LOW"),
        ("Kpler Commodities",                       "Kpler",                         "USED_IN_ERP",              "LOW"),
        ("Kpler Commodities Tracker",               "Kpler",                         "USED_IN_ERP",              "LOW"),
        ("Platts Gas Assessment",                   "Platts",                        "USED_IN_ERP",              "LOW"),
        ("Platts Oil Price Assessment",             "Platts",                        "USED_IN_ERP",              "MEDIUM"),
        ("S&P Global Market Intelligence",          "S&P Global",                    "USED_IN_ERP",              "MEDIUM"),
        ("Platts Metals",                           "S&P Global Commodity Insights", "USED_IN_ERP",              "LOW"),
        ("Platts Oil Benchmarks",                   "S&P Global Commodity Insights", "USED_IN_ERP",              "MEDIUM"),
        ("S&P Global Market Intelligence Platform", "S&P Global Commodity Insights", "USED_IN_ERP",              "MEDIUM"),
        ("Wood Mackenzie Lens",                     "Wood Mackenzie",                "USED_IN_ERP",              "LOW"),
        # ── USED_IN_BOARD_REPORTING: data appears in executive / board-level reports ─
        ("Argus Crude",                             "Argus Media",                   "USED_IN_BOARD_REPORTING",  "LOW"),
        ("Argus Crude Report",                      "Argus Media",                   "USED_IN_BOARD_REPORTING",  "MEDIUM"),
        ("Argus Fertilizer",                        "Argus Media",                   "USED_IN_BOARD_REPORTING",  "LOW"),
        ("Bloomberg Data License",                  "Bloomberg",                     "USED_IN_BOARD_REPORTING",  "MEDIUM"),
        ("Bloomberg Terminal",                      "Bloomberg",                     "USED_IN_BOARD_REPORTING",  "MEDIUM"),
        ("Uranium SEA",                             "Energy Aspects",                "USED_IN_BOARD_REPORTING",  "LOW"),
        ("Fastmarkets Base Metals",                 "Fastmarkets",                   "USED_IN_BOARD_REPORTING",  "LOW"),
        ("ICIS Chemical Business",                  "ICIS",                          "USED_IN_BOARD_REPORTING",  "LOW"),
        ("ICIS Petrochemicals",                     "ICIS",                          "USED_IN_BOARD_REPORTING",  "LOW"),
        ("Kpler Commodities",                       "Kpler",                         "USED_IN_BOARD_REPORTING",  "LOW"),
        ("Kpler Commodities Tracker",               "Kpler",                         "USED_IN_BOARD_REPORTING",  "LOW"),
        ("Platts Gas Assessment",                   "Platts",                        "USED_IN_BOARD_REPORTING",  "LOW"),
        ("Platts Oil Price Assessment",             "Platts",                        "USED_IN_BOARD_REPORTING",  "LOW"),
        ("S&P Global Market Intelligence",          "S&P Global",                    "USED_IN_BOARD_REPORTING",  "HIGH"),
        ("Platts Metals",                           "S&P Global Commodity Insights", "USED_IN_BOARD_REPORTING",  "LOW"),
        ("Platts Oil Benchmarks",                   "S&P Global Commodity Insights", "USED_IN_BOARD_REPORTING",  "MEDIUM"),
        ("S&P Global Market Intelligence Platform", "S&P Global Commodity Insights", "USED_IN_BOARD_REPORTING",  "HIGH"),
        ("Wood Mackenzie Lens",                     "Wood Mackenzie",                "USED_IN_BOARD_REPORTING",  "HIGH"),
        # ── USED_IN_DAILY_OPERATIONS: consumed every working day in live operations ──
        ("Argus Crude",                             "Argus Media",                   "USED_IN_DAILY_OPERATIONS", "HIGH"),
        ("Argus Crude Report",                      "Argus Media",                   "USED_IN_DAILY_OPERATIONS", "HIGH"),
        ("Argus Fertilizer",                        "Argus Media",                   "USED_IN_DAILY_OPERATIONS", "MEDIUM"),
        ("Bloomberg Data License",                  "Bloomberg",                     "USED_IN_DAILY_OPERATIONS", "HIGH"),
        ("Bloomberg Terminal",                      "Bloomberg",                     "USED_IN_DAILY_OPERATIONS", "HIGH"),
        ("Uranium SEA",                             "Energy Aspects",                "USED_IN_DAILY_OPERATIONS", "LOW"),
        ("Fastmarkets Base Metals",                 "Fastmarkets",                   "USED_IN_DAILY_OPERATIONS", "MEDIUM"),
        ("ICIS Chemical Business",                  "ICIS",                          "USED_IN_DAILY_OPERATIONS", "MEDIUM"),
        ("ICIS Petrochemicals",                     "ICIS",                          "USED_IN_DAILY_OPERATIONS", "MEDIUM"),
        ("Kpler Commodities",                       "Kpler",                         "USED_IN_DAILY_OPERATIONS", "HIGH"),
        ("Kpler Commodities Tracker",               "Kpler",                         "USED_IN_DAILY_OPERATIONS", "HIGH"),
        ("Platts Gas Assessment",                   "Platts",                        "USED_IN_DAILY_OPERATIONS", "HIGH"),
        ("Platts Oil Price Assessment",             "Platts",                        "USED_IN_DAILY_OPERATIONS", "HIGH"),
        ("S&P Global Market Intelligence",          "S&P Global",                    "USED_IN_DAILY_OPERATIONS", "MEDIUM"),
        ("Platts Metals",                           "S&P Global Commodity Insights", "USED_IN_DAILY_OPERATIONS", "MEDIUM"),
        ("Platts Oil Benchmarks",                   "S&P Global Commodity Insights", "USED_IN_DAILY_OPERATIONS", "HIGH"),
        ("S&P Global Market Intelligence Platform", "S&P Global Commodity Insights", "USED_IN_DAILY_OPERATIONS", "MEDIUM"),
        ("Wood Mackenzie Lens",                     "Wood Mackenzie",                "USED_IN_DAILY_OPERATIONS", "LOW"),
        # ── USED_AS_REFERENCE: cited as the price/data reference in contracts or practice
        ("Argus Crude",                             "Argus Media",                   "USED_AS_REFERENCE",        "HIGH"),
        ("Argus Crude Report",                      "Argus Media",                   "USED_AS_REFERENCE",        "HIGH"),
        ("Argus Fertilizer",                        "Argus Media",                   "USED_AS_REFERENCE",        "MEDIUM"),
        ("Bloomberg Data License",                  "Bloomberg",                     "USED_AS_REFERENCE",        "HIGH"),
        ("Bloomberg Terminal",                      "Bloomberg",                     "USED_AS_REFERENCE",        "HIGH"),
        ("Uranium SEA",                             "Energy Aspects",                "USED_AS_REFERENCE",        "LOW"),
        ("Fastmarkets Base Metals",                 "Fastmarkets",                   "USED_AS_REFERENCE",        "HIGH"),
        ("ICIS Chemical Business",                  "ICIS",                          "USED_AS_REFERENCE",        "HIGH"),
        ("ICIS Petrochemicals",                     "ICIS",                          "USED_AS_REFERENCE",        "HIGH"),
        ("Kpler Commodities",                       "Kpler",                         "USED_AS_REFERENCE",        "MEDIUM"),
        ("Kpler Commodities Tracker",               "Kpler",                         "USED_AS_REFERENCE",        "MEDIUM"),
        ("Platts Gas Assessment",                   "Platts",                        "USED_AS_REFERENCE",        "HIGH"),
        ("Platts Oil Price Assessment",             "Platts",                        "USED_AS_REFERENCE",        "HIGH"),
        ("S&P Global Market Intelligence",          "S&P Global",                    "USED_AS_REFERENCE",        "MEDIUM"),
        ("Platts Metals",                           "S&P Global Commodity Insights", "USED_AS_REFERENCE",        "HIGH"),
        ("Platts Oil Benchmarks",                   "S&P Global Commodity Insights", "USED_AS_REFERENCE",        "HIGH"),
        ("S&P Global Market Intelligence Platform", "S&P Global Commodity Insights", "USED_AS_REFERENCE",        "MEDIUM"),
        ("Wood Mackenzie Lens",                     "Wood Mackenzie",                "USED_AS_REFERENCE",        "MEDIUM"),
        # fmt: on
    ]

    inserted = 0
    for product_name, vendor_name, indicator_code, rating_code in ratings:
        result = conn.execute(
            text("""
                INSERT INTO product_embeddedness_ratings
                    (id, product_id, indicator_code, rating_code, created_at, updated_at)
                SELECT
                    gen_random_uuid(),
                    vp.product_id,
                    :indicator_code,
                    :rating_code,
                    NOW(),
                    NOW()
                FROM vendor_products vp
                JOIN vendors v ON vp.vendor_id = v.vendor_id
                WHERE vp.product_name = :product_name
                  AND v.vendor_name   = :vendor_name
                  AND vp.deleted_at IS NULL
                ON CONFLICT ON CONSTRAINT uq_product_embeddedness_rating DO NOTHING
            """),
            {
                "product_name":   product_name,
                "vendor_name":    vendor_name,
                "indicator_code": indicator_code,
                "rating_code":    rating_code,
            },
        )
        inserted += result.rowcount
    print(f"  → {inserted} product embeddedness ratings seeded (ON CONFLICT DO NOTHING).")


def _compute_portfolio_insights() -> None:
    """Compute vendor_risk_scores and actionable_insights for the GETC tenant.

    These tables are normally populated by arq worker tasks (nightly cron).
    The seed script bypasses the application write path, so no arq jobs are
    triggered.  This function runs the same service functions synchronously
    via asyncio.run() so the test environment is fully usable after seeding.
    """
    import asyncio
    import os
    import uuid

    # Ensure the backend root (parent of scripts/) is on sys.path so that
    # the async imports inside asyncio.run() can resolve the 'app' package.
    backend_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if backend_root not in sys.path:
        sys.path.insert(0, backend_root)

    asyncio.run(_async_compute_portfolio_insights(uuid.UUID(T)))


async def _async_compute_portfolio_insights(tenant_id) -> None:
    import uuid
    from app.core.database import async_session_factory
    from app.core.security import CurrentUser
    from app.core.exceptions import BusinessRuleViolation
    from app.domains.portfolio_insights.service import (
        initialise_tenant_scoring_config,
        recompute_all_vendor_risks_for_tenant,
        regenerate_insights_for_tenant,
        create_subscription_embeddedness,
        update_subscription_embeddedness,
    )
    from app.domains.portfolio_insights.schemas import (
        SubscriptionEmbeddednessCreate,
        SubscriptionEmbeddednessUpdate,
    )
    from app.domains.portfolio_insights import repository

    GETC_PM = CurrentUser(
        user_id=uuid.UUID(DAVID),
        tenant_id=tenant_id,
        role_name="PROCUREMENT_MANAGER",
        email="david.chen@getc.internal",
    )

    # (subscription_id, usage_context) — grounded in GETC product usage patterns
    SUBSCRIPTION_EMBEDDEDNESS = [
        (SUB_BBG_TERM,   "TRADING_MODEL_INPUT"),
        (SUB_BBG_DATA,   "EMBEDDED_IN_SYSTEM"),
        (SUB_SPG,        "STRATEGIC_PLANNING"),
        (SUB_PLATTS_OIL, "CONTRACT_BENCHMARK_USE"),
        (SUB_PLATTS_GAS, "CONTRACT_BENCHMARK_USE"),
        (SUB_WMAC,       "STRATEGIC_PLANNING"),
        (SUB_KPLER,      "OPERATIONAL_WORKFLOW"),
        (SUB_ICIS,       "PRICING_VALUATION"),
        (SUB_ARGUS,      "PRICING_VALUATION"),
    ]

    from datetime import date as _date
    reviewed_on = _date(2026, 4, 1)

    created = 0
    updated = 0
    for sub_id_str, usage_ctx in SUBSCRIPTION_EMBEDDEDNESS:
        sub_id = uuid.UUID(sub_id_str)  # sub_id_str is a v5 UUID string from module constants
        async with async_session_factory() as session:
            try:
                await create_subscription_embeddedness(
                    session,
                    SubscriptionEmbeddednessCreate(
                        subscription_id=sub_id,
                        usage_context=usage_ctx,
                        last_reviewed_at=reviewed_on,
                    ),
                    GETC_PM,
                )
                await session.commit()
                created += 1
            except BusinessRuleViolation as exc:
                await session.rollback()
                if "DUPLICATE_EMBEDDEDNESS" not in str(exc):
                    raise
                async with async_session_factory() as s2:
                    existing = await repository.get_subscription_embeddedness_by_subscription(
                        s2, tenant_id, sub_id
                    )
                    if existing is not None:
                        await update_subscription_embeddedness(
                            s2,
                            existing.embeddedness_id,
                            SubscriptionEmbeddednessUpdate(
                                usage_context=usage_ctx,
                                last_reviewed_at=reviewed_on,
                            ),
                            GETC_PM,
                        )
                        await s2.commit()
                        updated += 1
    print(f"  → {created} subscription embeddedness records created, {updated} updated")

    async with async_session_factory() as session:
        await initialise_tenant_scoring_config(session, tenant_id)
        await session.commit()
        print(f"  → scoring config initialised from GENERIC preset")

    async with async_session_factory() as session:
        n = await recompute_all_vendor_risks_for_tenant(session, tenant_id)
        await session.commit()
        print(f"  → {n} vendor risk scores computed")

    async with async_session_factory() as session:
        n = await regenerate_insights_for_tenant(session, tenant_id)
        await session.commit()
        print(f"  → {n} actionable insights generated")


if __name__ == "__main__":
    run()
