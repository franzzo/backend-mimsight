# Portfolio Insights Domain

Seven-component dashboard that turns a tenant's vendor/subscription data into
actionable intelligence: risk scores, concentration analysis, embeddedness
ratings, dependency matrix, cluster analysis, and a rule-based insight engine.

**Architecture source of truth:** `Plan_Portfolio_Insights_Architecture_V1.md` (project root).

---

## Data Flow

```mermaid
flowchart TD
    subgraph RAW["Raw Tenant Data (cross-domain JOINs in repository.py)"]
        direction LR
        A1[contracts\nsubscriptions]
        A2[usage_records\noverlap_analyses]
        A3[attestation_campaigns\nbenchmark_aggregates]
    end

    subgraph COLLECT["Data Collection — get_vendor_risk_recompute_data()"]
        B[VendorRiskRecomputeData\nper vendor per tenant]
    end

    subgraph SCORE["Pure Scoring Functions — scoring/"]
        C1["compute_risk()\n6 weighted factors → 0-100 score"]
        C2["classify_quadrant()\ncriticality × switching difficulty"]
        C3["rollup_to_vendor()\nembeddedness 4-dim → 0-12 score"]
    end

    subgraph WEIGHTS["Tenant Config — tenant_scoring_configs"]
        W["resolve_tenant_weights()\nreads per-tenant factor weights\nfalls back to GENERIC preset"]
    end

    subgraph CACHE["Cached Output — vendor_risk_scores"]
        D["One row per vendor\nfinal_score · risk_level · quadrant\nspend_share_pct · rationale_json\n6 factor scores"]
    end

    subgraph RULES["Insight Engine — scoring/insights.py"]
        E1["load_tenant_analytics_context()\n6 snapshot queries"]
        E2["run_all_rules()\n25 deterministic rules, no DB"]
        E3["regenerate_insights_for_tenant()\ncooldown dedup + bulk insert"]
    end

    subgraph INSIGHTS["Cached Output — actionable_insights"]
        F["One row per triggered rule\nrule_code · severity · confidence\nexpires_at · dismissed_at"]
    end

    subgraph API["Dashboard API Endpoints (router.py)"]
        G1["GET /concentration\nBlue/Yellow/Grey spend bands"]
        G2["GET /risk-distribution\nGET /risk-distribution/detail"]
        G3["GET /dependency-matrix\nQuadrant bubbles"]
        G4["GET /clusters\nsegment or market_sector grouping"]
        G5["GET /insights\nactive non-dismissed rules"]
    end

    RAW -->|"collect per vendor"| COLLECT
    COLLECT --> SCORE
    W -->|"weights at call time"| C1
    SCORE --> CACHE
    CACHE -->|"read by all 5 dashboard\nendpoints"| API
    CACHE -->|"vendor risk snapshots"| E1
    RAW -->|"overlap · renewal · utilisation\nembeddedness · benchmark"| E1
    E1 --> E2
    E2 --> E3
    E3 --> INSIGHTS
    INSIGHTS --> G5
```

### Write Triggers (fire-and-forget via arq)

| Event | Task enqueued |
|-------|--------------|
| `POST/PUT /embeddedness/subscription` | `recompute_vendor_risk_task` |
| `PUT /scoring-config` | `recompute_all_tenant_task` |
| New overlap analysis created | `recompute_vendor_risk_task` (both vendors) |

### Nightly Schedule (arq cron, UTC)

| Time | Job | What it does |
|------|-----|-------------|
| 02:00 | `nightly_portfolio_recompute` | Recomputes `vendor_risk_scores` for all tenants sequentially |
| 03:00 | `nightly_portfolio_insight_regen` | Regenerates `actionable_insights` for all tenants sequentially |

---

## Key Endpoints

