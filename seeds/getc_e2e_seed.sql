-- ============================================================
-- GETC TENANT: COMPREHENSIVE E2E TEST DATA SEED
-- Global Energy Trading Corporation
-- Context: Today = 2026-02-23
-- Run: docker exec mktintel_postgres psql -U mktintel -d market_intelligence -f /tmp/getc_e2e_seed.sql
-- ============================================================

-- ─────────── IDENTITY CONSTANTS ───────────
-- Tenant
\set tid            'e0cfd922-781b-4aea-81fa-0b65bdbd1465'

-- Users
\set u_admin        '7933c609-5a69-4be5-a31e-2e211c14366b'
\set u_john         '0e23db04-d044-4381-8023-3d54913d3fb1'
\set u_maria        '572d7768-5321-4913-8cc1-75113c72a6b9'
\set u_david        '62d48817-5b05-4592-828f-6247a9bb5504'
\set u_emily        '29cd4c30-eb42-4b78-8059-cf3686802a4b'
\set u_robert       'eabfbbe9-846d-46e0-a9d1-943836112e93'

-- Contracts
\set c_kpler        '596cfe7d-b22c-49f0-8507-b1a1146228eb'
\set c_sp           '859866e0-5c68-477a-bb0e-9527edbe7cca'
\set c_arg          'a05d5c9b-a186-4f83-9281-338106ec8ec3'
\set c_bbg          '08ec048e-6411-4da2-8fc0-40f2bee578a5'

-- Subscriptions
\set s_argus        'b55c46d5-9615-4b63-89a1-8cf21a0b7d55'
\set s_bbgdata      '15d13df6-fc4b-4549-91d0-df3da6f4b51c'
\set s_bbgterm      'a09407c5-3d95-49ba-9a60-ebad5808ed17'
\set s_kpler        '04efaaa5-5de7-4d10-95c2-aadbedc560af'
\set s_platts       'd6c9f61f-77fa-436e-b5ea-92d6b307bdcf'
\set s_spmi         'd7f8185c-9993-415d-a139-c81b311ebe5c'

-- Business Units
\set bu_ctd         '7d71b146-10fe-48d8-9833-8972e3f6f1e3'
\set bu_proc        '856b706a-7674-40ad-8e6c-c6a2e3b866f3'
\set bu_risk        '49a382a9-1191-4428-9009-55cbb35e4d8e'
\set bu_eprc        '7113997a-7698-4c5e-9803-a2c6bd603b88'
\set bu_mi          'e53b24a5-5853-4453-8081-67ca4a2ca86e'
\set bu_mat         'ae7f93c5-8dff-40dd-9940-4685940d04f0'
\set bu_etd         'c3e9d591-16aa-4818-add7-7c6f5b0f08b1'
\set bu_mtd         '186fff71-56a1-409e-b789-e539aab94957'

-- Vendors
\set v_argus        'e0681e6d-f4da-4a44-b36e-f44b4f19a15e'
\set v_bbg          '5d067dda-66b4-402a-bf34-df70b47c8f3b'
\set v_kpler        '4bf8154e-f5da-4b0e-b25c-ab9ede00ca96'
\set v_sp           '28ea093e-a814-4e24-91de-feb6c2307843'

-- Products
\set p_argus        '99f900e2-9d03-46c6-9c95-9e896c6c34b3'
\set p_bbgterm      'c0b7b5cb-7420-4bb0-90b8-0d2f0a6d4ca5'
\set p_bbgdata      'd9730afd-5118-4714-ac70-dd92e16e32b7'
\set p_kpler        '4569b3aa-660a-4383-bf3b-4544279fe768'
\set p_platts       '2e8dad60-9f73-4bba-8002-ac04a438d631'
\set p_spmi         '247bb228-e586-4e66-9d6c-b0e103866b58'
\set p_woodmac      'd95f8b7c-43d4-47fa-9371-e72cc5ec1d00'

-- Playbooks (existing)
\set pb_std         '6b4c05b6-e1a5-412d-8c90-cea5976c8070'
\set pb_comp        'd1916950-2efe-4a51-b464-9b98d6e86f61'
\set pb_consol      '211d6b30-2634-4337-be60-6d54b74d71c9'

-- New cross-referenced UUIDs (stable for re-runs)
\set chain_renewal  'ca000001-0000-4000-a000-000000000001'
\set chain_scenario 'ca000002-0000-4000-a000-000000000002'
\set req_bbg_renew  'ca000003-0000-4000-a000-000000000003'
\set req_bbg_scen   'ca000004-0000-4000-a000-000000000004'
\set req_sp_renew   'ca000005-0000-4000-a000-000000000005'
\set camp_argus     'ca000006-0000-4000-a000-000000000006'
\set camp_bbg       'ca000007-0000-4000-a000-000000000007'
\set camp_q3        'ca000008-0000-4000-a000-000000000008'
\set scen_bbg       'ca000009-0000-4000-a000-000000000009'
\set scen_sp        'ca000010-0000-4000-a000-000000000010'
\set scen_kpler     'ca000011-0000-4000-a000-000000000011'
\set neg_k_rfi      'ca000012-0000-4000-a000-000000000012'
\set neg_k_cnt      'ca000013-0000-4000-a000-000000000013'
\set neg_k_fin      'ca000014-0000-4000-a000-000000000014'
\set neg_k_out      'ca000015-0000-4000-a000-000000000015'
\set neg_b_init     'ca000016-0000-4000-a000-000000000016'
\set neg_b_cnt      'ca000017-0000-4000-a000-000000000017'
\set neg_b_out      'ca000018-0000-4000-a000-000000000018'
\set clus_bbg       'ca000019-0000-4000-a000-000000000019'
\set clus_crude     'ca000020-0000-4000-a000-000000000020'
\set act_bbg1       'ca000021-0000-4000-a000-000000000021'
\set act_sp1        'ca000022-0000-4000-a000-000000000022'
\set act_sp2        'ca000023-0000-4000-a000-000000000023'
\set act_kp1        'ca000024-0000-4000-a000-000000000024'

BEGIN;

-- ============================================================
-- SECTION 0: FIX EXISTING DATA ANOMALIES
-- ============================================================

-- 0a. Kpler contract: expired 2025-06-30 (8 months ago), month-to-month holdover
UPDATE contracts
   SET contract_status = 'EXPIRED',
       contract_notes  = 'Expired 2025-06-30. Operating month-to-month at $10,500/mo penalty rate pending new contract execution. Renegotiation completed Oct 2025 at 10% discount.',
       updated_at = NOW(), updated_by = :'u_admin'
 WHERE contract_id = :'c_kpler';

UPDATE subscriptions
   SET subscription_status = 'EXPIRED',
       notes = 'Month-to-month holdover. New agreement at $108K/yr pending contract signature.',
       updated_at = NOW(), updated_by = :'u_admin'
 WHERE subscription_id = :'s_kpler';

-- 0b. S&P contract: expired 2025-12-31 (2 months ago), renewal approved
UPDATE contracts
   SET contract_status = 'EXPIRED',
       contract_notes  = 'Expired 2025-12-31. Renewal approved by Finance Dec 10 2025. New contract at $170K/yr (8% reduction) pending execution.',
       updated_at = NOW(), updated_by = :'u_admin'
 WHERE contract_id = :'c_sp';

UPDATE subscriptions
   SET subscription_status = 'EXPIRED',
       notes = 'Expired. Renewal approved; pending new contract execution.',
       updated_at = NOW(), updated_by = :'u_admin'
 WHERE subscription_id IN (:'s_platts', :'s_spmi');

-- 0c. Argus contract: EXPIRING in 5 days, auto-renewal expected
UPDATE contracts
   SET contract_status = 'EXPIRING',
       contract_notes  = 'Auto-renewal will trigger on 2026-02-28. Pre-renewal attestation confirmed critical usage. All 4 users renewing at same rate.',
       updated_at = NOW(), updated_by = :'u_admin'
 WHERE contract_id = :'c_arg';

-- 0d. Bloomberg contract: notice deadline PASSED 2025-12-01, renewal negotiation ongoing
UPDATE contracts
   SET contract_status = 'EXPIRING',
       contract_notes  = 'Notice deadline (2025-12-01) passed without action — Bloomberg was notified of intent to negotiate. Active seat-reduction discussion ongoing. Bloomberg proposed 5% increase ($340K); GETC counter at $280K.',
       updated_at = NOW(), updated_by = :'u_admin'
 WHERE contract_id = :'c_bbg';

-- 0e. Fix overlap severity — was seeded with all HIGH regardless of score
UPDATE overlap_analyses
   SET overlap_severity = CASE
         WHEN composite_overlap_score >= 30 THEN 'HIGH'::overlapseverity
         WHEN composite_overlap_score >= 15 THEN 'MEDIUM'::overlapseverity
         ELSE 'LOW'::overlapseverity
       END,
       updated_at = NOW(), updated_by = :'u_admin'
 WHERE tenant_id = :'tid';

-- ============================================================
-- SECTION 1: RENEWAL MILESTONES
-- ============================================================
-- Bloomberg BBG-2024-003 (ends 2026-03-31, notice 120 days → deadline 2025-12-01)
INSERT INTO renewal_milestones
  (milestone_id, tenant_id, contract_id, milestone_type, milestone_date, alert_status,
   assigned_to, acknowledged_at, acknowledged_by, action_notes, window_days, risk_level,
   created_at, updated_at, created_by, updated_by)
VALUES
  (gen_random_uuid(), :'tid', :'c_bbg', 'NOTICE_DEADLINE',    '2025-12-01', 'ACTIONED',
   :'u_john', '2025-12-03 09:15:00+00', :'u_john',
   'Notice deadline passed. Bloomberg account team notified of intent to renegotiate rather than auto-renew. Negotiation initiated.',
   120, 'CRITICAL', '2025-11-01 08:00:00+00', NOW(), :'u_admin', :'u_admin'),

  (gen_random_uuid(), :'tid', :'c_bbg', 'RENEWAL_WINDOW',     '2026-01-01', 'ACKNOWLEDGED',
   :'u_john', '2026-01-05 10:00:00+00', :'u_john',
   'Within 90-day window. Bloomberg initial proposal received: $340K (+5%). Counter-proposal prepared.',
   90, 'HIGH', '2025-12-15 08:00:00+00', NOW(), :'u_admin', :'u_admin'),

  (gen_random_uuid(), :'tid', :'c_bbg', 'RENEWAL_WINDOW',     '2026-01-31', 'ACKNOWLEDGED',
   :'u_john', '2026-02-01 14:00:00+00', :'u_john',
   'Counter-offer submitted at $280K (seat reduction to 8 terminals). Bloomberg reviewing.',
   60, 'HIGH', '2026-01-01 08:00:00+00', NOW(), :'u_admin', :'u_admin'),

  (gen_random_uuid(), :'tid', :'c_bbg', 'RENEWAL_WINDOW',     '2026-03-01', 'SENT',
   :'u_john', NULL, NULL,
   NULL,
   30, 'CRITICAL', '2026-02-01 08:00:00+00', NOW(), :'u_admin', :'u_admin'),

  (gen_random_uuid(), :'tid', :'c_bbg', 'CONTRACT_EXPIRY',    '2026-03-31', 'PENDING',
   :'u_john', NULL, NULL, NULL,
   NULL, 'CRITICAL', '2026-02-01 08:00:00+00', NOW(), :'u_admin', :'u_admin');

-- Argus ARG-2025-002 (ends 2026-02-28, notice 60 days → deadline 2025-12-29)
INSERT INTO renewal_milestones
  (milestone_id, tenant_id, contract_id, milestone_type, milestone_date, alert_status,
   assigned_to, acknowledged_at, acknowledged_by, action_notes, window_days, risk_level,
   created_at, updated_at, created_by, updated_by)
VALUES
  (gen_random_uuid(), :'tid', :'c_arg', 'NOTICE_DEADLINE',    '2025-12-29', 'ACTIONED',
   :'u_john', '2025-12-30 11:00:00+00', :'u_john',
   'Auto-renewal confirmed. Pre-renewal attestation completed (4/4 users: RENEW). No action needed.',
   60, 'MEDIUM', '2025-11-28 08:00:00+00', NOW(), :'u_admin', :'u_admin'),

  (gen_random_uuid(), :'tid', :'c_arg', 'RENEWAL_WINDOW',     '2026-01-29', 'ACKNOWLEDGED',
   :'u_john', '2026-01-30 09:00:00+00', :'u_john',
   'Auto-renewal within 30 days. Argus will invoice same rate ($55K). Confirmed with vendor.',
   30, 'MEDIUM', '2026-01-01 08:00:00+00', NOW(), :'u_admin', :'u_admin'),

  (gen_random_uuid(), :'tid', :'c_arg', 'CONTRACT_EXPIRY',    '2026-02-28', 'SENT',
   :'u_john', NULL, NULL,
   'Auto-renewal expected — new 12-month term begins 2026-03-01 at same rate.',
   NULL, 'HIGH', '2026-02-01 08:00:00+00', NOW(), :'u_admin', :'u_admin');

-- Kpler KPLER-2024-001 (ended 2025-06-30, no notice period set)
INSERT INTO renewal_milestones
  (milestone_id, tenant_id, contract_id, milestone_type, milestone_date, alert_status,
   assigned_to, acknowledged_at, acknowledged_by, action_notes, window_days, risk_level,
   created_at, updated_at, created_by, updated_by)
