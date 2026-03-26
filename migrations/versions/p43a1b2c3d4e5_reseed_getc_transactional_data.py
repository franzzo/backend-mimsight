"""Wipe and reseed GETC tenant transactional test data.

Revision ID: p43a1b2c3d4e5
Revises: p42a1b2c3d4e5
Create Date: 2026-03-26 00:00:00.000000

Wipes all tenant-scoped transactional data for the GETC test tenant
(e0cfd922-781b-4aea-81fa-0b65bdbd1465) and reseeds a comprehensive
dataset that exercises every test case in frontend-test-case.md:

  Usage page — Under-Utilised tab (Issue #6 CTA):
    4 ACTIVE subscriptions with utilisation_pct < 50%:
      Bloomberg Terminal      22%  (18 seats, 4 active)
      Bloomberg Data License  35%  (API calls at 35% of quota)
      Wood Mackenzie Lens     20%  (1 of 5 seats active)
      Argus Crude             42%  (report downloads at 42% of quota)

  Usage page — Dormant tab:
    2 subscriptions with last usage_record.period_end > 6 months ago
    (GETC dormant_threshold_months = 6):
      Kpler Commodities   last used 2025-08-31  (7 months ago)
      ICIS Petrochemicals last used 2025-09-15  (6.4 months ago)

  Renewals pipeline (all notice deadlines within 365 days):
    Bloomberg    notice 2026-07-02  (98 days)   HIGH risk   → STRONG BATNA
    Kpler        notice 2026-05-01  (36 days)   CRITICAL    → MODERATE BATNA
    Argus        notice 2026-10-01  (189 days)  MEDIUM      → STRONG BATNA
    S&P Global   notice 2026-11-01  (220 days)  MEDIUM      → WEAK BATNA
    ICIS         notice 2026-11-02  (221 days)  LOW
    Wood Mac     notice 2026-11-01  (220 days)  LOW         → STRONG BATNA

  Negotiation history (all event types + tactic arrays):
    Bloomberg contract: INITIAL_OFFER → COUNTER_OFFER → FINAL_AGREEMENT
    S&P Global:         RFI_ISSUED → ALTERNATIVE_PRESENTED
    Wood Mackenzie:     INTENT_TO_NOT_RENEW

  Scenarios (3, one linked to negotiation events):
    Bloomberg seat reduction  (DRAFT,        SEAT_REDUCTION)
    Kpler cancellation        (UNDER_REVIEW, VENDOR_CONSOLIDATION)
    S&P renegotiation         (DRAFT,        CONTRACT_RENEGOTIATION) — linked to negotiation events

  Overlaps (3 HIGH/CRITICAL severity pairs):
    Bloomberg Terminal   × Platts Oil             73% composite  HIGH
    Bloomberg Data Lic   × S&P Market Intel       68% composite  HIGH
    Argus Crude          × Platts Oil             77% composite  CRITICAL

  Vendor relationship scores: Bloomberg, S&P Global, Wood Mackenzie, Kpler
  Tenant vendor notes:        Bloomberg (negotiation intel), S&P (tactics), Kpler (urgent action)

Platform data preserved (vendors, products, taxonomy, tenants, users,
business units, commodities, negotiation_playbooks).
"""
from alembic import op

revision: str = "p43a1b2c3d4e5"
down_revision = "p42a1b2c3d4e5"
branch_labels = None
depends_on = None

# ── GETC tenant / user constants (preserved rows — used only as FK values) ──────
TENANT = 'e0cfd922-781b-4aea-81fa-0b65bdbd1465'
ADMIN  = '7933c609-5a69-4be5-a31e-2e211c14366b'   # admin@getc.example.com
DAVID  = '62d48817-5b05-4592-828f-6247a9bb5504'   # david.kim  — Procurement Manager
EMILY  = '29cd4c30-eb42-4b78-8059-cf3686802a4b'   # emily.johnson
JOHN   = '0e23db04-d044-4381-8023-3d54913d3fb1'   # john.smith

# ── Platform vendor IDs (preserved) ─────────────────────────────────────────────
V_BBG   = '5d067dda-66b4-402a-bf34-df70b47c8f3b'   # Bloomberg
V_SPG   = '28ea093e-a814-4e24-91de-feb6c2307843'   # S&P Global Commodity Insights
V_WMAC  = '5ab54d35-e908-4705-9bfe-adc6136e52c0'   # Wood Mackenzie
V_KPLER = '4bf8154e-f5da-4b0e-b25c-ab9ede00ca96'   # Kpler
V_ICIS  = '5226c65c-dd68-4841-864c-2ef023b0a6f7'   # ICIS
V_ARGUS = 'e0681e6d-f4da-4a44-b36e-f44b4f19a15e'   # Argus Media

# ── Platform product IDs (preserved) ────────────────────────────────────────────
P_BBG_TERM   = 'c0b7b5cb-7420-4bb0-90b8-0d2f0a6d4ca5'   # Bloomberg Terminal
P_BBG_DATA   = 'd9730afd-5118-4714-ac70-dd92e16e32b7'   # Bloomberg Data License
P_PLATTS_OIL = '2e8dad60-9f73-4bba-8002-ac04a438d631'   # Platts Oil Benchmarks
P_SPG_MKT    = '247bb228-e586-4e66-9d6c-b0e103866b58'   # S&P Global Market Intelligence Platform
P_WMAC_LENS  = 'd95f8b7c-43d4-47fa-9371-e72cc5ec1d00'   # Wood Mackenzie Lens
P_KPLER_COMM = '4569b3aa-660a-4383-bf3b-4544279fe768'   # Kpler Commodities
P_ICIS_PETRO = '5e7cceb4-e701-4e67-a373-946a548022a1'   # ICIS Petrochemicals
P_ARGUS_CRUD = '99f900e2-9d03-46c6-9c95-9e896c6c34b3'   # Argus Crude

# ── GETC business unit IDs (preserved) ──────────────────────────────────────────
BU_ENERGY_TRADING = 'c3e9d591-16aa-4818-add7-7c6f5b0f08b1'
BU_MARKET_INTEL   = 'e53b24a5-5853-4453-8081-67ca4a2ca86e'
BU_COMMODITIES    = '7d71b146-10fe-48d8-9833-8972e3f6f1e3'
BU_ENERGY_PROC    = '7113997a-7698-4c5e-9803-a2c6bd603b88'

