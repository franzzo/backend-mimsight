# Claude Code Session Prompts — Phase-by-Phase Implementation

Each section below is a self-contained prompt to paste into a fresh Claude Code session.
Copy everything between the `---START---` and `---END---` markers.

---

## PHASE 2: Multi-Tenancy RLS + Authentication & Authorisation

---START---

## Context

I am building a multi-tenant SaaS backend for **Commodity & Financial Market Intelligence Subscription Management**. Phase 1 is complete — the database schema, models, migrations, and reference data seeding are all working.

**Read these files first** (in this order) to understand the full business domain and existing codebase:

1. `./business-requirement-functional-specs.txt` — Business & functional requirements
2. `./entity-relationship-model-and-business-rules.md` — Full ER model, business rules (especially Section 2.5 Access Control Rules R-ACC-01 through R-ACC-04, and Section 4 Multi-Tenancy Architecture), NFRs, and user personas
3. Study the existing codebase under `./backend/app/` — understand the project structure, all models, enums, mixins, and the database module

**What already exists (Phase 1 completed):**
- Docker: PostgreSQL 16 (port 5434) + Redis 7 (port 6379) via `docker-compose.yml`
- 26 SQLAlchemy models across domain packages (`app/domains/*/models.py`)
- Shared enums (`app/shared/enums.py` — 35 ENUMs)
- Base mixins (`app/shared/models.py` — AuditMixin, TimestampMixin, SoftDeleteMixin, TenantScopedMixin)
- Reference data seeded: 21 commodity categories, 94 commodities, 13 geography regions, 57 sub-regions, 13 data types, 7 system roles
- Alembic migrations working, FastAPI health endpoint at `/health`
- Config via pydantic-settings reading from `.env`

**What to build in this phase — Multi-Tenancy + Auth + RBAC:**

### 1. PostgreSQL Row-Level Security (RLS)

Create a new Alembic migration that adds RLS policies to ALL tenant-scoped tables. Per spec Section 4.1 and rule R-ACC-01:

- Enable RLS on: `business_units`, `user_accounts`, `contracts`, `subscriptions`, `subscription_cost_histories`, `usage_records`, `overlap_analyses`, `optimisation_scenarios`, `scenario_actions`, `renewal_milestones`, `data_ingestion_batches`, `tenant_vendor_notes`, `tenant_configurations`
- The RLS policy should check: `tenant_id = current_setting('app.current_tenant_id')::uuid`
- `audit_logs` should have RLS on `tenant_id` too
- Do NOT apply RLS to shared/global tables: `vendors`, `vendor_products`, `product_*_coverages`, `commodity_categories`, `commodities`, `geographies`, `geography_regions`, `data_types`, `roles`, `tenants` (tenants table itself is system-scoped)
- Create a dedicated database role for the application connection that has RLS enforced (not the superuser)

### 2. Tenant-Aware Database Session Middleware

Update `app/core/database.py` (or create `app/core/middleware.py`):

- After authenticating a request and extracting `tenant_id` from the JWT, execute `SET LOCAL app.current_tenant_id = '{tenant_id}'` on the database session
- This ensures RLS policies filter all queries automatically
- PLATFORM_ADMIN role should be able to set any tenant_id (for support operations)
- Create a FastAPI dependency `get_current_tenant_session` that does this

### 3. JWT Authentication

Create `app/core/security.py`:

- JWT decode/verify (HS256 for pilot, structure to swap to RS256 later)
- `get_current_user` FastAPI dependency that extracts user from JWT
- JWT payload must include: `user_id`, `tenant_id`, `role_name`, `email`
- Token creation endpoint: `POST /auth/token` (email + password for pilot — no external IdP yet)
- Password hashing (bcrypt via passlib or equivalent)
- Add `password_hash` field to `UserAccount` model (new migration)

### 4. RBAC Permission System

Create `app/core/permissions.py`:

- Implement the 7 system roles from the spec with their permission matrix (see ROLE table in ER doc)
- Permission checking dependency: `require_role(minimum_role)` or `require_permission(action)`
- Business-unit scoping (R-ACC-02): if `user.assigned_business_units` is not NULL, filter all subscription/contract/cost/usage queries to those BUs only
- Cost data sensitivity (R-ACC-03): EXECUTIVE_VIEWER sees summary only, BUSINESS_UNIT_VIEWER sees own unit only
- Scenario management permissions (R-ACC-04): specific create/edit/delete/approve rules per role

### 5. Auth Router

Create `app/domains/auth/router.py`:

- `POST /auth/token` — login, returns JWT access token
- `POST /auth/refresh` — token refresh
- `GET /auth/me` — return current user profile