VALUES
  (gen_random_uuid(), :'tid', :'c_kpler', 'RENEWAL_WINDOW',    '2025-05-01', 'ACTIONED',
   :'u_john', '2025-05-05 09:30:00+00', :'u_john',
   'Renewal decision: do not auto-renew at list price. Initiate renegotiation. RFI sent to Kpler and alternatives (Vortexa, Kayrros).',
   60, 'HIGH', '2025-04-01 08:00:00+00', NOW(), :'u_admin', :'u_admin'),

  (gen_random_uuid(), :'tid', :'c_kpler', 'RENEWAL_WINDOW',    '2025-06-01', 'ACTIONED',
   :'u_john', '2025-06-02 10:00:00+00', :'u_john',
   'Kpler counter-offered at $115K. Negotiation ongoing. Contract allowed to lapse to M2M while negotiating.',
   30, 'HIGH', '2025-05-01 08:00:00+00', NOW(), :'u_admin', :'u_admin'),

  (gen_random_uuid(), :'tid', :'c_kpler', 'CONTRACT_EXPIRY',   '2025-06-30', 'ACTIONED',
   :'u_john', '2025-07-01 08:00:00+00', :'u_admin',
   'Contract expired. M2M holdover at $10,500/mo. Negotiation targeting $108K/yr concluded Oct 2025. New contract pending.',
   NULL, 'CRITICAL', '2025-06-01 08:00:00+00', NOW(), :'u_admin', :'u_admin');

-- S&P SP-2025-001 (ended 2025-12-31, notice 90 days → deadline 2025-10-02)
INSERT INTO renewal_milestones
  (milestone_id, tenant_id, contract_id, milestone_type, milestone_date, alert_status,
   assigned_to, acknowledged_at, acknowledged_by, action_notes, window_days, risk_level,
   created_at, updated_at, created_by, updated_by)
VALUES
  (gen_random_uuid(), :'tid', :'c_sp', 'NOTICE_DEADLINE',    '2025-10-02', 'ACTIONED',
   :'u_john', '2025-10-03 09:00:00+00', :'u_john',
   'Notice deadline. Intent to renew confirmed but with renegotiation target: 8% cost reduction. S&P notified.',
   90, 'HIGH', '2025-09-01 08:00:00+00', NOW(), :'u_admin', :'u_admin'),

  (gen_random_uuid(), :'tid', :'c_sp', 'RENEWAL_WINDOW',     '2025-11-01', 'ACTIONED',
   :'u_john', '2025-11-03 10:00:00+00', :'u_john',
   'S&P proposed flat renewal at $185K. Submitted counter-proposal at $170K (8% reduction, drop Platts & use Argus for crude).',
   60, 'HIGH', '2025-10-01 08:00:00+00', NOW(), :'u_admin', :'u_admin'),

  (gen_random_uuid(), :'tid', :'c_sp', 'RENEWAL_WINDOW',     '2025-12-01', 'ACTIONED',
   :'u_john', '2025-12-10 11:00:00+00', :'u_david',
   'S&P agreed: $170K renewal (S&P MI only, Platts product removed). Finance approval granted by David Kim.',
   30, 'HIGH', '2025-11-01 08:00:00+00', NOW(), :'u_admin', :'u_admin'),

  (gen_random_uuid(), :'tid', :'c_sp', 'CONTRACT_EXPIRY',    '2025-12-31', 'ACTIONED',
   :'u_john', '2026-01-02 09:00:00+00', :'u_admin',
   'Contract expired. New S&P MI-only contract at $170K/yr execution in progress. Platts sub not being renewed.',
   NULL, 'CRITICAL', '2025-12-01 08:00:00+00', NOW(), :'u_admin', :'u_admin');

-- ============================================================
-- SECTION 2: SUBSCRIPTION USER ASSIGNMENTS
-- Bloomberg Terminal (12 seats, 10 assigned — Energy Trading Desk + MI + Risk)
-- ============================================================
INSERT INTO subscription_user_assignments
  (assignment_id, tenant_id, subscription_id,
   user_identifier, user_name, user_email, user_department,
   business_unit_id, assigned_date, last_access_date, access_frequency,
   is_primary_user, notes, created_at, updated_at, created_by, updated_by)
VALUES
  (gen_random_uuid(), :'tid', :'s_bbgterm',
   'BBG-ETD-001', 'James Carter',  'j.carter@getc-internal.com',  'Energy Trading',
   :'bu_etd', '2024-04-01', '2026-02-22', 'DAILY',   TRUE,  'Lead crude trader. Uses Terminal daily for price discovery and order entry.', NOW(), NOW(), :'u_admin', :'u_admin'),

  (gen_random_uuid(), :'tid', :'s_bbgterm',
   'BBG-ETD-002', 'Sophie Bennett','s.bennett@getc-internal.com', 'Energy Trading',
   :'bu_etd', '2024-04-01', '2026-02-21', 'DAILY',   FALSE, 'Natural gas trader. Bloomberg essential for Henry Hub and JKM pricing.', NOW(), NOW(), :'u_admin', :'u_admin'),

  (gen_random_uuid(), :'tid', :'s_bbgterm',
   'BBG-ETD-003', 'Alex Rivera',   'a.rivera@getc-internal.com',  'Energy Trading',
   :'bu_etd', '2024-04-01', '2026-02-20', 'DAILY',   FALSE, 'Oil products trader.', NOW(), NOW(), :'u_admin', :'u_admin'),

  (gen_random_uuid(), :'tid', :'s_bbgterm',
   'BBG-ETD-004', 'Tom Walker',    't.walker@getc-internal.com',  'Energy Trading',
   :'bu_etd', '2024-04-01', '2026-02-19', 'DAILY',   FALSE, 'LNG trader. Heavy Bloomberg user for cargo pricing and freight rates.', NOW(), NOW(), :'u_admin', :'u_admin'),

  (gen_random_uuid(), :'tid', :'s_bbgterm',
   'BBG-ETD-005', 'Rachel Chen',   'r.chen@getc-internal.com',    'Energy Trading',
   :'bu_etd', '2024-04-01', '2026-02-18', 'WEEKLY',  FALSE, 'Junior trader. Accesses 3-4 days per week.', NOW(), NOW(), :'u_admin', :'u_admin'),

  (gen_random_uuid(), :'tid', :'s_bbgterm',
   'BBG-MI-001',  'Mark Thompson', 'm.thompson@getc-internal.com','Market Intelligence',
   :'bu_mi',  '2024-04-01', '2026-02-17', 'WEEKLY',  FALSE, 'Senior analyst. Uses Bloomberg for sector research and news.', NOW(), NOW(), :'u_admin', :'u_admin'),

  (gen_random_uuid(), :'tid', :'s_bbgterm',
   'BBG-MI-002',  'Lisa Wu',       'l.wu@getc-internal.com',      'Market Intelligence',
   :'bu_mi',  '2024-06-01', '2026-02-15', 'WEEKLY',  FALSE, 'Commodity analyst. Accesses primarily for data downloads.', NOW(), NOW(), :'u_admin', :'u_admin'),

  (gen_random_uuid(), :'tid', :'s_bbgterm',
   'BBG-RISK-001','Chris Davis',   'c.davis@getc-internal.com',   'Risk Management',
   :'bu_risk', '2024-04-01', '2026-02-10', 'MONTHLY', FALSE, 'Risk manager. Uses Bloomberg for mark-to-market and scenario pricing. Primarily uses Data License API.', NOW(), NOW(), :'u_admin', :'u_admin'),

  (gen_random_uuid(), :'tid', :'s_bbgterm',
   'BBG-RISK-002','Emma Wilson',   'e.wilson@getc-internal.com',  'Risk Management',
   :'bu_risk', '2024-04-01', '2026-01-28', 'MONTHLY', FALSE, 'Quantitative analyst. Rarely accesses Terminal directly — uses Data License feed.', NOW(), NOW(), :'u_admin', :'u_admin'),

  (gen_random_uuid(), :'tid', :'s_bbgterm',
   'BBG-ETD-006', 'Ryan Park',     'r.park@getc-internal.com',    'Energy Trading',
   :'bu_etd', '2024-09-01', '2026-02-22', 'DAILY',   FALSE, 'Freight and shipping desk. Joined 2024-09.', NOW(), NOW(), :'u_admin', :'u_admin');

-- Kpler Commodities (4 seats, 3 active — Energy Trading Desk)
INSERT INTO subscription_user_assignments
  (assignment_id, tenant_id, subscription_id,
   user_identifier, user_name, user_email, user_department,
   business_unit_id, assigned_date, last_access_date, access_frequency,
   is_primary_user, notes, created_at, updated_at, created_by, updated_by)
VALUES
  (gen_random_uuid(), :'tid', :'s_kpler',
   'KPL-ETD-001', 'James Carter',  'j.carter@getc-internal.com',  'Energy Trading',
   :'bu_etd', '2024-07-01', '2026-02-22', 'DAILY',   TRUE,  'Primary Kpler user. Tracks crude tanker flows for physical position management.', NOW(), NOW(), :'u_admin', :'u_admin'),

  (gen_random_uuid(), :'tid', :'s_kpler',
   'KPL-ETD-002', 'Sophie Bennett','s.bennett@getc-internal.com', 'Energy Trading',
   :'bu_etd', '2024-07-01', '2026-02-20', 'DAILY',   FALSE, 'Uses Kpler for LNG cargo tracking and terminal utilization data.', NOW(), NOW(), :'u_admin', :'u_admin'),

  (gen_random_uuid(), :'tid', :'s_kpler',
   'KPL-ETD-003', 'Ryan Park',     'r.park@getc-internal.com',    'Energy Trading',
   :'bu_etd', '2024-09-15', '2026-02-15', 'WEEKLY',  FALSE, 'Freight desk. Tracks vessel movements for voyage execution.', NOW(), NOW(), :'u_admin', :'u_admin');

-- S&P MI Platform (3 seats, 2 active — Market Intelligence)
INSERT INTO subscription_user_assignments
  (assignment_id, tenant_id, subscription_id,
   user_identifier, user_name, user_email, user_department,
   business_unit_id, assigned_date, last_access_date, access_frequency,
   is_primary_user, notes, created_at, updated_at, created_by, updated_by)
VALUES
  (gen_random_uuid(), :'tid', :'s_spmi',
   'SPM-MI-001', 'Mark Thompson', 'm.thompson@getc-internal.com', 'Market Intelligence',
   :'bu_mi', '2025-01-01', '2026-02-18', 'WEEKLY',  TRUE,  'Primary S&P MI user. Uses platform for company financials and sector analysis.', NOW(), NOW(), :'u_admin', :'u_admin'),

  (gen_random_uuid(), :'tid', :'s_spmi',
   'SPM-MI-002', 'Lisa Wu',       'l.wu@getc-internal.com',      'Market Intelligence',
   :'bu_mi', '2025-01-01', '2026-02-12', 'WEEKLY',  FALSE, 'Accesses for competitor analysis and M&A screening. 3rd seat unused.', NOW(), NOW(), :'u_admin', :'u_admin');

-- Argus Crude (no seat limit, 4 users — Energy Procurement)
INSERT INTO subscription_user_assignments
  (assignment_id, tenant_id, subscription_id,
   user_identifier, user_name, user_email, user_department,
   business_unit_id, assigned_date, last_access_date, access_frequency,
   is_primary_user, notes, created_at, updated_at, created_by, updated_by)
VALUES
  (gen_random_uuid(), :'tid', :'s_argus',
   'ARG-EP-001', 'James Carter',   'j.carter@getc-internal.com',  'Energy Trading',
   :'bu_etd', '2025-03-01', '2026-02-22', 'DAILY',   TRUE,  'Downloads Argus Crude assessments daily for price-setting in physical contracts.', NOW(), NOW(), :'u_admin', :'u_admin'),

  (gen_random_uuid(), :'tid', :'s_argus',
   'ARG-EP-002', 'Maria Garcia',   'maria.garcia@getc.example.com','Procurement',
   :'bu_eprc', '2025-03-01', '2026-02-19', 'DAILY',  FALSE, 'Uses Argus Crude for procurement contract benchmarking.', NOW(), NOW(), :'u_admin', :'u_admin'),

  (gen_random_uuid(), :'tid', :'s_argus',
   'ARG-EP-003', 'Alex Rivera',    'a.rivera@getc-internal.com',  'Energy Trading',
   :'bu_etd', '2025-03-01', '2026-02-15', 'WEEKLY',  FALSE, 'References Argus for fuel oil differentials.', NOW(), NOW(), :'u_admin', :'u_admin'),

  (gen_random_uuid(), :'tid', :'s_argus',
   'ARG-EP-004', 'Tom Walker',     't.walker@getc-internal.com',  'Energy Trading',
   :'bu_etd', '2025-03-01', '2026-02-10', 'WEEKLY',  FALSE, 'LNG benchmarking — cross-references Argus vs Platts.', NOW(), NOW(), :'u_admin', :'u_admin');

-- ============================================================
-- SECTION 3: USAGE RECORDS — fill in the 3 missing subscriptions
-- Period: monthly Aug 2025 → Jan 2026 (6 months each = 18 more records)
-- ============================================================
-- Argus Crude (b55c46d5): 4 users, no seat limit → utilisation = actual/4 licensed proxy
INSERT INTO usage_records
  (usage_record_id, tenant_id, subscription_id, period_start, period_end,
   usage_type, usage_value, licensed_capacity, utilisation_pct,
   data_source, confidence_level, notes, created_at, created_by, updated_by)