# ── New record IDs (deterministic de000X prefix for clean downgrade) ─────────────
# Contracts       de000001-…
C_BBG   = 'de000001-0000-0000-0000-000000000001'
C_SPG   = 'de000001-0000-0000-0000-000000000002'
C_WMAC  = 'de000001-0000-0000-0000-000000000003'
C_KPLER = 'de000001-0000-0000-0000-000000000004'
C_ICIS  = 'de000001-0000-0000-0000-000000000005'
C_ARGUS = 'de000001-0000-0000-0000-000000000006'

# Subscriptions   de000002-…
S_BBG_TERM   = 'de000002-0000-0000-0000-000000000001'
S_BBG_DATA   = 'de000002-0000-0000-0000-000000000002'
S_PLATTS_OIL = 'de000002-0000-0000-0000-000000000003'
S_SPG_MKT    = 'de000002-0000-0000-0000-000000000004'
S_WMAC_LENS  = 'de000002-0000-0000-0000-000000000005'
S_KPLER      = 'de000002-0000-0000-0000-000000000006'
S_ICIS       = 'de000002-0000-0000-0000-000000000007'
S_ARGUS      = 'de000002-0000-0000-0000-000000000008'

# Scenarios       de000005-…
SC_BBG_SEATS   = 'de000005-0000-0000-0000-000000000001'
SC_KPLER_CNCL  = 'de000005-0000-0000-0000-000000000002'
SC_SPG_RENEGOT = 'de000005-0000-0000-0000-000000000003'


