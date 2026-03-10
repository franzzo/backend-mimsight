# Taxonomy Domain — Architecture Rules

## The 9 Dimensions Live in the DB, Not in Code

Taxonomy dimensions are managed via `app/domains/taxonomy/` tables and the `/taxonomy/` API.
**Never add a Python enum for these.** New values are added by PLATFORM_ADMIN — no code change needed.

| Dimension | DB Table | Repo Function |
|---|---|---|
| Vendor Type | `taxonomy_vendor_types` | `taxonomy_repo.list_vendor_types()` |
| Market Segment | `taxonomy_segments` | `taxonomy_repo.list_segments()` |
| Subsegment | `taxonomy_subsegments` | `taxonomy_repo.list_subsegments()` |
| Product Category | `taxonomy_product_categories` | `taxonomy_repo.list_product_categories()` |
| Delivery Method | `taxonomy_delivery_methods` | `taxonomy_repo.list_delivery_methods()` |
| Pricing Model | `taxonomy_pricing_models` | `taxonomy_repo.list_pricing_models()` |
| Product Criticality | `taxonomy_criticalities` | `taxonomy_repo.list_criticalities()` |
| Embeddedness Indicator | `taxonomy_embeddedness` | `taxonomy_repo.list_embeddedness_indicators()` |
| Usage Context | `taxonomy_usage_contexts` | `taxonomy_repo.list_usage_contexts()` |

Only remaining enum: `SwitchingDifficulty` (no taxonomy table, used in schema validation).

---

## Pattern Rules

**Model fields:** `Mapped[str]` (or `Mapped[str | None]`) — never `Mapped[SomeTaxonomyEnum]`.

**Pattern A — Loaders:** Store as plain `str` directly. `Vendor.vendor_type = row.vendor_type`
(not `VendorType(row.vendor_type)`).

**Pattern B — Validators:** Pre-load live codes once per batch via async repo call.
Pass `frozenset[str]` to the synchronous per-row validator. Never use module-level frozensets.
```python
valid_vendor_types = frozenset(r.code for r in await taxonomy_repo.list_vendor_types(session))
```

**Pattern C — Templates:** `VENDOR_CATALOG`, `PRODUCT_CATALOG`, `VENDOR_SWITCHING_CONDITIONS`
are registered in `TAXONOMY_TEMPLATE_FACTORIES` (not `TEMPLATE_REGISTRY`). Column lists are
built at request time from live taxonomy values — never hardcode taxonomy codes in `ColumnDef`.

**Pattern D — Seeds:** Plain string literals only. `vendor_type="PURE_PLAY_COMMODITY"`
(not `VendorType.PURE_PLAY_COMMODITY`).

---

## The One Discipline That Keeps DB Taxonomy Safe

Because taxonomy values are managed by platform admins at runtime (not in code), there are no
Python enum types to catch mistakes at compile time. The entire type safety of this architecture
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
grep -r "VendorType\|MarketSegment\|UsageContext\|VendorSubsegment\|ProductCriticality\|EmbeddednessIndicator\|ProductCategory\|DeliveryMethod\|PricingModel" backend/app/ \
  | grep -v "Taxonomy" | grep -v "^Binary" | grep -v ".pyc"
# Must return 0 lines

# Check 2: No stale .value calls on taxonomy fields (fossils from pre-migration enum era)
grep -rn "\.product_category\.value\|\.vendor_type\.value\|\.primary_segment\.value\|\.delivery_method\.value\|\.pricing_model\.value\|\.product_criticality\.value\|\.embeddedness\.value\|\.usage_context\.value\|\.product_subsegment\.value" backend/app/
# Must return 0 lines
```

Check 1 catches enum class references. Check 2 catches instance `.value` calls — a different
failure mode that Check 1 structurally cannot see.