VALUES
  (gen_random_uuid(), :'tid', :'s_argus', '2025-08-01','2025-08-31','ACTIVE_USERS', 4, 4, 100.0,'CLIENT_PROVIDED','HIGH','All 4 registered Argus users active in Aug.', NOW(), :'u_admin', :'u_admin'),
  (gen_random_uuid(), :'tid', :'s_argus', '2025-09-01','2025-09-30','ACTIVE_USERS', 4, 4, 100.0,'CLIENT_PROVIDED','HIGH','Full team active.', NOW(), :'u_admin', :'u_admin'),
  (gen_random_uuid(), :'tid', :'s_argus', '2025-10-01','2025-10-31','ACTIVE_USERS', 3, 4,  75.0,'CLIENT_PROVIDED','HIGH','Tom Walker on leave 2 weeks.', NOW(), :'u_admin', :'u_admin'),
  (gen_random_uuid(), :'tid', :'s_argus', '2025-11-01','2025-11-30','ACTIVE_USERS', 4, 4, 100.0,'CLIENT_PROVIDED','HIGH','Full team active.', NOW(), :'u_admin', :'u_admin'),
  (gen_random_uuid(), :'tid', :'s_argus', '2025-12-01','2025-12-31','ACTIVE_USERS', 4, 4, 100.0,'CLIENT_PROVIDED','HIGH','End-of-year pricing benchmarking — high demand.', NOW(), :'u_admin', :'u_admin'),
  (gen_random_uuid(), :'tid', :'s_argus', '2026-01-01','2026-01-31','ACTIVE_USERS', 4, 4, 100.0,'CLIENT_PROVIDED','HIGH','Q1 contract pricing period — critical usage.', NOW(), :'u_admin', :'u_admin');

-- Bloomberg Data License (15d13df6): API-driven, no seat limit → track API_CALLS
INSERT INTO usage_records
  (usage_record_id, tenant_id, subscription_id, period_start, period_end,
   usage_type, usage_value, licensed_capacity, utilisation_pct,
   data_source, confidence_level, notes, created_at, created_by, updated_by)
VALUES
  (gen_random_uuid(), :'tid', :'s_bbgdata', '2025-08-01','2025-08-31','API_CALLS', 48200, 60000, 80.3,'VENDOR_REPORT','HIGH','Bloomberg Data License API calls Aug 2025. Fed into risk pricing model.', NOW(), :'u_admin', :'u_admin'),
  (gen_random_uuid(), :'tid', :'s_bbgdata', '2025-09-01','2025-09-30','API_CALLS', 52100, 60000, 86.8,'VENDOR_REPORT','HIGH','Higher API usage due to increased mark-to-market frequency.', NOW(), :'u_admin', :'u_admin'),
  (gen_random_uuid(), :'tid', :'s_bbgdata', '2025-10-01','2025-10-31','API_CALLS', 55400, 60000, 92.3,'VENDOR_REPORT','HIGH','Near-capacity usage — Q4 volatility drove high M2M frequency.', NOW(), :'u_admin', :'u_admin'),
  (gen_random_uuid(), :'tid', :'s_bbgdata', '2025-11-01','2025-11-30','API_CALLS', 49800, 60000, 83.0,'VENDOR_REPORT','HIGH','Usage slightly down from Oct peak.', NOW(), :'u_admin', :'u_admin'),
  (gen_random_uuid(), :'tid', :'s_bbgdata', '2025-12-01','2025-12-31','API_CALLS', 58700, 60000, 97.8,'VENDOR_REPORT','HIGH','Near maximum — Dec year-end mark drove very high API consumption. Consider upgrading tier.', NOW(), :'u_admin', :'u_admin'),
  (gen_random_uuid(), :'tid', :'s_bbgdata', '2026-01-01','2026-01-31','API_CALLS', 44300, 60000, 73.8,'VENDOR_REPORT','HIGH','Jan lower as Q4 close passed. Normal baseline.', NOW(), :'u_admin', :'u_admin');

-- Platts Oil Benchmarks (d6c9f61f): 8 actual users, no seat limit
INSERT INTO usage_records
  (usage_record_id, tenant_id, subscription_id, period_start, period_end,
   usage_type, usage_value, licensed_capacity, utilisation_pct,
   data_source, confidence_level, notes, created_at, created_by, updated_by)
VALUES
  (gen_random_uuid(), :'tid', :'s_platts', '2025-08-01','2025-08-31','ACTIVE_USERS', 7, 8,  87.5,'CLIENT_PROVIDED','MEDIUM','7 of 8 registered users accessed Platts Oil platform in Aug.', NOW(), :'u_admin', :'u_admin'),
  (gen_random_uuid(), :'tid', :'s_platts', '2025-09-01','2025-09-30','ACTIVE_USERS', 8, 8, 100.0,'CLIENT_PROVIDED','MEDIUM','Full usage. Q3 end pricing period.', NOW(), :'u_admin', :'u_admin'),
  (gen_random_uuid(), :'tid', :'s_platts', '2025-10-01','2025-10-31','ACTIVE_USERS', 6, 8,  75.0,'CLIENT_PROVIDED','MEDIUM','Two Risk Management users inactive — shifted to Bloomberg Data License feed.', NOW(), :'u_admin', :'u_admin'),
  (gen_random_uuid(), :'tid', :'s_platts', '2025-11-01','2025-11-30','ACTIVE_USERS', 7, 8,  87.5,'CLIENT_PROVIDED','MEDIUM','Pre-renewal period — team referencing to assess value.', NOW(), :'u_admin', :'u_admin'),
  (gen_random_uuid(), :'tid', :'s_platts', '2025-12-01','2025-12-31','ACTIVE_USERS', 5, 8,  62.5,'CLIENT_PROVIDED','MEDIUM','Only 5 active Dec — contract expired Dec 31. Access wound down.', NOW(), :'u_admin', :'u_admin'),
  (gen_random_uuid(), :'tid', :'s_platts', '2026-01-01','2026-01-31','ACTIVE_USERS', 2, 8,  25.0,'CLIENT_PROVIDED','LOW', 'Jan 2026: access formally expired, 2 users still had holdover access. Sub now EXPIRED.', NOW(), :'u_admin', :'u_admin');

-- ============================================================
-- SECTION 4: USAGE METRICS — aggregate/per-seat breakdowns
-- ============================================================
INSERT INTO usage_metrics
  (metric_id, tenant_id, subscription_id, metric_type, period_type, period_date,
   metric_value, breakdown_dimension, breakdown_value,
   data_source, confidence_level, confidence_reason, created_at, updated_at, created_by, updated_by)
VALUES
  -- Bloomberg Terminal: monthly seats_used
  (gen_random_uuid(),:'tid',:'s_bbgterm','SEATS_USED','MONTHLY','2025-09-01',10,NULL,NULL,'VENDOR_REPORT','HIGH',NULL,NOW(),NOW(),:'u_admin',:'u_admin'),
  (gen_random_uuid(),:'tid',:'s_bbgterm','SEATS_USED','MONTHLY','2025-10-01',10,NULL,NULL,'VENDOR_REPORT','HIGH',NULL,NOW(),NOW(),:'u_admin',:'u_admin'),
  (gen_random_uuid(),:'tid',:'s_bbgterm','SEATS_USED','MONTHLY','2025-11-01',10,NULL,NULL,'VENDOR_REPORT','HIGH',NULL,NOW(),NOW(),:'u_admin',:'u_admin'),
  (gen_random_uuid(),:'tid',:'s_bbgterm','SEATS_USED','MONTHLY','2025-12-01',10,NULL,NULL,'VENDOR_REPORT','HIGH',NULL,NOW(),NOW(),:'u_admin',:'u_admin'),
  (gen_random_uuid(),:'tid',:'s_bbgterm','SEATS_USED','MONTHLY','2026-01-01',10,NULL,NULL,'VENDOR_REPORT','HIGH',NULL,NOW(),NOW(),:'u_admin',:'u_admin'),
  -- Bloomberg Terminal: peak concurrent users
  (gen_random_uuid(),:'tid',:'s_bbgterm','PEAK_CONCURRENT_USERS','MONTHLY','2025-09-01', 7,NULL,NULL,'VENDOR_REPORT','MEDIUM',NULL,NOW(),NOW(),:'u_admin',:'u_admin'),
  (gen_random_uuid(),:'tid',:'s_bbgterm','PEAK_CONCURRENT_USERS','MONTHLY','2025-10-01', 8,NULL,NULL,'VENDOR_REPORT','MEDIUM',NULL,NOW(),NOW(),:'u_admin',:'u_admin'),
  (gen_random_uuid(),:'tid',:'s_bbgterm','PEAK_CONCURRENT_USERS','MONTHLY','2025-11-01', 9,NULL,NULL,'VENDOR_REPORT','MEDIUM',NULL,NOW(),NOW(),:'u_admin',:'u_admin'),
  (gen_random_uuid(),:'tid',:'s_bbgterm','PEAK_CONCURRENT_USERS','MONTHLY','2025-12-01',10,NULL,NULL,'VENDOR_REPORT','MEDIUM',NULL,NOW(),NOW(),:'u_admin',:'u_admin'),
  (gen_random_uuid(),:'tid',:'s_bbgterm','PEAK_CONCURRENT_USERS','MONTHLY','2026-01-01', 7,NULL,NULL,'VENDOR_REPORT','MEDIUM',NULL,NOW(),NOW(),:'u_admin',:'u_admin'),
  -- Kpler: seats used
  (gen_random_uuid(),:'tid',:'s_kpler','SEATS_USED','MONTHLY','2025-09-01',3,NULL,NULL,'CLIENT_PROVIDED','HIGH',NULL,NOW(),NOW(),:'u_admin',:'u_admin'),
  (gen_random_uuid(),:'tid',:'s_kpler','SEATS_USED','MONTHLY','2025-10-01',3,NULL,NULL,'CLIENT_PROVIDED','HIGH',NULL,NOW(),NOW(),:'u_admin',:'u_admin'),
  (gen_random_uuid(),:'tid',:'s_kpler','SEATS_USED','MONTHLY','2025-11-01',3,NULL,NULL,'CLIENT_PROVIDED','HIGH',NULL,NOW(),NOW(),:'u_admin',:'u_admin'),
  (gen_random_uuid(),:'tid',:'s_kpler','SEATS_USED','MONTHLY','2025-12-01',3,NULL,NULL,'CLIENT_PROVIDED','HIGH',NULL,NOW(),NOW(),:'u_admin',:'u_admin'),
  (gen_random_uuid(),:'tid',:'s_kpler','SEATS_USED','MONTHLY','2026-01-01',3,NULL,NULL,'CLIENT_PROVIDED','HIGH',NULL,NOW(),NOW(),:'u_admin',:'u_admin'),
  -- Bloomberg Data License: report downloads by Risk team
  (gen_random_uuid(),:'tid',:'s_bbgdata','REPORT_DOWNLOADS','MONTHLY','2025-10-01',1240,NULL,NULL,'SYSTEM_TRACKED','MEDIUM',NULL,NOW(),NOW(),:'u_admin',:'u_admin'),
  (gen_random_uuid(),:'tid',:'s_bbgdata','REPORT_DOWNLOADS','MONTHLY','2025-11-01',1180,NULL,NULL,'SYSTEM_TRACKED','MEDIUM',NULL,NOW(),NOW(),:'u_admin',:'u_admin'),
  (gen_random_uuid(),:'tid',:'s_bbgdata','REPORT_DOWNLOADS','MONTHLY','2025-12-01',1550,NULL,NULL,'SYSTEM_TRACKED','MEDIUM',NULL,NOW(),NOW(),:'u_admin',:'u_admin');

-- ============================================================
-- SECTION 5: BUDGET ALLOCATIONS FY2026
-- ============================================================
INSERT INTO budget_allocations
  (budget_id, tenant_id, fiscal_year, business_unit_id, budget_amount, currency_code,
   budget_status, approved_by, approved_at, notes, created_at, updated_at, created_by, updated_by)
VALUES
  (gen_random_uuid(), :'tid', 2026, :'bu_etd',  450000.00, 'USD', 'APPROVED',
   :'u_david', '2026-01-10 14:00:00+00',
   'Covers Bloomberg Terminal ($300K), Bloomberg Data License ($24K), and Kpler renewal ($108K estimated). Buffer: $18K.',
   NOW(), NOW(), :'u_john', :'u_admin'),

  (gen_random_uuid(), :'tid', 2026, :'bu_eprc',  80000.00, 'USD', 'APPROVED',
   :'u_david', '2026-01-10 14:00:00+00',
   'Covers Argus Crude auto-renewal ($55K). Buffer for potential scope expansion to replace Platts Oil coverage ($25K).',
   NOW(), NOW(), :'u_john', :'u_admin'),

  (gen_random_uuid(), :'tid', 2026, :'bu_mi',   160000.00, 'USD', 'APPROVED',
   :'u_david', '2026-01-10 14:00:00+00',
   'Covers S&P MI Platform renewal ($170K negotiated — split $90K this unit, $80K cross-charged to Risk). Buffer for ad-hoc data sourcing.',
   NOW(), NOW(), :'u_john', :'u_admin'),

  (gen_random_uuid(), :'tid', 2026, :'bu_risk',  40000.00, 'USD', 'APPROVED',
   :'u_david', '2026-01-10 14:00:00+00',
   'Risk Management data cost allocation — cross-charge from Bloomberg Data License ($24K) and S&P MI ($16K portion).',
   NOW(), NOW(), :'u_john', :'u_admin'),

  (gen_random_uuid(), :'tid', 2026, :'bu_mat',   15000.00, 'USD', 'DRAFT',
   NULL, NULL,
   'Contingency budget for materials pricing data (Fastmarkets or ICIS evaluation in H2 2026).',
   NOW(), NOW(), :'u_john', :'u_admin');

