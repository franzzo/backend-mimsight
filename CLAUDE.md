# Backend Development Guidelines

## Architecture
- **Stack:** FastAPI (Python 3.11+) · SQLAlchemy 2.0 · Pydantic v2 · PostgreSQL · Alembic
- **Principle:** DB stays normalized; API responses denormalized for frontend efficiency.
- **File layout:** `models.py` → `schemas.py` → `repository.py` → `service.py` → `router.py`

---

## Pattern Decision Tree

```
Need to add a field?
├─ User input / needs storing?          → Real DB Column  (model + migration + RLS + schemas)
├─ Derived from existing relationship?  → Hybrid Property (@hybrid_property + Read schema only)
└─ SQL aggregation / calculation?       → Service-Layer   (repo method + ApiResponseModel)
```

### Real DB Column
Steps: model → `alembic revision --autogenerate` → apply RLS if TenantScopedMixin → Create/Update/Read schemas.

### Hybrid Property
Steps: `@hybrid_property` on model → field on `{Entity}Read` only — no migration needed.
- Return `str` (not `str | None`) when FK is NOT NULL + `lazy="selectin"` — no defensive `if x else None` guards.
- **Single-hop within own domain only.** Cross-domain traversals (e.g. `subscription.product.vendor.vendor_name`) belong in the Service-Layer Calculation branch via explicit repo JOINs.
- Examples: `VendorProduct.vendor_name` · `Subscription.contract_reference` (same-domain contract FK) — *not* `OverlapAnalysis.vendor_a_name` (cross-domain → use Service-Layer Calculation branch instead)

### Service-Layer Calculation (Aggregations)
Steps: repo method → `ApiResponseModel` subclass → `response_model=list[XxxRead]` on router.
- **Never return `list[dict]`** — untyped dicts are invisible to mypy and Pydantic, making field-type bugs undetectable until runtime.
- This is especially critical for taxonomy fields (`product_category`, `vendor_type`, etc.): because those are DB-managed at runtime with no Python enum types, `ApiResponseModel` is the *only* compile-time safety net. See `app/domains/taxonomy/CLAUDE.md`.
- Examples: `get_vendor_enrichment()` · `get_normalised_costs()` · `get_bu_allocation_matrix()`

---

## HTTP Method Convention

| Method | When to use |
|---|---|
| `PATCH` | Partial update — body is `Partial[XxxUpdate]` or a subset of fields. **Default for all update endpoints.** |
| `PUT` | Full replacement or upsert — the entire resource is always sent (e.g. budget allocations, scoring config overrides, contact records). |

**Rule:** If the Update schema is `Optional`-field-heavy or derives from `Partial`, use `PATCH`. If the operation is idempotent and replaces the whole resource, use `PUT`. When in doubt, use `PATCH`.

This convention is enforced at the frontend by `openapi-fetch` — a method mismatch is a TypeScript compile error. Do not add both `PUT` and `PATCH` to the same route as a workaround.

---

## Key Conventions

| Convention | Rule |
|---|---|
| Relationships | Always `lazy="selectin"` for async compatibility |
| Soft deletes | Set `deleted_at = datetime.now(timezone.utc)` — never hard delete |
| Query active | `.where(Entity.deleted_at.is_(None))` |
| Schema base | `ReadBaseModel` (ORM) · `ApiResponseModel` (aggregations) · `BaseModel` (input) |
| Enums | `ReadBaseModel` has `use_enum_values=True` — never call `.value` manually on serialized fields |
| Taxonomy fields | `Mapped[str]` — plain string, never enum. See `app/domains/taxonomy/CLAUDE.md` |
| Imports | Never `from x import y` inside a function body when `y` is already imported at module level — see **Python Inline Import Rule** below |

---

## Async SQLAlchemy — Repo-Layer Re-select Rule

