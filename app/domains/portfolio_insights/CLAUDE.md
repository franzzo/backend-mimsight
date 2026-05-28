# Portfolio Insights Domain — Architecture Rules

**Source of truth:** `Plan_Portfolio_Insights_Architecture_V1.md` (project root).
The plan doc governs everything below — in case of conflict, the plan doc wins.

---

## Scoring Module (`scoring/`)

### Pure functions only — no DB access

Every function in `scoring/` takes plain Python dataclasses and returns plain
dataclasses or scalars.  No ORM imports, no `AsyncSession` args (except
`weights.py::resolve_tenant_weights`, which is the designated DB bridge).

### Weight-constraint invariant

**No scoring weight or threshold may be a module-level constant.**
All weights (risk factor weights, rollup weights, thresholds, cutoffs) are
resolved at call time via `resolve_tenant_weights(session, tenant_id)`, which
reads `tenant_scoring_configs` and falls back to the GENERIC preset defined
in migration p65.  Hardcoded constants in scoring functions are bugs — they
silently override per-tenant configuration.

Approved module constants (stable product semantics, never tenant-specific):
- `CORE_OVERLAP_THRESHOLD`, `GREY_UTIL_THRESHOLD`, `CORE_UTIL_THRESHOLD` in `concentration.py`
- `HIGH_BAND`, `MEDIUM_BAND` in `embeddedness.py`
- `_MIN_CONFIDENCE = Decimal("30")` in `insights.py`

### Confidence band discipline (§8.5)

| Band | Severity | Verb |
|---|---|---|
| confidence ≥ 80 | HIGH | "Act now" / "Consolidate" |
| 50–79 | MEDIUM | "Review" / "Consider consolidating" |
| 30–49 | LOW | "Monitor" |
| < 30 | — | rule does NOT emit |

Every rule's `evaluate()` MUST guard `if confidence < _MIN_CONFIDENCE: continue / return []`
before appending a result.

### Cooldown is the service layer's responsibility

`insights.py::run_all_rules()` emits results without cooldown filtering.
Cooldown deduplication (skip a rule_code + primary_vendor_id pair already active
within `tenant_scoring_configs.insight_cooldown_days` days) lives in
`service.py::regenerate_insights_for_tenant`.  No rule class may call the DB.

### Rule registry

`_ALL_RULES` in `insights.py` is the canonical registry of all live rules.
Adding a rule requires:
1. Define the class with `code: str`, `insight_type: str`, and `evaluate()`.
2. Append an instance to `_ALL_RULES`.
3. Ensure `_INSIGHT_TYPE_MAP` in `service.py` covers the new `insight_type` key.
4. Write ≥ 3 unit tests (no-emit, low-confidence, high-confidence) in
   `tests/domains/portfolio_insights/scoring/test_insights.py`.

**Current rule count: 29 (25 original + 3 license/pricing rules added in restructuring + CrossSegmentOverlapSprawlRule).**

---

## Repository Layer

### Re-select rule (§18.1)

Every `create_*` and `upsert_*` function MUST re-SELECT after `session.flush()`.
`lazy="selectin"` relationships are only loaded via a SELECT — objects built in
Python and never fetched from DB will raise `MissingGreenlet` during Pydantic
serialization.

Acceptance grep (must return 0 lines):
```bash
grep -A2 "await session.flush()" backend/app/domains/portfolio_insights/repository.py \
  | grep "return " | grep -v "scalar_one\|scalar_one_or_none\|len("
```

### Never return `list[dict]` (§18.7)

All repository functions return typed `ApiResponseModel` subclasses or ORM model
instances — never `list[dict]`.  Raw SQLAlchemy `Row` attributes are typed as
`Any` by mypy, making field-type bugs undetectable.

### Cross-domain imports (§18.5)

`repository.py` MAY import models from other domains for SQL JOINs.
Every such import MUST be top-level (never inside a function) and carry a
`# cross-domain JOIN dependency` comment.

`service.py` MUST NOT import from other domains' `models.py`.  Call those
domains' `service.py` functions instead.

---

## Taxonomy field discipline (§18.3, §18.8, §18.9)

### No `.value` on taxonomy fields