-- ============================================================
-- SECTION 6: NOTIFICATIONS
-- ============================================================
INSERT INTO notifications
  (notification_id, tenant_id, notification_type, priority, entity_type, entity_id,
   title, message, assigned_to, status, channel, digest_schedule,
   is_escalated, escalated_at, escalated_to,
   created_at, created_by, updated_by)
VALUES
  -- 1. Argus contract expiring in 5 days — CRITICAL
  (gen_random_uuid(), :'tid', 'CONTRACT_EXPIRING', 'CRITICAL',
   'contract', :'c_arg',
   'Argus Contract Expires in 5 Days',
   'Contract ARG-2025-002 (Argus Crude, $55K/yr) expires 2026-02-28. Auto-renewal is set — confirm Argus has been notified and new PO is raised.',
   :'u_john', 'UNREAD', 'BOTH', 'IMMEDIATE',
   FALSE, NULL, NULL,
   '2026-02-23 07:00:00+00', :'u_admin', :'u_admin'),

  -- 2. Bloomberg notice deadline MISSED — CRITICAL, escalated
  (gen_random_uuid(), :'tid', 'NOTICE_DEADLINE_APPROACHING', 'CRITICAL',
   'contract', :'c_bbg',
   'Bloomberg Notice Deadline Passed — Action Required',
   'The 120-day notice deadline for BBG-2024-003 (Bloomberg Terminal, $324K/yr) was 2025-12-01 — it has now passed without formal notice. Bloomberg has been verbally notified of intent to renegotiate. Formal response required urgently.',
   :'u_john', 'ACKNOWLEDGED', 'BOTH', 'IMMEDIATE',
   TRUE, '2025-12-04 09:00:00+00', :'u_emily',
   '2025-12-01 07:00:00+00', :'u_admin', :'u_admin'),

  -- 3. Bloomberg 30-day renewal window opens in 6 days
  (gen_random_uuid(), :'tid', 'RENEWAL_WINDOW_APPROACHING', 'HIGH',
   'contract', :'c_bbg',
   'Bloomberg: 30-Day Renewal Window Opens 1 March',
   'BBG-2024-003 enters its final 30-day renewal window on 2026-03-01. Negotiation must conclude before contract expiry on 2026-03-31. Approval request is IN_PROGRESS — Finance review outstanding.',
   :'u_john', 'UNREAD', 'IN_APP', 'IMMEDIATE',
   FALSE, NULL, NULL,
   '2026-02-22 07:00:00+00', :'u_admin', :'u_admin'),

  -- 4. Kpler operating month-to-month
  (gen_random_uuid(), :'tid', 'CONTRACT_STATUS_CHANGE', 'MEDIUM',
   'contract', :'c_kpler',
   'Kpler Contract EXPIRED — Month-to-Month Holdover',
   'KPLER-2024-001 expired 2025-06-30. Operating on M2M terms at $10,500/month ($126K/yr vs agreed $108K). New contract execution delayed — please follow up with Kpler account team to formalise.',
   :'u_john', 'ACKNOWLEDGED', 'IN_APP', 'DAILY',
   FALSE, NULL, NULL,
   '2025-07-01 07:00:00+00', :'u_admin', :'u_admin'),

  -- 5. S&P contract expired
  (gen_random_uuid(), :'tid', 'CONTRACT_STATUS_CHANGE', 'MEDIUM',
   'contract', :'c_sp',
   'S&P Contract EXPIRED — New Contract Pending',
   'SP-2025-001 expired 2025-12-31. Renewal approved at $170K (S&P MI only). New contract document sent to S&P legal 2026-01-05 — awaiting countersigned copy.',
   :'u_john', 'ACKNOWLEDGED', 'IN_APP', 'DAILY',
   FALSE, NULL, NULL,
   '2026-01-01 07:00:00+00', :'u_admin', :'u_admin'),

  -- 6. High overlap: S&P MI vs Bloomberg Terminal
  (gen_random_uuid(), :'tid', 'OVERLAP_DETECTED', 'MEDIUM',
   'subscription', :'s_spmi',
   'Significant Overlap: S&P MI Platform vs Bloomberg Terminal (44%)',
   'Overlap analysis detected 44.3% composite overlap between S&P Global Market Intelligence Platform ($90K) and Bloomberg Terminal ($300K). Shared coverage: commodities (66.7%) and data types (57.1%). Estimated redundancy cost: $80–120K/yr. Review Scenario: Bloomberg Seat Reduction.',
   :'u_john', 'READ', 'IN_APP', 'WEEKLY',
   FALSE, NULL, NULL,
   '2026-01-15 08:00:00+00', :'u_admin', :'u_admin'),

  -- 7. Overlap: Platts Oil vs Argus Crude
  (gen_random_uuid(), :'tid', 'OVERLAP_DETECTED', 'LOW',
   'subscription', :'s_platts',
   'Overlap Detected: Platts Oil vs Argus Crude (41%)',
   'Platts Oil Benchmarks and Argus Crude share 40.5% composite coverage (commodity 40%, geo 33%, datatype 50%). Combined cost: $150K. Potential to consolidate to Argus only, saving up to $55K/yr. See Scenario: S&P Consolidation.',
   :'u_maria', 'READ', 'IN_APP', 'WEEKLY',
   FALSE, NULL, NULL,
   '2026-01-15 08:00:00+00', :'u_admin', :'u_admin'),

  -- 8. Kpler seat utilization
  (gen_random_uuid(), :'tid', 'USAGE_DECLINE', 'LOW',
   'subscription', :'s_kpler',
   'Kpler Commodities: 3 of 4 Seats Used (75%)',
   'Kpler Commodities subscription has 4 licensed seats but only 3 active users over the past 6 months. 4th seat unused since contract start. Consider reducing to 3 seats at renewal — potential saving: $27K/yr.',
   :'u_john', 'ACKNOWLEDGED', 'IN_APP', 'WEEKLY',
   FALSE, NULL, NULL,
   '2025-10-01 08:00:00+00', :'u_admin', :'u_admin'),

  -- 9. Bloomberg seat reduction scenario approved
  (gen_random_uuid(), :'tid', 'SCENARIO_COMPLETED', 'MEDIUM',
   'subscription', :'s_bbgterm',
   'Scenario Approved: Bloomberg Seat Reduction (Save $100K)',
   'The Bloomberg Terminal Seat Reduction scenario (12→8 seats, saving $100K/yr) has been approved by Procurement and Admin. Incorporate into current Bloomberg renewal negotiation — propose reduced seat count at lower total cost.',
   :'u_john', 'READ', 'IN_APP', 'DAILY',
   FALSE, NULL, NULL,
   '2026-01-26 09:00:00+00', :'u_admin', :'u_admin'),

  -- 10. Bloomberg Data License near-capacity
  (gen_random_uuid(), :'tid', 'USAGE_DECLINE', 'HIGH',
   'subscription', :'s_bbgdata',
   'Bloomberg Data License at 97.8% Capacity in December',
   'API call volume reached 58,700 of 60,000 licensed calls in Dec 2025 (97.8%). If Q1 2026 volumes remain elevated, consider upgrading the Bloomberg Data License tier. Contact Bloomberg AM to discuss pricing for the next tier.',
   :'u_david', 'UNREAD', 'IN_APP', 'IMMEDIATE',
   FALSE, NULL, NULL,
   '2026-02-01 08:00:00+00', :'u_admin', :'u_admin');

-- ============================================================
-- SECTION 7: APPROVAL CHAINS
-- ============================================================
INSERT INTO approval_chains
  (chain_id, tenant_id, chain_name, entity_type, value_threshold_min, value_threshold_max,
   is_active, steps, threshold_currency, created_at, updated_at, created_by, updated_by)
VALUES
  (:'chain_renewal', :'tid',
   'Standard High-Value Contract Renewal (>$100K)',
   'CONTRACT', 100000, NULL, TRUE,
   '[
     {"step_order": 1, "approver_id": "0e23db04-d044-4381-8023-3d54913d3fb1", "approver_name": "John Smith",  "role": "PROCUREMENT_MANAGER", "description": "Procurement review — validate commercial terms and vendor relationship"},
     {"step_order": 2, "approver_id": "62d48817-5b05-4592-828f-6247a9bb5504", "approver_name": "David Kim",   "role": "FINANCE_REVIEWER",     "description": "Finance approval — validate budget availability and ROI"}
   ]'::jsonb,
   'USD', NOW(), NOW(), :'u_admin', :'u_admin'),

  (:'chain_scenario', :'tid',
   'Optimisation Scenario Approval',
   'SCENARIO', 0, NULL, TRUE,
   '[
     {"step_order": 1, "approver_id": "0e23db04-d044-4381-8023-3d54913d3fb1", "approver_name": "John Smith",  "role": "PROCUREMENT_MANAGER", "description": "Technical & vendor review — confirm coverage gaps acceptable and transition plan feasible"},
     {"step_order": 2, "approver_id": "7933c609-5a69-4be5-a31e-2e211c14366b", "approver_name": "Sarah Chen",  "role": "TENANT_ADMIN",        "description": "Final authorisation — sign-off on implementation plan"}
   ]'::jsonb,
   'USD', NOW(), NOW(), :'u_admin', :'u_admin');

-- ============================================================
-- SECTION 8 & 9: APPROVAL REQUESTS + DECISIONS
-- ============================================================

-- Request A: Bloomberg BBG-2024-003 Renewal — IN_PROGRESS (step 1 done, step 2 pending)
INSERT INTO approval_requests
  (request_id, tenant_id, chain_id, entity_type, entity_id, requested_by,
   current_step, overall_status, submitted_at, completed_at, notes,
   created_at, updated_at, created_by, updated_by)
VALUES (:'req_bbg_renew', :'tid', :'chain_renewal', 'CONTRACT', :'c_bbg', :'u_john',
   2, 'IN_PROGRESS', '2026-01-16 09:00:00+00', NULL,
   'Bloomberg BBG-2024-003 renewal negotiation at $280K (seat reduction 12→8). Requires Finance sign-off before final offer to Bloomberg.',
   NOW(), NOW(), :'u_john', :'u_admin');

INSERT INTO approval_decisions
  (decision_id, tenant_id, request_id, step_order, approver_id, decision,
   conditions, comments, decided_at, created_at, updated_at, created_by, updated_by)
VALUES (gen_random_uuid(), :'tid', :'req_bbg_renew', 1, :'u_john', 'APPROVED_WITH_CONDITIONS',
   'Renewal must incorporate seat reduction to 8 terminals. Final agreed price must not exceed $290K.',
   'Commercial terms acceptable. Bloomberg seat reduction scenario approved — must be built into final contract. Do not agree to CPI escalation clause without cap.',
   '2026-01-20 16:00:00+00', NOW(), NOW(), :'u_john', :'u_admin');

-- Request B: Bloomberg Seat Reduction Scenario — APPROVED
INSERT INTO approval_requests
  (request_id, tenant_id, chain_id, entity_type, entity_id, requested_by,
   current_step, overall_status, submitted_at, completed_at, notes,
   created_at, updated_at, created_by, updated_by)
VALUES (:'req_bbg_scen', :'tid', :'chain_scenario', 'SCENARIO', :'scen_bbg', :'u_john',
   2, 'APPROVED', '2026-01-15 10:00:00+00', '2026-01-25 15:00:00+00',
   'Bloomberg Terminal seat reduction from 12 to 8 — estimated saving $100K/yr. Usage data confirms 2 seats inactive >3 months.',
   NOW(), NOW(), :'u_john', :'u_admin');

INSERT INTO approval_decisions
  (decision_id, tenant_id, request_id, step_order, approver_id, decision,
   conditions, comments, decided_at, created_at, updated_at, created_by, updated_by)
VALUES
  (gen_random_uuid(), :'tid', :'req_bbg_scen', 1, :'u_john', 'APPROVED',
   NULL,
   'Usage data confirms 4 users with <10% monthly activity. Safe to reduce to 8 seats. Identify which 4 seats to relinquish before negotiation.',
   '2026-01-20 11:00:00+00', NOW(), NOW(), :'u_john', :'u_admin'),

  (gen_random_uuid(), :'tid', :'req_bbg_scen', 2, :'u_admin', 'APPROVED',
   NULL,
   'Approved. Savings of $100K/yr confirmed. Incorporate into Bloomberg negotiation mandate. Ensure no trading workflow disruption — confirm with James Carter before execution.',
   '2026-01-25 15:00:00+00', NOW(), NOW(), :'u_admin', :'u_admin');

-- Request C: S&P SP-2025-001 Renewal — APPROVED (completed Dec 2025)
INSERT INTO approval_requests
  (request_id, tenant_id, chain_id, entity_type, entity_id, requested_by,
   current_step, overall_status, submitted_at, completed_at, notes,
   created_at, updated_at, created_by, updated_by)
