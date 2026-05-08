"""
Load-test data seed — realistic-scale tenant for performance benchmarking.

Creates:
  • 200 synthetic vendors  (platform-catalog tier, prefix "ld")
  • 800 vendor_products    (4 per vendor)
  • 1  load-test tenant   (LOADTEST)
  • 1  business unit
  • 200 contracts          (1 per vendor, all ACTIVE)
  • 800 subscriptions      (4 per vendor)
  • 5000 usage_records     (~6 per subscription)
  • ~400 overlap_analyses  (same-segment vendor pairs)
  • 200 vendor_risk_scores (pre-computed synthetic values)
  • 1  tenant_scoring_config (GENERIC preset)
  • 20 actionable_insights

Usage:
  Local:   DATABASE_URL=... uv run python scripts/seed_load_test.py
           DATABASE_URL=... uv run python scripts/seed_load_test.py --wipe

Note: load-test vendors are synthetic platform-catalog rows (normally owned by
the ingestion pipeline). They use UUID prefix "ld" and are clearly named
"LT Vendor NNN" to prevent confusion with real catalog data.  Run with --wipe
to remove all load-test data before re-seeding.
"""

import argparse
import os
import random
import sys
from datetime import date, timedelta
from decimal import Decimal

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

random.seed(42)  # deterministic

# ── UUID helpers ──────────────────────────────────────────────────────────────
def _ld(domain: int, seq: int) -> str:
    """Deterministic load-test UUID — '1d' prefix guarantees no collision with 'ce' GETC data."""
    return f"1d{domain:06d}-0000-0000-0000-{seq:012d}"


# ── Fixed IDs ─────────────────────────────────────────────────────────────────
LOAD_T     = _ld(0, 1)   # load-test tenant
LOAD_USER  = _ld(0, 2)   # load-test tenant admin user
LOAD_BU    = _ld(0, 3)   # single business unit

# ── Taxonomy constants (must match live DB) ───────────────────────────────────
VENDOR_TYPES = [
    "MULTI_ASSET", "BROKERS_AND_ANALYTICS", "PURE_PLAY_COMMODITY",
    "PURE_PLAY_FINANCIAL", "NICHE_SPECIALIST", "EXCHANGE",
]
SEGMENTS = [
    "ALTERNATIVE_SATELLITE", "BENCHMARK_PRICE_REPORTING", "CHEMICALS_DOWNSTREAM",
    "DERIVATIVES_RISK_ANALYTICS", "FINANCIAL_MULTI_ASSET", "FLOWS_PHYSICAL_INTELLIGENCE",
    "FUNDAMENTAL_ENERGY", "METALS_MINING", "NICHE_REGIONAL", "POWER_GAS",
    "SHIPPING_FREIGHT", "UPSTREAM",
]
MARKET_SECTORS = [
    "AGRICULTURE", "BASE_METALS", "CARBON", "COAL", "CRUDE_PRODUCTS",
    "DERIVATIVES", "EQUITIES", "FIXED_INCOME", "FOREX", "IRON_ORE",
    "LNG", "NATURAL_GAS", "NGL_LPG", "PETCHEMS_CHEMICALS", "POWER",
    "PRECIOUS_METALS", "RENEWABLES", "SHIPPING",
]
PRODUCT_CATEGORIES = [
    "PRICE_ASSESSMENT", "MARKET_NEWS", "ANALYTICS_PLATFORM", "DATA_FEED_API",
    "RESEARCH_REPORTS", "INDEX_BENCHMARK", "FORECASTING", "CARGO_TRACKING",
    "TERMINAL_PLATFORM", "FORWARD_CURVES", "SATELLITE_DERIVED_METRICS",
    "COST_CURVES", "TRANSACTION_DATA", "AI_ANALYTICS",
]
CRITICALITIES = [
    "MISSION_CRITICAL", "IMPORTANT", "RISK_MANAGEMENT", "CONTRACT_BENCHMARK",
    "OPERATIONAL_SIGNAL", "STRATEGIC_PLANNING", "COMPLIANCE_REQUIRED",
    "NICE_TO_HAVE", "RESEARCH_ONLY",
]
USAGE_TYPES = ["ACTIVE_USERS", "API_CALLS", "DATA_DOWNLOADS"]
RISK_LEVELS = ["HIGH", "MODERATE", "LOW"]
QUADRANTS   = ["STRATEGIC_LOCKIN", "REPLACEABLE_CRITICAL", "LOW_PRIORITY", "NON_CRITICAL"]
INSIGHT_TYPES = [
    "OVERLAP_ALERT", "HIGH_RISK_RENEWAL", "CONCENTRATION_RISK",
    "USAGE_WASTE", "GOVERNANCE_GAP",
]


