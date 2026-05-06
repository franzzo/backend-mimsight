# Taxonomy Domain — Architecture Rules

## The 11 Dimensions Live in the DB, Not in Code

Taxonomy dimensions are managed via `app/domains/taxonomy/` tables and the `/taxonomy/` API.
**Never add a Python enum for these.** New values are added by PLATFORM_ADMIN — no code change needed.

| Dimension | DB Table | Repo Function |
|---|---|---|
| Vendor Category | `taxonomy_categories` | `taxonomy_repo.list_vendor_categories()` |
| Market Segment | `taxonomy_segments` | `taxonomy_repo.list_segments()` |
| Subsegment | `taxonomy_subsegments` | `taxonomy_repo.list_subsegments()` |
| Product Category | `taxonomy_product_categories` | `taxonomy_repo.list_product_categories()` |
| Delivery Method | `taxonomy_delivery_methods` | `taxonomy_repo.list_delivery_methods()` |
| Pricing Model | `taxonomy_pricing_models` | `taxonomy_repo.list_pricing_models()` |
| Product Criticality | `taxonomy_criticalities` | `taxonomy_repo.list_criticalities()` |
| Dependency Type | `taxonomy_dependency_types` | `taxonomy_repo.list_dependency_types()` |
| Embeddedness Indicator | `taxonomy_embeddedness_indicators` | `taxonomy_repo.list_embeddedness_indicators()` |
| Usage Context | `taxonomy_usage_contexts` | `taxonomy_repo.list_usage_contexts()` |
| Update Frequency | `taxonomy_update_frequencies` | `taxonomy_repo.list_update_frequencies()` |

Only remaining enum: `SwitchingDifficulty` (no taxonomy table, used in schema validation).

---

## Pattern Rules

**Model fields:** `Mapped[str]` (or `Mapped[str | None]`) — never `Mapped[SomeTaxonomyEnum]`.

**Pattern A — Loaders:** Store as plain `str` directly. `Vendor.vendor_type = row.vendor_type`
(not `VendorType(row.vendor_type)`).

**Pattern B — Validators:** Pre-load live codes once per batch via async repo call.
Pass `frozenset[str]` to the synchronous per-row validator. Never use module-level frozensets.
```python
valid_vendor_categories = frozenset(r.code for r in await taxonomy_repo.list_vendor_categories(session))
```

**Pattern C — Templates:** `VENDOR_CATALOG`, `PRODUCT_CATALOG`, `VENDOR_SWITCHING_CONDITIONS`
are registered in `TAXONOMY_TEMPLATE_FACTORIES` (not `TEMPLATE_REGISTRY`). Column lists are
built at request time from live taxonomy values — never hardcode taxonomy codes in `ColumnDef`.

**Pattern D — Seeds:** Plain string literals only. `vendor_type="PURE_PLAY_COMMODITY"`
(not `VendorType.PURE_PLAY_COMMODITY`).

---

## Three-Layer Data Integrity Stack

Taxonomy ↔ vendor/product integrity is enforced at three independent layers:

**Layer 1 — DB FK constraints (migration p48a1b2c3d4e5)**
All 10 scalar taxonomy-backed columns have `ON DELETE RESTRICT` FK constraints to their
respective taxonomy tables. The DB rejects any write with a non-existent code and blocks
deletion of any taxonomy code that is referenced by vendor/product rows.

| Table | Column | References |
|---|---|---|
| `vendors` | `vendor_type` | `taxonomy_categories(code)` |
| `vendors` | `primary_segment` | `taxonomy_segments(code)` |
| `vendors` | `pricing_by_market_data` | `taxonomy_pricing_models(code)` |
| `vendors` | `pricing_by_terminal` | `taxonomy_pricing_models(code)` |
| `vendors` | `pricing_by_region` | `taxonomy_pricing_models(code)` |
| `vendors` | `pricing_by_enterprise` | `taxonomy_pricing_models(code)` |
| `vendor_products` | `product_category` | `taxonomy_product_categories(code)` |
| `vendor_products` | `product_subsegment` | `taxonomy_subsegments(code)` |
| `vendor_products` | `product_criticality` | `taxonomy_criticalities(code)` |
| `vendor_products` | `update_frequency` | `taxonomy_update_frequencies(code)` |
| `vendor_switching_difficulty_conditions` | `usage_context` | `taxonomy_usage_contexts(code)` |