VALUES (:'req_sp_renew', :'tid', :'chain_renewal', 'CONTRACT', :'c_sp', :'u_john',
   2, 'APPROVED', '2025-11-28 09:00:00+00', '2025-12-10 17:00:00+00',
   'S&P SP-2025-001 renewal at $170K (S&P MI only, Platts not renewed). Achieves 8% reduction vs prior year $185K.',
   NOW(), NOW(), :'u_john', :'u_admin');

INSERT INTO approval_decisions
  (decision_id, tenant_id, request_id, step_order, approver_id, decision,
   conditions, comments, decided_at, created_at, updated_at, created_by, updated_by)
VALUES
  (gen_random_uuid(), :'tid', :'req_sp_renew', 1, :'u_john', 'APPROVED',
   NULL,
   'Recommended: renew S&P MI platform only. Platts Oil coverage can be sourced from Argus Crude (existing subscription) for crude benchmarks. Confirm with trading desk that Platts discontinuation acceptable.',
   '2025-12-01 14:00:00+00', NOW(), NOW(), :'u_john', :'u_admin'),

  (gen_random_uuid(), :'tid', :'req_sp_renew', 2, :'u_david', 'APPROVED',
   NULL,
   'Budget approved. $170K within FY2026 MI allocation. Good outcome — $15K saving vs Platts-only and $15K from renegotiation. Proceed with new contract.',
   '2025-12-10 17:00:00+00', NOW(), NOW(), :'u_david', :'u_admin');

-- ============================================================
-- SECTION 10: ATTESTATION CAMPAIGNS
-- ============================================================
INSERT INTO attestation_campaigns
  (campaign_id, tenant_id, campaign_name, campaign_type,
   target_subscriptions, target_business_units, due_date,
   status, response_count, total_recipients, notes,
   created_at, updated_at, created_by, updated_by)
VALUES
  -- Campaign 1: Argus pre-renewal (CLOSED - complete)
  (:'camp_argus', :'tid',
   'Argus Crude — Pre-Renewal Attestation Dec 2025', 'PRE_RENEWAL',
   ARRAY[:'s_argus'::uuid], ARRAY[:'bu_eprc'::uuid, :'bu_etd'::uuid],
   '2025-12-15',
   'CLOSED', 4, 4,
   'Pre-renewal attestation for Argus Crude subscription (ARG-2025-002, expires 2026-02-28). All 4 registered users responded — unanimous RENEW. Auto-renewal confirmed.',
   '2025-11-25 09:00:00+00', NOW(), :'u_john', :'u_admin'),

  -- Campaign 2: Bloomberg pre-renewal (ACTIVE - partially responded)
  (:'camp_bbg', :'tid',
   'Bloomberg Terminal — Pre-Renewal Attestation Q1 2026', 'PRE_RENEWAL',
   ARRAY[:'s_bbgterm'::uuid], ARRAY[:'bu_etd'::uuid, :'bu_mi'::uuid, :'bu_risk'::uuid],
   '2026-02-28',
   'ACTIVE', 4, 10,
   'Pre-renewal attestation for Bloomberg Terminal (BBG-2024-003, expires 2026-03-31). 10 users surveyed; 4 responses received so far. Mixed signals on criticality — some users recommend seat reduction. Close: 2026-02-28.',
   '2026-01-10 09:00:00+00', NOW(), :'u_john', :'u_admin'),

  -- Campaign 3: Quarterly Q3 2025 review (CLOSED)
  (:'camp_q3', :'tid',
   'Quarterly Subscription Review — Q3 2025', 'QUARTERLY_REVIEW',
   ARRAY[:'s_bbgterm'::uuid, :'s_bbgdata'::uuid, :'s_argus'::uuid,
         :'s_kpler'::uuid, :'s_platts'::uuid, :'s_spmi'::uuid],
   ARRAY[:'bu_etd'::uuid, :'bu_eprc'::uuid, :'bu_mi'::uuid, :'bu_risk'::uuid],
   '2025-09-30',
   'CLOSED', 8, 12,
   'Q3 2025 all-subscriptions review. 8 of 12 targeted users responded. Key findings: Kpler seat 4 unused; Platts/Argus overlap flagged; Bloomberg Data License approaching capacity.',
   '2025-09-01 09:00:00+00', NOW(), :'u_john', :'u_admin');

-- ============================================================
-- SECTION 11: ATTESTATION RESPONSES
-- ============================================================
-- Campaign 1 (Argus, CLOSED): 4/4 responses — all RENEW, all critical
INSERT INTO attestation_responses
  (response_id, tenant_id, campaign_id, subscription_id, respondent_id,
   usage_frequency, criticality_assessment, comments, responded_at, renewal_recommendation,
   created_at, updated_at, created_by, updated_by)
VALUES
  (gen_random_uuid(), :'tid', :'camp_argus', :'s_argus', :'u_john',
   'DAILY', 'MISSION_CRITICAL',
   'Argus Crude is our primary benchmark source for physical crude procurement contracts. Cannot price deals without it. Renew at same or better rate.',
   '2025-12-01 10:00:00+00', 'RENEW', NOW(), NOW(), :'u_john', :'u_admin'),

  (gen_random_uuid(), :'tid', :'camp_argus', :'s_argus', :'u_maria',
   'DAILY', 'MISSION_CRITICAL',
   'Used daily for procurement benchmarking. Essential for fair value pricing in crude supply contracts. Strongly recommend renewal.',
   '2025-12-02 14:00:00+00', 'RENEW', NOW(), NOW(), :'u_maria', :'u_admin'),

  (gen_random_uuid(), :'tid', :'camp_argus', :'s_argus', :'u_robert',
   'WEEKLY', 'IMPORTANT',
   'I access Argus Crude weekly for reporting purposes. Would recommend renewing — the data quality is excellent.',
   '2025-12-05 11:00:00+00', 'RENEW', NOW(), NOW(), :'u_robert', :'u_admin'),

  (gen_random_uuid(), :'tid', :'camp_argus', :'s_argus', :'u_david',
   'WEEKLY', 'IMPORTANT',
   'Finance uses Argus pricing for P&L calculations and hedge accounting. Renewal is necessary.',
   '2025-12-08 09:30:00+00', 'RENEW', NOW(), NOW(), :'u_david', :'u_admin');

-- Campaign 2 (Bloomberg, ACTIVE): 4/10 responses received so far
INSERT INTO attestation_responses
  (response_id, tenant_id, campaign_id, subscription_id, respondent_id,
   usage_frequency, criticality_assessment, comments, responded_at, renewal_recommendation,
   created_at, updated_at, created_by, updated_by)
VALUES
  (gen_random_uuid(), :'tid', :'camp_bbg', :'s_bbgterm', :'u_john',
   'DAILY', 'MISSION_CRITICAL',
   'Bloomberg Terminal is core to trading operations — real-time pricing, news, and order workflow. However, 2 seats in Risk are rarely used. Recommend renewing at 8 seats (not 12). Also note: S&P MI covers some of the same analytics — overlap review warranted.',
   '2026-01-18 10:00:00+00', 'RENEGOTIATE', NOW(), NOW(), :'u_john', :'u_admin'),

  (gen_random_uuid(), :'tid', :'camp_bbg', :'s_bbgterm', :'u_maria',
   'DAILY', 'MISSION_CRITICAL',
   'Essential for crude and energy market pricing. The Terminal is our primary trading tool. Renew — but push back on any price increase given 2 dormant seats.',
   '2026-01-20 14:00:00+00', 'RENEGOTIATE', NOW(), NOW(), :'u_maria', :'u_admin'),

  (gen_random_uuid(), :'tid', :'camp_bbg', :'s_bbgterm', :'u_david',
   'WEEKLY', 'IMPORTANT',
   'Finance uses Bloomberg mainly for mark-to-market. Bloomberg Data License API feeds risk models. The Terminal is supplementary for Finance — but cutting it would require a Data License upgrade. Net cost neutral to cut terminal seat for Finance.',
   '2026-01-22 11:00:00+00', 'RENEGOTIATE', NOW(), NOW(), :'u_david', :'u_admin'),

  (gen_random_uuid(), :'tid', :'camp_bbg', :'s_bbgterm', :'u_emily',
   'MONTHLY', 'NICE_TO_HAVE',
   'Executive view: Bloomberg is high cost relative to usage by some teams. Recommend seat reduction. If Risk Management can use Data License API only, 2 seats can be released. Target renewal at $280K maximum.',
   '2026-01-25 09:00:00+00', 'RENEGOTIATE', NOW(), NOW(), :'u_emily', :'u_admin');

-- Campaign 3 (Q3 2025 Quarterly): 8 sample responses
INSERT INTO attestation_responses
  (response_id, tenant_id, campaign_id, subscription_id, respondent_id,
   usage_frequency, criticality_assessment, comments, responded_at, renewal_recommendation,
   created_at, updated_at, created_by, updated_by)
VALUES
  (gen_random_uuid(), :'tid', :'camp_q3', :'s_bbgterm', :'u_john',  'DAILY',  'MISSION_CRITICAL', 'Essential. No change.',                                          '2025-09-15 10:00:00+00', 'RENEW',       NOW(), NOW(), :'u_john',  :'u_admin'),
  (gen_random_uuid(), :'tid', :'camp_q3', :'s_bbgdata', :'u_david', 'DAILY',  'MISSION_CRITICAL', 'API feed critical for risk models. Approaching capacity.',       '2025-09-16 11:00:00+00', 'RENEW',       NOW(), NOW(), :'u_david', :'u_admin'),
  (gen_random_uuid(), :'tid', :'camp_q3', :'s_kpler',   :'u_john',  'DAILY',  'IMPORTANT',        'Seat 4 unused for 6 months. Negotiate to 3 seats at renewal.',   '2025-09-15 10:30:00+00', 'RENEGOTIATE', NOW(), NOW(), :'u_john',  :'u_admin'),
  (gen_random_uuid(), :'tid', :'camp_q3', :'s_argus',   :'u_maria', 'DAILY',  'MISSION_CRITICAL', 'Critical for physical procurement pricing. Renew.',              '2025-09-17 09:00:00+00', 'RENEW',       NOW(), NOW(), :'u_maria', :'u_admin'),
  (gen_random_uuid(), :'tid', :'camp_q3', :'s_platts',  :'u_john',  'DAILY',  'IMPORTANT',        'Good product but overlaps with Argus significantly for crude.',  '2025-09-15 11:00:00+00', 'RENEGOTIATE', NOW(), NOW(), :'u_john',  :'u_admin'),
  (gen_random_uuid(), :'tid', :'camp_q3', :'s_spmi',    :'u_robert','WEEKLY', 'IMPORTANT',        'Useful for market reports. Some overlap with Bloomberg.',        '2025-09-20 14:00:00+00', 'RENEW',       NOW(), NOW(), :'u_robert', :'u_admin'),
  (gen_random_uuid(), :'tid', :'camp_q3', :'s_platts',  :'u_david', 'WEEKLY', 'IMPORTANT',        'Finance uses for external price validation. Good quality.',      '2025-09-18 10:00:00+00', 'RENEW',       NOW(), NOW(), :'u_david', :'u_admin'),
  (gen_random_uuid(), :'tid', :'camp_q3', :'s_spmi',    :'u_emily', 'MONTHLY','NICE_TO_HAVE',     'Used occasionally for executive briefings. Lower priority.',     '2025-09-25 15:00:00+00', 'UNSURE',      NOW(), NOW(), :'u_emily', :'u_admin');

-- ============================================================
-- SECTION 16: OPTIMISATION SCENARIOS
-- ============================================================
INSERT INTO optimisation_scenarios
  (scenario_id, tenant_id, scenario_name, scenario_description, scenario_status,
   scenario_type, created_by, current_annual_cost, projected_annual_cost,
   estimated_annual_savings, savings_confidence, implementation_risk,
   implementation_notes, currency_code, created_at, updated_at, updated_by)
VALUES
  -- Scenario 1: Bloomberg seat reduction (UNDER_REVIEW — approved, in negotiation)
  (:'scen_bbg', :'tid',
   'Bloomberg Terminal: Reduce Seats 12 → 8',
   'Reduce Bloomberg Terminal licences from 12 to 8 seats based on 6-month usage analysis showing 4 seats with <10% monthly activity (Risk team, 1 junior trader). Annual saving: $100K. Incorporate into BBG-2024-003 renewal negotiation.',
   'APPROVED',
   'SEAT_REDUCTION', :'u_john',
   300000, 200000, 100000,
   'ESTIMATED', 'MEDIUM',
   'Identify 4 lowest-activity seats (confirmed: Chris Davis, Emma Wilson, Rachel Chen + 1 TBD). Risk team to rely on Bloomberg Data License API. Confirm with trading desk lead (James Carter) before finalising. Target: execute in Bloomberg renewal contract March 2026.',
   'USD',
   '2026-01-15 09:00:00+00', NOW(), :'u_admin'),

  -- Scenario 2: S&P consolidation (DRAFT)
  (:'scen_sp', :'tid',
   'S&P Vendor Consolidation: Drop Platts, Expand Argus',
   'Cancel renewal of Platts Oil Benchmarks ($95K/yr) and instead expand Argus Crude scope to cover crude benchmark gaps ($75K/yr). Net annual saving: $20K. Reduces vendor count from 3 price-data vendors to 2. Addresses Platts-Argus overlap (40.5% composite score).',
   'DRAFT',
   'PRODUCT_SUBSTITUTION', :'u_john',
   185000, 165000, 20000,
   'INDICATIVE', 'MEDIUM',
   'Prerequisite: Validate that Argus Crude covers all crude grades currently sourced from Platts (Brent, WTI, Fuel Oil differentials). James Carter and Maria Garcia to confirm. Draft new Argus scope request for H1 2026.',
   'USD',
   '2026-01-20 10:00:00+00', NOW(), :'u_john'),

  -- Scenario 3: Kpler-Argus migration (ARCHIVED — abandoned after renegotiation)
  (:'scen_kpler', :'tid',
   'Kpler → Argus Data Migration (ABANDONED)',
   'Cancel Kpler Commodities and migrate cargo-tracking needs to an enhanced Argus Crude subscription combined with Kpler free-tier vessel alerts. Estimated saving: $80K/yr. ABANDONED after Kpler renegotiation achieved 10% discount — migration risk outweighed incremental savings.',
   'ARCHIVED',
   'VENDOR_CONSOLIDATION', :'u_john',
   175000, 95000, 80000,
   'INDICATIVE', 'HIGH',
   'Archived 2025-10-15. Decision: Kpler renegotiation at $108K achieved sufficient savings. Cargo tracking data migration to Argus would disrupt trading workflows (est. 45 days switchover). Argus does not yet have real-time vessel-position capability. Revisit in 2027 if Argus expands capabilities.',
   'USD',
   '2025-05-01 09:00:00+00', NOW(), :'u_john');