# ── Wipe ──────────────────────────────────────────────────────────────────────

def _wipe(conn) -> None:
    """Remove all load-test data in FK-safe order."""
    print("Wiping load-test data...")
    conn.execute(text(f"DELETE FROM actionable_insights   WHERE tenant_id = '{LOAD_T}'"))
    conn.execute(text(f"DELETE FROM vendor_risk_scores     WHERE tenant_id = '{LOAD_T}'"))
    conn.execute(text(f"DELETE FROM tenant_scoring_config_history WHERE tenant_id = '{LOAD_T}'"))
    conn.execute(text(f"DELETE FROM tenant_scoring_configs WHERE tenant_id = '{LOAD_T}'"))
    conn.execute(text(f"DELETE FROM tenant_subscription_embeddedness WHERE tenant_id = '{LOAD_T}'"))

    conn.execute(text(f"DELETE FROM overlap_analyses       WHERE tenant_id = '{LOAD_T}'"))
    conn.execute(text(f"DELETE FROM usage_records          WHERE tenant_id = '{LOAD_T}'"))
    conn.execute(text(f"DELETE FROM subscriptions          WHERE tenant_id = '{LOAD_T}'"))
    conn.execute(text(f"DELETE FROM contracts              WHERE tenant_id = '{LOAD_T}'"))

    conn.execute(text(f"DELETE FROM user_accounts          WHERE tenant_id = '{LOAD_T}'"))
    conn.execute(text(f"DELETE FROM business_units         WHERE tenant_id = '{LOAD_T}'"))
    conn.execute(text(f"DELETE FROM tenant_configurations  WHERE tenant_id = '{LOAD_T}'"))
    conn.execute(text(f"DELETE FROM tenants                WHERE tenant_id = '{LOAD_T}'"))

    # Platform catalog synthetic rows (vendors + products with 1d prefix)
    conn.execute(text("DELETE FROM vendor_products WHERE product_id::text LIKE '1d000002%'"))
    conn.execute(text("DELETE FROM vendors         WHERE vendor_id::text  LIKE '1d000001%'"))
    print("Wipe complete.")


# ── Catalog: vendors + products (platform tier) ───────────────────────────────

def _seed_vendors(conn) -> list[dict]:
    """Insert 200 synthetic load-test vendors. Returns list of vendor dicts."""
    vendors = []
    for i in range(1, 201):
        vid = _ld(1, i)
        seg = SEGMENTS[(i - 1) % len(SEGMENTS)]
        vtype = VENDOR_TYPES[(i - 1) % len(VENDOR_TYPES)]
        sector = MARKET_SECTORS[(i - 1) % len(MARKET_SECTORS)]
        conn.execute(text(f"""
            INSERT INTO vendors (
                vendor_id, vendor_name, vendor_type,
                primary_segment, market_sector,
                switching_difficulty,
                is_active, created_at, updated_at
            ) VALUES (
                '{vid}',
                'LT Vendor {i:03d}',
                '{vtype}',
                '{seg}',
                '{sector}',
                'MEDIUM',
                true, NOW(), NOW()
            ) ON CONFLICT (vendor_id) DO NOTHING
        """))
        vendors.append({"vendor_id": vid, "segment": seg, "sector": sector, "idx": i})
    return vendors