`RatingLevel`, `usage_context`, and all `_override` columns are `Mapped[str]`.
Calling `.value` raises `AttributeError` at runtime and is invisible to mypy.

### Three-Layer Data Integrity for taxonomy-backed columns

| Column group | L1 (DB FK) | L2 (service) | L3 (deactivation guard) |
|---|---|---|---|
| `product_embeddedness_profiles.usage_context` | FK → taxonomy_usage_contexts | `validate_taxonomy_code()` | `reference_checks.py` |
| `product_embeddedness_profiles.*` (4 rating dims) | FK → taxonomy_rating_levels | `validate_taxonomy_codes()` | `reference_checks.py` |
| `tenant_subscription_embeddedness.usage_context` | FK → taxonomy_usage_contexts | `validate_taxonomy_code()` | `reference_checks.py` |
| `tenant_subscription_embeddedness.*_override` (4 cols) | FK → taxonomy_rating_levels | `validate_taxonomy_codes()` | `reference_checks.py` |

`resolved_*` cached columns are intentionally excluded from L3 — they are
derived, not user-input; they update automatically when a taxonomy code changes.

### Literal types — only for computed, bounded classifications (§18.9)

`Literal` in `schemas.py` is allowed only for:
- CHECK-constraint-enforced DB values (not user-extensible via taxonomy API), AND
- Produced by code (not input by users), AND
- Semantically bounded by the product

Approved: `RiskLevel`, `Quadrant`, `OpportunityPotential`, `InsightType`.
Forbidden: any field whose column is FK'd to a `taxonomy_*` table (`RatingLevel = str`).

---

## Refresh Strategy

### Two-pass nightly pipeline

```
02:00 UTC — nightly_portfolio_recompute    (all tenants, sequential)
             └── recompute_all_vendor_risks_for_tenant per tenant
                 └── recompute_vendor_risk per vendor
                     └── reads: subscriptions, overlaps, usage, governance, benchmarks
                     └── writes: vendor_risk_scores (upsert)

03:00 UTC — nightly_portfolio_insight_regen (all tenants, sequential)
             └── regenerate_insights_for_tenant per tenant
                 └── load_tenant_analytics_context (6 snapshot queries)
                 └── run_all_rules (pure — no DB)
                 └── expire stale rows (expires_at = now() for rows > cooldown_days)
                 └── insert new rows (cooldown dedup applied)
```

### Write-path triggers (fire-and-forget)

Inline `.delay()` equivalents using arq pool `enqueue_job`:
- After `POST/PUT` subscription_embeddedness → `recompute_vendor_risk_task`
- After renewal milestone creation → `recompute_vendor_risk_task`
- After new overlap analysis → `recompute_vendor_risk_task` (both vendors)
- After scoring config update → `recompute_all_tenant_task`

### Insight expiry vs dismissal

- **Dismissed:** user action; row excluded from `list_active_insights`; audit-visible.
- **Expired:** set by `regenerate_insights_for_tenant`; rows older than
  `cooldown_days` that were neither acknowledged nor dismissed get `expires_at = now()`.
  Expired rows are also excluded from `list_active_insights` (filter:
  `expires_at IS NULL OR expires_at > NOW()`).

---

## Raw SQL param casts (§18.4)

Never write `:param_name::type` in `text()` queries — SQLAlchemy silently skips
the substitution and asyncpg raises `syntax error at or near ":"`.

```python
# WRONG
text("WHERE tenant_id = :tid::uuid")

# RIGHT
text("WHERE tenant_id = CAST(:tid AS uuid)")
# or
text("WHERE tenant_id = :tid").bindparams(bindparam("tid", type_=PGUUID(as_uuid=True)))
```

---

## Legacy data (§20)

`vendor_products.embeddedness_indicators` (legacy `VARCHAR(50)[]`) and
`taxonomy_embeddedness_indicators` (7 legacy rows) MUST NOT be read or written
by any code in this domain.  Embeddedness reads come only from:
- `tenant_subscription_embeddedness.resolved_*` (tenant scope)
- `product_embeddedness_profiles` (platform scope)

Acceptance grep (must return 0 lines):
```bash
grep -rn "embeddedness_indicators" backend/app/domains/portfolio_insights/
```

---

**Last Updated:** 2026-04-24 · **Session:** 3a