-- ============================================================
-- SECTION 17: SCENARIO ACTIONS
-- ============================================================
INSERT INTO scenario_actions
  (action_id, tenant_id, scenario_id, action_type, subscription_id,
   current_cost, proposed_cost, savings_amount,
   current_seats, proposed_seats,
   affected_users_count, affected_business_unit_id,
   action_notes, action_status,
   implemented_date, implemented_by, actual_savings, variance_notes,
   currency_code, created_at, updated_at, created_by, updated_by)
VALUES
  -- Scenario 1 action: reduce Bloomberg Terminal seats
  (:'act_bbg1', :'tid', :'scen_bbg', 'REDUCE_SEATS', :'s_bbgterm',
   300000, 200000, 100000,
   12, 8,
   4, :'bu_etd',
   'Remove 4 lowest-activity seats: (1) Chris Davis - Risk, (2) Emma Wilson - Risk, (3) Rachel Chen - junior trader, (4) TBD (confirm with James Carter). Risk team retains Bloomberg via Data License API feed. Effective at contract renewal Mar 2026.',
   'IN_PROGRESS',
   NULL, NULL, NULL, NULL,
   'USD', NOW(), NOW(), :'u_john', :'u_admin'),

  -- Scenario 2 action A: cancel Platts renewal
  (:'act_sp1', :'tid', :'scen_sp', 'CANCEL_SUBSCRIPTION', :'s_platts',
   95000, 0, 95000,
   NULL, NULL,
   8, :'bu_etd',
   'Do not renew Platts Oil Benchmarks. Access expired Dec 31 2025. Confirm crude benchmark coverage is adequate from Argus Crude before executing.',
   'PENDING',
   NULL, NULL, NULL, NULL,
   'USD', NOW(), NOW(), :'u_john', :'u_admin'),

  -- Scenario 2 action B: upgrade Argus scope (cost increase)
  (:'act_sp2', :'tid', :'scen_sp', 'RENEGOTIATE_PRICE', :'s_argus',
   55000, 75000, -20000,
   NULL, NULL,
   4, :'bu_eprc',
   'Negotiate expanded Argus Crude scope to add: additional crude grades (WTI Midland, Dubai, Urals) and fuel oil differentials currently sourced from Platts. Net cost impact: +$20K but offset by Platts cancellation ($95K saving). Initiate conversation with Argus account team.',
   'PENDING',
   NULL, NULL, NULL, NULL,
   'USD', NOW(), NOW(), :'u_john', :'u_admin'),

  -- Scenario 3 action: cancel Kpler (DEFERRED — scenario archived)
  (:'act_kp1', :'tid', :'scen_kpler', 'CANCEL_SUBSCRIPTION', :'s_kpler',
   120000, 0, 120000,
   4, 0,
   3, :'bu_etd',
   'Action deferred — scenario archived Oct 2025 after Kpler renegotiation at $108K/yr. Migration risk to Argus too high. Revisit 2027.',
   'DEFERRED',
   NULL, NULL, NULL, NULL,
   'USD', NOW(), NOW(), :'u_john', :'u_admin');

-- ============================================================
-- SECTION 18: DATA INGESTION BATCHES
-- ============================================================
INSERT INTO data_ingestion_batches
  (batch_id, tenant_id, uploaded_by, template_type, file_name,
   total_rows, successful_rows, failed_rows, status,
   ingestion_mode, started_at, completed_at, created_at, created_by, updated_by)
VALUES
  (gen_random_uuid(), :'tid', :'u_john', 'USAGE_DATA',
   'bloomberg_terminal_usage_jan2026.xlsx',
   30, 30, 0, 'FULLY_LOADED', 'APPEND',
   '2026-02-01 09:00:00+00', '2026-02-01 09:04:22+00',
   NOW(), :'u_john', :'u_admin'),

  (gen_random_uuid(), :'tid', :'u_john', 'USAGE_DATA',
   'kpler_usage_jan2026.xlsx',
   12, 12, 0, 'FULLY_LOADED', 'APPEND',
   '2026-02-01 09:10:00+00', '2026-02-01 09:11:55+00',
   NOW(), :'u_john', :'u_admin'),

  (gen_random_uuid(), :'tid', :'u_john', 'USAGE_DATA',
   'sp_mi_usage_jan2026.xlsx',
   10, 10, 0, 'FULLY_LOADED', 'APPEND',
   '2026-02-01 09:15:00+00', '2026-02-01 09:16:40+00',
   NOW(), :'u_john', :'u_admin'),

  (gen_random_uuid(), :'tid', :'u_maria', 'SUBSCRIPTIONS',
   'subscriptions_full_load_feb2026.xlsx',
   6, 6, 0, 'FULLY_LOADED', 'FULL_REPLACE',
   '2026-02-05 10:00:00+00', '2026-02-05 10:03:15+00',
   NOW(), :'u_maria', :'u_admin'),

  (gen_random_uuid(), :'tid', :'u_david', 'COST_UPDATE',
   'bloomberg_cost_escalation_jan2026.xlsx',
   3, 3, 0, 'FULLY_LOADED', 'INCREMENTAL_UPDATE',
   '2026-02-10 14:00:00+00', '2026-02-10 14:01:58+00',
   NOW(), :'u_david', :'u_admin'),

  (gen_random_uuid(), :'tid', :'u_maria', 'VENDOR_NOTES',
   'vendor_relationship_notes_q4_2025.xlsx',
   6, 4, 2, 'PARTIALLY_LOADED', 'APPEND',
   '2026-01-08 11:00:00+00', '2026-01-08 11:02:30+00',
   NOW(), :'u_maria', :'u_admin');

-- ============================================================
-- SECTION 12: NEGOTIATION EVENTS
-- ============================================================
-- Kpler 2025 renegotiation (3 events, completed Oct 2025)
INSERT INTO negotiation_events
  (event_id, tenant_id, contract_id, event_type, event_date, conducted_by,
   vendor_initial_ask, our_target, agreed_amount, discount_achieved_pct,
   leverage_used, outcome_assessment, notes, lessons_learned,
   linked_scenario_id, currency_code, created_at, updated_at, created_by, updated_by)
VALUES
  (:'neg_k_rfi', :'tid', :'c_kpler', 'RFI_ISSUED', '2025-08-05', :'u_john',
   120000, 90000, NULL, NULL,
   ARRAY['USAGE_DATA_PRESENTED','ALTERNATIVE_VENDOR_SCOPED'],
   'ACCEPTABLE',
   'Formal RFI issued to Kpler requesting pricing for 4-seat renewal. Simultaneously issued RFI to Vortexa and Kayrros as alternatives. Shared usage data showing 3 of 4 seats active — leveraged to signal over-licensing.',
   NULL, :'scen_kpler', 'USD', NOW(), NOW(), :'u_john', :'u_admin'),

  (:'neg_k_cnt', :'tid', :'c_kpler', 'COUNTER_OFFER', '2025-09-12', :'u_john',
   115000, 90000, NULL, NULL,
   ARRAY['COMPETITIVE_BID_RECEIVED','MULTI_YEAR_OFFER_DECLINED'],
   'ACCEPTABLE',
   'Kpler counter-proposed $115K (4% reduction). GETC counter at $100K (17% reduction) citing Vortexa quote at $95K for equivalent. Kpler pushing multi-year deal — GETC declined pending cargo tracking feature comparison.',
   NULL, :'scen_kpler', 'USD', NOW(), NOW(), :'u_john', :'u_admin'),

  (:'neg_k_fin', :'tid', :'c_kpler', 'FINAL_AGREEMENT', '2025-10-10', :'u_john',
   120000, 90000, 108000, 10.0,
   ARRAY['COMPETITIVE_BID_RECEIVED','USAGE_DATA_PRESENTED'],
   'GOOD',
   'Final agreement reached at $108,000/yr (10% discount vs original list). Kpler agreed to annual pricing with 30-day termination clause replacing auto-renewal. New contract at $108K — pending signature.',
   'Kpler is more flexible on pricing than expected when presented with real usage data and credible alternative (Vortexa). Always run competitive process even if intent is to stay.',
   :'scen_kpler', 'USD', NOW(), NOW(), :'u_john', :'u_admin');

-- Bloomberg 2026 renewal (2 events, ongoing)
INSERT INTO negotiation_events
  (event_id, tenant_id, contract_id, event_type, event_date, conducted_by,
   vendor_initial_ask, our_target, agreed_amount, discount_achieved_pct,
   leverage_used, outcome_assessment, notes, lessons_learned,
   linked_scenario_id, currency_code, created_at, updated_at, created_by, updated_by)
VALUES
  (:'neg_b_init', :'tid', :'c_bbg', 'INITIAL_OFFER', '2026-01-15', :'u_john',
   340200, 280000, NULL, NULL,
   ARRAY['SEAT_REDUCTION_MODELED','USAGE_DATA_PRESENTED'],
   'POOR',
   'Bloomberg account team presented renewal proposal: $340,200 (5% increase on $324K). Cited CPI and APAC support enhancements as justification. GETC position: 12-seat renewal at same rate is not acceptable given 2 dormant seats. Scenario analysis presented: 8-seat deal at $200K for Terminal.',
   NULL, :'scen_bbg', 'USD', NOW(), NOW(), :'u_john', :'u_admin'),

  (:'neg_b_cnt', :'tid', :'c_bbg', 'COUNTER_OFFER', '2026-02-10', :'u_john',
   340200, 280000, NULL, NULL,
   ARRAY['SEAT_REDUCTION_MODELED','ALTERNATIVE_PRESENTED','OVERLAP_DATA_SHARED'],
   'ACCEPTABLE',
   'GETC counter-proposal: 8-terminal deal at $220K (reflecting removal of 4 least-active seats) + existing Data License. Bloomberg AM escalated to Regional Director. Bloomberg reviewing internal discount authorisation. Shared S&P MI overlap analysis to signal potential substitution.',
   NULL, :'scen_bbg', 'USD', NOW(), NOW(), :'u_john', :'u_admin');

-- ============================================================
-- SECTION 13: NEGOTIATION OUTCOMES
-- ============================================================
-- Kpler 2025 outcome (completed)
INSERT INTO negotiation_outcomes
  (outcome_id, tenant_id, contract_id, vendor_id, negotiation_year,
   starting_position, target_position, final_outcome,
   discount_from_ask_pct, discount_from_list_pct,
   tactics_used, vendor_concessions, duration_days,
   batna_strength_at_start, outcome_rating, conducted_by, playbook_id,
   lessons_learned, currency_code, created_at, updated_at, created_by, updated_by)
VALUES
  (:'neg_k_out', :'tid', :'c_kpler', :'v_kpler', 2025,
   120000, 90000, 108000,
   10.0, 10.0,
   ARRAY['COMPETITIVE_BID','USAGE_DATA_TRANSPARENCY','ALTERNATIVE_PRESENTED','CONTRACT_TERM_FLEXIBILITY'],
   'Kpler agreed to: (1) 10% price reduction to $108K, (2) Replace auto-renewal with 30-day notice provision, (3) Quarterly usage reports at no extra charge.',
   66,
   'MODERATE', 'GOOD', :'u_john', :'pb_comp',
   'Presenting verified usage data (3/4 seats active) was the most effective lever. Kpler feared losing the account to Vortexa. Multi-year commitment ask declined — good call given M&A uncertainty in cargo tracking space.',
   'USD', NOW(), NOW(), :'u_john', :'u_admin');

-- ============================================================
-- SECTION 14: BENCHMARK CONTRIBUTIONS
-- ============================================================
-- Update profile to is_contributor = true, set metadata
UPDATE tenant_benchmark_profiles
   SET is_contributor = TRUE,
       industry_sector = 'Energy',
       company_size_band = 'LARGE',
       primary_region = 'APAC',
       contributed_subscriptions = ARRAY[:'s_bbgterm'::uuid, :'s_kpler'::uuid],
       last_contribution_at = '2026-02-01 00:00:00+00',
       contribution_consent_at = '2025-06-01 00:00:00+00',
       updated_at = NOW()
 WHERE tenant_id = :'tid';