def upgrade() -> None:

    # ────────────────────────────────────────────────────────────────────────────
    # 1. WIPE — delete existing GETC transactional data in FK-safe order
    # ────────────────────────────────────────────────────────────────────────────

    # Operational / derived tables (wipe only, no reseed needed)
    for tbl in [
        'audit_logs', 'notifications', 'report_exports', 'data_ingestion_batches',
        'approval_decisions', 'approval_requests', 'approval_chains',
        'attestation_responses', 'attestation_campaign_recipients', 'attestation_campaigns',
        'budget_allocations', 'spend_forecasts',
        'benchmark_contributions', 'tenant_benchmark_profiles',
    ]:
        op.execute(f"DELETE FROM {tbl} WHERE tenant_id = '{TENANT}'")

    # overlap_analyses in the old seed were stored under a platform tenant_id ('aaaa...'),
    # not under GETC's tenant_id — so DELETE WHERE tenant_id = GETC misses them.
    # Delete by subscription reference instead to catch them regardless of tenant_id.
    # overlap_coverage_details has no tenant_id and must go first.
    op.execute(f"""
        DELETE FROM overlap_coverage_details
        WHERE overlap_id IN (
            SELECT overlap_id FROM overlap_analyses
            WHERE subscription_a_id IN (
                SELECT subscription_id FROM subscriptions WHERE tenant_id = '{TENANT}'
            )
            OR subscription_b_id IN (
                SELECT subscription_id FROM subscriptions WHERE tenant_id = '{TENANT}'
            )
        )
    """)
    op.execute(f"""
        DELETE FROM overlap_analyses
        WHERE subscription_a_id IN (
            SELECT subscription_id FROM subscriptions WHERE tenant_id = '{TENANT}'
        )
        OR subscription_b_id IN (
            SELECT subscription_id FROM subscriptions WHERE tenant_id = '{TENANT}'
        )
    """)

    # Core transactional — leaf tables before parent tables
    for tbl in [
        'scenario_actions',
        'negotiation_outcomes',
        'negotiation_events',
        'overlap_clusters',
        # overlap_analyses already wiped via subscription subquery above
        'renewal_milestones',
        'subscription_cost_components',
        'subscription_cost_histories',
        'subscription_user_assignments',
        'subscription_dependencies',
        'usage_metrics',
        'usage_records',
        'vendor_relationship_scores',
        'tenant_vendor_notes',
        'optimisation_scenarios',
        'subscriptions',
        # contract child tables before contracts
        'contract_escalation_terms',
        'contract_clauses',
        'contracts',
    ]:
        op.execute(f"DELETE FROM {tbl} WHERE tenant_id = '{TENANT}'")

    # ────────────────────────────────────────────────────────────────────────────
    # 2. CONTRACTS (6)
    #    All notice deadlines within 365 days of 2026-03-26 so they appear
    #    in the renewals pipeline (within_days: 365).
    # ────────────────────────────────────────────────────────────────────────────
    op.execute(f"""
        INSERT INTO contracts (
            contract_id, vendor_id, tenant_id,
            contract_reference, contract_status,
            contract_start_date, contract_end_date,
            annual_contract_value, total_contract_value, currency_code,
            payment_frequency, auto_renewal, notice_period_days,
            notice_deadline_date,
            internal_owner_id, ownership_role,
            created_by, updated_by, created_at, updated_at
        ) VALUES
        -- Bloomberg Master Agreement
        -- notice deadline 2026-07-02  (98 days out)  HIGH urgency
        ('{C_BBG}', '{V_BBG}', '{TENANT}',
         'GETC-BBG-2024-001', 'ACTIVE',
         '2024-04-01', '2026-09-30',
         960000.00, 1920000.00, 'USD',
         'ANNUAL', false, 90, '2026-07-02',
         '{DAVID}', 'RESPONSIBLE',
         '{ADMIN}', '{ADMIN}', NOW(), NOW()),

        -- S&P Global Data Services Agreement
        -- notice deadline 2026-11-01  (220 days out)  MEDIUM urgency
        ('{C_SPG}', '{V_SPG}', '{TENANT}',
         'GETC-SPG-2024-001', 'ACTIVE',
         '2024-01-01', '2026-12-31',
         520000.00, 1040000.00, 'USD',
         'ANNUAL', false, 60, '2026-11-01',
         '{DAVID}', 'RESPONSIBLE',
         '{ADMIN}', '{ADMIN}', NOW(), NOW()),

        -- Wood Mackenzie Research License
        -- notice deadline 2026-11-01  (220 days out)  LOW urgency, STRONG BATNA
        ('{C_WMAC}', '{V_WMAC}', '{TENANT}',
         'GETC-WMAC-2023-001', 'ACTIVE',
         '2023-07-01', '2026-12-31',
         185000.00, 555000.00, 'USD',
         'ANNUAL', false, 60, '2026-11-01',
         '{EMILY}', 'RESPONSIBLE',
         '{ADMIN}', '{ADMIN}', NOW(), NOW()),

        -- Kpler Trade Analytics
        -- notice deadline 2026-05-01  (36 days out)  CRITICAL urgency
        ('{C_KPLER}', '{V_KPLER}', '{TENANT}',
         'GETC-KPLER-2025-001', 'ACTIVE',
         '2025-06-01', '2026-06-30',
         145000.00, 145000.00, 'USD',
         'ANNUAL', false, 60, '2026-05-01',
         '{JOHN}', 'RESPONSIBLE',
         '{ADMIN}', '{ADMIN}', NOW(), NOW()),

        -- ICIS Market Intelligence
        -- notice deadline 2026-11-02  (221 days out)  LOW urgency
        ('{C_ICIS}', '{V_ICIS}', '{TENANT}',
         'GETC-ICIS-2024-001', 'ACTIVE',
         '2024-10-01', '2027-01-31',
         95000.00, 190000.00, 'USD',
         'ANNUAL', false, 90, '2026-11-02',
         '{EMILY}', 'RESPONSIBLE',
         '{ADMIN}', '{ADMIN}', NOW(), NOW()),

        -- Argus Media Intelligence Contract
        -- notice deadline 2026-10-01  (189 days out)  MEDIUM urgency, STRONG BATNA
        ('{C_ARGUS}', '{V_ARGUS}', '{TENANT}',
         'GETC-ARGUS-2024-001', 'ACTIVE',
         '2024-07-01', '2026-11-30',
         65000.00, 130000.00, 'USD',
         'ANNUAL', false, 60, '2026-10-01',
         '{JOHN}', 'RESPONSIBLE',
         '{ADMIN}', '{ADMIN}', NOW(), NOW())
    """)

    # ────────────────────────────────────────────────────────────────────────────
    # 3. SUBSCRIPTIONS (8)
    # ────────────────────────────────────────────────────────────────────────────
    op.execute(f"""
        INSERT INTO subscriptions (
            subscription_id, contract_id, product_id, business_unit_id,
            tenant_id, subscription_status,
            licensed_seats, actual_users,
            annual_cost, currency_code, cost_allocation_method, per_seat_cost,
            start_date, end_date,
            internal_owner_id, business_justification,
            created_by, updated_by, created_at, updated_at
        ) VALUES
        -- Bloomberg Terminal — 18 seats procured, only 4 active (22% utilisation) → UNDER-UTILISED
        ('{S_BBG_TERM}', '{C_BBG}', '{P_BBG_TERM}', '{BU_ENERGY_TRADING}',
         '{TENANT}', 'ACTIVE', 18, 4,
         96000.00, 'USD', 'DIRECT', 5333.33,
         '2024-04-01', '2026-09-30',
         '{DAVID}',
         'Core terminal access for energy trading desk. 18 seats procured pre-restructure; headcount now 4.',
         '{ADMIN}', '{ADMIN}', NOW(), NOW()),

        -- Bloomberg Data License — API calls at 35% of contracted quota → UNDER-UTILISED
        ('{S_BBG_DATA}', '{C_BBG}', '{P_BBG_DATA}', '{BU_MARKET_INTEL}',
         '{TENANT}', 'ACTIVE', NULL, NULL,
         180000.00, 'USD', 'ENTERPRISE', NULL,
         '2024-04-01', '2026-09-30',
         '{EMILY}',
         'Enterprise data feed for risk systems and quant models. API call volume well below contracted limit.',
         '{ADMIN}', '{ADMIN}', NOW(), NOW()),

        -- Platts Oil Benchmarks — 78% utilisation, deeply embedded → normal, weakens BATNA for S&P
        ('{S_PLATTS_OIL}', '{C_SPG}', '{P_PLATTS_OIL}', '{BU_ENERGY_TRADING}',
         '{TENANT}', 'ACTIVE', NULL, NULL,
         280000.00, 'USD', 'SHARED', NULL,
         '2024-01-01', '2026-12-31',
         '{DAVID}',
         'Critical benchmark prices embedded in trading and settlement systems. High switching cost.',
         '{ADMIN}', '{ADMIN}', NOW(), NOW()),

        -- S&P Market Intelligence Platform — 10 of 12 seats active (83% utilisation) → normal
        ('{S_SPG_MKT}', '{C_SPG}', '{P_SPG_MKT}', '{BU_MARKET_INTEL}',
         '{TENANT}', 'ACTIVE', 12, 10,
         240000.00, 'USD', 'SHARED', 20000.00,
         '2024-01-01', '2026-12-31',
         '{EMILY}',
         'Daily platform for analyst team — company financials, sector research, earnings.',
         '{ADMIN}', '{ADMIN}', NOW(), NOW()),

        -- Wood Mackenzie Lens — 1 of 5 seats active (20% utilisation) → UNDER-UTILISED, STRONG BATNA
        ('{S_WMAC_LENS}', '{C_WMAC}', '{P_WMAC_LENS}', '{BU_COMMODITIES}',
         '{TENANT}', 'ACTIVE', 5, 1,
         185000.00, 'USD', 'DIRECT', 37000.00,
         '2023-07-01', '2026-12-31',
         '{EMILY}',
         'Procured for strategy team long-term energy research. Key analysts departed. Only 1 seat in use.',
         '{ADMIN}', '{ADMIN}', NOW(), NOW()),

        -- Kpler Commodities — no logins since 2025-08-31 (7 months ago) → DORMANT
        ('{S_KPLER}', '{C_KPLER}', '{P_KPLER_COMM}', '{BU_ENERGY_TRADING}',
         '{TENANT}', 'ACTIVE', 3, 0,
         145000.00, 'USD', 'DIRECT', 48333.33,
         '2025-06-01', '2026-06-30',
         '{JOHN}',
         'Cargo tracking trial for LNG desk. Project deprioritised Q3 2025. No active users remain.',
         '{ADMIN}', '{ADMIN}', NOW(), NOW()),

        -- ICIS Petrochemicals — last access 2025-09-15 (6.4 months ago) → DORMANT
        ('{S_ICIS}', '{C_ICIS}', '{P_ICIS_PETRO}', '{BU_MARKET_INTEL}',
         '{TENANT}', 'ACTIVE', NULL, NULL,
         95000.00, 'USD', 'SHARED', NULL,
         '2024-10-01', '2027-01-31',
         '{EMILY}',
         'Petrochemical price feeds. Internal champion left the company. No active users identified.',
         '{ADMIN}', '{ADMIN}', NOW(), NOW()),

        -- Argus Crude — report downloads at 42% of contracted volume → UNDER-UTILISED
        ('{S_ARGUS}', '{C_ARGUS}', '{P_ARGUS_CRUD}', '{BU_ENERGY_PROC}',
         '{TENANT}', 'ACTIVE', NULL, NULL,
         65000.00, 'USD', 'DIRECT', NULL,
         '2024-07-01', '2026-11-30',
         '{JOHN}',
         'Crude oil price assessments for procurement benchmarking. Download volume below quota.',
         '{ADMIN}', '{ADMIN}', NOW(), NOW())
    """)

    # ────────────────────────────────────────────────────────────────────────────
    # 4. USAGE RECORDS
    #    Under-utilised subs: latest period 2025-12-01→2025-12-31
    #    Normal subs:         latest period 2025-12-01→2025-12-31
    #    Dormant subs:        latest period_end > 6 months before today
    #      GETC dormant_threshold_months=6; today=2026-03-26
    #      cutoff = 2025-09-26 → Kpler (2025-08-31) and ICIS (2025-09-15) are dormant
    # ────────────────────────────────────────────────────────────────────────────
    op.execute(f"""
        INSERT INTO usage_records (
            usage_record_id, subscription_id, tenant_id,
            period_start, period_end,
            usage_type, usage_value, licensed_capacity, utilisation_pct,
            data_source, confidence_level,
            created_by, created_at
        ) VALUES
        -- Bloomberg Terminal: 4 of 18 seats = 22.22%
        ('de000003-0000-0000-0000-000000000001', '{S_BBG_TERM}', '{TENANT}',
         '2025-12-01', '2025-12-31',
         'SEATS_USED', 4.00, 18.00, 22.22,
         'VENDOR_REPORT', 'HIGH',
         '{ADMIN}', NOW()),
        ('de000003-0000-0000-0000-000000000002', '{S_BBG_TERM}', '{TENANT}',
         '2025-11-01', '2025-11-30',
         'SEATS_USED', 4.00, 18.00, 22.22,
         'VENDOR_REPORT', 'HIGH',
         '{ADMIN}', NOW()),

        -- Bloomberg Data License: 350k of 1M API calls = 35%
        ('de000003-0000-0000-0000-000000000003', '{S_BBG_DATA}', '{TENANT}',
         '2025-12-01', '2025-12-31',
         'API_CALLS', 350000.00, 1000000.00, 35.00,
         'SYSTEM_TRACKED', 'HIGH',
         '{ADMIN}', NOW()),
        ('de000003-0000-0000-0000-000000000004', '{S_BBG_DATA}', '{TENANT}',
         '2025-11-01', '2025-11-30',
         'API_CALLS', 320000.00, 1000000.00, 32.00,
         'SYSTEM_TRACKED', 'HIGH',
         '{ADMIN}', NOW()),

        -- Platts Oil Benchmarks: 78% active user engagement
        ('de000003-0000-0000-0000-000000000005', '{S_PLATTS_OIL}', '{TENANT}',
         '2025-12-01', '2025-12-31',
         'ACTIVE_USERS', 78.00, 100.00, 78.00,
         'SYSTEM_TRACKED', 'HIGH',
         '{ADMIN}', NOW()),

        -- S&P Market Intelligence: 10 of 12 seats = 83.33%
        ('de000003-0000-0000-0000-000000000006', '{S_SPG_MKT}', '{TENANT}',
         '2025-12-01', '2025-12-31',
         'SEATS_USED', 10.00, 12.00, 83.33,
         'VENDOR_REPORT', 'HIGH',
         '{ADMIN}', NOW()),

        -- Wood Mackenzie Lens: 1 of 5 seats = 20%
        ('de000003-0000-0000-0000-000000000007', '{S_WMAC_LENS}', '{TENANT}',
         '2025-12-01', '2025-12-31',
         'SEATS_USED', 1.00, 5.00, 20.00,
         'VENDOR_REPORT', 'MEDIUM',
         '{ADMIN}', NOW()),
        ('de000003-0000-0000-0000-000000000008', '{S_WMAC_LENS}', '{TENANT}',
         '2025-11-01', '2025-11-30',
         'SEATS_USED', 1.00, 5.00, 20.00,
         'VENDOR_REPORT', 'MEDIUM',
         '{ADMIN}', NOW()),

        -- Kpler Commodities: DORMANT — last usage 2025-08-31 (7 months ago)
        ('de000003-0000-0000-0000-000000000009', '{S_KPLER}', '{TENANT}',
         '2025-08-01', '2025-08-31',
         'LOGIN_COUNT', 0.00, NULL, NULL,
         'SYSTEM_TRACKED', 'HIGH',
         '{ADMIN}', NOW()),

        -- ICIS Petrochemicals: DORMANT — last usage 2025-09-15 (6.4 months ago)
        ('de000003-0000-0000-0000-000000000010', '{S_ICIS}', '{TENANT}',
         '2025-09-01', '2025-09-15',
         'ACTIVE_USERS', 0.00, NULL, NULL,
         'SYSTEM_TRACKED', 'MEDIUM',
         '{ADMIN}', NOW()),

        -- Argus Crude: 42 of 100 report downloads = 42%
        ('de000003-0000-0000-0000-000000000011', '{S_ARGUS}', '{TENANT}',
         '2025-12-01', '2025-12-31',
         'REPORT_DOWNLOADS', 42.00, 100.00, 42.00,
         'VENDOR_REPORT', 'MEDIUM',
         '{ADMIN}', NOW()),
        ('de000003-0000-0000-0000-000000000012', '{S_ARGUS}', '{TENANT}',
         '2025-11-01', '2025-11-30',
         'REPORT_DOWNLOADS', 38.00, 100.00, 38.00,
         'VENDOR_REPORT', 'MEDIUM',
         '{ADMIN}', NOW())
    """)

    # ────────────────────────────────────────────────────────────────────────────
    # 5. RENEWAL MILESTONES
    # ────────────────────────────────────────────────────────────────────────────
    op.execute(f"""
        INSERT INTO renewal_milestones (
            milestone_id, contract_id, tenant_id,
            milestone_type, milestone_date,
            alert_status, risk_level, window_days,
            assigned_to,
            created_by, updated_by, created_at, updated_at
        ) VALUES
        -- Bloomberg (3 milestones — HIGH urgency)
        ('de000007-0000-0000-0000-000000000001', '{C_BBG}', '{TENANT}',
         'RENEWAL_WINDOW', '2026-04-02', 'SENT', 'HIGH', 180,
         '{DAVID}', '{ADMIN}', '{ADMIN}', NOW(), NOW()),
        ('de000007-0000-0000-0000-000000000002', '{C_BBG}', '{TENANT}',
         'NOTICE_DEADLINE', '2026-07-02', 'PENDING', 'HIGH', NULL,
         '{DAVID}', '{ADMIN}', '{ADMIN}', NOW(), NOW()),
        ('de000007-0000-0000-0000-000000000003', '{C_BBG}', '{TENANT}',
         'CONTRACT_EXPIRY', '2026-09-30', 'PENDING', 'HIGH', NULL,
         '{DAVID}', '{ADMIN}', '{ADMIN}', NOW(), NOW()),

        -- S&P Global (3 milestones — MEDIUM urgency)
        ('de000007-0000-0000-0000-000000000004', '{C_SPG}', '{TENANT}',
         'RENEWAL_WINDOW', '2026-07-04', 'PENDING', 'MEDIUM', 180,
         '{EMILY}', '{ADMIN}', '{ADMIN}', NOW(), NOW()),
        ('de000007-0000-0000-0000-000000000005', '{C_SPG}', '{TENANT}',
         'NOTICE_DEADLINE', '2026-11-01', 'PENDING', 'MEDIUM', NULL,
         '{EMILY}', '{ADMIN}', '{ADMIN}', NOW(), NOW()),
        ('de000007-0000-0000-0000-000000000006', '{C_SPG}', '{TENANT}',
         'CONTRACT_EXPIRY', '2026-12-31', 'PENDING', 'MEDIUM', NULL,
         '{EMILY}', '{ADMIN}', '{ADMIN}', NOW(), NOW()),

        -- Wood Mackenzie (3 milestones — LOW urgency)
        ('de000007-0000-0000-0000-000000000007', '{C_WMAC}', '{TENANT}',
         'RENEWAL_WINDOW', '2026-07-04', 'PENDING', 'LOW', 180,
         '{EMILY}', '{ADMIN}', '{ADMIN}', NOW(), NOW()),
        ('de000007-0000-0000-0000-000000000008', '{C_WMAC}', '{TENANT}',
         'NOTICE_DEADLINE', '2026-11-01', 'PENDING', 'LOW', NULL,
         '{EMILY}', '{ADMIN}', '{ADMIN}', NOW(), NOW()),
        ('de000007-0000-0000-0000-000000000009', '{C_WMAC}', '{TENANT}',
         'CONTRACT_EXPIRY', '2026-12-31', 'PENDING', 'LOW', NULL,
         '{EMILY}', '{ADMIN}', '{ADMIN}', NOW(), NOW()),

        -- Kpler (2 milestones — CRITICAL, notice deadline 36 days out)
        ('de000007-0000-0000-0000-000000000010', '{C_KPLER}', '{TENANT}',
         'NOTICE_DEADLINE', '2026-05-01', 'SENT', 'CRITICAL', NULL,
         '{JOHN}', '{ADMIN}', '{ADMIN}', NOW(), NOW()),
        ('de000007-0000-0000-0000-000000000011', '{C_KPLER}', '{TENANT}',
         'CONTRACT_EXPIRY', '2026-06-30', 'PENDING', 'CRITICAL', NULL,
         '{JOHN}', '{ADMIN}', '{ADMIN}', NOW(), NOW()),

        -- ICIS (3 milestones — LOW urgency)
        ('de000007-0000-0000-0000-000000000012', '{C_ICIS}', '{TENANT}',
         'RENEWAL_WINDOW', '2026-08-04', 'PENDING', 'LOW', 180,
         '{EMILY}', '{ADMIN}', '{ADMIN}', NOW(), NOW()),
        ('de000007-0000-0000-0000-000000000013', '{C_ICIS}', '{TENANT}',
         'NOTICE_DEADLINE', '2026-11-02', 'PENDING', 'LOW', NULL,
         '{EMILY}', '{ADMIN}', '{ADMIN}', NOW(), NOW()),
        ('de000007-0000-0000-0000-000000000014', '{C_ICIS}', '{TENANT}',
         'CONTRACT_EXPIRY', '2027-01-31', 'PENDING', 'LOW', NULL,
         '{EMILY}', '{ADMIN}', '{ADMIN}', NOW(), NOW()),

        -- Argus (2 milestones — MEDIUM urgency)
        ('de000007-0000-0000-0000-000000000015', '{C_ARGUS}', '{TENANT}',
         'NOTICE_DEADLINE', '2026-10-01', 'PENDING', 'MEDIUM', NULL,
         '{JOHN}', '{ADMIN}', '{ADMIN}', NOW(), NOW()),
        ('de000007-0000-0000-0000-000000000016', '{C_ARGUS}', '{TENANT}',
         'CONTRACT_EXPIRY', '2026-11-30', 'PENDING', 'MEDIUM', NULL,
         '{JOHN}', '{ADMIN}', '{ADMIN}', NOW(), NOW())
    """)

    # ────────────────────────────────────────────────────────────────────────────
    # 6. OPTIMISATION SCENARIOS (3)
    # ────────────────────────────────────────────────────────────────────────────
    op.execute(f"""
        INSERT INTO optimisation_scenarios (
            scenario_id, tenant_id,
            scenario_name, scenario_description,
            scenario_status, scenario_type,
            current_annual_cost, projected_annual_cost, estimated_annual_savings,
            savings_confidence, implementation_risk, currency_code,
            created_by, updated_by, created_at, updated_at
        ) VALUES
        -- Scenario 1: Reduce Bloomberg Terminal from 18 → 6 seats
        ('{SC_BBG_SEATS}', '{TENANT}',
         'Bloomberg Terminal Seat Reduction',
         'Reduce Bloomberg Terminal seats from 18 to 6 to match actual active users. '
         '12 seats have been unused for 6+ months following the energy desk restructure. '
         'Seat flexibility clause secured in Dec 2025 negotiation enables this reduction mid-term.',
         'DRAFT', 'SEAT_REDUCTION',
         96000.00, 32000.00, 64000.00,
         'ESTIMATED', 'LOW', 'USD',
         '{DAVID}', '{DAVID}', NOW(), NOW()),

        -- Scenario 2: Cancel Kpler entirely (CRITICAL — notice deadline 36 days away)
        ('{SC_KPLER_CNCL}', '{TENANT}',
         'Cancel Kpler Trade Analytics',
         'Cancel Kpler Commodities subscription immediately. Zero active logins since August 2025. '
         'The LNG cargo tracking project was deprioritised in Q3 2025 and no active users remain. '
         'Contract notice deadline is 2026-05-01 — written notice must be served within days.',
         'UNDER_REVIEW', 'VENDOR_CONSOLIDATION',
         145000.00, 0.00, 145000.00,
         'VALIDATED', 'LOW', 'USD',
         '{JOHN}', '{JOHN}', NOW(), NOW()),

        -- Scenario 3: Renegotiate S&P Global on renewal (linked to negotiation events)
        ('{SC_SPG_RENEGOT}', '{TENANT}',
         'S&P Global Renewal Renegotiation',
         'Leverage S&P renewal to negotiate a 15–20% price reduction across Platts Oil and '
         'Market Intelligence Platform. Use Bloomberg MI as credible competitive alternative. '
         'RFI results show Bloomberg quoted $390k for equivalent Market Intelligence coverage '
         '— $130k cheaper than current S&P rate.',
         'DRAFT', 'CONTRACT_RENEGOTIATION',
         520000.00, 430000.00, 90000.00,
         'INDICATIVE', 'MEDIUM', 'USD',
         '{EMILY}', '{EMILY}', NOW(), NOW())
    """)

    # ────────────────────────────────────────────────────────────────────────────
    # 7. SCENARIO ACTIONS (4)
    # ────────────────────────────────────────────────────────────────────────────
    op.execute(f"""
        INSERT INTO scenario_actions (
            action_id, scenario_id, subscription_id, tenant_id,
            action_type, action_status,
            current_cost, proposed_cost, savings_amount,
            current_seats, proposed_seats,
            affected_users_count, affected_business_unit_id,
            action_notes, currency_code,
            created_by, updated_by, created_at, updated_at
        ) VALUES
        -- Action 1: Bloomberg seat reduction (12 seats removed)
        ('de000006-0000-0000-0000-000000000001',
         '{SC_BBG_SEATS}', '{S_BBG_TERM}', '{TENANT}',
         'REDUCE_SEATS', 'PENDING',
         96000.00, 32000.00, 64000.00,
         18, 6,
         12, '{BU_ENERGY_TRADING}',
         'Remove 12 unused seats. 6 seats covers all current active users with a 50%% buffer for growth.',
         'USD',
         '{DAVID}', '{DAVID}', NOW(), NOW()),

        -- Action 2: Kpler cancellation
        ('de000006-0000-0000-0000-000000000002',
         '{SC_KPLER_CNCL}', '{S_KPLER}', '{TENANT}',
         'CANCEL_SUBSCRIPTION', 'PENDING',
         145000.00, 0.00, 145000.00,
         3, 0,
         0, '{BU_ENERGY_TRADING}',
         'Full cancellation. Zero active users. Written notice must be served by 2026-04-25 at the latest.',
         'USD',
         '{JOHN}', '{JOHN}', NOW(), NOW()),

        -- Action 3: S&P Market Intelligence renegotiation
        ('de000006-0000-0000-0000-000000000003',
         '{SC_SPG_RENEGOT}', '{S_SPG_MKT}', '{TENANT}',
         'RENEGOTIATE_PRICE', 'PENDING',
         240000.00, 196000.00, 44000.00,
         12, 12,
         10, '{BU_MARKET_INTEL}',
         'Target 18%% reduction. Bloomberg MI Platform at $196k is the credible alternative.',
         'USD',
         '{EMILY}', '{EMILY}', NOW(), NOW()),

        -- Action 4: Platts Oil bundled into same S&P renegotiation
        ('de000006-0000-0000-0000-000000000004',
         '{SC_SPG_RENEGOT}', '{S_PLATTS_OIL}', '{TENANT}',
         'RENEGOTIATE_PRICE', 'PENDING',
         280000.00, 234000.00, 46000.00,
         NULL, NULL,
         NULL, '{BU_ENERGY_TRADING}',
         'Bundle Platts Oil into the same renewal negotiation for cross-product leverage.',
         'USD',
         '{EMILY}', '{EMILY}', NOW(), NOW())
    """)

    # ────────────────────────────────────────────────────────────────────────────
    # 8. NEGOTIATION EVENTS (6)
    #    Bloomberg:    INITIAL_OFFER → COUNTER_OFFER → FINAL_AGREEMENT
    #    S&P Global:   RFI_ISSUED → ALTERNATIVE_PRESENTED
    #    Wood Mackenzie: INTENT_TO_NOT_RENEW
    #
    #    leverage_used is varchar[] — uses ARRAY[...]::varchar[] syntax
    # ────────────────────────────────────────────────────────────────────────────
    op.execute(f"""
        INSERT INTO negotiation_events (
            event_id, contract_id, tenant_id,
            event_type, event_date, conducted_by,
            vendor_initial_ask, our_target, agreed_amount,
            discount_achieved_pct,
            leverage_used, outcome_assessment, currency_code,
            notes, lessons_learned, linked_scenario_id,
            created_by, updated_by, created_at, updated_at
        ) VALUES
        -- Bloomberg #1: Vendor opens high
        ('de000004-0000-0000-0000-000000000001', '{C_BBG}', '{TENANT}',
         'INITIAL_OFFER', '2025-10-15', '{DAVID}',
         1100000.00, 900000.00, NULL,
         NULL,
         ARRAY['COMPETITIVE_BID', 'MULTI_YEAR_COMMITMENT']::varchar[],
         NULL, 'USD',
         'Bloomberg rep opened at $1.1M for 2-year renewal. We countered with a competitive quote from Refinitiv.',
         NULL, NULL,
         '{ADMIN}', '{ADMIN}', NOW(), NOW()),

        -- Bloomberg #2: We push back with BATNA leverage
        ('de000004-0000-0000-0000-000000000002', '{C_BBG}', '{TENANT}',
         'COUNTER_OFFER', '2025-11-05', '{DAVID}',
         NULL, 920000.00, NULL,
         NULL,
         ARRAY['THREAT_TO_LEAVE', 'VOLUME_CONSOLIDATION']::varchar[],
         NULL, 'USD',
         'Escalated to VP level. Presented Refinitiv terminal as drop-in replacement for 8 of 18 seats. '
         'Bloomberg agreed to discuss seat reduction pricing.',
         NULL, '{SC_BBG_SEATS}',
         '{ADMIN}', '{ADMIN}', NOW(), NOW()),

        -- Bloomberg #3: Deal closed at $960k with seat flexibility clause
        ('de000004-0000-0000-0000-000000000003', '{C_BBG}', '{TENANT}',
         'FINAL_AGREEMENT', '2025-12-01', '{DAVID}',
         NULL, 920000.00, 960000.00,
         12.73,
         ARRAY['THREAT_TO_LEAVE', 'COMPETITIVE_BID']::varchar[],
         'GOOD', 'USD',
         'Agreed $960k for 18 seats with contractual right to reduce to 6 seats at year-end on 30 days notice. '
         'Slightly above our $920k target but the seat flexibility clause is the key win.',
         'The seat flexibility clause is worth more than the price. Always negotiate usage rights alongside price.',
         '{SC_BBG_SEATS}',
         '{ADMIN}', '{ADMIN}', NOW(), NOW()),

        -- S&P #1: Issue RFI to build competitive pressure
        ('de000004-0000-0000-0000-000000000004', '{C_SPG}', '{TENANT}',
         'RFI_ISSUED', '2025-09-01', '{EMILY}',
         NULL, NULL, NULL,
         NULL,
         ARRAY['COMPETITIVE_BID']::varchar[],
         NULL, 'USD',
         'Issued RFI to Bloomberg, Refinitiv, and FactSet as S&P Market Intelligence alternatives. '
         'Building competitive pressure 15 months ahead of Dec 2026 renewal.',
         NULL, '{SC_SPG_RENEGOT}',
         '{ADMIN}', '{ADMIN}', NOW(), NOW()),

        -- S&P #2: Present alternative to account team
        ('de000004-0000-0000-0000-000000000005', '{C_SPG}', '{TENANT}',
         'ALTERNATIVE_PRESENTED', '2025-10-15', '{EMILY}',
         NULL, 430000.00, NULL,
         NULL,
         ARRAY['COMPETITIVE_BID', 'THREAT_TO_LEAVE']::varchar[],
         NULL, 'USD',
         'Presented Bloomberg MI Platform RFI results to S&P account team. '
         'Bloomberg quoted $390k for equivalent coverage — $130k below current S&P rate. '
         'S&P account team acknowledged pricing pressure; escalating to their commercial director.',
         NULL, '{SC_SPG_RENEGOT}',
         '{ADMIN}', '{ADMIN}', NOW(), NOW()),

        -- Wood Mackenzie: Formal intent to not renew (leverage for mid-term price reduction)
        ('de000004-0000-0000-0000-000000000006', '{C_WMAC}', '{TENANT}',
         'INTENT_TO_NOT_RENEW', '2025-11-20', '{EMILY}',
         NULL, NULL, NULL,
         NULL,
         ARRAY['THREAT_TO_LEAVE', 'VOLUME_CONSOLIDATION']::varchar[],
         NULL, 'USD',
         'Formally notified Wood Mackenzie of intent not to renew. Only 1 of 5 seats active for 12 months. '
         'Demanding 60%% cost reduction or cancellation. WoodMac given 30 days to respond.',
         NULL, NULL,
         '{ADMIN}', '{ADMIN}', NOW(), NOW())
    """)

    # ────────────────────────────────────────────────────────────────────────────
    # 9. OVERLAP ANALYSES (3)
    # ────────────────────────────────────────────────────────────────────────────
    op.execute(f"""
        INSERT INTO overlap_analyses (
            overlap_id, tenant_id,
            product_a_id, product_b_id,
            subscription_a_id, subscription_b_id,
            commodity_overlap_pct, geography_overlap_pct, datatype_overlap_pct,
            composite_overlap_score, overlap_severity,
            combined_annual_cost, potential_savings_low, potential_savings_high,
            is_excluded, currency_code,
            last_computed_at,
            created_by, updated_by, created_at, updated_at
        ) VALUES
        -- Bloomberg Terminal × Platts Oil: both deliver global oil price data
        ('de000008-0000-0000-0000-000000000001', '{TENANT}',
         '{P_BBG_TERM}', '{P_PLATTS_OIL}',
         '{S_BBG_TERM}', '{S_PLATTS_OIL}',
         75.00, 85.00, 68.00, 76.00, 'HIGH',
         376000.00, 56400.00, 94000.00,
         false, 'USD',
         NOW(), '{ADMIN}', '{ADMIN}', NOW(), NOW()),

        -- Bloomberg Data License × S&P Market Intelligence: significant financial data overlap
        ('de000008-0000-0000-0000-000000000002', '{TENANT}',
         '{P_BBG_DATA}', '{P_SPG_MKT}',
         '{S_BBG_DATA}', '{S_SPG_MKT}',
         55.00, 90.00, 60.00, 68.33, 'HIGH',
         420000.00, 63000.00, 105000.00,
         false, 'USD',
         NOW(), '{ADMIN}', '{ADMIN}', NOW(), NOW()),

        -- Argus Crude × Platts Oil: near-identical crude oil price assessments
        ('de000008-0000-0000-0000-000000000003', '{TENANT}',
         '{P_ARGUS_CRUD}', '{P_PLATTS_OIL}',
         '{S_ARGUS}', '{S_PLATTS_OIL}',
         85.00, 75.00, 70.00, 76.67, 'CRITICAL',
         345000.00, 51750.00, 86250.00,
         false, 'USD',
         NOW(), '{ADMIN}', '{ADMIN}', NOW(), NOW()),

        -- Bloomberg Terminal × Wood Mackenzie Lens: both cover energy sector research & analytics
        -- Adding this overlap gives Bloomberg 3 viable alternatives (viable_count=3),
        -- pushing its BATNA score to 55.2 → STRONG (threshold ≥55).
        ('de000008-0000-0000-0000-000000000004', '{TENANT}',
         '{P_BBG_TERM}', '{P_WMAC_LENS}',
         '{S_BBG_TERM}', '{S_WMAC_LENS}',
         55.00, 70.00, 50.00, 58.33, 'HIGH',
         281000.00, 42150.00, 70250.00,
         false, 'USD',
         NOW(), '{ADMIN}', '{ADMIN}', NOW(), NOW())
    """)

    # ────────────────────────────────────────────────────────────────────────────
    # 10. VENDOR RELATIONSHIP SCORES (4)
    #     overall/responsiveness/flexibility/quality/value: 1–5 (check constraints)
    # ────────────────────────────────────────────────────────────────────────────
    op.execute(f"""
        INSERT INTO vendor_relationship_scores (
            score_id, vendor_id, tenant_id,
            assessment_date, assessed_by,
            overall_score, responsiveness_score, flexibility_score,
            product_quality_score, value_for_money_score,
            strategic_importance, notes,
            created_by, updated_by, created_at, updated_at
        ) VALUES
        ('de000009-0000-0000-0000-000000000001', '{V_BBG}', '{TENANT}',
         '2025-12-15', '{DAVID}',
         3, 3, 2, 4, 2, 'IMPORTANT',
         'Strong product but inflexible on pricing and contract terms. '
         'Account team slow to respond outside renewal windows.',
         '{ADMIN}', '{ADMIN}', NOW(), NOW()),

        ('de000009-0000-0000-0000-000000000002', '{V_SPG}', '{TENANT}',
         '2025-12-15', '{EMILY}',
         4, 3, 2, 5, 2, 'CRITICAL',
         'Market-leading data quality. Platts benchmarks embedded in trading systems — very high switching cost. '
         'Limited negotiation flexibility on price.',
         '{ADMIN}', '{ADMIN}', NOW(), NOW()),

        ('de000009-0000-0000-0000-000000000003', '{V_WMAC}', '{TENANT}',
         '2025-12-15', '{EMILY}',
         3, 4, 3, 4, 3, 'STANDARD',
         'Good research quality but usage has dropped significantly since key analysts departed. '
         'More flexible on deal structure than Bloomberg or S&P.',
         '{ADMIN}', '{ADMIN}', NOW(), NOW()),

        ('de000009-0000-0000-0000-000000000004', '{V_KPLER}', '{TENANT}',
         '2025-12-15', '{JOHN}',
         2, 4, 4, 3, 2, 'MARGINAL',
         'Good product functionality but no internal champions remain. '
         'Relationship effectively dormant alongside the subscription.',
         '{ADMIN}', '{ADMIN}', NOW(), NOW())
    """)

    # ────────────────────────────────────────────────────────────────────────────
    # 11. TENANT VENDOR NOTES (3)
    # ────────────────────────────────────────────────────────────────────────────
    op.execute(f"""
        INSERT INTO tenant_vendor_notes (
            note_id, vendor_id, tenant_id,
            note_type, note_content,
            created_by, updated_by, created_at, updated_at
        ) VALUES
        ('de000010-0000-0000-0000-000000000001', '{V_BBG}', '{TENANT}',
         'NEGOTIATION_HISTORY',
         'Bloomberg account rep (Marcus Webb) consistently opens 15-20%% above target and pushes '
         'for 2-year multi-year commitments. Always responds to written competitive quotes — never '
         'negotiate verbally only. Key decision-maker is Regional Director; escalate early for price movement.',
         '{DAVID}', '{DAVID}', NOW(), NOW()),

        ('de000010-0000-0000-0000-000000000002', '{V_SPG}', '{TENANT}',
         'NEGOTIATION_HISTORY',
         'S&P has very limited flexibility on list price but will offer usage-based pricing as alternative. '
         'Always reference Argus crude oil competition when negotiating Platts feeds — effective leverage. '
         'Contract renewals managed from New York HQ; local account team has no pricing authority.',
         '{EMILY}', '{EMILY}', NOW(), NOW()),

        ('de000010-0000-0000-0000-000000000003', '{V_KPLER}', '{TENANT}',
         'INTERNAL_RATING',
         'URGENT — Contract notice deadline 2026-05-01 (36 days). Zero active users since Aug 2025. '
         'Cancellation scenario approved by Procurement Director. '
         'Serve written cancellation notice immediately — do not allow auto-renewal.',
         '{JOHN}', '{JOHN}', NOW(), NOW())
    """)