| Method | Path | Component | Auth | Notes |
|--------|------|-----------|------|-------|
| GET | `/portfolio-insights/concentration` | 1 | tenant user | Top-N Blue/Yellow/Grey spend |
| GET | `/portfolio-insights/risk-distribution` | 2 | tenant user | Risk band counts (HIGH/MODERATE/LOW) |
| GET | `/portfolio-insights/risk-distribution/detail` | 2 | tenant user | Per-vendor 6-factor breakdown |
| GET | `/portfolio-insights/dependency-matrix` | 4 | tenant user | Quadrant bubbles (criticality × switching) |
| GET | `/portfolio-insights/clusters` | 5 | tenant user | `?grouping=segment\|market_sector` |
| GET | `/portfolio-insights/insights` | 7 | tenant user | Active non-dismissed insights |
| POST | `/portfolio-insights/insights/{id}/acknowledge` | 7 | tenant user | Mark acknowledged |
| POST | `/portfolio-insights/insights/{id}/dismiss` | 7 | tenant user | Dismiss with reason |
| GET | `/portfolio-insights/embeddedness/profiles` | 3 | PLATFORM_ADMIN | Platform baseline profiles |
| POST | `/portfolio-insights/embeddedness/profiles` | 3 | PLATFORM_ADMIN | Create/upsert profile |
| PUT | `/portfolio-insights/embeddedness/profiles/{id}` | 3 | PLATFORM_ADMIN | Update profile |
| DELETE | `/portfolio-insights/embeddedness/profiles/{id}` | 3 | PLATFORM_ADMIN | Soft-delete profile |
| GET | `/portfolio-insights/embeddedness/subscription/{id}` | 3 | PROCUREMENT_MANAGER | Tenant subscription rating |
| POST | `/portfolio-insights/embeddedness/subscription` | 3 | PROCUREMENT_MANAGER | Create rating + auto-resolve |
| PUT | `/portfolio-insights/embeddedness/subscription/{id}` | 3 | PROCUREMENT_MANAGER | Update + re-resolve + recompute |
| GET | `/portfolio-insights/embeddedness/vendor/{id}` | 3 | tenant user | Vendor rollup (weighted avg) |

All tenant endpoints use `get_current_tenant_session` (RLS active).
Platform profile endpoints use `get_async_session` (no RLS — shared catalog).

---

## Tables

| Table | Scope | Description |
|-------|-------|-------------|
| `scoring_presets` | Platform | 4 industry presets (GENERIC, COMMODITIES_TRADING, FINANCIAL_SERVICES, INSURANCE) |
| `tenant_scoring_configs` | Tenant (RLS) | Per-tenant weights + thresholds + cooldown. PK = `tenant_id`. |
| `tenant_scoring_config_history` | Tenant (RLS) | Audit trail for weight changes |
| `product_embeddedness_profiles` | Platform | Platform baseline 4-dim ratings per product (no RLS) |
| `tenant_subscription_embeddedness` | Tenant (RLS) | Tenant overrides + resolved scores per subscription |
| `vendor_risk_scores` | Tenant (RLS) | Cached 6-factor score per vendor (recomputed nightly) |
| `actionable_insights` | Tenant (RLS) | Rule output with cooldown, severity, and dismissal |

---

## Scoring Modules (`scoring/`)

All functions are **pure** (no DB access, no side effects):

| Module | Key function | Input → Output |
|--------|-------------|---------------|
| `weights.py` | `resolve_tenant_weights()` | `session, tenant_id` → `ResolvedTenantWeights` (DB bridge) |
| `risk.py` | `compute_risk()` | `RiskInputs, RiskWeights` → `RiskResult` |
| `embeddedness.py` | `compute_product_embeddedness()` | 4 rating codes → 0–12 score |
| `embeddedness.py` | `rollup_to_vendor()` | `list[SubscriptionRollupInput]` → `VendorEmbeddednessRollup` |
| `concentration.py` | `classify_concentration()` | `list[SubscriptionConcentrationInput]` → Blue/Yellow/Grey buckets |
| `quadrant.py` | `classify_quadrant()` | criticality + switching → `Quadrant` |
| `insights.py` | `run_all_rules()` | `TenantAnalyticsContext` → `list[InsightResult]` |

**25 insight rules** across 6 categories: OVERLAP, RENEWAL, CONCENTRATION, PRICING, USAGE, GOVERNANCE, EMBEDDEDNESS, RISK. Rule registry: `_ALL_RULES` in `insights.py`.

---