def _seed_products(conn, vendors: list[dict]) -> list[dict]:
    """Insert 4 products per vendor = 800 products. Returns list of product dicts."""
    products = []
    seq = 1
    for v in vendors:
        for j in range(4):
            pid = _ld(2, seq)
            cat = PRODUCT_CATEGORIES[(seq - 1) % len(PRODUCT_CATEGORIES)]
            crit = CRITICALITIES[(seq - 1) % len(CRITICALITIES)]
            conn.execute(text(f"""
                INSERT INTO vendor_products (
                    product_id, vendor_id, product_name, product_code,
                    product_category, product_criticality,
                    pricing_model, is_active, created_at, updated_at
                ) VALUES (
                    '{pid}', '{v["vendor_id"]}',
                    'LT Product {v["idx"]:03d}-{j+1}',
                    'LTP{v["idx"]:03d}{j+1}',
                    '{cat}', '{crit}',
                    'PER_SEAT', true, NOW(), NOW()
                ) ON CONFLICT (product_id) DO NOTHING
            """))
            products.append({
                "product_id": pid, "vendor_id": v["vendor_id"],
                "segment": v["segment"], "vendor_idx": v["idx"],
            })
            seq += 1
    return products


# ── Tenant, user, BU ──────────────────────────────────────────────────────────

def _seed_tenant(conn) -> None:
    conn.execute(text(f"""
        INSERT INTO tenants (
            tenant_id, tenant_name, display_name, industry_sector,
            reporting_currency, timezone, subscription_tier, max_users,
            max_tracked_subscriptions, onboarding_status,
            contract_start_date, contract_end_date,
            data_retention_months, created_at, updated_at
        ) VALUES (
            '{LOAD_T}', 'LOADTEST', 'Load Test Corp',
            'COMMODITIES_TRADING', 'USD', 'UTC',
            'ENTERPRISE', 500, 2000, 'ACTIVE',
            '2024-01-01', '2027-01-01',
            36, NOW(), NOW()
        ) ON CONFLICT (tenant_id) DO NOTHING
    """))


def _seed_user_and_bu(conn) -> None:
    role_row = conn.execute(
        text("SELECT role_id FROM roles WHERE role_name = 'TENANT_ADMIN' LIMIT 1")
    )
    role_id = role_row.scalar_one()

    conn.execute(text(f"""
        INSERT INTO user_accounts (
            user_id, tenant_id, email, full_name,
            role_id, is_active, created_at, updated_at
        ) VALUES (
            '{LOAD_USER}', '{LOAD_T}',
            'lt-admin@loadtest.internal', 'LT Admin',
            '{role_id}', true, NOW(), NOW()
        ) ON CONFLICT (user_id) DO NOTHING
    """))

    conn.execute(text(f"""
        INSERT INTO business_units (
            business_unit_id, tenant_id, unit_name, unit_code, unit_type,
            is_active, created_at, updated_at
        ) VALUES (
            '{LOAD_BU}', '{LOAD_T}', 'All Operations', 'OPS', 'DIVISION',
            true, NOW(), NOW()
        ) ON CONFLICT (business_unit_id) DO NOTHING
    """))

    conn.execute(text(f"""
        INSERT INTO tenant_configurations (
            tenant_id,
            renewal_window_days, notice_deadline_alert_days,
            alert_channel, alert_assignee_strategy,
            under_utilised_threshold_pct, dormant_threshold_months, usage_decline_alert_pct,
            overlap_commodity_weight, overlap_geography_weight, overlap_datatype_weight,
            overlap_critical_threshold, overlap_high_threshold, overlap_medium_threshold,
            overlap_high_cost_threshold, overlap_critical_cost_threshold,
            risk_weight_value, risk_weight_urgency, risk_weight_notice,
            risk_weight_dependency, risk_weight_alternative,
            volume_discount_impact_factor, escalation_days,
            tco_retraining_pct, tco_expansion_premium_pct, cpi_estimate_pct,
            fx_rate_source, cost_visibility_executive, data_ingestion_default_mode,
            survey_notification_channel, created_at, updated_at
        ) VALUES (
            '{LOAD_T}',
            '{{90,60,30}}', '{{30,14,7,0}}',
            'IN_APP', 'CONTRACT_OWNER',
            50, 3, 25,
            0.45, 0.30, 0.25,
            75, 60, 40, 100000.00, 50000.00,
            0.25, 0.25, 0.20, 0.15, 0.15,
            0.85, 7,
            0.100, 0.150, 2.50,
            'SYSTEM', 'SUMMARY_ONLY', 'APPEND',
            'IN_APP', NOW(), NOW()
        ) ON CONFLICT (tenant_id) DO NOTHING
    """))