**`expire_on_commit=False` is set** on the session factory — objects are not expired after commit.
However, objects *constructed in Python* and inserted via `session.add()` + `flush()` have
**never been loaded via a SELECT**, so `lazy="selectin"` relationships are uninitialised.
When FastAPI's Pydantic serialization (synchronous) accesses a relationship-traversing hybrid
property on such an object, SQLAlchemy tries to async-load it outside a greenlet → `MissingGreenlet`.

**Rule:** Every `repo.create_*` function must re-select the inserted row after `flush()`.
`lazy="selectin"` fires during the SELECT, loading all relationships within the async greenlet.
With `expire_on_commit=False`, this loaded state survives the router's `await session.commit()`.
Routers need no special handling — `return obj` after commit is always safe.

```python
# WRONG — object was never loaded via SELECT; relationships are uninitialised
async def create_vendor_note(session, note) -> TenantVendorNote:
    session.add(note)
    await session.flush()
    return note  # creator relationship not loaded → MissingGreenlet on serialization

# RIGHT — re-select triggers lazy="selectin"; expire_on_commit=False preserves state
async def create_vendor_note(session, note) -> TenantVendorNote:
    session.add(note)
    await session.flush()
    result = await session.execute(select(TenantVendorNote).where(TenantVendorNote.note_id == note.note_id))
    return result.scalar_one()
```

**Router code needs no change** — the loaded state survives commit:
```python
# This is always correct after the repo-layer fix is in place
note = await service.create_vendor_note(session, vendor_id, body, current_user)
await session.commit()
return note  # relationships already loaded; expire_on_commit=False preserves them
```

**Exempt:** `ingestion/` loaders — bulk pipeline creates, never serialized as API responses.

**Acceptance grep** — scan for the anti-pattern before every PR:
```bash
grep -A2 "await session.flush()" app/domains/*/repository.py | grep "return " | grep -v "scalar_one\|scalar_one_or_none\|len("
```
Any hit means a `create_*` function is returning a never-loaded object.

---

## Async SQLAlchemy — Worker Session Rule

**All worker jobs and worker utilities must use `ctx["db_session"]()`** — never bare `AsyncSession(engine)`.

`ctx["db_session"]` is an `async_sessionmaker(engine, expire_on_commit=False)` created in `startup()`.
Bare `AsyncSession(engine)` defaults to `expire_on_commit=True`, which expires all ORM objects after
every `session.commit()`. Any subsequent attribute access triggers `await_only()` outside a
`greenlet_spawn` context → `MissingGreenlet` crash. This affects every job that commits mid-execution
and then reads from any ORM object — not just ingestion.

```python
# WRONG — expire_on_commit=True by default; MissingGreenlet after any commit
async with AsyncSession(ctx["db_engine"]) as session:
    ...

# RIGHT — uses factory with expire_on_commit=False, matching the main app
async with ctx["db_session"]() as session:
    ...
```

**Worker database URL:** Always use `settings.async_database_url` (not `settings.database_url`) when
creating the engine in `startup()`. Railway injects `DATABASE_URL` as `postgresql://` (psycopg2 format).
`async_database_url` rewrites the driver to `postgresql+asyncpg://`. Using `database_url` directly
causes `ModuleNotFoundError: No module named 'psycopg2'` on Railway even though psycopg2 is not installed.

**Acceptance grep** — scan for bare AsyncSession in worker code before every PR:
```bash
grep -rn "AsyncSession(" app --include="*.py" | grep -v "database.py\|# noqa\|AsyncSession\["
```
Only `database.py` (factory definition) and comments should appear. Any other hit is a violation.

---

## Raw SQL (`text()`) Rules

**NEVER write `:param_name::type` in `text()` queries.** SQLAlchemy's parameter regex refuses
to match `:param_name` when immediately followed by `::` — the substitution is silently skipped,
the raw `:param_name::type` reaches asyncpg, and PostgreSQL throws `syntax error at or near ":"`.

```python
# WRONG — :tenant_id is never substituted; asyncpg receives the raw colon
text("WHERE x = :tenant_id::uuid")

# RIGHT — declare the type on the bindparam; no cast needed in the SQL
text("WHERE x = :tenant_id").bindparams(bindparam("tenant_id", type_=PGUUID(as_uuid=True)))

# ALSO RIGHT — CAST() syntax avoids the :: conflict (acceptable fallback)
text("WHERE x = CAST(:tenant_id AS uuid)")
```

