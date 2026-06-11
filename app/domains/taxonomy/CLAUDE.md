# Taxonomy Domain — Architecture Rules

## The 16 Dimensions Live in the DB, Not in Code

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
| Embeddedness Indicator | `taxonomy_embeddedness_indicators` | `taxonomy_repo.list_embeddedness_indicators()` |
| Usage Context | `taxonomy_usage_contexts` | `taxonomy_repo.list_usage_contexts()` |
| Update Frequency | `taxonomy_update_frequencies` | `taxonomy_repo.list_update_frequencies()` |
| Dependency Type | `taxonomy_dependency_types` | `taxonomy_repo.list_dependency_types()` |
| Market Sector | `taxonomy_market_sectors` | `taxonomy_repo.list_market_sectors()` |
| Region | `taxonomy_regions` | `taxonomy_repo.list_regions()` |
| Rating Level | `taxonomy_rating_levels` | `taxonomy_repo.list_rating_levels()` |
| Capability | `taxonomy_capabilities` | `taxonomy_repo.list_capabilities()` |
| **Market Hub** | **`taxonomy_market_hubs`** | **`taxonomy_repo.list_market_hubs()`** |
| **License Structure** | **`taxonomy_license_structures`** | **`taxonomy_repo.list_license_structures()`** |
| **Regulatory Relevance** | **`taxonomy_regulatory_relevance`** | **`taxonomy_repo.list_regulatory_relevance()`** |
| **Benchmark Accreditation** | **`taxonomy_benchmark_accreditations`** | **`taxonomy_repo.list_benchmark_accreditations()`** |

**Note — Data Type (`taxonomy_data_types`):** Managed through the same taxonomy CRUD stack
but defined in `shared/reference_data.py` as `DataType`, imported as `TaxonomyDataType`
in `taxonomy/models.py`. Not counted as a standalone taxonomy domain dimension.

**Market Hub notes (migrations p150, p151):**
- Introduced in p150 as `taxonomy_market_hubs` — 153 entries seeded covering all geographic markets, financial market hubs, and exchange venues needed for product coverage.
- Replaces `taxonomy_geographic_markets` (dropped in p151). Model: `TaxonomyMarketHub` in `taxonomy/models.py`.
- `region_code` FK → `taxonomy_regions.code` — provides broad parent region for each hub.
- Coverage refs use `market_hub_code` (code string FK, ON DELETE RESTRICT) — deactivation guard wired via `check_taxonomy_code_references["market_hubs"]`.
- Coverage junction: `product_market_coverages`. Column `market_hub_code` FK → `taxonomy_market_hubs(code)`.
- `OverlapDimension.MARKET`. `overlap_analyses.market_overlap_pct`.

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

## Aggregation Query Rules

Because taxonomy values are managed by platform admins at runtime (not in code), there are no
Python enum types to catch mistakes at compile time. Two rules enforce type safety:

**Rule 1 — Always return `ApiResponseModel`, never `list[dict]`.**
`list[dict]` makes mypy treat all SQLAlchemy `Row` attributes as `Any` — field-type bugs pass
static analysis silently and only surface when a real user hits the endpoint with real data.

**Rule 2 — Never call `.value` on taxonomy fields.**
Taxonomy fields are `Mapped[str]` — already plain strings from the DB. Calling `.value` raises
`AttributeError: 'str' object has no attribute 'value'` at runtime, invisible to mypy.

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

## Migration History

When adding a new taxonomy value, follow the p51 pattern with `ON CONFLICT (code) DO NOTHING` and append a row to this table.

`p34a1b2c3d4e5` is the **last bootstrap DML migration** for `roles`, `tenants`, and `user_accounts` — no future migration may INSERT into those tables.