**Patterns to follow:**
- Domain-driven module structure: create `app/domains/auth/` with `router.py`, `service.py`, `schemas.py`
- All new dependencies go in `app/core/`
- Use existing `app/core/exceptions.py` patterns for auth errors
- Pydantic v2 schemas for all request/response bodies
- Add auth router to `app/main.py`

**Verification:** After implementation, demonstrate:
1. Create a test tenant + user via a seed/script
2. Login and get a JWT
3. Show that queries are tenant-isolated (user from tenant A cannot see tenant B data)
4. Show that RLS blocks cross-tenant access at the DB level even if app code has a bug

---END---

---

## PHASE 3: Core CRUD APIs (FM-01, FM-02)

---START---

## Context

I am building a multi-tenant SaaS backend for **Commodity & Financial Market Intelligence Subscription Management**. Phases 1 and 2 are complete.

**Read these files first:**

1. `./business-requirement-functional-specs.txt` — especially FR-01 through FR-04 (Subscription Registry, Overview Dashboard, Vendor Library, Product Catalogue)
2. `./entity-relationship-model-and-business-rules.md` — Full ER model for entity definitions, Section 1.4 Key Cardinality Rules, Section 2.5 Access Control Rules, Section 5 Workflow Narratives
3. Study the existing codebase under `./backend/app/` — understand models, enums, auth system, RBAC, and RLS setup from Phases 1-2

**What already exists (Phases 1-2 completed):**
- Full database schema (26 tables) with RLS policies on all tenant-scoped tables
- JWT authentication (`POST /auth/token`, `GET /auth/me`)
- RBAC permission system with 7 roles and business-unit scoping
- Tenant-aware database sessions (RLS enforced via `app.current_tenant_id`)
- All SQLAlchemy models, enums, and mixins
- Reference data seeded (commodities, geographies, data types, roles)

**What to build in this phase — CRUD APIs for core entities:**

For each entity below, create the full vertical slice: `schemas.py` (Pydantic v2), `repository.py` (SQLAlchemy queries), `service.py` (business logic), `router.py` (FastAPI endpoints). Register all routers in `app/main.py`.

### 1. Tenant Management (`app/domains/tenants/`)
- `GET /tenants/{id}` — TENANT_ADMIN+ can view own tenant
- `PATCH /tenants/{id}` — TENANT_ADMIN can update display_name, timezone, reporting_currency
- `GET /tenants/{id}/configuration` — get tenant config
- `PATCH /tenants/{id}/configuration` — TENANT_ADMIN can update configurable parameters
- PLATFORM_ADMIN endpoints: `POST /admin/tenants`, `GET /admin/tenants`, `PATCH /admin/tenants/{id}`

### 2. Business Unit Management (`app/domains/tenants/`)
- `GET /business-units` — list BUs for current tenant (respect BU scoping from R-ACC-02)
- `POST /business-units` — TENANT_ADMIN creates BU
- `GET /business-units/{id}` — detail with hierarchy
- `PATCH /business-units/{id}` — update
- `DELETE /business-units/{id}` — soft-delete (only if no active subscriptions)
- Support hierarchical queries: parent-child tree, cost roll-up path

### 3. User Management (`app/domains/tenants/`)
- `GET /users` — list users for current tenant
- `POST /users` — TENANT_ADMIN invites user (creates account)
- `GET /users/{id}` — detail
- `PATCH /users/{id}` — update role, assigned BUs, active status
- `DELETE /users/{id}` — soft-delete (deactivate)
- Enforce `tenant.max_users` limit on creation (from Tenant entity)

### 4. Vendor Library (`app/domains/vendors/`) — SHARED DATA
- `GET /vendors` — list all active vendors (with search, filter by vendor_type)
- `GET /vendors/{id}` — detail including products
- `GET /vendors/{id}/products` — list products for vendor
- `POST /vendors` / `PATCH /vendors/{id}` — PLATFORM_ADMIN only (shared data)
- `GET /vendors/{id}/notes` — tenant's private notes (TenantVendorNote)
- `POST /vendors/{id}/notes` — add tenant note
- These are SHARED read / TENANT-SCOPED notes

### 5. Product Catalogue (`app/domains/vendors/`)
- `GET /products` — list all products (search, filter by category, vendor, commodity coverage)
- `GET /products/{id}` — detail with coverage mappings
- `GET /products/{id}/coverage` — commodity, geography, data type coverage
- `POST /products` / `PATCH /products/{id}` — PLATFORM_ADMIN only
- Coverage management: `POST/DELETE /products/{id}/coverage/{dimension}`

### 6. Contract Management (`app/domains/contracts/`)
- `GET /contracts` — list contracts for current tenant (filter by vendor, status, date range)
- `POST /contracts` — create (auto-compute `notice_deadline_date` from `contract_end_date - notice_period_days`)
- `GET /contracts/{id}` — detail with subscriptions
- `PATCH /contracts/{id}` — update (re-compute notice_deadline_date if dates change)
- `DELETE /contracts/{id}` — soft-delete

