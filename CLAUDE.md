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
- Examples: `VendorProduct.vendor_name` · `Subscription.product_name` · `OverlapAnalysis.vendor_a_name`

### Service-Layer Calculation (Aggregations)
Steps: repo method → `ApiResponseModel` subclass → `response_model=list[XxxRead]` on router.
- **Never return `list[dict]`** — untyped dicts are invisible to mypy and Pydantic, making field-type bugs undetectable until runtime.
- This is especially critical for taxonomy fields (`product_category`, `vendor_type`, etc.): because those are DB-managed at runtime with no Python enum types, `ApiResponseModel` is the *only* compile-time safety net. See `app/domains/taxonomy/CLAUDE.md`.
- Examples: `get_vendor_enrichment()` · `get_normalised_costs()` · `get_bu_allocation_matrix()`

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

## Cross-Domain Boundary Rules — Vendors

**Service layer (MANDATORY):** No `service.py` outside `vendors/` may import from `app.domains.vendors.models`.
Call `vendors/service.py` functions instead — they return Pydantic DTOs.

**Repository layer:** May import vendor models for SQL JOINs only.
Every such import must be top-level with a `# cross-domain JOIN dependency` comment.
No inline imports, no ORM traversal beyond join keys (`vendor_id`, `vendor_name`).

**ORM traversal ban:** `subscription.contract.vendor.vendor_name` and similar multi-hop traversals are banned.
Replace with explicit JOINs in repository or `vendor_service` calls in service.

---

## Railway Deployment Rules

**Any DB data change (UPDATE/INSERT/DELETE) must be an Alembic migration — never a terminal script.**
Terminal SQL and Python scripts only touch the local PostgreSQL instance.
Railway has its own separate database that is never touched by local terminal commands.

Workflow for every DB fix:
1. Create migration in `migrations/versions/` with the next revision ID.
2. Test locally: `uv run alembic upgrade heads` (verify it applies cleanly or is a no-op).
3. Commit and push — Railway auto-runs `alembic upgrade heads` via `start.sh` on deploy.

**Multiple heads:** Always `alembic upgrade heads` (plural) — `head` (singular) fails when multiple heads exist.
`start.sh` already uses `heads` — never revert it. Merge two heads: `down_revision = ("rev1", "rev2")`.

---

## Known Technical Debt — Vendor Coupling

Fix when next touching these files:

**Service-layer violations** (`from app.domains.vendors.models` imports in service files):
- `reporting/service.py` — lines 639, 689, 743, 962, 1009, 1062
- `reporting/repository.py` — line 291 (also missing cross-domain JOIN comment)
- `notifications/service.py` — lines 351, 442, 524

**ORM traversal violations:**
- `overlaps/coverage_impact_service.py:131`
- `scenarios/service.py:728, 751, 837`
- `notifications/service.py:571`

**Repository notes:** `benchmarks/repository.py:19` — missing cross-domain JOIN comment.
**Exempt:** `ingestion/` — direct vendor imports are correct by design (data pipeline).

---

## Monetary Values — Non-Negotiable Rules

**Invariant:** Every monetary Decimal stored in or returned from a ScenarioAction, OverlapAnalysis, or any aggregation is in the tenant's reporting_currency. No bare-Decimal arithmetic is ever performed across values that could be in different currencies.

**Rule 1 — Storage:** Every DB model column that stores money must have a paired `currency_code: Mapped[str]` (NOT NULL) on the same model. Nullable currency codes are forbidden on monetary columns.
Examples of correct pairing: `Contract.annual_contract_value` + `currency_code`, `Subscription.annual_cost` + `currency_code`.
Counterexample to never repeat: `OverlapAnalysis.potential_savings_low` with no paired currency (this was a bug, now fixed).

**Rule 2 — Aggregation:** Every `sum()` or `func.sum()` over a monetary field must either:
- (a) GROUP BY `currency_code` and return separate rows per currency, OR
- (b) JOIN to `TenantFxRate` and normalise to `reporting_currency` first.

The canonical reference implementation is `_normalised_cost_expr()` and `_latest_fx_rate_subquery()` in `reporting/repository.py`.
Never write `sum(item.cost for item in items)` across a collection that may contain items from different subscriptions/contracts.

**Rule 3 — Input boundary:** Any form or API endpoint that accepts a cost amount must also accept a `currency_code`. If the amount originates from a subscription record, it must be converted from `subscription.currency_code` to the tenant's `reporting_currency` before being submitted. Never submit a bare cost Decimal without knowing its denomination.

**Rule 4 — ScenarioAction specifically:** `current_cost`, `proposed_cost`, and `savings_amount` on `ScenarioAction` are always in the tenant's `reporting_currency`. The form pre-fills `current_cost` by converting `subscription.annual_cost` via the FX rate table. `proposed_cost` is entered and stored in `reporting_currency`. `savings_amount = current_cost - proposed_cost` is therefore always a valid single-currency subtraction.

**Rule 5 — Response schemas:** Every top-level API response schema (router `response_model=`) that contains aggregated monetary values must include a `reporting_currency: str` field. This tells the frontend which currency the monetary values are denominated in, preventing hardcoded `'USD'` fallbacks that break for non-USD tenants. Nested item schemas (e.g. `SpendByVendorItem` inside `DashboardOverviewRead`) inherit denomination from their parent and do not need their own `reporting_currency`. Benchmark schemas use `normalisation_currency: str = "USD"` instead, since benchmark data is always cross-tenant normalised to USD.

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
- **`app/domains/taxonomy/CLAUDE.md`** — taxonomy architecture rules (9 DB-managed dimensions).

---

## VERIFY, DON'T ASSUME
Before writing any code: find the model definition → read actual column names → check Pydantic v2 patterns.

## Quick Commands
```bash
alembic revision --autogenerate -m "description"  # create migration
alembic upgrade heads                              # run (always plural)
alembic downgrade -1                              # rollback one
alembic current && alembic history               # inspect state
uvicorn app.main:app --reload                    # start backend
pytest                                           # run tests
```

---
**Last Updated:** 2026-03-17 · **Architecture:** Hybrid Properties + DB Taxonomy (Production)