| Migration | What it seeds | Table(s) |
|---|---|---|
| `p31a1b2c3d4e5` | 7 system roles | `roles` |
| `p32a1b2c3d4e5` | platform tenant + config + admin user | `tenants`, `tenant_configurations`, `user_accounts` |
| `p33a1b2c3d4e5` | platform admin password hash fix | `user_accounts` |
| `p34a1b2c3d4e5` | DATA_USER role (8th role) | `roles` |
| `p0a1b2c3d4e5` | **NO-OP** — vendor data moved to Tier 2 ingestion pipeline | *(nothing)* |
| `p25a1b2c3d4e5` | taxonomy gap fixes: subsegments (vendorsubsegment enum, 34 values), pricing model enum extensions (MODULE_BASED, BENCHMARK_LICENSING, DATA_FEED_LICENSING, REGIONAL_BASED), usagecontext enum (8 values), vendor pricing dimension columns | `taxonomy_subsegments`, `vendors`, `vendor_products` |
| `p30a1b2c3d4e5` | taxonomy gap fixes: METALS_MINING segment, METALS_COST_CURVES + CARBON_MARKETS subsegment parent fix, 5 product categories (FORWARD_CURVES, SATELLITE_DERIVED_METRICS, COST_CURVES, TRANSACTION_DATA, AI_ANALYTICS), USAGE_BASED pricing model | `taxonomy_segments`, `taxonomy_subsegments`, `taxonomy_product_categories`, `taxonomy_pricing_models` |
| `p45a1b2c3d4e5` | MISSION_CRITICAL + IMPORTANT criticality levels (required by PRODUCT_CATALOG ingestion validation) | `taxonomy_criticalities` |
| `p49a1b2c3d4e5` | taxonomy_market_sectors table + 19 values (Layer C); taxonomy_regions table + 5 values (Layer D); BROKERS_AND_ANALYTICS vendor type (renames ANALYTICS_PLATFORM); drops orphaned vendortype PG enum | `taxonomy_market_sectors` *(new)*, `taxonomy_regions` *(new)*, `taxonomy_vendor_types` *(renamed to `taxonomy_categories` in p52)*, `vendors` |
| `p50a1b2c3d4e5` | UPSTREAM segment; TEXT_MESSAGE delivery method; RISK_MANAGEMENT criticality; COUNTERPARTY_CONTRACT embeddedness indicator; BIWEEKLY + YEARLY updatefrequency enum values; FK constraints on vendor_products.pricing_model + taxonomy_subsegments.segment_code; varchar(50→100) expansion on FK-referencing columns; geography_regions taxonomy bridge column | `taxonomy_segments`, `taxonomy_delivery_methods`, `taxonomy_criticalities`, `taxonomy_embeddedness_indicators`, `vendor_products`, `vendors`, `geography_regions` |
| `p51a1b2c3d4e5` | ALL_COMMODITIES + ALL_FINANCIALS market sectors; 8 subsegments (FREIGHT_RATES, OIL_FLOWS, LNG_FLOWS, BIOREFINERY_MONITORING, ENERGY_TRANSITION, SHIPPING_NEWS, MACROECONOMICS, COMMODITY_RESEARCH); HISTORICAL_ARCHIVES delivery method; ONE_YEAR_FORWARD + TWO_YEAR_FORWARD updatefrequency enum values | `taxonomy_market_sectors`, `taxonomy_subsegments`, `taxonomy_delivery_methods` |
| `p55a1b2c3d4e5` | CSV label alignment (CSV = master source of truth): 4 new data_types (FORWARD_CURVES, SATELLITE_DERIVED_METRICS, COST_CURVES, TRANSACTION_DATA); label fixes on 3 data_types (PRICE_MARKET_FORECASTS→"Forecast Models", ANALYTICS_TOOLS→"AI Analytics", HISTORICAL_DATA→"Historical Archives"); CRUDE_PRODUCTS market_sector label → "Oil"; REFINERY_MONITORING subsegment reclassified to FLOWS_PHYSICAL_INTELLIGENCE; 5 segment label fixes (Price Reporting, Cross-Asset Terminal, Chemicals & Downstream, Power & Gas, Shipping & Freight); 4 delivery_method label fixes (UI Platform, PDF Research, Excel Plug-in, Email); 2 pricing_model label fixes (Seat-Based, Data Feed License) | `taxonomy_data_types`, `taxonomy_market_sectors`, `taxonomy_subsegments`, `taxonomy_segments`, `taxonomy_delivery_methods`, `taxonomy_pricing_models` |
| `p56a1b2c3d4e5` | RESEARCH_REPORTS data_type label → "Research Reports" (CSV master source fix) | `taxonomy_data_types` |
| `p77a1b2c3d4e5` | Embeddedness scoring weights: adds `numeric_value` (0–100) to `taxonomy_embeddedness_indicators`; seeds platform default weights for all 8 stakeholder codes; soft-retires STANDALONE; inserts USED_IN_DAILY_OPERATIONS + USED_AS_REFERENCE; creates `tenant_embeddedness_weight_overrides` (tenant-scope, RLS) for two-tier weight override pattern | `taxonomy_embeddedness_indicators`, `tenant_embeddedness_weight_overrides` *(new)* |
| `p78a1b2c3d4e5` | Adds FK constraints on `created_by`/`updated_by` → `user_accounts(user_id)` for `tenant_embeddedness_weight_overrides` — omitted from p77, inconsistent with all other tenant-scoped tables | `tenant_embeddedness_weight_overrides` |
| `p79a1b2c3d4e5` | Phase 1b: `product_embeddedness_ratings` junction table (platform-scope) — one H/M/L rating per product per embeddedness indicator; old `product_embeddedness_profiles` table stays alive during transition | `product_embeddedness_ratings` *(new)* |
| `p80a1b2c3d4e5` | Phase 1c: `taxonomy_dependency_types` table + 8 seed codes; migrates `subscription_dependencies.dependency_type` and `criticality` from PG ENUM to VARCHAR FK | `taxonomy_dependency_types` *(new)*, `subscription_dependencies` |
| `p81a1b2c3d4e5` | Phase 1d: `tenant_criticality_weight_overrides` table (tenant-scope, RLS) — sparse tenant overrides for criticality scoring weights | `tenant_criticality_weight_overrides` *(new)* |
| `p82a1b2c3d4e5` | Phase 1e: adds nullable `criticality_override` VARCHAR FK → `taxonomy_criticalities` column to `subscriptions` | `subscriptions` |
| `p86a1b2c3d4e5` | Captures 8 taxonomy labels changed via /taxonomy/ API but missing from migration chain: 5 segment labels (FUNDAMENTAL_ENERGY→"Fundamental Data", FLOWS_PHYSICAL_INTELLIGENCE→"Physical Flows", ALTERNATIVE_SATELLITE→"Satellite Analytics", DERIVATIVES_RISK_ANALYTICS→"Derivatives & Risk", NICHE_REGIONAL→"Specialised/Alternative"); 3 vendor category labels (PURE_PLAY_COMMODITY→"Pure Commodity Play", NICHE_SPECIALIST→"Niche/Specialized", EXCHANGE→"Exchanges (Direct Data)") | `taxonomy_segments`, `taxonomy_categories` |
| `p97a1b2c3d4e5` | **Phase 1 taxonomy restructure — promotes `geographies` into taxonomy system.** Adds lifecycle columns (`region_code` FK → `taxonomy_regions.code`, `is_active`, `description`, `display_order`, `deleted_at`, `created_at`, `updated_at`) to `geographies`. Backfills `region_code` from `geography_regions` bridge. Fixes AMERICAS→GLOBAL drift (Brazil → LATIN_AMERICA). Drops `geography_regions` bridge table. Adds `/taxonomy/pricing-markets` CRUD API. | `geographies` *(structural)*, `geography_regions` *(dropped)* |
| `p98a1b2c3d4e5` | **Phase 2 rename sweep — complete geography → pricing_market rename.** Renames table `geographies` → `taxonomy_pricing_markets`; columns `geography_id/code/name` → `id/code/label`. Renames `product_geography_coverages` → `product_market_coverages`; column `geography_id` → `pricing_market_id`. Renames `overlap_analyses.geography_overlap_pct` → `market_overlap_pct`. Adds `MARKET` to `overlapdimension` Postgres enum; migrates existing `GEOGRAPHY` rows to `MARKET`. `Geography` class fully removed from `shared/reference_data.py`; `TaxonomyPricingMarket` defined directly in `taxonomy/models.py`. | `taxonomy_pricing_markets` *(renamed)*, `product_market_coverages` *(renamed)*, `overlap_analyses`, `overlap_coverage_details`, `overlapdimension` *(enum extended)* |
| `p103a1b2c3d4e5` | **Gap 1 — Add taxonomy_license_structures + vendor_products.license_structure FK.** 5 seed codes (NAMED_USER, CONCURRENT_USER, ENTERPRISE_WIDE, DEPARTMENTAL, PROJECT_BASED). Nullable FK on vendor_products.license_structure ON DELETE RESTRICT. | `taxonomy_license_structures` *(new)*, `vendor_products` |
| `p104a1b2c3d4e5` | **Gap 2 — Add taxonomy_regulatory_relevance + subscriptions.regulatory_relevance FK.** 6 seed codes (NONE, EMIR, MIFID_II, REMIT, IOSCO_PRA, MULTI_REGULATORY). Nullable FK on subscriptions.regulatory_relevance ON DELETE RESTRICT. No new RLS policy — subscriptions already has RLS. | `taxonomy_regulatory_relevance` *(new)*, `subscriptions` |
| `p105a1b2c3d4e5` | **Gap 3 — Add taxonomy_benchmark_accreditations + vendor_products.benchmark_accreditation FK.** 4 seed codes (NON_REGULATED, IOSCO_COMPLIANT, EU_BMR_REGULATED, MULTI_ACCREDITED). Nullable FK on vendor_products.benchmark_accreditation ON DELETE RESTRICT. | `taxonomy_benchmark_accreditations` *(new)*, `vendor_products` |
| `p106a1b2c3d4e5` | **Structural Error 1 fix — soft-deactivate ENTERPRISE_LICENSE in taxonomy_pricing_models.** Migrates the 2 affected vendor_products rows (Bloomberg Data License, Wood Mackenzie Lens) to license_structure=ENTERPRISE_WIDE; clears pricing_model. Zero data lost. | `taxonomy_pricing_models`, `vendor_products` |
| `p107a1b2c3d4e5` | **Structural Error 2 fix — soft-deactivate HISTORICAL_ARCHIVES in taxonomy_delivery_methods.** Data content type, not a delivery channel. Zero products reference it. Equivalent concept exists as HISTORICAL_DATA in taxonomy_data_types. | `taxonomy_delivery_methods` |
| `p110a1b2c3d4e5` | **Contamination cleanup — DELETE 17 non-geographic entries from taxonomy_pricing_markets.** Removes: 11 commodity benchmark hubs (TTF, HENRY_HUB, CUSHING_WTI, LME_LONDON, NBP, JKM_ASIA, QATAR_LNG, ESPO, URALS, NWE_CHEMICALS, EUROPEAN_POWER), 3 exchange venues (COMEX_NYMEX, CBOT_CHICAGO, SHFE_SHANGHAI), 3 geographic zones (NORTH_SEA, MEDITERRANEAN, FREIGHT_GLOBAL). All had zero usage in product_market_coverages. | `taxonomy_pricing_markets` |
| `p111a1b2c3d4e5` | **Rename taxonomy_pricing_markets → taxonomy_geographic_markets + swap UUID FK → code FK.** Renames table. Adds `geographic_market_code VARCHAR(100)` to `product_market_coverages`, backfills from code, sets NOT NULL, adds FK ON DELETE RESTRICT. Drops old `pricing_market_id UUID` column and FK. Replaces partial unique index. | `taxonomy_geographic_markets` *(renamed)*, `product_market_coverages` |
| `p112a1b2c3d4e5` | **Fix taxonomy_geographic_markets.code column width VARCHAR(50) → VARCHAR(100).** Pre-existing drift from p97; all other taxonomy code columns are VARCHAR(100). Safe — all existing codes are well under 50 chars. | `taxonomy_geographic_markets` |
| `p113a1b2c3d4e5` | **Rename stale taxonomy_pricing_markets_* index and constraint names.** p111 RENAME TABLE preserved old names. Renames PK, UNIQUE, and FK constraint to taxonomy_geographic_markets_* equivalents. | `taxonomy_geographic_markets` |
| `p114a1b2c3d4e5` | *(Non-taxonomy)* Cluster graph schema: adds nucleus columns to `overlap_clusters`, creates `overlap_cluster_pairs` join table, GIN index on subscription_ids. | `overlap_clusters`, `overlap_cluster_pairs` *(new)* |
| `p115a1b2c3d4e5` | *(Non-taxonomy)* Add `score_delta` nullable column to `overlap_analyses` for trend chip display. | `overlap_analyses` |
| `p116a1b2c3d4e5` | *(Non-taxonomy)* Add `SESSIONS_PER_WEEK` to `usagetype` PostgreSQL enum (non-transactional ALTER TYPE). | `usagetype` *(enum)* |
| `p117a1b2c3d4e5` | *(Non-taxonomy)* Backfill `overlap_coverage_details`: rename stale `GEOGRAPHY` dimension value → `MARKET` in existing rows missed by p98. | `overlap_coverage_details` |
| `p118a1b2c3d4e5` | *(Non-taxonomy)* Replace `overlapdimension` PostgreSQL enum to remove stale `GEOGRAPHY` value. Creates new enum type, migrates column, drops old type, renames. | `overlapdimension` *(enum)* |
| `p119a1b2c3d4e5` | **Seed 2 missing pricing model codes and 3 missing license structure codes.** Pricing models: HYBRID (display_order=11), EXCHANGE_REDISTRIBUTOR_FEE (display_order=12). License structures: INTERNAL_USE_ONLY (display_order=6), REDISTRIBUTION_LICENSE (display_order=7), MACHINE_READABLE_LICENSE (display_order=8). Gaps identified by real-world commodities trading industry validation. | `taxonomy_pricing_models`, `taxonomy_license_structures` |
| `p120a1b2c3d4e5` | **Fix vendors.pricing_by_* downstream refactoring gap.** p106 soft-deactivated ENTERPRISE_LICENSE and cleaned vendor_products but missed vendors. NULLs out all 19 stale ENTERPRISE_LICENSE values across pricing_by_enterprise/market_data/region/terminal. Also widens those 4 columns VARCHAR(50) → VARCHAR(100) to match taxonomy FK standard. | `vendors` |
| `p121a1b2c3d4e5` | **Add vendors.license_structure column.** Captures vendor's primary commercial licensing framework arrangement at the vendor level, independent of per-product license terms. Nullable FK → taxonomy_license_structures(code) ON DELETE RESTRICT. Also adds license_structure to ingestion VENDOR_CATALOG template (validator, loader, row_model, template ColumnDef, ingestion service). | `vendors` |
| `p122a1b2c3d4e5` | **Add subscriptions.pricing_model and subscriptions.license_structure columns.** Tenant-negotiated actuals at subscription level, mirroring criticality_override (p82) pattern. NULL = inherit product catalog default. Nullable FKs → taxonomy_pricing_models and taxonomy_license_structures ON DELETE RESTRICT. Adds L2 taxonomy validation in contracts/service.py; adds Subscription to reference_checks.py for both dimensions. | `subscriptions` |
| `p134a1b2c3d4e5` | **Add pricing_model + license_structure snapshot columns to spend_forecasts; add scoping dimensions to budget_allocations.** spend_forecasts: SET NULL FKs — snapshot effective values at forecast-compute time so history survives subscription renegotiation. budget_allocations: RESTRICT FKs — enables segmented budget lines by pricing class. Replaces 2 partial unique indexes with 4 (base + segmented cases). Adds L2 taxonomy validation in budget/service.py; adds SpendForecast to reference_checks.py for both dimensions. | `spend_forecasts`, `budget_allocations` |
| *(API, no migration)* | **BENCHMARK_LICENSE added to taxonomy_license_structures via /taxonomy/ API** after p119. display_order=9. Not captured in a migration — added at runtime by PLATFORM_ADMIN. | `taxonomy_license_structures` |
| `p141a1b2c3d4e5` | **Reactivate SATELLITE_DERIVED_METRICS and COST_CURVES in taxonomy_product_categories.** Both seeded in p30 and subsequently soft-deleted, leaving them inactive while referenced by live catalogue data. COST_CURVES: referenced by CRU Cost Curves product (FK allowed insert since ON DELETE RESTRICT only blocks hard deletes). SATELLITE_DERIVED_METRICS: required for Kayrros satellite analytics products. FORWARD_CURVES and TRANSACTION_DATA remain soft-deleted — no live rows reference them. | `taxonomy_product_categories` |
| `p142a1b2c3d4e5` | *(Non-taxonomy)* Drop `vendors.pricing_by_market_data`, `pricing_by_terminal`, `pricing_by_region`, `pricing_by_enterprise` columns. These 4 pricing dimension columns were widened to VARCHAR(100) in p120 and soft-zeroed in p120; now fully removed as unused dead weight after the commercial pricing model restructure. | `vendors` |
| `p143a1b2c3d4e5` | **Seed 4 subsegment gaps identified during Argus Media vendor seeding.** COAL_BENCHMARKS → BENCHMARK_PRICE_REPORTING (display_order 110); FERTILIZER_MARKETS → CHEMICALS_DOWNSTREAM (111); BATTERY_MATERIALS → METALS_MINING (112); GREEN_ENERGY_CERTIFICATES → FUNDAMENTAL_ENERGY (113). | `taxonomy_subsegments` |
| `p144a1b2c3d4e5` | **Seed 2 missing geographic market codes: RUSSIA_CIS and MIDDLE_EAST.** Gaps identified during Argus Media seeding (Argus Eurasia Energy + Argus Ammonia). RUSSIA_CIS → region CIS_RUSSIA (display_order 9); MIDDLE_EAST → region MIDDLE_EAST (10). High-reuse additions needed across crude oil, gas, coal, metals, and fertilizer vendors. | `taxonomy_geographic_markets` |
| `p145a1b2c3d4e5` | *(Non-taxonomy commodity data)* Seed 3 missing commodity_categories (CARBON, POWER, NGL_LPG) and 5 missing system-managed commodities (EUA → CARBON; NBP_GAS → NATURAL_GAS; POWER_ELECTRICITY → POWER; FUEL_OIL → REFINED_PRODUCTS; LPG → NGL_LPG). Gaps identified during Braemar vessel-broking vendor seeding. | `commodity_categories`, `commodities` |
| `p146a1b2c3d4e5` | **Seed 2 subsegments + 5 geographic market codes for Cboe vendor seeding.** Subsegments: FX_MARKETS → FINANCIAL_MULTI_ASSET (display_order 114); INDEX_DATA → FINANCIAL_MULTI_ASSET (115). Geographic markets: US_EQUITIES_MARKETS → NORTH_AMERICA (11); EUROPE_EQUITIES_MARKETS → EUROPE (12); CANADA_EQUITIES_MARKETS → NORTH_AMERICA (13); AUSTRALIA_EQUITIES_MARKETS → ASIA_PACIFIC (14); GLOBAL_FX → GLOBAL (15). | `taxonomy_subsegments`, `taxonomy_geographic_markets` |
| `p147a1b2c3d4e5` | **Seed 2 product category codes + 2 subsegment codes for CME Group (parent) vendor seeding.** Product categories: CLEARING_SERVICE (display_order 160); HOSTING_INFRASTRUCTURE (170). Subsegments: OTC_CLEARING → DERIVATIVES_RISK_ANALYTICS (116); EXCHANGE_INFRASTRUCTURE → DERIVATIVES_RISK_ANALYTICS (117). | `taxonomy_product_categories`, `taxonomy_subsegments` |
| `p148a1b2c3d4e5` | **Seed 4 subsegment codes + 1 geographic market code for CME Group (CBOT) vendor seeding.** Subsegments: AGRICULTURAL_BENCHMARKS → BENCHMARK_PRICE_REPORTING (118); LIVESTOCK_MARKETS → BENCHMARK_PRICE_REPORTING (119); DAIRY_MARKETS → BENCHMARK_PRICE_REPORTING (120); TIMBER_MARKETS → BENCHMARK_PRICE_REPORTING (121). Geographic market: US_INTEREST_RATE_MARKETS → NORTH_AMERICA (display_order 16). | `taxonomy_subsegments`, `taxonomy_geographic_markets` |
| `p149a1b2c3d4e5` | **Seed 1 geographic market code + 1 system-managed commodity for CME Group (COMEX) vendor seeding.** Geographic market: TURKEY → EUROPE (display_order 17) — Turkey steel/ferrous scrap import market, required for HMS 80/20 Ferrous Scrap CFR Turkey (Platts TSI) product coverage. Commodity: MOLYBDENUM → BASE_METALS — Molybdenum, required for Molybdenum Oxide (Platts) Futures product coverage. | `taxonomy_geographic_markets`, `commodities` |
| `p150a1b2c3d4e5` | **Introduce taxonomy_market_hubs — 153-entry replacement for taxonomy_geographic_markets.** Creates `taxonomy_market_hubs` table (code, label, region_code FK → taxonomy_regions, display_order, is_active, soft-delete lifecycle columns). Seeds all 153 market hub codes covering geographic markets, financial market hubs, and exchange venues needed across the product catalogue. No RLS (platform-scope reference table). | `taxonomy_market_hubs` *(new)* |
| `p151a1b2c3d4e5` | **Pivot product_market_coverages from geographic_markets to market_hubs. Drop taxonomy_geographic_markets.** Drops unique partial index `uq_pmc_product_market_active`, FK `fk_pmc_geographic_market_code`, and index `ix_product_market_coverages_geographic_market_code`. Renames column `geographic_market_code` → `market_hub_code`. Adds FK `fk_pmc_market_hub_code` → `taxonomy_market_hubs(code)` ON DELETE RESTRICT, index `ix_product_market_coverages_market_hub_code`, and unique partial index `uq_pmc_product_market_hub_active`. Drops `taxonomy_geographic_markets` table. | `product_market_coverages`, `taxonomy_geographic_markets` *(dropped)* |
| `p152a1b2c3d4e5` | **Drop vendors.license_structure column.** License Structure operates at the Contract + Product level, not the Vendor level (adversarially verified against Cboe, Argus, Wood Mackenzie, CME — 3-0). A single vendor has multiple concurrent licence types across its products; a single FK on vendors cannot represent this. Correct placements (vendor_products and subscriptions) retained. | `vendors` |
| `p153a1b2c3d4e5` | **Seed DISPLAY_USAGE and NON_DISPLAY_USAGE into taxonomy_license_structures.** Both confirmed (3-0) as formally named licence categories by Cboe Market Data Policies. DISPLAY_USAGE: human-readable GUI/terminal/portal access (display_order=10). NON_DISPLAY_USAGE: machine/automated access — algo trading, order routing, risk systems, portfolio valuation, LLM/AI training as of April 2026 (display_order=11). The most consequential licensing distinction for systematic and quant users. | `taxonomy_license_structures` |
| `p156a1b2c3d4e5` | **Seed HYBRID_DATA_VENDOR into taxonomy_categories.** Gap identified during Energy Aspects vendor seeding. Covers vendors whose offering spans both original analytical research AND proprietary data products/technology delivery tools (e.g. Energy Aspects, Wood Mackenzie). Distinct from PURE_PLAY_COMMODITY (research-only) and BROKERS_AND_ANALYTICS (brokerage-inclusive). display_order=7. | `taxonomy_categories` |
| `p160a1b2c3d4e5` | **Seed CREDIT_RATING_SERVICE into taxonomy_product_categories.** Gap identified during S&P Global parent vendor seeding. Covers formally issued analytical opinions on credit quality, financial strength, or risk profile published by a recognised CRA — including issuer/issue credit ratings, fund ratings, financial strength ratings, credit assessments/estimates, counterparty instrument ratings, preliminary ratings, climate transition assessments, second-party opinions, asset manager practices classifications, and servicer evaluations. Distinct from RESEARCH_REPORTS (general research documents) and ANALYTICS_PLATFORM (technology tools). display_order=180. 17 S&P Global Ratings products updated from RESEARCH_REPORTS proxy to this code via direct SQL (Tier-2 bypass). | `taxonomy_product_categories` |
| `p161a1b2c3d4e5` | **Seed LEVERAGED_LOAN_PRICING into taxonomy_subsegments.** Gap identified during IHS Markit child vendor seeding. IHS Markit's "Loan and CLO Pricing Data" product explicitly covers independent bid-offer pricing, analytics and liquidity measures daily for over 8,000 leveraged loan facilities worldwide. Placed under FINANCIAL_MULTI_ASSET. display_order=123. | `taxonomy_subsegments` |
| `p163a1b2c3d4e5` | **Tier-1 correction — migrate Platts commodity categories + commodities to Alembic.** NUCLEAR and BUILDING_MATERIALS commodity categories; NAPHTHA (REFINED_PRODUCTS), URANIUM (NUCLEAR), LNG_BUNKER (NATURAL_GAS), CEMENT (BUILDING_MATERIALS), RGGI_ALLOWANCE (CARBON) system-managed commodities. All were incorrectly inserted via direct SQL during Platts STEP 5A gap fixing — corrected to Alembic per Tier-1 rule, consistent with p145/p149/p155/p157. ON CONFLICT DO NOTHING for idempotency. | `commodity_categories`, `commodities` |
| `p162a1b2c3d4e5` | **Seed CLOUD delivery method + 5 market hubs for Platts (S&P Global) vendor seeding.** Delivery method: CLOUD — vendor-managed cloud hosting layer, distinct from FILE_FEED or API; stated verbatim on all 18 Platts product pages ("API Solutions, Cloud, Data Feed, Desktop & Mobile"); display_order=13. Market hubs: SEAM_LNG (Platts South-East Asia Marker, ASIA_PACIFIC, LNG Markets, Price Benchmark, 1540); EMM_LNG (Platts East-Mediterranean Marker, EUROPE, LNG Markets, Price Benchmark, 1550); MOPFUJ_FUJAIRAH (MOPFUJ Fujairah refined products, MIDDLE_EAST, Refined Products, Price Benchmark, 1560); SEAT_COAL (Southeast Asia Thermal Coal Marker, ASIA_PACIFIC, Coal, Price Index, 1570); NEAT_COAL (Northeast Asia Thermal Coal Index, ASIA_PACIFIC, Coal, Price Index, 1580). Direct-SQL follow-on: CLOUD added to all 18 Platts product_delivery_methods rows; NUCLEAR + BUILDING_MATERIALS commodity_categories added; NAPHTHA (REFINED_PRODUCTS), URANIUM (NUCLEAR), LNG_BUNKER (NATURAL_GAS), CEMENT (BUILDING_MATERIALS) commodities added; corresponding product_commodity_coverages and product_market_coverages child rows back-filled. | `taxonomy_delivery_methods`, `taxonomy_market_hubs` |

**Current totals (as of p162):** vendor_types=7, segments=12, subsegments=55, market_sectors=21, regions=8, criticalities=9, pricing_models=10 active (3 soft-deactivated: ENTERPRISE_LICENSE, DATA_FEED_LICENSING, BENCHMARK_LICENSING), delivery_methods=12 active (1 soft-deactivated: HISTORICAL_ARCHIVES), embeddedness_indicators=8 active (1 soft-deactivated: STANDALONE), **product_categories=16 active (1 soft-deleted: TRANSACTION_DATA)**, data_types=14 active (1 soft-deleted: ANALYTICS_TOOLS), usage_contexts=8, update_frequencies=11, dependency_types=8, capabilities=14, rating_levels=3, **market_hubs=158** (153 from p150 + 5 added in p162), **license_structures=11** (p103+p119+BENCHMARK_LICENSE via API+p153; DISPLAY_USAGE display_order=10, NON_DISPLAY_USAGE display_order=11; consumed by vendor_products, subscriptions p122, spend_forecasts+budget_allocations p134), **regulatory_relevance=6** (p104), **benchmark_accreditations=4** (p105). vendors.pricing_by_* columns dropped in p142. vendors.license_structure dropped in p152.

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