### 7. Subscription Management (`app/domains/contracts/`)
- `GET /subscriptions` — list for current tenant (filter by vendor, BU, status, product)
- `POST /subscriptions` — create (auto-compute `per_seat_cost` if `licensed_seats` provided)
- `GET /subscriptions/{id}` — detail with cost history
- `PATCH /subscriptions/{id}` — update (create cost history entry if cost changes)
- `DELETE /subscriptions/{id}` — soft-delete
- Enforce `tenant.max_tracked_subscriptions` limit on creation
- `GET /subscriptions/{id}/cost-history` — cost change timeline
- `POST /subscriptions/{id}/cost-history` — manually add history entry

### 8. Audit Logging

Every create/update/delete operation across ALL entities above must write to `audit_logs` via a service-level helper. Capture: `action` (e.g., "subscription.create"), `entity_type`, `entity_id`, `old_values` (JSON of prior state for updates), `new_values` (JSON of new state).

**Patterns to follow:**
- Repository pattern: all SQL in `repository.py`, never in service or router
- Service layer: business rules, audit logging, permission checks
- Router: thin — parse request, call service, return response
- Pydantic v2 schemas: separate `Create`, `Update`, `Read` schemas per entity
- Pagination: use `limit`/`offset` with a `PaginatedResponse[T]` generic wrapper
- All list endpoints support `search` (text search), relevant filters, sorting
- Soft-delete: set `deleted_at`, never hard-delete. List queries filter out soft-deleted by default.
- Every mutation writes an audit log entry

**Verification:** After implementation, demonstrate:
1. Create a tenant, BUs, users, contracts, and subscriptions via the API
2. Show that BU-scoped users only see their own data
3. Show that `notice_deadline_date` auto-computes on contract creation
4. Show that `per_seat_cost` auto-computes
5. Show that cost history is created when subscription cost changes
6. Show audit log entries for all mutations

---END---

---

## PHASE 4: Data Ingestion Pipeline (FM-08)

---START---

## Context

I am building a multi-tenant SaaS backend for **Commodity & Financial Market Intelligence Subscription Management**. Phases 1-3 are complete.

**Read these files first:**

1. `./entity-relationship-model-and-business-rules.md` — especially Section 2.6 Data Ingestion Rules (R-ING-01 through R-ING-04), Section 3.1 Data Ingestion Flow diagram, and the DataIngestionBatch entity definition
2. `./business-requirement-functional-specs.txt` — FR-15 (Data Ingestion via Standard Templates), FR-16 (Data Update & Maintenance)
3. Study the existing codebase under `./backend/app/` — especially `app/domains/ingestion/models.py`, `app/domains/contracts/models.py`, `app/shared/enums.py` (IngestionBatchStatus, IngestionMode, TemplateType)

**What already exists (Phases 1-3 completed):**
- Full CRUD APIs for all core entities (tenants, BUs, users, vendors, products, contracts, subscriptions)
- JWT auth + RBAC + RLS tenant isolation
- Audit logging on all mutations
- All models and reference data

**What to build in this phase — CSV data ingestion pipeline:**

### 1. Template Download Endpoints

Create `app/domains/ingestion/` with full vertical slice:

- `GET /ingestion/templates/{type}` — download CSV template (SUBSCRIPTIONS, USAGE_DATA, VENDOR_NOTES, COST_UPDATE)
- Templates must have correct headers matching R-ING-01 schema
- Include example rows with comments explaining valid values

### 2. File Upload & Validation

- `POST /ingestion/upload` — upload CSV file (multipart form)
  - Request: file + `template_type` + `ingestion_mode` (APPEND/INCREMENTAL_UPDATE/FULL_REPLACE)
  - FULL_REPLACE requires TENANT_ADMIN role (R-ING-04)
  - Maximum file size: 10MB
  - Create `DataIngestionBatch` record immediately with status=UPLOADED

### 3. Validation Pipeline (R-ING-01)

Implement the validation flow from Section 3.1:

- **Schema validation:** required fields present, correct data types, format constraints
- **Referential integrity:** vendor names match existing vendors (fuzzy match + exact match), BU names match, currency codes are valid ISO 4217, dates are valid ISO 8601
- **Business rules:** `contract_end_date > contract_start_date`, `annual_cost > 0`, `notice_period_days < contract_duration`
- Each row gets status: VALIDATED or REJECTED with detailed error (field_name, expected_format, actual_value, error_message)
- If `failed_rows / total_rows > 0.50`: reject entire batch (R-ING-01)
- Update batch status through: UPLOADED → VALIDATING → VALIDATED/FAILED

### 4. Duplicate Detection (R-ING-02)