INSERT INTO benchmark_contributions
  (contribution_id, tenant_id, product_id,
   annual_cost_normalised, per_seat_cost, seat_count,
   industry_sector, company_size_band, region,
   per_commodity_cost, per_geography_cost,
   contributed_at, is_active, is_opted_in,
   contract_duration_months, has_multi_year_discount,
   escalation_rate, discount_from_list,
   created_at, updated_at, created_by, updated_by)
VALUES
  -- Bloomberg Terminal contribution
  (gen_random_uuid(), :'tid', :'p_bbgterm',
   300000, 25000, 12,
   'Energy', 'LARGE', 'APAC',
   NULL, NULL,
   '2026-02-01 00:00:00+00', TRUE, TRUE,
   24, TRUE, 3.0, 5.0,
   NOW(), NOW(), :'u_admin', :'u_admin'),

  -- Kpler Commodities contribution (pre-renegotiation rate)
  (gen_random_uuid(), :'tid', :'p_kpler',
   108000, 27000, 4,
   'Energy', 'LARGE', 'APAC',
   NULL, NULL,
   '2026-02-01 00:00:00+00', TRUE, TRUE,
   12, FALSE, 0.0, 10.0,
   NOW(), NOW(), :'u_admin', :'u_admin');

-- ============================================================
-- SECTION 15: BENCHMARK AGGREGATES
-- ============================================================
INSERT INTO benchmark_aggregates
  (aggregate_id, product_id, time_period, contributor_count,
   median_per_seat_cost, p25_per_seat_cost, p75_per_seat_cost,
   median_annual_cost, avg_discount_from_list, avg_escalation_rate,
   median_per_commodity_cost, median_per_geography_cost,
   common_contract_terms, computed_at, created_at, updated_at, created_by, updated_by)
VALUES
  -- Bloomberg Terminal market benchmark
  (gen_random_uuid(), :'p_bbgterm', '2025-H2', 47,
   28500, 22000, 36000,
   285000, 8.2, 3.1,
   NULL, NULL,
   '{"typical_term_months": 12, "auto_renewal_rate_pct": 78, "notice_period_days_median": 90, "common_escalation_cap_pct": 5}'::jsonb,
   '2025-12-31 00:00:00+00', NOW(), NOW(), :'u_admin', :'u_admin'),

  -- Kpler Commodities market benchmark
  (gen_random_uuid(), :'p_kpler', '2025-H2', 23,
   31000, 24000, 40000,
   124000, 6.5, 2.0,
   NULL, NULL,
   '{"typical_term_months": 12, "auto_renewal_rate_pct": 65, "notice_period_days_median": 60, "common_escalation_cap_pct": 3}'::jsonb,
   '2025-12-31 00:00:00+00', NOW(), NOW(), :'u_admin', :'u_admin'),

  -- Platts Oil Benchmarks market benchmark
  (gen_random_uuid(), :'p_platts', '2025-H2', 31,
   NULL, NULL, NULL,
   95000, 4.0, 3.5,
   12500, 8000,
   '{"typical_term_months": 12, "auto_renewal_rate_pct": 82, "notice_period_days_median": 90}'::jsonb,
   '2025-12-31 00:00:00+00', NOW(), NOW(), :'u_admin', :'u_admin'),

  -- Argus Crude market benchmark
  (gen_random_uuid(), :'p_argus', '2025-H2', 28,
   NULL, NULL, NULL,
   55000, 5.5, 2.5,
   8000, 5500,
   '{"typical_term_months": 12, "auto_renewal_rate_pct": 88, "notice_period_days_median": 60}'::jsonb,
   '2025-12-31 00:00:00+00', NOW(), NOW(), :'u_admin', :'u_admin'),

  -- S&P MI Platform market benchmark
  (gen_random_uuid(), :'p_spmi', '2025-H2', 19,
   38000, 30000, 48000,
   95000, 7.0, 3.0,
   NULL, NULL,
   '{"typical_term_months": 12, "auto_renewal_rate_pct": 70, "notice_period_days_median": 90}'::jsonb,
   '2025-12-31 00:00:00+00', NOW(), NOW(), :'u_admin', :'u_admin');

-- ============================================================
-- SECTION 19: OVERLAP CLUSTERS
-- ============================================================
INSERT INTO overlap_clusters
  (cluster_id, tenant_id, cluster_name,
   cluster_commodity_ids, subscription_ids,
   unique_coverage_by_subscription,
   full_redundancy_pct, partial_redundancy_pct,
   total_combined_cost, minimum_cost_to_maintain_coverage,
   currency_code, computed_at, created_at, updated_at, created_by, updated_by)
VALUES
  -- Cluster 1: Bloomberg analytics vs S&P analytics overlap group
  (:'clus_bbg', :'tid',
   'Bloomberg–S&P Analytics Overlap Cluster',
   ARRAY['267c42b8-acc0-4cec-9fa1-2a1f93465b16'::uuid,  -- Brent
         '2b87d2e9-5e3e-48fe-886c-a516a10a3e05'::uuid,  -- WTI
         'df97249f-c682-417f-a008-fc8b591796e1'::uuid], -- Fuel Oil
   ARRAY[:'s_bbgterm'::uuid, :'s_platts'::uuid, :'s_spmi'::uuid],
   '{
     "Bloomberg Terminal":           {"unique": ["real_time_pricing","order_execution","news_terminal","charting"], "shared": ["oil_benchmarks","analytics"]},
     "Platts Oil Benchmarks":        {"unique": ["official_platts_assessments","physical_market_specialist"], "shared": ["oil_benchmarks","price_assessment"]},
     "S&P MI Platform":              {"unique": ["company_financials","m_and_a_intelligence","sector_research"], "shared": ["analytics","oil_coverage"]}
   }'::jsonb,
   14.0, 44.3,
   485000, 350000,
   'USD', '2026-01-15 00:00:00+00', NOW(), NOW(), :'u_admin', :'u_admin'),

  -- Cluster 2: Crude oil price benchmark redundancy
  (:'clus_crude', :'tid',
   'Crude Oil Price Benchmark Redundancy Cluster',
   ARRAY['267c42b8-acc0-4cec-9fa1-2a1f93465b16'::uuid,  -- Brent
         '2b87d2e9-5e3e-48fe-886c-a516a10a3e05'::uuid,  -- WTI
         'df97249f-c682-417f-a008-fc8b591796e1'::uuid,  -- Fuel Oil
         '3005a515-63bd-4d6b-a045-7544cecf9341'::uuid], -- Diesel
   ARRAY[:'s_platts'::uuid, :'s_argus'::uuid, :'s_kpler'::uuid],
   '{
     "Platts Oil Benchmarks": {"unique": ["official_platts_assessments","spot_price_records"], "shared": ["crude_benchmarks","fuel_oil"]},
     "Argus Crude":           {"unique": ["argus_assessments","physical_deal_reporting"], "shared": ["crude_benchmarks","crude_differentials"]},
     "Kpler Commodities":     {"unique": ["cargo_flow_tracking","vessel_positions","terminal_utilisation"], "shared": ["crude_volumes","trade_flows"]}
   }'::jsonb,
   25.0, 40.5,
   270000, 175000,
   'USD', '2026-01-15 00:00:00+00', NOW(), NOW(), :'u_admin', :'u_admin');

-- ============================================================
-- SECTION 20: OVERLAP COVERAGE DETAILS (top 2 overlaps)
-- ============================================================
-- Top overlap: S&P MI (product_a) vs Bloomberg Terminal (product_b) — score 44.29
-- overlap_id = 0656de87-d0ee-4548-bf2f-606a66eb18f2
INSERT INTO overlap_coverage_details
  (detail_id, overlap_id, dimension, item_id, item_name,
   depth_product_a, depth_product_b, depth_comparison,
   created_at, updated_at, created_by, updated_by)
VALUES
  -- Commodity overlaps
  (gen_random_uuid(), '0656de87-d0ee-4548-bf2f-606a66eb18f2',
   'COMMODITY', '267c42b8-acc0-4cec-9fa1-2a1f93465b16', 'Brent',
   'STANDARD', 'DEEP', 'B_DEEPER', NOW(), NOW(), :'u_admin', :'u_admin'),

  (gen_random_uuid(), '0656de87-d0ee-4548-bf2f-606a66eb18f2',
   'COMMODITY', '2b87d2e9-5e3e-48fe-886c-a516a10a3e05', 'WTI',
   'STANDARD', 'DEEP', 'B_DEEPER', NOW(), NOW(), :'u_admin', :'u_admin'),

  (gen_random_uuid(), '0656de87-d0ee-4548-bf2f-606a66eb18f2',
   'COMMODITY', 'a739dcda-a607-4962-9c4e-46c21a4c24fe', 'Henry Hub',
   'STANDARD', 'DEEP', 'B_DEEPER', NOW(), NOW(), :'u_admin', :'u_admin'),

  -- Datatype overlaps (using data_type names as item_name, ids from data_types table)
  (gen_random_uuid(), '0656de87-d0ee-4548-bf2f-606a66eb18f2',
   'DATATYPE', 'a5b65fd3-35e1-45dd-9cc3-7e1403cca538'::uuid,
   'Price Assessment',
   'STANDARD', 'COMPREHENSIVE', 'B_DEEPER', NOW(), NOW(), :'u_admin', :'u_admin'),

  (gen_random_uuid(), '0656de87-d0ee-4548-bf2f-606a66eb18f2',
   'DATATYPE', '2b4d666e-0841-4bfd-8c69-cfb64aa426d2'::uuid,
   'Market News',
   'DEEP', 'COMPREHENSIVE', 'B_DEEPER', NOW(), NOW(), :'u_admin', :'u_admin'),

  (gen_random_uuid(), '0656de87-d0ee-4548-bf2f-606a66eb18f2',
   'DATATYPE', 'f4a88cb3-cb4a-4f56-a992-4108313dbc26'::uuid,
   'Analytics',
   'COMPREHENSIVE', 'DEEP', 'A_DEEPER', NOW(), NOW(), :'u_admin', :'u_admin');

-- Second overlap: Platts Oil (product_a) vs Argus Crude (product_b) — score 40.50
-- overlap_id = 333afcca-24ae-419a-b733-39dcd45ea8fb
INSERT INTO overlap_coverage_details
  (detail_id, overlap_id, dimension, item_id, item_name,
   depth_product_a, depth_product_b, depth_comparison,
   created_at, updated_at, created_by, updated_by)
VALUES
  (gen_random_uuid(), '333afcca-24ae-419a-b733-39dcd45ea8fb',
   'COMMODITY', '267c42b8-acc0-4cec-9fa1-2a1f93465b16', 'Brent',
   'COMPREHENSIVE', 'DEEP', 'A_DEEPER', NOW(), NOW(), :'u_admin', :'u_admin'),

  (gen_random_uuid(), '333afcca-24ae-419a-b733-39dcd45ea8fb',
   'COMMODITY', '2b87d2e9-5e3e-48fe-886c-a516a10a3e05', 'WTI',
   'DEEP', 'STANDARD', 'A_DEEPER', NOW(), NOW(), :'u_admin', :'u_admin'),

  (gen_random_uuid(), '333afcca-24ae-419a-b733-39dcd45ea8fb',
   'COMMODITY', 'df97249f-c682-417f-a008-fc8b591796e1', 'Fuel Oil',
   'STANDARD', 'STANDARD', 'EQUAL', NOW(), NOW(), :'u_admin', :'u_admin'),

  (gen_random_uuid(), '333afcca-24ae-419a-b733-39dcd45ea8fb',
   'DATATYPE', 'a5b65fd3-35e1-45dd-9cc3-7e1403cca538'::uuid,
   'Price Assessment',
   'COMPREHENSIVE', 'DEEP', 'A_DEEPER', NOW(), NOW(), :'u_admin', :'u_admin'),

  (gen_random_uuid(), '333afcca-24ae-419a-b733-39dcd45ea8fb',
   'DATATYPE', 'f7e584e5-bdea-4f68-b4ec-5935dc75884f'::uuid,
   'Forward Curves',
   'STANDARD', 'BENCHMARK_ONLY', 'A_DEEPER', NOW(), NOW(), :'u_admin', :'u_admin');

-- ============================================================
-- SECTION 21: TENANT VENDOR NOTES
-- ============================================================
INSERT INTO tenant_vendor_notes
  (note_id, tenant_id, vendor_id, note_type, note_content,
   created_by, created_at, updated_at, updated_by)