**NEVER build numbered params manually for IN clauses** (`sub_0`, `sub_1`, ...).
Use `bindparam("name", expanding=True, type_=PGUUID(as_uuid=True))` — pass a `list[UUID]`
directly; SQLAlchemy expands it into positional placeholders at execution time.

```python
# WRONG — manual loop, numbered params, ::uuid cast conflict
placeholders = ", ".join(f":sub_{i}::uuid" for i in range(len(ids)))
sub_filter = f"AND id IN ({placeholders})"

# RIGHT — single expanding param, no string building, no cast conflict
sub_filter = "AND id IN :ids"
bp = bindparam("ids", expanding=True, type_=PGUUID(as_uuid=True))
sql = text(f"... {sub_filter}").bindparams(bp)
params = {"ids": ids}  # list[UUID] passed directly
```

**Column-expression casts are fine** — `unnested.alt_id::uuid` in a SELECT or JOIN is a SQL
expression cast on a column, not on a parameter. It never involves `:name` syntax and is safe.

---

## RLS — Mandatory for Every TenantScopedMixin Table

Apply in the **same migration** as `op.create_table`. Use this exact pattern verbatim:

```python
# upgrade() — after op.create_table(...)
for table in ["new_table_name"]:
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY;")
    op.execute(f"DROP POLICY IF EXISTS tenant_isolation_policy ON {table};")
    op.execute(f"DROP POLICY IF EXISTS superuser_bypass_policy ON {table};")
    op.execute(f"""
        CREATE POLICY tenant_isolation_policy ON {table}
            USING (tenant_id = current_setting('app.current_tenant_id', true)::uuid)
            WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true)::uuid);
    """)
    op.execute(f"""
        CREATE POLICY superuser_bypass_policy ON {table}
            FOR ALL TO mktintel USING (true) WITH CHECK (true);
    """)

# downgrade() — before op.drop_table(...)
for table in ["new_table_name"]:
    op.execute(f"DROP POLICY IF EXISTS superuser_bypass_policy ON {table};")
    op.execute(f"DROP POLICY IF EXISTS tenant_isolation_policy ON {table};")
    op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY;")
    op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY;")
```

- `DROP POLICY IF EXISTS` before every `CREATE POLICY` — prevents `DuplicateObjectError` on Railway redeploys.
- `current_setting(..., true)` returns NULL when unset → zero rows visible (safe default).
- Canonical reference: `migrations/versions/p12a1b2c3d4e5_rls_phase9_plus_tables.py`

---

## Soft-Delete + Uniqueness — Partial Unique Index Rule

**Rule: any table with both a `deleted_at` column (soft-delete) and a `UNIQUE` constraint
must scope that constraint to active rows only, via a partial unique index.** Never
`sa.UniqueConstraint(...)` on a soft-deletable table.