- Check for duplicates: same vendor + product + business_unit + overlapping dates + ACTIVE status
- Flag duplicates, require user confirmation before loading
- `GET /ingestion/batches/{id}/duplicates` — list flagged duplicates
- `POST /ingestion/batches/{id}/duplicates/resolve` — user confirms skip/merge/override per duplicate

### 5. Data Loading

- `POST /ingestion/batches/{id}/load` — trigger loading of validated rows
- Three modes (R-ING-04):
  - APPEND: add new records only
  - INCREMENTAL_UPDATE: match by vendor+product+BU, update matches, add new
  - FULL_REPLACE: replace ALL subscriptions for tenant (TENANT_ADMIN only, confirmation dialog)
- Create contracts and subscriptions from validated rows
- Auto-compute `notice_deadline_date` and `per_seat_cost` (reuse logic from Phase 3)
- Update batch: VALIDATED → PARTIALLY_LOADED/FULLY_LOADED

### 6. Post-Load Processing

After successful load, trigger (can be synchronous for now, flag as TODO for async):
- Recompute renewal milestones for new/updated contracts
- Flag for overlap recomputation (store a flag, actual computation is Phase 5)
- Write audit log entries for all created/updated records

### 7. Error Reporting

- `GET /ingestion/batches/{id}/errors` — download error report as CSV
- Error report columns: row_number, field_name, error_type, expected_format, actual_value, error_message
- `GET /ingestion/batches` — list all batches for tenant (with status, row counts)
- `GET /ingestion/batches/{id}` — batch detail

### 8. Audit Trail (R-ING-03)

Every ingestion event creates an immutable audit_log entry and DataIngestionBatch record. No data enters without an audit trail.

**Patterns to follow:**
- Heavy validation logic goes in `app/domains/ingestion/validators.py`
- File parsing logic in `app/domains/ingestion/parsers.py`
- Reuse existing contract/subscription repository and service for actual record creation
- Batch processing should be transactional: all validated rows in one transaction

**Verification:** After implementation:
1. Download a subscription template CSV
2. Upload a CSV with 10 valid rows and 3 invalid rows
3. Show that validation catches errors and produces a downloadable error report
4. Show that batch rejection triggers if >50% fail
5. Load valid rows and verify contracts + subscriptions are created
6. Run again with same data, show duplicate detection works
7. Verify audit log entries

---END---

---

## PHASE 5: Business Logic Engines (FM-03, FM-04, FM-05, FM-06)

---START---

## Context

I am building a multi-tenant SaaS backend for **Commodity & Financial Market Intelligence Subscription Management**. Phases 1-4 are complete.

**Read these files first:**

1. `./entity-relationship-model-and-business-rules.md` — this is critical for this phase. Read thoroughly:
   - Section 2.1 Renewal Management Rules (R-REN-01 through R-REN-04)
   - Section 2.2 Overlap Detection Rules (R-OVL-01 through R-OVL-04)
   - Section 2.3 Usage & Utilisation Rules (R-USG-01 through R-USG-03)
   - Section 2.4 Cost Analysis & Optimisation Rules (R-CST-01 through R-CST-05)
   - Section 3.2 Computed Data Refresh Strategy
   - Section 4.3 Tenant Configuration Table (all configurable thresholds)
2. `./business-requirement-functional-specs.txt` — FR-05 through FR-13
3. Study the existing codebase — especially `app/domains/*/models.py` for OverlapAnalysis, RenewalMilestone, UsageRecord, and TenantConfiguration

**What already exists (Phases 1-4 completed):**
- Full CRUD APIs for all entities, data ingestion pipeline working
- TenantConfiguration stores all configurable thresholds per tenant
- Models for OverlapAnalysis, RenewalMilestone, UsageRecord already exist (empty tables)
- JWT auth + RBAC + RLS working

**What to build in this phase — the four computation engines:**

### 1. Renewal Engine (`app/domains/renewals/`)

Create `service.py`, `repository.py`, `router.py`, `schemas.py`:

**R-REN-01: Renewal Window Alerting**
- Compute renewal milestones at configurable intervals (read `tenant_config.renewal_window_days`)
- Create RENEWAL_MILESTONE records for each window threshold
- `POST /renewals/compute` — trigger recomputation for tenant (on-demand)
- Daily scheduled trigger (implement as an invocable async function, wire to a cron/scheduler in Phase 7)

**R-REN-02: Notice Deadline Alerting (CRITICAL)**
- For contracts with `auto_renewal=TRUE` and `notice_period_days`, compute notice_deadline_date
- Generate NOTICE_DEADLINE milestones at [notice_deadline - 30, -14, -7, 0] days (configurable)
- These are the highest-value alerts — the message must include contract value, vendor name, lock-in risk