def downgrade() -> None:
    # Remove only the records seeded by this migration (identified by de0000XX prefix).
    # Does NOT restore the previous thin seed — run the prior seed script manually if needed.
    op.execute("DELETE FROM scenario_actions        WHERE action_id::text        LIKE 'de000006%'")
    op.execute("DELETE FROM negotiation_events      WHERE event_id::text         LIKE 'de000004%'")
    op.execute("DELETE FROM overlap_analyses        WHERE overlap_id::text       LIKE 'de000008%'")
    op.execute("DELETE FROM renewal_milestones      WHERE milestone_id::text     LIKE 'de000007%'")
    op.execute("DELETE FROM optimisation_scenarios  WHERE scenario_id::text      LIKE 'de000005%'")
    op.execute("DELETE FROM usage_records           WHERE usage_record_id::text  LIKE 'de000003%'")
    op.execute("DELETE FROM vendor_relationship_scores WHERE score_id::text      LIKE 'de000009%'")
    op.execute("DELETE FROM tenant_vendor_notes     WHERE note_id::text          LIKE 'de000010%'")
    op.execute("DELETE FROM subscriptions           WHERE subscription_id::text  LIKE 'de000002%'")
    op.execute("DELETE FROM contracts               WHERE contract_id::text      LIKE 'de000001%'")