VALUES
  -- Bloomberg
  (gen_random_uuid(), :'tid', :'v_bbg', 'NEGOTIATION_HISTORY',
   'Bloomberg has historically resisted reductions >5% in standalone negotiations. Most effective lever: seat reduction (they prioritise seat count over per-seat rate). Account Manager: Jennifer Davis (responsive, good escalation path to Regional Director Marcus Tan). APAC desk tends to discount 3-5% more readily in Q4. Never agree to auto-renewal with CPI escalation uncapped — always negotiate cap at 3%.',
   :'u_john', NOW(), NOW(), :'u_admin'),

  (gen_random_uuid(), :'tid', :'v_bbg', 'INTERNAL_RATING',
   'Tier 1 strategic vendor. Bloomberg Terminal is embedded in trading workflow — switching cost estimated at 6-12 months disruption. Bloomberg Data License API feeds all risk models. Despite high cost ($324K/yr), replacement would be disruptive and expensive. However, seat rationalisation opportunity exists (2-4 seats dormant). Priority: negotiate seat reduction, not cancellation.',
   :'u_john', NOW(), NOW(), :'u_admin'),

  -- Argus Media
  (gen_random_uuid(), :'tid', :'v_argus', 'RELATIONSHIP_QUALITY',
   'Strong, collaborative relationship since GETC first contract in 2023. Argus account team is flexible and responsive — data quality issues resolved within 48 hours. They proactively offered expanded crude scope during 2025 renewal. Preferred partner for crude price assessments in APAC physical market. Good candidate for expanded scope to absorb Platts coverage.',
   :'u_maria', NOW(), NOW(), :'u_admin'),

  -- Kpler
  (gen_random_uuid(), :'tid', :'v_kpler', 'NEGOTIATION_HISTORY',
   'Kpler renegotiation Oct 2025: achieved 10% discount ($120K → $108K) by presenting verified usage data (3/4 seats active) and competitive quote from Vortexa. Kpler AM confirmed they have flexibility of up to 15% for retention. Company growing rapidly — pricing pressure likely to increase FY2027. Recommend locking in multi-year deal at 2026 renewal if cargo tracking dependency continues.',
   :'u_john', NOW(), NOW(), :'u_admin'),

  (gen_random_uuid(), :'tid', :'v_kpler', 'INTERNAL_RATING',
   'Kpler provides unique cargo flow and vessel tracking data not available in Platts or Argus. Primary alternative is Vortexa (comparable, priced ~$95K for 4 seats). BATNA is MODERATE. Critical for physical trading execution and position management. Upgrade to include LNG tracking being considered for 2026.',
   :'u_john', NOW(), NOW(), :'u_admin'),

  -- S&P Global
  (gen_random_uuid(), :'tid', :'v_sp', 'RELATIONSHIP_QUALITY',
   'S&P relationship is good at senior level (Regional VP Jonathan Lee — responsive). However APAC sales team (day-to-day contacts) are less proactive. Platts Oil data quality is excellent and considered the gold standard for crude benchmarks in APAC. S&P MI Platform has some overlap with Bloomberg Terminal analytics. Renewal at $170K (S&P MI only) is good value. Keep relationship warm for potential Platts re-addition in 2027 if Argus scope expansion insufficient.',
   :'u_maria', NOW(), NOW(), :'u_admin');

-- ============================================================
-- SECTION 22: VENDOR RELATIONSHIP SCORES
-- ============================================================
INSERT INTO vendor_relationship_scores
  (score_id, tenant_id, vendor_id, assessment_date, assessed_by,
   overall_score, responsiveness_score, flexibility_score,
   product_quality_score, value_for_money_score,
   strategic_importance, notes, created_at, updated_at, created_by, updated_by)
VALUES
  -- Bloomberg
  (gen_random_uuid(), :'tid', :'v_bbg', '2026-01-31', :'u_john',
   4, 3, 3, 5, 3,
   'CRITICAL',
   'High product quality but poor value for money at $324K. Flexibility limited — any discount >5% requires VP-level approval at Bloomberg. Responsiveness below average (24-48hr response time for issues).',
   NOW(), NOW(), :'u_john', :'u_admin'),

  -- Argus
  (gen_random_uuid(), :'tid', :'v_argus', '2026-01-31', :'u_maria',
   4, 5, 4, 5, 4,
   'IMPORTANT',
   'Strong all-round performer. Best value vendor in GETC portfolio. Flexible on scope, responsive on data issues. Recommended for expanded role.',
   NOW(), NOW(), :'u_maria', :'u_admin'),

  -- Kpler
  (gen_random_uuid(), :'tid', :'v_kpler', '2026-01-31', :'u_john',
   4, 4, 3, 4, 4,
   'IMPORTANT',
   'Unique capability — cargo tracking not replicated by other vendors. Moderate flexibility but improving. Product quality good and improving. Pricing elevated relative to BATNA.',
   NOW(), NOW(), :'u_john', :'u_admin'),

  -- S&P Global
  (gen_random_uuid(), :'tid', :'v_sp', '2026-01-31', :'u_maria',
   4, 4, 3, 5, 4,
   'IMPORTANT',
   'Excellent product quality (Platts assessments are market standard). Senior relationship strong but day-to-day APAC team less responsive. Flexibility moderate — they allowed 8% reduction after pressure. Price competitive vs Bloomberg for analytics.',
   NOW(), NOW(), :'u_maria', :'u_admin');

-- ============================================================
-- SECTION 23: SUBSCRIPTION DEPENDENCIES
-- ============================================================
INSERT INTO subscription_dependencies
  (dependency_id, tenant_id, subscription_id, dependency_type, criticality,
   dependent_process, dependent_business_unit_id,
   switchover_time_days, switchover_cost_estimate,
   alternative_subscription_id, last_assessed_date, assessed_by,
   regulatory_reference, notes,
   created_at, updated_at, created_by, updated_by)
VALUES
  -- Bloomberg Terminal: trading workflow
  (gen_random_uuid(), :'tid', :'s_bbgterm', 'TRADING_WORKFLOW', 'MISSION_CRITICAL',
   'Real-time energy commodity price discovery, order routing, and execution management for physical and paper trading.',
   :'bu_etd', 90, 250000,
   NULL, '2026-01-31', :'u_john',
   NULL,
   'Switching from Bloomberg Terminal would require re-tooling all trading workflows. Estimated 90-day migration with significant operational risk. No direct substitute — Refinitiv Eikon is closest alternative at similar cost.',
   NOW(), NOW(), :'u_john', :'u_admin'),

  -- Bloomberg Data License: risk models
  (gen_random_uuid(), :'tid', :'s_bbgdata', 'RISK_MODEL_INPUT', 'MISSION_CRITICAL',
   'Bloomberg Data License API feeds daily mark-to-market pricing into risk management system (RMS) and hedge accounting models.',
   :'bu_risk', 45, 80000,
   NULL, '2026-01-31', :'u_david',
   'IFRS 9 — Hedge Accounting requires daily benchmark pricing from recognised price sources.',
   'Risk system ingests ~50K daily API calls. Switching to alternative (ICE, Refinitiv) would require RMS integration work (est. 6 weeks). Bloomberg API is embedded in compliance reporting.',
   NOW(), NOW(), :'u_david', :'u_admin'),

  -- Argus Crude: procurement benchmarking
  (gen_random_uuid(), :'tid', :'s_argus', 'PRICING_BENCHMARK', 'MISSION_CRITICAL',
   'Argus Crude assessments used as price reference in GETC physical crude supply contracts (approx. 15 active contracts reference Argus indices).',
   :'bu_eprc', 30, 15000,
   :'s_platts', '2026-01-31', :'u_maria',
   NULL,
   'Physical supply contracts reference Argus Crude indices (Argus Sour Crude Index, ASCI, Dubai). If Argus discontinued, contracts would need to be renegotiated to reference Platts or ICE alternative. 30-day switchover feasible with vendor cooperation.',
   NOW(), NOW(), :'u_maria', :'u_admin'),

  -- Kpler: physical flow reporting
  (gen_random_uuid(), :'tid', :'s_kpler', 'REPORTING_REQUIREMENT', 'IMPORTANT',
   'Kpler cargo flow data used in weekly physical trading position reports and monthly board reporting on crude import/export exposures.',
   :'bu_etd', 21, 5000,
   :'s_argus', '2026-01-31', :'u_john',
   NULL,
   'Position reports can be produced without Kpler but would lose vessel-level granularity. Vortexa is a direct alternative. Switchover estimated 3 weeks. Dependency assessed as IMPORTANT (not MISSION_CRITICAL) because reports can be modified to use aggregated data.',
   NOW(), NOW(), :'u_john', :'u_admin'),

  -- S&P MI Platform: executive reporting
  (gen_random_uuid(), :'tid', :'s_spmi', 'REPORTING_REQUIREMENT', 'NICE_TO_HAVE',
   'S&P MI Platform used to generate competitor financial benchmarking slides in quarterly board packs.',
   :'bu_mi', 7, 0,
   NULL, '2026-01-31', :'u_emily',
   NULL,
   'Board pack competitor data can be sourced from public filings if S&P MI not available. Low switching cost — dependency is convenience, not workflow critical.',
   NOW(), NOW(), :'u_emily', :'u_admin'),

  -- Platts Oil: client deliverables
  (gen_random_uuid(), :'tid', :'s_platts', 'CLIENT_DELIVERABLE', 'IMPORTANT',
   'Platts Oil Benchmarks referenced in 3 long-term client contracts for physical crude oil supply pricing.',
   :'bu_etd', 60, 25000,
   :'s_argus', '2025-12-01', :'u_john',
   NULL,
   'Three client contracts reference Platts price indices. If Platts not renewed, client contracts must be amended to reference Argus or ICE — requires client consent and likely a 60-day notice period. Major risk to not renewing Platts without prior client contract amendments.',
   NOW(), NOW(), :'u_john', :'u_admin');

-- ============================================================
-- FINAL: verify row counts before committing
-- ============================================================
SELECT 'renewal_milestones'          AS tbl, COUNT(*) AS rows FROM renewal_milestones          WHERE tenant_id = 'e0cfd922-781b-4aea-81fa-0b65bdbd1465'
UNION ALL
SELECT 'subscription_user_assignments', COUNT(*) FROM subscription_user_assignments WHERE tenant_id = 'e0cfd922-781b-4aea-81fa-0b65bdbd1465'
UNION ALL
SELECT 'usage_records (total)',        COUNT(*) FROM usage_records                  WHERE tenant_id = 'e0cfd922-781b-4aea-81fa-0b65bdbd1465'
UNION ALL
SELECT 'usage_metrics',                COUNT(*) FROM usage_metrics                  WHERE tenant_id = 'e0cfd922-781b-4aea-81fa-0b65bdbd1465'
UNION ALL
SELECT 'budget_allocations',           COUNT(*) FROM budget_allocations              WHERE tenant_id = 'e0cfd922-781b-4aea-81fa-0b65bdbd1465'
UNION ALL
SELECT 'notifications',                COUNT(*) FROM notifications                  WHERE tenant_id = 'e0cfd922-781b-4aea-81fa-0b65bdbd1465'
UNION ALL
SELECT 'approval_chains',              COUNT(*) FROM approval_chains                WHERE tenant_id = 'e0cfd922-781b-4aea-81fa-0b65bdbd1465'
UNION ALL
SELECT 'approval_requests',            COUNT(*) FROM approval_requests              WHERE tenant_id = 'e0cfd922-781b-4aea-81fa-0b65bdbd1465'
UNION ALL
SELECT 'approval_decisions',           COUNT(*) FROM approval_decisions             WHERE tenant_id = 'e0cfd922-781b-4aea-81fa-0b65bdbd1465'
UNION ALL
SELECT 'attestation_campaigns',        COUNT(*) FROM attestation_campaigns          WHERE tenant_id = 'e0cfd922-781b-4aea-81fa-0b65bdbd1465'
UNION ALL
SELECT 'attestation_responses',        COUNT(*) FROM attestation_responses          WHERE tenant_id = 'e0cfd922-781b-4aea-81fa-0b65bdbd1465'
UNION ALL
SELECT 'negotiation_events',           COUNT(*) FROM negotiation_events             WHERE tenant_id = 'e0cfd922-781b-4aea-81fa-0b65bdbd1465'
UNION ALL
SELECT 'negotiation_outcomes',         COUNT(*) FROM negotiation_outcomes           WHERE tenant_id = 'e0cfd922-781b-4aea-81fa-0b65bdbd1465'
UNION ALL
SELECT 'benchmark_contributions',      COUNT(*) FROM benchmark_contributions        WHERE tenant_id = 'e0cfd922-781b-4aea-81fa-0b65bdbd1465'
UNION ALL
SELECT 'benchmark_aggregates',         COUNT(*) FROM benchmark_aggregates
UNION ALL
SELECT 'optimisation_scenarios',       COUNT(*) FROM optimisation_scenarios         WHERE tenant_id = 'e0cfd922-781b-4aea-81fa-0b65bdbd1465'
UNION ALL
SELECT 'scenario_actions',             COUNT(*) FROM scenario_actions               WHERE tenant_id = 'e0cfd922-781b-4aea-81fa-0b65bdbd1465'
UNION ALL
SELECT 'data_ingestion_batches',       COUNT(*) FROM data_ingestion_batches         WHERE tenant_id = 'e0cfd922-781b-4aea-81fa-0b65bdbd1465'
UNION ALL
SELECT 'overlap_clusters',             COUNT(*) FROM overlap_clusters               WHERE tenant_id = 'e0cfd922-781b-4aea-81fa-0b65bdbd1465'
UNION ALL
SELECT 'overlap_coverage_details',     COUNT(*) FROM overlap_coverage_details
UNION ALL
SELECT 'tenant_vendor_notes',          COUNT(*) FROM tenant_vendor_notes            WHERE tenant_id = 'e0cfd922-781b-4aea-81fa-0b65bdbd1465'
UNION ALL
SELECT 'vendor_relationship_scores',   COUNT(*) FROM vendor_relationship_scores     WHERE tenant_id = 'e0cfd922-781b-4aea-81fa-0b65bdbd1465'
UNION ALL
SELECT 'subscription_dependencies',    COUNT(*) FROM subscription_dependencies      WHERE tenant_id = 'e0cfd922-781b-4aea-81fa-0b65bdbd1465'
ORDER BY tbl;

COMMIT;