**R-REN-03: Renewal Risk Score**
- Compute a 0-100 composite risk score per contract approaching renewal
- 5 weighted factors: contract value (25%), days to expiry (25%), auto-renewal notice proximity (20%), dependent users (15%), availability of alternatives (15%)
- Read weights from tenant config if overridden, otherwise use defaults
- Classify: CRITICAL >= 80, HIGH >= 60, MEDIUM >= 40, LOW < 40

**R-REN-04: Historical Price Escalation Tracking**
- Compute `avg_annual_escalation_pct` from SubscriptionCostHistory
- Flag subscriptions with >5% or >10% average escalation

**Endpoints:**
- `GET /renewals/milestones` — list milestones for tenant (filter: status, date range, priority)
- `GET /renewals/milestones/{id}` — detail
- `PATCH /renewals/milestones/{id}` — acknowledge, snooze, add action notes
- `GET /renewals/risk-scores` — list contracts with risk scores
- `GET /renewals/upcoming` — contracts expiring within N days (default 90)

### 2. Overlap Detection Engine (`app/domains/overlaps/`)

Create `service.py`, `engine.py`, `repository.py`, `router.py`, `schemas.py`:

**R-OVL-01: Coverage Overlap Computation**
- Jaccard similarity across 3 dimensions: commodity, geography, data type
- Composite score = weighted average using tenant config weights (default: 0.45, 0.30, 0.25)
- Compare ALL active subscription pairs within a tenant

**R-OVL-02: Overlap Severity Classification**
- CRITICAL: score >= 75% AND combined cost > $50K
- HIGH: score >= 60% OR combined cost > $100K
- MEDIUM: score >= 40%
- LOW: score < 40%
- All thresholds read from TenantConfiguration

**R-OVL-03: Scope**
- ONLY within single tenant's ACTIVE subscriptions
- Recompute when subscriptions added/modified/cancelled or product coverage updated

**R-OVL-04: Intentional Exclusion**
- PROCUREMENT_MANAGER+ can exclude specific pairs with mandatory justification
- Predefined exclusion reasons + free-text (minimum 20 chars)

**Computation approach:**
- Create `engine.py` with the overlap algorithm:
  1. Fetch all active subscriptions with their product coverage mappings
  2. For each unique product pair, compute Jaccard overlap on each dimension
  3. Compute composite score, classify severity
  4. Estimate savings (R-CST-04 formula)
  5. Store results in `overlap_analyses` table

**Endpoints:**
- `POST /overlaps/compute` — trigger full recomputation for tenant
- `GET /overlaps` — list overlap pairs (filter: severity, min_score, vendor)
- `GET /overlaps/{id}` — detail with coverage breakdown
- `PATCH /overlaps/{id}/exclude` — mark as intentional overlap with reason
- `GET /overlaps/summary` — aggregate stats (total pairs, savings estimate)

### 3. Usage & Utilisation Engine (`app/domains/usage/`)

Create `service.py`, `repository.py`, `router.py`, `schemas.py`:

**R-USG-01: Utilisation Calculation**
- Support 4 methods: SEAT_BASED, LOGIN_FREQUENCY, API_VOLUME, QUALITATIVE
- Auto-select method based on subscription data (spec has selection logic)
- Compute `utilisation_pct` on UsageRecord save

**R-USG-02: Under-Utilisation Detection**
- Flag subscriptions below `under_utilised_threshold_pct` (default 50%)
- Flag DORMANT: no usage for `dormant_threshold_months` consecutive months (default 3)
- Compute `waste_cost = annual_cost × (1 - utilisation_pct / 100)`
- Alert on MoM usage decline > `usage_decline_alert_pct` (default 25%)

**R-USG-03: Confidence Level Display**
- All usage metrics must carry confidence level (HIGH/MEDIUM/LOW)
- Stale data (>6 months) auto-downgrades to LOW

**Endpoints:**
- `POST /usage/records` — submit usage data
- `GET /usage/subscriptions/{id}/records` — usage history for a subscription
- `GET /usage/utilisation` — utilisation summary across all subscriptions
- `GET /usage/under-utilised` — flagged under-utilised subscriptions with waste cost
- `GET /usage/dormant` — dormant subscriptions

### 4. Cost Analysis Engine (`app/domains/contracts/` or new `app/domains/costs/`)

**R-CST-01: Cost Normalisation**
- Convert all costs to tenant's `reporting_currency` using FX rates
- Support both system-provided and tenant-provided budget rates (configurable)
- NEVER silently convert — always preserve original currency + amount
- Display FX rate source on all outputs

**R-CST-02: Cost Per User Metrics**
- `cost_per_licensed_seat = annual_cost / licensed_seats`
- `cost_per_active_user = annual_cost / actual_active_users`
- `cost_premium_pct` — flag if >50% or >100%