## How to Recompute a Tenant Manually

### Vendor risk scores

```python
# In a Python shell with DATABASE_URL set:
import asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from app.domains.portfolio_insights import service
import os

TENANT_ID = "ce000000-0000-0000-0000-000000000001"  # GETC

async def recompute():
    engine = create_async_engine(os.environ["DATABASE_URL"])
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as session:
        await session.execute(text(f"SET LOCAL app.current_tenant_id = '{TENANT_ID}'"))
        count = await service.recompute_all_vendor_risks_for_tenant(session, TENANT_ID)
        await session.commit()
        print(f"Recomputed {count} vendors")

asyncio.run(recompute())
```

### Actionable insights

```python
async def regen():
    async with factory() as session:
        await session.execute(text(f"SET LOCAL app.current_tenant_id = '{TENANT_ID}'"))
        n = await service.regenerate_insights_for_tenant(session, TENANT_ID)
        await session.commit()
        print(f"Inserted {n} new insights")

asyncio.run(regen())
```

### Via arq worker (fire-and-forget)

```python
# From any async context with access to the arq pool:
await arq_pool.enqueue_job("recompute_all_tenant_task",  tenant_id=TENANT_ID)
await arq_pool.enqueue_job("regenerate_insights_task", tenant_id=TENANT_ID)
```

### Via seed script (dev/staging only)

```bash
# Re-seeds GETC demo tenant including scoring config; then recompute manually above.
DATABASE_URL=... uv run python scripts/seed_test_data.py
```

---

## Development Notes

- **New insight rule:** define class with `code`, `insight_type`, `evaluate()`; append to `_ALL_RULES`; update `_INSIGHT_TYPE_MAP` in `service.py`; write ≥3 tests. See `CLAUDE.md`.
- **New scoring weight:** add to `tenant_scoring_configs` migration + `scoring_presets` seed; add field to `TenantScoringConfig` ORM + `ResolvedTenantWeights` dataclass; never hardcode as a module constant.
- **§18 acceptance greps** must pass before every PR — see `CLAUDE.md`.

---

## Performance (Session 3b)

**Query optimization indexes** added in migration `p70a1b2c3d4e5`, targeting the
hot paths identified by EXPLAIN ANALYZE across the 7 dashboard endpoints:

| Index | Table | Covers |
|-------|-------|--------|
| `ix_oa_tenant_active` | `overlap_analyses` | `(tenant_id, is_excluded) WHERE deleted_at IS NULL` |
| `ix_oa_sub_a` / `ix_oa_sub_b` | `overlap_analyses` | `(subscription_a_id)` / `(subscription_b_id)` |
| `ix_ur_tenant_sub` | `usage_records` | `(tenant_id, subscription_id)` |
| `ix_contracts_tenant_status` | `contracts` | `(tenant_id, contract_status) WHERE deleted_at IS NULL` |
| `ix_subs_contract_active` | `subscriptions` | `(contract_id) WHERE deleted_at IS NULL` |
| `ix_vrs_tenant_active` | `vendor_risk_scores` | `(tenant_id) WHERE deleted_at IS NULL` |

**Smoke test** — sequential single-user requests confirmed all 7 endpoints return
200 OK with no errors against a realistic-scale seed tenant (200 vendors, 800
subscriptions, 4800 usage records, 381 overlap analyses). Latency figures below
are single-user sequential measurements only — **not** concurrent load results.

| Endpoint | single-user p50 | single-user p95 |
|----------|----------------|----------------|
| GET /concentration | 56ms | 165ms |
| GET /risk-distribution | 59ms | 229ms |
| GET /risk-distribution/detail | 56ms | 194ms |
| GET /dependency-matrix | 57ms | 216ms |
| GET /clusters (segment) | 20ms | 28ms |
| GET /clusters (market_sector) | 24ms | 31ms |
| GET /insights | 7ms | 13ms |

**Concurrent load test deferred.** A proper test (locust, 10–20 concurrent users,
real uvicorn process) should be run before the first paying tenants are onboarded.
See `scripts/seed_load_test.py` for the seed data and `scripts/benchmark_endpoints.py`
for the sequential smoke harness.