# ── Contracts + subscriptions ─────────────────────────────────────────────────

def _seed_contracts_and_subscriptions(
    conn, vendors: list[dict], products: list[dict],
) -> tuple[list[dict], list[dict]]:
    """1 contract per vendor + 4 subscriptions per contract."""
    contracts = []
    subscriptions = []
    sub_seq = 1

    # Group products by vendor for easy lookup
    vendor_products: dict[str, list[str]] = {}
    for p in products:
        vendor_products.setdefault(p["vendor_id"], []).append(p["product_id"])

    today = date.today()
    for i, v in enumerate(vendors, start=1):
        cid = _ld(3, i)
        start_date = date(2024, 1, 1)
        end_date = date(2027, 1, 1)
        # Add slight variation so some contracts expire sooner
        if i % 5 == 0:
            end_date = today + timedelta(days=random.randint(30, 180))
        acv = 50_000 + (i * 9_000) % 1_950_000  # $50K – $2M

        conn.execute(text(f"""
            INSERT INTO contracts (
                contract_id, tenant_id, vendor_id,
                contract_reference, contract_status,
                contract_start_date, contract_end_date,
                annual_contract_value, currency_code,
                auto_renewal, notice_period_days,
                ownership_role, created_at, updated_at
            ) VALUES (
                '{cid}', '{LOAD_T}', '{v["vendor_id"]}',
                'LT-REF-{i:04d}', 'ACTIVE',
                '{start_date}', '{end_date}',
                {acv}, 'USD',
                {str(i % 3 == 0).lower()}, 90,
                'RESPONSIBLE', NOW(), NOW()
            ) ON CONFLICT (contract_id) DO NOTHING
        """))
        contracts.append({"contract_id": cid, "vendor_id": v["vendor_id"], "segment": v["segment"]})

        # 4 subscriptions per contract, one per product
        vprods = vendor_products.get(v["vendor_id"], [])
        for j in range(4):
            sid = _ld(4, sub_seq)
            pid = vprods[j % len(vprods)] if vprods else _ld(2, sub_seq)
            annual_cost = (acv // 4) + (sub_seq * 1_000) % 50_000
            seats = 5 + (sub_seq % 45) * 10  # 5 to 450
            conn.execute(text(f"""
                INSERT INTO subscriptions (
                    subscription_id, tenant_id, contract_id, product_id,
                    business_unit_id, subscription_status,
                    licensed_seats, annual_cost, currency_code,
                    cost_allocation_method,
                    start_date, end_date,
                    created_at, updated_at
                ) VALUES (
                    '{sid}', '{LOAD_T}', '{cid}', '{pid}',
                    '{LOAD_BU}', 'ACTIVE',
                    {seats}, {annual_cost}, 'USD',
                    'DIRECT',
                    '2024-01-01', '2027-01-01',
                    NOW(), NOW()
                ) ON CONFLICT (subscription_id) DO NOTHING
            """))
            subscriptions.append({
                "subscription_id": sid, "contract_id": cid,
                "product_id": pid, "vendor_id": v["vendor_id"],
                "segment": v["segment"], "annual_cost": annual_cost,
            })
            sub_seq += 1

    return contracts, subscriptions


# ── Usage records (~5000) ─────────────────────────────────────────────────────

def _seed_usage_records(conn, subscriptions: list[dict]) -> None:
    """~6 usage records per subscription = ~4800 rows (rounds to 5000 with extras)."""
    seq = 1
    periods = [
        ("2025-07-01", "2025-09-30"),
        ("2025-10-01", "2025-12-31"),
        ("2026-01-01", "2026-03-31"),
        ("2026-04-01", "2026-06-30"),
        ("2025-04-01", "2025-06-30"),
        ("2024-10-01", "2024-12-31"),
    ]
    # Values to INSERT in bulk (build list, flush every 500)
    batch = []
    for sub in subscriptions:
        util_base = 30 + (random.randint(0, 60))  # 30–90 %
        for k, (pstart, pend) in enumerate(periods):
            # slight variation across periods
            util = max(10, min(100, util_base + random.randint(-10, 10)))
            utype = USAGE_TYPES[k % len(USAGE_TYPES)]
            val = util * 10 if utype == "ACTIVE_USERS" else util * 10000
            licensed = sub["annual_cost"] // 10000 + 5
            batch.append(
                f"('{_ld(7, seq)}', '{LOAD_T}', '{sub['subscription_id']}', "
                f"'{pstart}', '{pend}', '{utype}', {val}, "
                f"{licensed}, {util}.00, 'VENDOR_REPORT', 'HIGH', NOW())"
            )
            seq += 1
            if len(batch) >= 500:
                _flush_usage_batch(conn, batch)
                batch.clear()
    if batch:
        _flush_usage_batch(conn, batch)
    print(f"  {seq - 1} usage_records inserted.")


def _flush_usage_batch(conn, batch: list[str]) -> None:
    values = ",\n".join(batch)
    conn.execute(text(f"""
        INSERT INTO usage_records (
            usage_record_id, tenant_id, subscription_id,
            period_start, period_end, usage_type, usage_value,
            licensed_capacity, utilisation_pct,
            data_source, confidence_level, created_at
        ) VALUES {values}
        ON CONFLICT DO NOTHING
    """))


# ── Overlap analyses (~400) ───────────────────────────────────────────────────

def _seed_overlap_analyses(
    conn, subscriptions: list[dict], products: list[dict],
) -> None:
    """Create overlap pairs between subscriptions that share the same segment."""
    # Group subscriptions by segment
    by_segment: dict[str, list[dict]] = {}
    for s in subscriptions:
        by_segment.setdefault(s["segment"], []).append(s)

    # product lookup
    prod_map: dict[str, str] = {p["product_id"]: p["product_id"] for p in products}

    seq = 1
    batch = []
    for seg, subs in by_segment.items():
        # Shuffle and take up to 35 pairs per segment (12 segs × 33 = ~400)
        shuffled = subs[:]
        random.shuffle(shuffled)
        pairs_done = 0
        for idx_a in range(0, len(shuffled) - 1, 2):
            if pairs_done >= 34:
                break
            sub_a = shuffled[idx_a]
            sub_b = shuffled[idx_a + 1]
            if sub_a["vendor_id"] == sub_b["vendor_id"]:
                continue  # skip same-vendor pairs
            overlap = 20 + random.randint(0, 70)
            combined = sub_a["annual_cost"] + sub_b["annual_cost"]
            batch.append(
                f"('{_ld(8, seq)}', '{LOAD_T}', "
                f"'{sub_a['product_id']}', '{sub_b['product_id']}', "
                f"'{sub_a['subscription_id']}', '{sub_b['subscription_id']}', "
                f"{overlap:.1f}, {overlap:.1f}, {overlap:.1f}, {overlap:.1f}, "
                f"'MEDIUM', {combined:.2f}, NULL, NULL, "
                f"false, NULL, NOW(), 'USD', NOW(), NOW())"
            )
            seq += 1
            pairs_done += 1
            if len(batch) >= 100:
                _flush_overlap_batch(conn, batch)
                batch.clear()
    if batch:
        _flush_overlap_batch(conn, batch)
    print(f"  {seq - 1} overlap_analyses inserted.")


def _flush_overlap_batch(conn, batch: list[str]) -> None:
    values = ",\n".join(batch)
    conn.execute(text(f"""
        INSERT INTO overlap_analyses (
            overlap_id, tenant_id,
            product_a_id, product_b_id,
            subscription_a_id, subscription_b_id,
            commodity_overlap_pct, geography_overlap_pct,
            datatype_overlap_pct, composite_overlap_score,
            overlap_severity, combined_annual_cost,
            potential_savings_low, potential_savings_high,
            is_excluded, exclusion_reason,
            last_computed_at, currency_code,
            created_at, updated_at
        ) VALUES {values}
        ON CONFLICT DO NOTHING
    """))


# ── Vendor risk scores (200 pre-computed) ────────────────────────────────────

def _seed_vendor_risk_scores(conn, vendors: list[dict]) -> None:
    """Pre-computed synthetic vendor risk scores for load-test benchmarking."""
    batch = []
    for i, v in enumerate(vendors, start=1):
        sid = _ld(9, i)
        final_score = 20 + (i * 37) % 80  # 20–99
        rl = "HIGH" if final_score >= 70 else ("MODERATE" if final_score >= 40 else "LOW")
        quad = QUADRANTS[i % len(QUADRANTS)]
        spend = 50_000 + (i * 9_000) % 1_950_000
        total = 200_000_000  # denominator for spend_share
        spend_pct = round((spend / total) * 100, 4)
        # business_criticality and switching_difficulty are NUMERIC(5,2) scores
        biz_crit = 60 + (i * 13) % 40   # 60–99
        switch_diff = 40 + (i * 7) % 50  # 40–89
        embed = 3 + (i % 9)              # 3–11 (0–12 range)
        renewal_f = 30 + i % 70
        batch.append(
            f"('{sid}', '{LOAD_T}', '{v['vendor_id']}', NOW(), "
            f"{renewal_f:.1f}, {25 + i % 75:.1f}, {20 + i % 80:.1f}, "
            f"{15 + i % 85:.1f}, {10 + i % 90:.1f}, {20 + i % 80:.1f}, "
            f"{final_score:.1f}, '{rl}', "
            f"{biz_crit:.1f}, {switch_diff:.1f}, {embed:.1f}, '{quad}', "
            f"{spend:.2f}, 'USD', {spend_pct:.4f}, "
            f"'{{\"renewal\": {renewal_f}, \"note\": \"synthetic\"}}'::jsonb, "
            f"NOW(), NOW())"
        )
        if len(batch) >= 100:
            _flush_risk_batch(conn, batch)
            batch.clear()
    if batch:
        _flush_risk_batch(conn, batch)
    print(f"  {len(vendors)} vendor_risk_scores inserted.")


def _flush_risk_batch(conn, batch: list[str]) -> None:
    values = ",\n".join(batch)
    conn.execute(text(f"""
        INSERT INTO vendor_risk_scores (
            score_id, tenant_id, vendor_id, computed_at,
            renewal_factor, concentration_factor, overlap_factor,
            pricing_factor, usage_factor, governance_factor,
            final_score, risk_level,
            business_criticality, switching_difficulty, embeddedness_rollup, quadrant,
            tenant_spend, currency_code, spend_share_pct,
            rationale_json, created_at, updated_at
        ) VALUES {values}
        ON CONFLICT DO NOTHING
    """))


# ── Tenant scoring config ─────────────────────────────────────────────────────

def _seed_scoring_config(conn) -> None:
    conn.execute(text(f"""
        INSERT INTO tenant_scoring_configs (
            tenant_id, preset_code,
            w_renewal, w_concentration, w_overlap, w_pricing, w_usage, w_governance,
            threshold_high, threshold_moderate,
            criticality_cutoff, switching_cutoff,
            ew_cost, ew_seat_count, ew_criticality,
            insight_cooldown_days,
            concentration_overlap_threshold, concentration_grey_util_threshold,
            embed_high_band, embed_medium_band,
            insight_rule_params,
            sw_weight_embed, sw_weight_time, sw_weight_cost,
            sw_weight_no_alternative, sw_weight_regulatory,
            sw_time_normaliser_days,
            created_at, updated_at
        ) VALUES (
            '{LOAD_T}', 'PHYSICAL_COMMODITY',
            0.250, 0.250, 0.150, 0.200, 0.100, 0.050,
            70.0, 40.0,
            50.0, 50.0,
            0.600, 0.250, 0.150,
            7,
            40.0, 30.0,
            9.0, 6.0,
            '{{}}',
            0.300, 0.150, 0.100, 0.400, 0.050,
            270,
            NOW(), NOW()
        ) ON CONFLICT (tenant_id) DO NOTHING
    """))


# ── Actionable insights (20 rows) ─────────────────────────────────────────────

def _seed_insights(conn, vendors: list[dict]) -> None:
    batch = []
    for i in range(1, 21):
        iid = _ld(10, i)
        v = vendors[i % len(vendors)]
        vid = v["vendor_id"]
        itype = INSIGHT_TYPES[i % len(INSIGHT_TYPES)]
        sev = "HIGH" if i % 3 == 0 else ("MEDIUM" if i % 3 == 1 else "LOW")
        score = 50 + i
        conf = 50 + i % 45
        batch.append(
            f"('{iid}', '{LOAD_T}', 'LT_RULE_{i:03d}', '{itype}', '{sev}', "
            f"ARRAY['{vid}']::uuid[], ARRAY[]::uuid[], "
            f"'Synthetic load-test insight {i}', NULL, "
            f"'{{\"score\": {score}}}'::jsonb, "
            f"{conf:.1f}, NOW(), NULL, NULL, NULL, NULL, NULL, NULL, "
            f"NOW(), NOW())"
        )
    values = ",\n".join(batch)
    conn.execute(text(f"""
        INSERT INTO actionable_insights (
            insight_id, tenant_id, rule_code, insight_type, severity,
            vendor_ids, subscription_ids,
            message, suggested_action,
            metric_json, confidence_score,
            generated_at, expires_at,
            acknowledged_at, acknowledged_by,
            dismissed_at, dismissed_by, dismissed_reason,
            created_at, updated_at
        ) VALUES {values}
        ON CONFLICT DO NOTHING
    """))
    print(f"  20 actionable_insights inserted.")


# ── Orchestration ─────────────────────────────────────────────────────────────

def run(*, wipe_first: bool = True) -> None:
    import re
    sync_url = re.sub(r"^postgres(ql)?(\+\w+)?://", "postgresql+psycopg://", DATABASE_URL)
    engine = create_engine(sync_url)

    with engine.begin() as conn:
        conn.execute(text(f"SET LOCAL app.current_tenant_id = '{LOAD_T}'"))

        if wipe_first:
            _wipe(conn)

        print("Seeding load-test vendors + products (platform catalog)...")
        vendors = _seed_vendors(conn)
        products = _seed_products(conn, vendors)
        print(f"  {len(vendors)} vendors, {len(products)} products.")

        print("Seeding load-test tenant + user + BU...")
        _seed_tenant(conn)
        _seed_user_and_bu(conn)

        print("Seeding contracts + subscriptions...")
        contracts, subscriptions = _seed_contracts_and_subscriptions(conn, vendors, products)
        print(f"  {len(contracts)} contracts, {len(subscriptions)} subscriptions.")

        print("Seeding usage records...")
        _seed_usage_records(conn, subscriptions)

        print("Seeding overlap analyses...")
        _seed_overlap_analyses(conn, subscriptions, products)

        print("Seeding vendor risk scores...")
        _seed_vendor_risk_scores(conn, vendors)

        print("Seeding scoring config + insights...")
        _seed_scoring_config(conn)
        _seed_insights(conn, vendors)

        # Verify
        row = conn.execute(
            text("SELECT COUNT(*) FROM subscriptions WHERE tenant_id = CAST(:t AS uuid)")
            .bindparams(t=LOAD_T)
        )
        sub_count = row.scalar_one()
        row2 = conn.execute(
            text("SELECT COUNT(*) FROM usage_records WHERE tenant_id = CAST(:t AS uuid)")
            .bindparams(t=LOAD_T)
        )
        ur_count = row2.scalar_one()

        print(
            f"\nLoad test seed complete — "
            f"APP_ENV={APP_ENV} | tenant LOADTEST ({LOAD_T})\n"
            f"  vendors={len(vendors)}, subs={sub_count}, usage_records={ur_count}"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--wipe", action="store_true", default=True,
                        help="Wipe existing load-test data before seeding (default: true)")
    parser.add_argument("--no-wipe", dest="wipe", action="store_false")
    args = parser.parse_args()
    run(wipe_first=args.wipe)