**R-CST-03: Seat Reduction Savings**
- Simple savings + volume-discount-aware savings
- Apply `volume_discount_impact_factor` (default 0.85)

**Endpoints:**
- `GET /costs/summary` — total spend by vendor, BU, commodity, time period
- `GET /costs/per-user` — per-user cost metrics across subscriptions
- `GET /costs/normalised` — all costs in reporting currency with FX info
- `GET /costs/optimisation-opportunity` — aggregate R-CST-05 score

**Key architecture note:** All configurable thresholds, weights, and windows MUST be read from `TenantConfiguration` at runtime — NEVER hardcoded. This is how the platform supports per-tenant business rule customisation.

**Patterns:**
- Each engine has its own `service.py` with the core computation logic
- The overlap engine should be in a separate `engine.py` since it's computationally heavier
- For now, all computations are synchronous. Mark heavy ones with `# TODO: move to background job` for Phase 7
- Write comprehensive tests for the computation logic (especially overlap Jaccard calculation and renewal risk scoring)

**Verification:** After implementation:
1. Create test data: 2 vendors, 4 products with overlapping coverage, 5 subscriptions
2. Run overlap computation — show that overlapping pairs are detected with correct scores
3. Show renewal milestones are generated for contracts approaching expiry
4. Show that notice deadline alerts are generated for auto-renewing contracts
5. Submit usage data and show under-utilisation flags + waste cost calculation
6. Show cost normalisation working with different currencies
7. Show that changing TenantConfiguration thresholds changes engine behaviour

---END---

---

## PHASE 6: Scenario Modelling (FM-06 continued)

---START---

## Context

I am building a multi-tenant SaaS backend for **Commodity & Financial Market Intelligence Subscription Management**. Phases 1-5 are complete.

**Read these files first:**

1. `./entity-relationship-model-and-business-rules.md` — especially:
   - OptimisationScenario and ScenarioAction entity definitions (Section 1.2)
   - R-CST-03 (Seat Reduction Savings), R-CST-04 (Vendor Consolidation Savings), R-CST-05 (Total Optimisation Opportunity Score)
   - R-ACC-04 (Scenario Management Permissions)
   - Section 5.2 Workflow 1 (Renewal Preparation — shows scenario builder in action)
2. `./business-requirement-functional-specs.txt` — FR-12 (Cost Optimisation Scenario Modelling)
3. Study the existing codebase — especially `app/domains/scenarios/models.py`, `app/domains/overlaps/` (overlap data feeds into scenarios), `app/domains/usage/` (utilisation data feeds into scenarios), `app/domains/contracts/` (subscription data)

**What already exists (Phases 1-5 completed):**
- Full CRUD, data ingestion, and all four business logic engines (renewal, overlap, usage, cost)
- Overlap analysis produces savings estimates
- Usage engine identifies under-utilised and dormant subscriptions
- Cost engine has per-user metrics and normalisation
- TenantConfiguration drives all thresholds

**What to build in this phase — scenario modelling:**

### 1. Scenario CRUD (`app/domains/scenarios/`)

Create `service.py`, `repository.py`, `router.py`, `schemas.py`:

- `POST /scenarios` — create scenario (PROCUREMENT_MANAGER, PROCUREMENT_ANALYST, TENANT_ADMIN only)
- `GET /scenarios` — list scenarios for tenant (filter: status, type, creator)
- `GET /scenarios/{id}` — detail with all actions and computed totals
- `PATCH /scenarios/{id}` — update name, description, notes (Creator + PROCUREMENT_MANAGER + TENANT_ADMIN)
- `DELETE /scenarios/{id}` — soft-delete (Creator + TENANT_ADMIN only)
- `POST /scenarios/{id}/clone` — deep clone scenario (PROCUREMENT_ANALYST+)

### 2. Scenario Status Workflow

Enforce strict status transitions:
```
DRAFT → UNDER_REVIEW → APPROVED → IMPLEMENTED → ARCHIVED
                     ↘ DRAFT (rejected, back to draft)
```
- `PATCH /scenarios/{id}/status` — transition status
- Only TENANT_ADMIN can transition to APPROVED
- Any role can view (subject to BU scoping)
- Audit log every status transition

### 3. Scenario Actions CRUD

- `POST /scenarios/{id}/actions` — add action to scenario
- `GET /scenarios/{id}/actions` — list actions
- `PATCH /scenarios/{id}/actions/{action_id}` — update action
- `DELETE /scenarios/{id}/actions/{action_id}` — remove action
- 6 action types: REDUCE_SEATS, CANCEL_SUBSCRIPTION, SUBSTITUTE_PRODUCT, CONSOLIDATE_VENDOR, RENEGOTIATE_PRICE, DOWNGRADE_TIER

### 4. Savings Computation

When actions are added/modified, auto-recompute scenario totals:

**Seat Reduction (R-CST-03):**
```
simple_savings = (current_seats - proposed_seats) × per_seat_cost
adjusted_savings = simple_savings × volume_discount_impact_factor (0.85)
```
Flag if seat reduction would change volume discount tier.

**Vendor Consolidation (R-CST-04):**
```
If overlap score >= 60%:
  savings_low = lower_cost × overlap_score × 0.50
  savings_high = lower_cost × overlap_score × 0.85
```

**Subscription Cancellation:**
```
savings = annual_cost (full amount, if dormant/unused)
```

**Scenario Totals:**
```
current_annual_cost = SUM(action.current_cost)
projected_annual_cost = SUM(action.proposed_cost)
estimated_annual_savings = current - projected
```

### 5. Scenario Builder Helpers

- `GET /scenarios/suggestions` — auto-suggest scenario actions based on:
  - Under-utilised subscriptions (from usage engine)
  - Dormant subscriptions (from usage engine)
  - CRITICAL/HIGH overlaps (from overlap engine)
  - High cost-premium subscriptions (from cost engine)
- Each suggestion includes: action_type, affected subscription, estimated savings, coverage gap risk

### 6. Total Optimisation Opportunity (R-CST-05)

- `GET /scenarios/opportunity-score` — aggregate all optimisation opportunities:
  ```
  total_potential_savings = seat_reduction + consolidation + dormant
  optimisation_opportunity_pct = total_potential_savings / total_annual_spend × 100
  ```
- Include industry benchmark context (5-10% well-managed, 10-20% needs rationalisation, 20%+ fragmented)

**Permission enforcement (R-ACC-04):**
| Action | Allowed Roles |
|---|---|
| Create scenario | PROCUREMENT_MANAGER, PROCUREMENT_ANALYST, TENANT_ADMIN |
| Edit scenario | Creator + PROCUREMENT_MANAGER + TENANT_ADMIN |
| Delete scenario | Creator + TENANT_ADMIN |
| Approve (→ APPROVED) | TENANT_ADMIN only |
| View | All roles (subject to BU scoping) |
| Clone | PROCUREMENT_ANALYST+ |

**Verification:** After implementation:
1. Create a scenario with 3 actions (seat reduction, consolidation, cancellation)
2. Show savings auto-compute correctly
3. Show volume discount tier warning on seat reduction
4. Walk through the full status workflow: DRAFT → UNDER_REVIEW → APPROVED
5. Show that only TENANT_ADMIN can approve
6. Show `GET /scenarios/suggestions` returning actionable suggestions from engine data
7. Clone a scenario and modify it

---END---

---

## PHASE 7: Dashboards, Reporting & Notifications (FM-07, FM-04 alerting)

---START---

## Context

I am building a multi-tenant SaaS backend for **Commodity & Financial Market Intelligence Subscription Management**. Phases 1-6 are complete.

**Read these files first:**

1. `./entity-relationship-model-and-business-rules.md` — especially:
   - Section 2.7 Notification & Alerting Rules (R-NOT-01 through R-NOT-03)
   - Section 3.2 Computed Data Refresh Strategy
   - Section 5.2 Workflow 3 (Quarterly Executive Review — shows dashboard data)
   - Section 6.1 Performance targets
2. `./business-requirement-functional-specs.txt` — FR-02 (Subscription Overview Dashboard), FR-08 (Renewal Alerting), FR-10 (Usage Visualisation), FR-11 (Cost Transparency & Breakdown), FR-13 (Procurement Insight Generation), FR-14 (Executive Reporting & Outputs)
3. Study the existing codebase — all domains, especially the engine outputs from Phase 5 and scenario data from Phase 6

**What already exists (Phases 1-6 completed):**
- Full CRUD, data ingestion, all business engines, scenario modelling
- Renewal milestones, overlap analysis, usage/utilisation, cost normalisation all working
- Scenario builder with savings computation
- All configurable via TenantConfiguration

**What to build in this phase:**

### 1. Dashboard Aggregation Endpoints (`app/domains/reporting/`)

Create `service.py`, `repository.py`, `router.py`, `schemas.py`:

**FR-02: Subscription Overview Dashboard**
- `GET /dashboard/overview` — aggregated dashboard:
  - Total active subscriptions count
  - Total annual spend (in reporting currency)
  - Vendor count
  - Spend by vendor (top 10 + "other")
  - Spend by business unit
  - Spend by commodity category
  - Subscription count by status
  - Average cost per subscription

**Renewal Dashboard:**
- `GET /dashboard/renewals` — renewal timeline view:
  - Contracts expiring by month (next 12 months)
  - Total value at risk per month
  - Contracts by risk score category
  - Notice deadlines in next 30/60/90 days
  - Auto-renewing contracts requiring action