**Why:** a plain `UniqueConstraint` counts soft-deleted rows toward uniqueness. If a row
is set, then cleared (soft-deleted), a later attempt to set a new value for that same
key falls into the create branch (the active-only lookup correctly finds nothing) and
collides with the dead row on INSERT — `UniqueViolation`, surfaced to the user as an
opaque 500. The business rule ("one *active* X per key") and the DB-enforced rule ("one
X per key, ever") silently diverge the moment anyone clears-then-resets a value.

*Incident reference: migration `p79a1b2c3d4e5` (`product_embeddedness_ratings`) shipped
a plain `UniqueConstraint(product_id, indicator_code)`. On 2026-07-16 this surfaced as
"Failed to save rating." for Argus AgriMarkets — clearing "Used In Risk Reporting" then
re-rating it hit the dead row. The same defect was found in three more tables via a
full-codebase audit (migrations `p177`–`p181` fix all four): `tenant_embeddedness_weight_overrides`,
`tenant_criticality_weight_overrides`, `tenant_embeddedness_subscription_overrides`,
`subscription_user_assignments`.*

### The pattern — migration

```python
# WRONG — plain constraint counts soft-deleted rows
op.create_table(
    "new_table",
    ...,
    sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    sa.UniqueConstraint("tenant_id", "some_code", name="uq_new_table_key"),
)

# RIGHT — partial index scoped to active rows
op.create_index(
    "uq_new_table_key",
    "new_table",
    ["tenant_id", "some_code"],
    unique=True,
    postgresql_where=sa.text("deleted_at IS NULL"),
)
```

### The pattern — ORM model

`sa.UniqueConstraint` has no `WHERE` option — use `Index(..., unique=True, postgresql_where=...)`
in `__table_args__` instead, so the model matches the DB and `alembic --autogenerate`
doesn't try to revert the fix on a later migration:

```python
__table_args__ = (
    Index(
        "uq_new_table_key",
        "tenant_id", "some_code",
        unique=True,
        postgresql_where="deleted_at IS NULL",
    ),
)
```

### The pattern — service-layer write path

The create-or-update lookup must see soft-deleted rows too, and resurrect (not
re-insert) when it finds one:

```python
# WRONG — lookup only sees active rows; a cleared-then-reset value crashes on INSERT
existing = await repo.get_thing_by_key(session, tenant_id, code)  # filters deleted_at IS NULL
if existing is None:
    obj = Thing(tenant_id=tenant_id, code=code, ...)   # collides with the dead row
    ...

# RIGHT — lookup sees soft-deleted rows; resurrect instead of insert
existing = await repo.get_thing_by_key_any(session, tenant_id, code)  # no deleted_at filter
if existing is not None:
    existing.value = new_value
    existing.deleted_at = None   # resurrect
    ...
else:
    obj = Thing(tenant_id=tenant_id, code=code, ...)
```

If the create path has no existing-row check at all (unconditional insert), add one —
and raise `BusinessRuleViolation` for a genuine active duplicate rather than letting a
raw `IntegrityError` reach the user as a 500.

### Checklist for any new soft-deletable table with a uniqueness rule

- [ ] Migration uses `op.create_index(..., postgresql_where=sa.text("deleted_at IS NULL"))`, never `sa.UniqueConstraint`
- [ ] ORM model's `__table_args__` uses `Index(..., postgresql_where=...)`, matching the migration
- [ ] Write-path lookup (`get_*_by_key`) has an `_any` variant that omits the `deleted_at` filter, used only by the create-or-update path
- [ ] Found row that's soft-deleted → resurrect (`deleted_at = None` + field updates), never re-insert
- [ ] Found row that's active → existing behavior (update in place, or reject as duplicate if creation is meant to be exclusive)

---

## Cross-Domain Boundary Rules — Vendors

**Service layer (MANDATORY):** No `service.py` outside `vendors/` may import from `app.domains.vendors.models`.
Call `vendors/service.py` functions instead — they return Pydantic DTOs.

**Repository layer:** May import vendor models for SQL JOINs only.
Every such import must be top-level with a `# cross-domain JOIN dependency` comment.
No inline imports, no ORM traversal beyond join keys (`vendor_id`, `vendor_name`).

**ORM traversal ban:** `subscription.contract.vendor.vendor_name` and similar multi-hop traversals are banned.
Replace with explicit JOINs in repository or `vendor_service` calls in service.

**Model layer:** Domain models that reference other domains via `relationship()` must use `TYPE_CHECKING` imports to resolve forward-reference string annotations for mypy without creating runtime circular imports. No `# noqa: F821` suppressors — resolve the name properly or remove the relationship. Cross-domain `hybrid_property` traversals that chain through cross-domain relationships are banned; those fields must come from explicit repository JOINs returning typed schema objects.

---

## Shared Utilities — FX Normalisation

**Single implementation rule:** `get_fx_rate_map` lives in `app/shared/fx.py`. No domain may define its own copy. `TenantFxRate` belongs to the costs domain — a utility querying it has no legitimate home in any other domain's repository. `app/shared/` is the correct location for cross-cutting infrastructure that multiple domains consume.

**Usage pattern — always bulk pre-fetch, never per-row lookup:**

```python
from app.shared.fx import get_fx_rate_map

fx_map = await get_fx_rate_map(session, tenant.reporting_currency, tenant_id)
normalised = amount * fx_map.get(currency_code, Decimal("1"))
```

The `.get(currency_code, Decimal("1"))` fallback is correct only when `currency_code == reporting_currency` (no conversion needed). For any other currency not in the map, the amount cannot be normalised.

**R-CST-01 — exclusion rule (mandatory):** When a subscription's currency has no FX rate in the map, exclude it from aggregates entirely. Never mix unconverted amounts with normalised ones. Track the failure explicitly:

```python
fx_map = await get_fx_rate_map(session, reporting_currency, tenant_id)
unconverted: list[str] = []

for row in rows:
    rate = fx_map.get(row.currency_code)
    if rate is None and row.currency_code != reporting_currency:
        unconverted.append(row.currency_code)
        continue  # exclude — do not use Decimal("1") as a silent fallback
    normalised_cost = row.annual_cost * (rate or Decimal("1"))
```

**What not to do:**
- Do not define `get_fx_rate_map` in any domain `repository.py`
- Do not silently fall back to `Decimal("1")` for currencies with no rate — that silently treats unconvertible amounts as already in reporting currency

---

## Service Boundary Rule — ORM Must Not Cross into the Router

**Rule:** When a Read schema contains fields that are not DB columns or `@hybrid_property` on the ORM model, the service function **must** build and return the complete Pydantic read schema. The router must never receive a raw ORM object for serialisation against such a schema.

ORM objects belong inside the service/repository layer. Only Pydantic read schemas cross the service → router boundary.

```
ORM layer    →    Service layer             →    Router
Contract          _contract_to_read()            return enriched  ← correct
                  builds ContractRead

Contract          (no enrichment)                return contract  ← BREAKS at runtime
                                                                    when vendor_name missing
```

### The `_xxx_to_read()` Pattern

Any time a Read schema has cross-domain fields (fields that require a JOIN to another domain's table), create a private enrichment function in `service.py` that:
1. Calls a dedicated repo JOIN function (e.g. `repo.get_contract_cross_domain_names`)
2. Builds and returns the Pydantic read schema via `model_validate()`

```python
# service.py — the ONLY path that produces a ContractRead
async def _contract_to_read(session: AsyncSession, c: Contract) -> ContractRead:
    cross = await repo.get_contract_cross_domain_names(session, c.contract_id)
    return ContractRead.model_validate(
        {**c.__dict__, "vendor_name": cross["vendor_name"], "backup_owner_name": cross["backup_owner_name"]}
    )

# router.py — every endpoint that returns ContractRead calls this, no exceptions
enriched = [await service._contract_to_read(session, c) for c in items]
return PaginatedResponse(items=enriched, ...)
```

**This applies to every endpoint** — list, get, create, update, delete (if it returns the schema). Missing it on even one endpoint causes a 500 at runtime when records exist in the database.

### Repo JOIN function rules

The repo function that fetches cross-domain names must:
- Use `.select_from(AnchorModel)` to set an unambiguous FROM clause — required whenever the SELECT columns span multiple tables
- Use `INNER JOIN` for required FK relationships, `LEFT OUTER JOIN` for nullable FKs
- Return a plain `dict`, never an ORM object

```python
# repository.py — correct pattern
async def get_contract_cross_domain_names(session: AsyncSession, contract_id: UUID) -> dict:
    result = await session.execute(
        select(Vendor.vendor_name, UserAccount.full_name)
        .select_from(Contract)                                          # ← explicit anchor
        .join(Vendor, Vendor.vendor_id == Contract.vendor_id)
        .outerjoin(UserAccount, UserAccount.user_id == Contract.backup_owner_id)
        .where(Contract.contract_id == contract_id)
    )
    row = result.one_or_none()
    if row is None:
        return {"vendor_name": None, "backup_owner_name": None}
    return {"vendor_name": row[0], "backup_owner_name": row[1]}
```

Omitting `.select_from()` when the SELECT spans multiple tables raises `InvalidRequestError: Can't determine which FROM clause to join from` at runtime.

### How to identify which schemas need this pattern

A Read schema needs `_xxx_to_read()` if **any required field** (no `= None` default) is absent from both:
- the ORM model's mapped columns, and
- the ORM model's `@hybrid_property` attributes

Quick check:
```python
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.ext.hybrid import hybrid_property

mapper = sa_inspect(MyModel)
orm_attrs = {c.key for c in mapper.columns} | {
    k for k, v in vars(MyModel).items() if isinstance(v, hybrid_property)
}
required_schema_fields = {k for k, v in MyRead.model_fields.items() if v.is_required()}
gaps = required_schema_fields - orm_attrs
# Any non-empty gaps → _xxx_to_read() is mandatory
```

### Reference implementations

| Domain | Enrichment function | Repo JOIN function | Gap fields |
|---|---|---|---|
| `contracts` | `service._contract_to_read()` | `repo.get_contract_cross_domain_names()` | `vendor_name`, `backup_owner_name` |
| `contracts` | `service._subscription_to_read()` | `repo.get_subscription_cross_domain_names()` | `vendor_id`, `vendor_name`, `product_name`, `business_unit_name` |
| `usage` | `service._usage_metric_to_read()` | `repo.get_usage_metric_cross_domain_names()` | `product_name`, `user_name` |

---

## Schema Change Checklist

**Every migration that adds, removes, or renames a DB column must walk this checklist before the PR is merged.** Skipping any layer causes silent runtime failures that are expensive to trace.

> *Incident reference: migration `p71a1b2c3d4e5` dropped `vendor_products.embeddedness_indicators` on 2026-04-24. Six layers were left out of sync — `reference_checks.py`, frontend TypeScript interfaces, frontend Zod response schemas, frontend form schemas, ingestion validator/template/row_model, and scenarios dead code. Result: "Failed to load products", "Failed to load subscriptions", "Failed to load contracts" across three pages.*

### Checklist

```
When any DB column is added, removed, or renamed:

Backend:
  □ models.py                — add/remove/rename the Mapped[] column
  □ schemas.py (Pydantic)    — update all Read/Create/Update schemas that reference the field
  □ reference_checks.py      — update _TAXONOMY_SCALAR_REFS or _TAXONOMY_ARRAY_REFS if the
                               field is taxonomy-validated (empty the list if column dropped)
  □ ingestion validator      — update app/domains/ingestion/validators/<template>.py
  □ ingestion template       — update app/domains/ingestion/templates/<template>.py
  □ ingestion row_model      — update app/domains/ingestion/row_models/<template>.py
  □ ingestion loader         — update app/domains/ingestion/loaders/<template>.py if the
                               field is written to the DB during ingestion
  □ downstream consumers     — grep all domains for the field name; update any service/schema
                               that references it (scenarios, portfolio_insights, renewals, etc.)

Frontend:
  □ TypeScript interface      — src/lib/api/types/<domain>.ts (the interface block)
  □ Zod response schema       — src/lib/api/types/<domain>.ts (the z.object() block)
  □ Zod form schema           — src/lib/api/types/<domain>.ts (create/update schemas)
                               only if field is user-editable
  □ Form component            — src/features/<domain>/<form>.tsx if the field has a UI input
  □ Page pre-fill             — any edit page that seeds defaultValues from the Read schema
```

### Verification grep

After completing the checklist, run this to confirm no stale references remain:

```bash
# Replace <field_name> with the actual column name
grep -rn "<field_name>" backend/app/ --include="*.py" | grep -v "__pycache__"
grep -rn "<field_name>" frontend/src/ --include="*.ts" --include="*.tsx"
```

Zero unexpected hits = safe to merge.

---

## Three-Tier Data Architecture (HARD RULE — never violate)

Each tool does exactly one job.  Nothing overlaps.

| Tier | Tool | Owns | Never owns |
|---|---|---|---|
| 1 | Alembic migrations | DDL (schema) + bootstrap rows (roles, platform tenant, admin user) + **taxonomy seed data** | vendor/product catalogue data, test data |
| 2 | Ingestion pipeline | analyst-managed platform catalogue data (vendors, products, coverage) | schema, taxonomy, test data |
| 3 | `scripts/seed_test_data.py` | tenant-scope test/demo data — wipe-and-reseed anytime | schema, catalogue data |

**Why taxonomy lives in Alembic (not ingestion):** Taxonomy is reference/configuration data — small, infrequently changed, and managed by PLATFORM_ADMIN via the `/taxonomy/` CRUD API. A flat CSV ingestion template would add significant complexity for no real benefit. Taxonomy rows in migrations are recoverable via `alembic upgrade heads` and are treated the same as bootstrap rows.

**What is forever banned from Alembic migrations:**
- Vendor / product rows (those go through the VENDOR_CATALOG / PRODUCT_CATALOG ingestion pipeline)
- Tenant test/demo data (that goes in `scripts/seed_test_data.py`)
- Any wipe-and-reseed of existing rows (p43 was the last — never again)

**`app/seeds/` is dead.** The directory contains only a tombstone `__init__.py`.  Do not create new files there.  Do not resurrect old scripts.

**Before adding a taxonomy migration — read `app/domains/taxonomy/CLAUDE.md` first.** It contains the full migration history, current totals per dimension, and the p51 pattern to follow. Current totals (as of p162): vendor_types=7, segments=12, subsegments=55, market_sectors=21, regions=8, criticalities=9, pricing_models=10 active (3 soft-deactivated: ENTERPRISE_LICENSE, DATA_FEED_LICENSING, BENCHMARK_LICENSING), delivery_methods=12 active (1 soft-deactivated: HISTORICAL_ARCHIVES), embeddedness_indicators=8 active (1 soft-deactivated: STANDALONE), product_categories=16 active (1 soft-deleted: TRANSACTION_DATA), data_types=14 active (1 soft-deleted: ANALYTICS_TOOLS), usage_contexts=8, update_frequencies=11, dependency_types=8, capabilities=14, rating_levels=3, market_hubs=158, license_structures=11 (p103+p119+BENCHMARK_LICENSE via API+p153), regulatory_relevance=6, benchmark_accreditations=4.

---

## Railway Deployment Rules

**Schema changes (DDL) must be an Alembic migration — never a terminal script.**
**Test/demo data seed (DML) must use `scripts/seed_test_data.py` — never an Alembic migration.**

| Concern | Tool | Why |
|---|---|---|
| CREATE TABLE / ALTER TABLE / ADD COLUMN | Alembic migration | Tracked in `alembic_version`, runs automatically on deploy via `start.sh` |
| INSERT/UPDATE test & demo data | `scripts/seed_test_data.py` | Re-runnable without touching migration chain; wipe-first ensures clean state |
| Platform catalogue (vendors, products, coverage) | Ingestion pipeline | Runtime-managed via VENDOR_CATALOG / PRODUCT_CATALOG CSV upload |
| Taxonomy values (new segment, delivery method, etc.) | Alembic migration | Config-level reference data; managed via `/taxonomy/` API at runtime, seeded via migration for restore |

Mixing seed data into migrations causes data gaps across phases and requires migration gymnastics that can corrupt `alembic_version`. Keep the two concerns strictly separate.

Workflow for schema changes:
1. Create migration in `migrations/versions/` with the next revision ID.
2. Test locally: `uv run alembic upgrade heads` (verify it applies cleanly or is a no-op).
3. Commit and push — Railway auto-runs `alembic upgrade heads` via `start.sh` on deploy.

Workflow for test/demo data re-seed:
- Local: `uv run python scripts/seed_test_data.py`
- Railway: `railway run python scripts/seed_test_data.py` (no redeploy required)
- The `APP_ENV` guard in the script prevents accidental runs outside `development`, `staging`, or `demo`.

**Multiple heads:** Always `alembic upgrade heads` (plural) — `head` (singular) fails when multiple heads exist.
`start.sh` already uses `heads` — never revert it. Merge two heads: `down_revision = ("rev1", "rev2")`.

---

## Python Inline Import Rule

**Never write `from x import y as alias` inside a function body when `alias` is
already defined by a module-level import in the same file.** Python classifies
any assigned name as local to the entire function at compile time — an inline
import that shadows a module-level alias causes `UnboundLocalError` on every use
of that name *above* the inline import, even though the code reads correctly
line-by-line.

Inline imports for cross-domain circular-import prevention are fine and common
in this codebase — the rule only applies when the **same alias** already exists
at module level.

```python
# module level — already imported
from app.domains.contracts import repository as contract_repo

# WRONG — shadows module-level alias; raises UnboundLocalError at line above
async def get_usage_decline_alerts(...):
    await contract_repo.get_subscription_by_id(...)       # ← UnboundLocalError
    if condition:
        from app.domains.contracts import repository as contract_repo  # ← bug

# RIGHT — delete the inline import; use the module-level name directly
async def get_usage_decline_alerts(...):
    await contract_repo.get_subscription_by_id(...)
    if condition:
        await contract_repo.get_subscription_cross_domain_names(...)
```

**Before adding any inline `from x import y as alias`:** grep the top of the
file for `as alias` — if the same alias already exists at module level, do not
add the inline import.

**Acceptance check** — must print `OK`:
```bash
python3 - <<'EOF'
import re, glob, sys
errors = []
for path in glob.glob("backend/app/domains/*/service.py") + \
            glob.glob("backend/app/domains/*/repository.py") + \
            glob.glob("backend/app/domains/*/router.py") + \
            glob.glob("backend/app/domains/*/*_service.py"):
    lines = open(path).read().splitlines()
    module_aliases = {
        m.group(1)
        for line in lines
        for m in [re.match(r"^from \S+ import \S+ as (\w+)", line)]
        if m
    }
    for i, line in enumerate(lines, 1):
        m = re.match(r"^\s{4,}from \S+ import \S+ as (\w+)", line)
        if m and m.group(1) in module_aliases:
            errors.append(f"{path}:{i}: inline import shadows module-level alias '{m.group(1)}'")
print("\n".join(errors) if errors else "OK")
sys.exit(bool(errors))
EOF
```

---

## Best Practices

1. Read existing code first — find similar patterns before implementing.
2. Naming: `{entity}_{field}` for denormalized fields.
3. Validate at system boundaries only — trust internal relationships (never add defensive null guards on NOT NULL FKs).
4. Every `TenantScopedMixin` table needs RLS in the same migration — no exceptions.
5. Keep Create/Update schemas minimal — only fields the user can actually set.

---

## Domain-Specific Rules

Loaded automatically when working in these directories:
- **`app/domains/ingestion/CLAUDE.md`** — 12 standing requirements for the ingestion domain.
- **`app/domains/taxonomy/CLAUDE.md`** — taxonomy architecture rules, full migration history, and current dimension totals. **Read this before adding any taxonomy migration.**

---

## VERIFY, DON'T ASSUME
Before writing any code: find the model definition → read actual column names → check Pydantic v2 patterns.

## Quick Commands
```bash
alembic revision --autogenerate -m "description"  # create migration
alembic upgrade heads                              # run (always plural)
alembic downgrade -1                              # rollback one
alembic current && alembic history                # inspect state
uv run honcho start                               # start web + all 3 worker tiers (use this, not uvicorn directly)
uv run arq app.worker.CriticalWorkerSettings      # start critical worker only (ENTERPRISE tenant queue)
pytest                                            # run tests
```

---
**Last Updated:** 2026-06-07 · **Architecture:** Hybrid Properties + DB Taxonomy + Three-Tier Data (Production)