Array columns (`delivery_method`, `embeddedness_indicators`) cannot carry Postgres FK
constraints natively. They are enforced at all three layers:
- **L1 (DB):** A BEFORE INSERT OR UPDATE trigger (`trg_validate_vendor_product_taxonomy_arrays`,
  added in migration p53) rejects any row whose array values are absent or inactive in the
  corresponding taxonomy table.
- **L2 (service):** `taxonomy_service.validate_taxonomy_codes()` fires on every API write.
- **L3 (deactivation guard):** `app/shared/reference_checks.py` blocks deactivation of any
  code still referenced by a product row.

Note: `secondary_segments` was formerly an ARRAY column. It is now a proper junction
table (`vendor_secondary_segments`) with full FK enforcement at the DB layer (migration p52).
It no longer requires L2/L3 coverage for integrity — the DB enforces it directly.

**Layer 2 — Service-layer write validation**
`taxonomy_service.validate_taxonomy_code()` and `validate_taxonomy_codes()` fire on every
create and update through the API — for both scalar and array fields.

**Layer 3 — Deactivation guard**
`app/shared/reference_checks.py` scans both scalar columns and array columns (using Postgres
`ANY()`) before any taxonomy code can be deactivated. A code cannot be deactivated while any
vendor, product, or switching condition references it.

---

## Taxonomy code is immutable once created

`code` is set at CREATE time only — it is never present in any `*Update` schema. It cannot be
changed via the API. After migration p48, it also cannot be changed via direct DB write if any
vendor/product row references it (DB FK blocks the UPDATE).

`label`, `description`, and `display_order` are freely changeable at any time with zero impact
on vendor/product rows — those rows store only the `code`, never the label.

---

## The One Discipline That Keeps Aggregation Queries Safe

Because taxonomy values are managed by platform admins at runtime (not in code), there are no
Python enum types to catch mistakes at compile time. The type safety of aggregation queries
rests on one rule:

**Every aggregation query that touches a taxonomy field MUST return a typed `ApiResponseModel`
subclass — never `list[dict]`.**

When a platform admin adds a new `product_category` value, Pydantic validates it flows through
correctly at construction time. When an engineer writes a new aggregation, the typed schema makes
field-type mistakes loud immediately — not silently in production.

`list[dict]` breaks this guarantee completely: mypy treats raw SQLAlchemy `Row` attributes as
`Any`, so any field access (including stale `.value` calls) passes static analysis without error.
The bug is only caught when a real user hits the endpoint with real data.

**Pattern for every aggregation touching taxonomy fields:**
```python
# schemas.py — define the typed contract
class MyAggregationRead(ApiResponseModel):
    product_category: str  # plain str, never an enum, never .value

# repository.py — construct typed models, never raw dicts
return [MyAggregationRead(product_category=row.product_category, ...) for row in rows]

# router.py — declare the contract to FastAPI
@router.get("/endpoint", response_model=list[MyAggregationRead])
```

---

## Aggregation Queries — Never Call `.value` on Taxonomy Fields

Taxonomy fields are `Mapped[str]` — already plain strings from the DB.
Calling `.value` raises `AttributeError: 'str' object has no attribute 'value'` at runtime,
and is invisible to mypy because raw aggregation `Row` attributes are typed as `Any`.

---

## Acceptance Criteria

Before completing any session touching taxonomy:

```bash
# Check 1: No stale enum class name references
grep -r "VendorType\|MarketSegment\|UsageContext\|VendorSubsegment\|ProductCriticality\|EmbeddednessIndicator\|ProductCategory\|DeliveryMethod\|PricingModel\|UpdateFrequency" backend/app/ \
  | grep -v "Taxonomy" | grep -v "^Binary" | grep -v ".pyc"
# Must return 0 lines

# Check 2: No stale .value calls on taxonomy fields (fossils from pre-migration enum era)
grep -rn "\.product_category\.value\|\.vendor_type\.value\|\.primary_segment\.value\|\.delivery_method\.value\|\.pricing_model\.value\|\.product_criticality\.value\|\.embeddedness\.value\|\.usage_context\.value\|\.product_subsegment\.value" backend/app/
# Must return 0 lines
```

Check 1 catches enum class references. Check 2 catches instance `.value` calls — a different
failure mode that Check 1 structurally cannot see.