**Usage Dashboard:**
- `GET /dashboard/usage` — utilisation summary:
  - Overall utilisation rate (weighted by cost)
  - Under-utilised subscription count + total waste cost
  - Dormant subscription count + total dormant cost
  - Utilisation by vendor
  - Utilisation by business unit

**Cost Dashboard:**
- `GET /dashboard/costs` — cost analysis:
  - Total spend trend (last 4 quarters if history exists)
  - Spend by vendor over time
  - Average cost per seat by vendor
  - Cost escalation trends
  - FX impact (original vs normalised)

**Optimisation Dashboard:**
- `GET /dashboard/optimisation` — optimisation opportunity summary:
  - Total identified savings (low/high range)
  - Savings by type (seat reduction, consolidation, dormant)
  - Active scenarios and their status
  - Optimisation opportunity % vs industry benchmarks

### 2. Executive Summary Endpoint

- `GET /reports/executive-summary` — single endpoint returning the complete executive view:
  - Designed for EXECUTIVE_VIEWER role
  - Aggregated costs only (no per-subscription detail per R-ACC-03)
  - Key metrics: total spend, renewal risk, optimisation opportunity, top vendor spend
  - Suitable for board-level reporting

### 3. Report Export

- `POST /reports/export` — generate downloadable report
  - Request body: `report_type` (EXECUTIVE_SUMMARY, SUBSCRIPTION_LIST, RENEWAL_CALENDAR, OVERLAP_ANALYSIS, COST_BREAKDOWN), `format` (CSV, PDF)
  - CSV export: straightforward data dump
  - PDF export: use a basic HTML-to-PDF approach (weasyprint or similar — add dependency)
  - Return a download URL
  - Performance target: < 10 seconds (Section 6.1)

### 4. Notification System (`app/domains/notifications/`)

Create `service.py`, `repository.py`, `router.py`, `schemas.py`, and add a `notifications` table if needed (or use RenewalMilestone.alert_status + a lightweight notification queue):

**R-NOT-01: Alert Priority Classification**
| Priority | Triggers | Delivery |
|---|---|---|
| CRITICAL | Notice deadline < 7 days, Contract value > $100K at risk | In-app + Email immediately |
| HIGH | Renewal window 30 days, Dormant subscription found | In-app + Email daily digest |
| MEDIUM | Renewal 60-90 days, Usage decline detected | In-app + weekly digest |
| LOW | New overlap detected, scenario completed | In-app only |

**R-NOT-02: Alert De-duplication**
- Don't re-send same alert type for same entity within alert window
- Respect ACKNOWLEDGED and SNOOZED states
- Snooze options: 7, 14, 30 days, or "Until next milestone"

**R-NOT-03: Escalation**
- If CRITICAL/HIGH alert unactioned for `escalation_days` (default 7): escalate to TENANT_ADMIN

**Endpoints:**
- `GET /notifications` — list notifications for current user (unread first, paginated)
- `GET /notifications/unread-count` — badge count
- `PATCH /notifications/{id}/acknowledge` — mark as acknowledged
- `PATCH /notifications/{id}/snooze` — snooze with duration
- `POST /notifications/process` — trigger notification processing (for cron)

### 5. Background Job Scheduling

Set up the background job infrastructure:

- Use `arq` (Redis-backed async task queue) — add `arq` as dependency
- Scheduled jobs:
  - **Daily:** Renewal milestone check (R-REN-01, R-REN-02), usage decline detection, contract status updates (ACTIVE → EXPIRING when within 90 days)
  - **On-demand:** Overlap recomputation (triggered by subscription changes), report generation
- `GET /admin/jobs/status` — PLATFORM_ADMIN view of job status

### 6. Performance Optimisation

- Add Redis caching for dashboard endpoints (cache TTL: 5 minutes, invalidate on data change)
- Dashboard queries should use SQL aggregations, not load all records into Python
- Ensure list endpoints respect pagination and never return unbounded result sets

**Patterns:**
- Dashboard endpoints are read-only, no mutations
- Use SQL `GROUP BY`, `SUM`, `COUNT` for aggregations — don't compute in Python
- Cache dashboard results in Redis with tenant-scoped keys: `dashboard:{tenant_id}:overview`
- Notification processing is idempotent — safe to run multiple times
- Background jobs use `arq` worker, configured in `app/core/worker.py`

**Verification:** After implementation:
1. Populate a tenant with realistic data (10+ subscriptions, 3+ vendors, usage data, overlaps)
2. Hit each dashboard endpoint and verify aggregations are correct
3. Show that EXECUTIVE_VIEWER gets summary-only cost data
4. Export a subscription list as CSV and an executive summary as PDF
5. Show notifications generated for upcoming renewals
6. Show notification de-duplication (same alert not sent twice)
7. Show snooze working
8. Verify dashboard response times < 3 seconds

---END---
