# Development Guidelines for Claude Code

## Architecture Overview

**Tech Stack:**
- **Backend:** FastAPI (Python 3.11+), SQLAlchemy 2.0, Pydantic v2, PostgreSQL
- **Database:** PostgreSQL with Alembic migrations
- **Patterns:** Hybrid properties for denormalization, service-layer for calculations

**Key Principle:** Database stays normalized, API responses are denormalized for frontend efficiency.

---

## Quick Reference: Adding/Modifying Fields

### 1. Real Database Column (Persistent Data)
**When:** User input, data that needs to be stored permanently
**Example:** `vendor_logo_url`, `product_rating`, `contract_reference`

**Steps:**
1. Update SQLAlchemy model (`app/domains/{domain}/models.py`)
2. Create migration: `alembic revision --autogenerate -m "add field_name"`
3. Review migration in `migrations/versions/`
4. **If the model uses `TenantScopedMixin`: apply RLS in the same migration** (see below)
5. Update Pydantic schemas: `{Entity}Create`, `{Entity}Update`, `{Entity}Read`
6. Run migration: `alembic upgrade head`

**Example:**
```python
# models.py
class Vendor(TimestampMixin, SoftDeleteMixin, Base):
    vendor_logo_url: Mapped[str | None] = mapped_column(
        String(500), nullable=True,
    )

# schemas.py
class VendorCreate(BaseModel):
    vendor_logo_url: str | None = Field(None, max_length=500)

class VendorRead(ReadBaseModel):
    vendor_logo_url: str | None
```

---

### 2. Hybrid Property (Denormalized from Relationship)
**When:** Field derived from existing relationships, no data duplication
**Example:** `vendor_name`, `product_name`, `business_unit_name`

**Steps:**
1. Add `@hybrid_property` to model
2. Update `{Entity}Read` schema ONLY (not Create/Update)
3. **No migration needed!**

**Example:**
```python
# models.py
from sqlalchemy.ext.hybrid import hybrid_property

class VendorProduct(Base):
    vendor: Mapped["Vendor"] = relationship(lazy="selectin")

    @hybrid_property
    def vendor_name(self) -> str | None:
        """Denormalized vendor name for API responses."""
        return self.vendor.vendor_name if self.vendor else None

# schemas.py
class ProductRead(ReadBaseModel):
    product_id: UUID
    vendor_id: UUID
    vendor_name: str | None  # ← Add this
```

**Real Examples in Codebase:**
- `VendorProduct.vendor_name` → [vendors/models.py:130](app/domains/vendors/models.py#L130)
- `Subscription.product_name` → [contracts/models.py:171](app/domains/contracts/models.py#L171)
- `OverlapAnalysis.vendor_a_name` → [overlaps/models.py:83](app/domains/overlaps/models.py#L83)

---

### 3. Service-Layer Calculation (Complex Aggregations)
**When:** SQL aggregations, counts, sums, multi-table calculations
**Example:** `product_count`, `tenant_spend`, `total_subscription_cost`

**Steps:**
1. Add calculation method to repository (`app/domains/{domain}/repository.py`)
2. Construct response in router or service
3. Update `{Entity}DetailRead` or `ApiResponseModel` schema
4. **No migration needed!**

**Example:**
```python
# repository.py
async def get_vendor_enrichment(
    session: AsyncSession, vendor_id: UUID, tenant_id: UUID
) -> dict:
    product_count_query = (
        select(func.count(VendorProduct.product_id))
        .where(VendorProduct.vendor_id == vendor_id)
    )
    product_count = (await session.execute(product_count_query)).scalar_one()
    return {"product_count": product_count}

# router.py
@vendor_router.get("/{vendor_id}", response_model=VendorDetailRead)
async def get_vendor(vendor_id: UUID, ...):
    vendor = await service.get_vendor(session, vendor_id)
    enrichment = await repository.get_vendor_enrichment(session, vendor_id, tenant_id)
    return VendorDetailRead(**vendor.__dict__, **enrichment)

# schemas.py
class VendorDetailRead(VendorRead):
    product_count: int  # ← Add this
```

**Real Examples in Codebase:**
- `get_vendor_enrichment()` → [vendors/repository.py:387](app/domains/vendors/repository.py#L387)
- `get_normalised_costs()` → [costs/service.py:311](app/domains/costs/service.py#L311)

---

## Decision Tree: Which Pattern to Use?

```
Need to add a field?
│
├─ Is it USER INPUT or needs to be STORED?
│  └─ YES → Real Database Column (Model + Migration + Schemas)
│
├─ Can it be derived from an EXISTING RELATIONSHIP?
│  └─ YES → Hybrid Property (@hybrid_property + Read schema)
│
└─ Does it need SQL AGGREGATION or COMPLEX CALCULATION?
   └─ YES → Service-Layer Calculation (Repository method + Router/Service)
```

---

## Key Patterns & Conventions

### RLS — Mandatory for Every TenantScopedMixin Table
**Rule:** Every table whose model inherits `TenantScopedMixin` MUST have PostgreSQL
Row Level Security applied in the **same migration** that creates the table.
This is the second layer of tenant isolation (the first is `WHERE tenant_id = X` in queries).
Omitting it means a service-layer bug can silently expose one tenant's data to another.

```python
# In upgrade() — after op.create_table(...)
for table in ["new_table_name"]:
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY;")
    op.execute(f"""
        CREATE POLICY tenant_isolation_policy ON {table}
            USING (tenant_id = current_setting('app.current_tenant_id', true)::uuid)
            WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true)::uuid);
    """)
    op.execute(f"""
        CREATE POLICY superuser_bypass_policy ON {table}
            FOR ALL TO mktintel
            USING (true) WITH CHECK (true);
    """)

# In downgrade() — before op.drop_table(...)
for table in ["new_table_name"]:
    op.execute(f"DROP POLICY IF EXISTS superuser_bypass_policy ON {table};")
    op.execute(f"DROP POLICY IF EXISTS tenant_isolation_policy ON {table};")
    op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY;")
    op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY;")
```

**Key details:**
- `FORCE ROW LEVEL SECURITY` — blocks even the table owner; `superuser_bypass_policy TO mktintel` grants it back for migrations/seeds
- `current_setting(..., true)` — the `true` returns NULL (not an error) when unset → zero rows visible, safe default
- `WITH CHECK` — also blocks INSERT/UPDATE into wrong tenant's rows, not just reads
- Reference: `migrations/versions/p12a1b2c3d4e5_rls_phase9_plus_tables.py` (canonical implementation)
- Full rationale: `migrations/README.md`

**RLS Migration Idempotency — Non-Negotiable Rule:**
Every `CREATE POLICY` in any migration MUST be preceded by `DROP POLICY IF EXISTS`
for the same policy name. This includes brand-new table migrations, not just fix
migrations. Failing to do this causes `DuplicateObjectError` on Railway redeploys
when a later fix migration recreates a policy the original migration already created.

```python
# WRONG — crashes if the policy already exists from a prior migration:
op.execute("CREATE POLICY tenant_isolation_policy ON my_table ...")

# CORRECT — always safe to run, always use this order:
op.execute("DROP POLICY IF EXISTS tenant_isolation_policy ON my_table;")
op.execute("DROP POLICY IF EXISTS superuser_bypass_policy ON my_table;")
op.execute("CREATE POLICY tenant_isolation_policy ON my_table ...")
op.execute("CREATE POLICY superuser_bypass_policy ON my_table ...")
```

The canonical for-loop pattern shown above already includes the drops — use it verbatim
and never deviate from it.

**Verification after migration:**
```bash
# Expect 0 rows — any row here = unprotected tenant-scoped table
docker exec mktintel_postgres psql -U mktintel -d market_intelligence -c "
SELECT tablename FROM pg_tables
WHERE schemaname = 'public' AND rowsecurity = false
  AND tablename NOT IN (
    'alembic_version','benchmark_contributions','commodities','commodity_categories',
    'data_types','geographies','geography_regions','overlap_coverage_details',
    'product_capabilities','product_commodity_coverages',
    'product_datatype_coverages','product_geography_coverages',
    'roles','tenants','vendor_products','vendors'
  )
ORDER BY tablename;"
```

---

### Relationships
**All relationships use `lazy="selectin"`** for async compatibility:
```python
vendor: Mapped["Vendor"] = relationship(lazy="selectin")
products: Mapped[list["VendorProduct"]] = relationship(lazy="selectin")
```

### Soft Deletes
**Never hard delete** - use `deleted_at` timestamp:
```python
# Query active records
.where(Entity.deleted_at.is_(None))

# Soft delete
entity.deleted_at = datetime.now(timezone.utc)
```

### Pydantic Schemas
- **`ReadBaseModel`**: ORM-backed schemas (uses `from_attributes=True`)
- **`ApiResponseModel`**: Manually constructed responses (calculations, aggregations)
- **`BaseModel`**: Input schemas (Create, Update)

### Enums
**Always serialize as values**, not `EnumClass.VALUE`:
```python
# ReadBaseModel already has use_enum_values=True
class ProductRead(ReadBaseModel):
    product_category: ProductCategory  # Serializes as "PRICE_ASSESSMENT"
```

---

## Common Tasks

### Removing a Field (Safe Multi-Step)
```bash
# Step 1: Remove from API schemas (Deploy #1)
# - Remove from Create, Update, Read schemas
# - Frontend stops using it

# Step 2: Create migration (Deploy #2)
alembic revision -m "drop field_name"
# Manually write migration
alembic upgrade head

# Step 3: Remove from model
# - Remove field from SQLAlchemy model
```

### Renaming a Field
```python
# Option 1: Gradual (Zero Downtime)
# Add new field as hybrid property alias
@hybrid_property
def new_name(self) -> str:
    return self.old_name

# Option 2: Direct (Coordination Required)
# Create migration with column rename
op.alter_column('table', 'old_name', new_column_name='new_name')
```

### Changing Field Type
```python
# Migration with data conversion
op.alter_column('vendors', 'year_founded',
                type_=sa.String(4),
                postgresql_using='year_founded::text')
```

---

## File Structure Reference

```
backend/
├── app/
│   ├── domains/
│   │   └── {domain}/
│   │       ├── models.py          # SQLAlchemy ORM models
│   │       ├── schemas.py         # Pydantic request/response schemas
│   │       ├── repository.py      # Database queries (SQL)
│   │       ├── service.py         # Business logic
│   │       └── router.py          # FastAPI endpoints
│   └── shared/
│       ├── schemas.py             # ReadBaseModel, ApiResponseModel
│       └── enums.py               # Shared enums
└── migrations/
    └── versions/                  # Alembic migrations
```

---

## Testing Migrations

**Always test migrations before production:**
```bash
# 1. Backup database
pg_dump market_intelligence > backup.sql

# 2. Test upgrade
alembic upgrade head

# 3. Test downgrade
alembic downgrade -1

# 4. Re-upgrade
alembic upgrade head

# 5. Verify data integrity
# Run application, check endpoints
```

---

## Examples from This Codebase

### Hybrid Properties (Denormalization)
| Model | Property | Purpose |
|-------|----------|---------|
| `VendorProduct` | `vendor_name` | Show vendor name in product lists |
| `Subscription` | `product_name`, `business_unit_name` | Subscription list display |
| `Contract` | `vendor_name`, `subscription_count` | Contract details |
| `OverlapAnalysis` | `product_a_name`, `vendor_b_name` | Overlap analysis display |

### Service-Layer Calculations
| Domain | Method | Purpose |
|--------|--------|---------|
| Vendors | `get_vendor_enrichment()` | Calculate product_count, tenant_spend |
| Costs | `get_normalised_costs()` | FX conversion, percentage calculations |
| Costs | `get_per_user_costs()` | Per-seat cost calculations |

---

## Best Practices

1. **Read existing code first** - Look for similar patterns before implementing
2. **Follow naming conventions** - `{entity}_{field}` for denormalized fields
3. **Document hybrid properties** - Add docstrings explaining what they compute
4. **Test migrations locally** - Never run untested migrations in production
5. **Keep schemas minimal** - Only add fields to Create/Update if users can set them
6. **Use type hints** - All fields should have proper type annotations
7. **Validate at boundaries** - Validate user input in Create/Update schemas
8. **Trust relationships** - Don't validate data from internal relationships
9. **Apply RLS in the same migration** - Any `TenantScopedMixin` table without RLS is a security gap; see the RLS section above

---

## When in Doubt

1. **Search the codebase** for similar fields
2. **Check this file** for the pattern that matches your need
3. **Ask Claude Code to analyze** existing implementations
4. **Start with the simplest approach** - Real column by default, optimize later

---

## VERIFY, DON'T ASSUME
BEFORE writing any code:
✅ Find where models are defined (Grep for class Commodity)
✅ Read the actual model file to see column names
✅ Check Pydantic version patterns (this codebase uses v2)

## Quick Commands

```bash
# Create migration
alembic revision --autogenerate -m "description"

# Run migrations
alembic upgrade head

# Rollback one migration
alembic downgrade -1

# Check current version
alembic current

# View migration history
alembic history

# Start backend
uvicorn app.main:app --reload

# Run tests
pytest
```

---

**Last Updated:** 2026-02-26
**Architecture Version:** Hybrid Properties Pattern (Production)

For questions about this architecture, refer to the commit:
`da2029e - fix: resolve frontend-backend schema mismatches using hybrid properties pattern`

---

## Railway Deployment Rules

**Any fix that changes data in the DB must be an Alembic migration, never an ad-hoc script.**

When asked to fix data (UPDATE/INSERT/DELETE rows), always:
1. Create a migration file in `migrations/versions/` with the next revision ID
2. Run `uv run alembic upgrade heads` locally to verify it applies cleanly (or is a no-op if already fixed locally)
3. Commit and push — Railway runs `alembic upgrade heads` automatically on deploy via `start.sh`

**Never run raw SQL or Python scripts directly against the DB as a "fix."**
Changes made in the terminal only apply to the local PostgreSQL instance.
Railway has its own separate PostgreSQL database — it is never touched by local terminal commands.

**Multiple migration heads:**
This project may have multiple heads (e.g. after branching migrations).
- Always use `alembic upgrade heads` (plural), never `alembic upgrade head` (singular)
- `head` (singular) fails with "Multiple head revisions" when more than one head exists
- `start.sh` already uses `heads` — never change it back to `head`
- When two heads need to be collapsed, create a merge migration with `down_revision = ("rev1", "rev2")`

---

## Ingestion Domain — Standing Requirements

These rules apply to every Claude Code session that touches
`backend/app/domains/ingestion/`. They are non-negotiable for production.

---

### 1. Never Run Alembic Migrations

Do NOT run `alembic upgrade head` during a coding session.
Migration execution is the operator's responsibility.

Your job is to:
1. Generate the migration: `alembic revision --autogenerate -m "description"`
2. Review the generated file in `migrations/versions/`
3. Stop there — do not apply it

---

### 2. PostgreSQL Enum Migrations Cannot Run Inside a Transaction

`ALTER TYPE ... ADD VALUE` cannot execute inside a PostgreSQL transaction.
Alembic wraps all migrations in transactions by default.

Every migration that adds a value to `templatetype` (or any other enum)
MUST use this exact pattern:

```python
def upgrade() -> None:
    # PostgreSQL requires ALTER TYPE ADD VALUE outside a transaction block
    op.execute(sa.text("COMMIT"))
    op.execute(sa.text(
        "ALTER TYPE templatetype ADD VALUE IF NOT EXISTS 'NEW_VALUE'"
    ))

def downgrade() -> None:
    # PostgreSQL does not support removing enum values.
    # To fully downgrade: recreate the enum (complex — document and skip).
    pass
```

Failure to use this pattern causes `alembic upgrade head` to fail with:
  `ERROR: ALTER TYPE ... ADD VALUE cannot run inside a transaction block`

---

### 3. Typed Intermediate Row Models (ValidatedXxxRow)

Every validator returns `list[ValidatedXxxRow]`, not `list[dict]`.
Every loader consumes `list[ValidatedXxxRow]`, not `list[dict]`.

The `row_models/` subpackage holds these Pydantic models. When adding a
new template type, create `row_models/<type>.py` first — it is the
typed contract between the validator and the loader.

When adding a new field to an existing template:
- Add the field to `ValidatedXxxRow` (optional with `None` default)
- Add the field to the validator output
- Add the field to the loader constructor call
- Run `mypy backend/app/domains/ingestion/` to confirm no mismatches

---

### 4. Auto-Generated Enum Descriptions in Templates

All `ColumnDef` descriptions that list valid enum values must be
auto-generated — never hardcoded strings:

```python
# WRONG — goes stale when enum values are added:
ColumnDef("usage_type", True, "text", "LOGIN_COUNT, ACTIVE_USERS, ...")

# CORRECT — always reflects current enum:
from app.shared.enums import UsageType
ColumnDef("usage_type", True, "text", ", ".join(e.value for e in UsageType))
```

---

### 5. RLS Context in Background Jobs

Background jobs bypass FastAPI middleware. The PostgreSQL RLS session
variable is NOT set automatically. Every background job function must
set it explicitly after opening its own session:

```python
async with SessionLocal() as session:
    async with session.begin():
        # CRITICAL: PostgreSQL SET LOCAL does NOT support bind parameters ($1).
        # The value must be a string literal. Validate through UUID() first as
        # defence-in-depth — only a canonical hex-and-hyphens UUID can reach the query.
        validated_tid = str(UUID(str(tenant_id)))
        await session.execute(
            text(f"SET LOCAL app.current_tenant_id = '{validated_tid}'")
        )
        # Now tenant-scoped queries are safe
```

Failure to set this causes all RLS-protected queries to return zero rows
silently — no error is raised.

---

### 6. Background Job Session Lifecycle

Background jobs must manage their own session with explicit transaction
boundaries. Never reuse a request-scoped session.

```python
async def run_ingestion_job(batch_id: UUID, tenant_id: UUID) -> None:
    async with SessionLocal() as session:
        async with session.begin():
            try:
                # Set RLS first (see rule 5)
                validated_tid = str(UUID(str(tenant_id)))
                await session.execute(
                    text(f"SET LOCAL app.current_tenant_id = '{validated_tid}'")
                )
                # Do work
                await session.commit()
            except Exception as e:
                await session.rollback()
                # Write failure status in a NEW session (current is rolled back)
                async with SessionLocal() as err_session:
                    async with err_session.begin():
                        validated_tid = str(UUID(str(tenant_id)))
                        await err_session.execute(
                            text(f"SET LOCAL app.current_tenant_id = '{validated_tid}'")
                        )
                        # update batch.status = FAILED
                        await err_session.commit()
                logger.exception("Job failed", batch_id=batch_id)
```

---

### 7. Sanitised Error Messages in Background Jobs

`job_error` on `DataIngestionBatch` is returned to the frontend.
Never store raw exception `repr()` or stack traces in `job_error`.

```python
# WRONG:
batch.job_error = str(e)           # may expose internal paths, SQL

# CORRECT:
batch.job_error = f"Validation failed: {type(e).__name__}"
logger.exception("Full traceback", batch_id=batch_id)  # full trace in logs only
```

---

### 8. Tenant Isolation — Session Only, Never Request Parameters

`tenant_id` must always come from the authenticated session
(`current_user.tenant_id`). Never accept it as a query parameter,
path parameter, or request body field.

```python
# WRONG:
@router.get("/config")
async def get_config(tenant_id: UUID = Query(...)):  # security hole

# CORRECT:
@router.get("/config")
async def get_config(current_user: User = Depends(get_current_user)):
    tenant_id = current_user.tenant_id  # always from session
```

---

### 9. Parameterized Queries for All User-Supplied Values

All lookups using CSV field values must use SQLAlchemy ORM filters or
bound parameters in `text()`. Never interpolate user-supplied strings
into query strings.

```python
# WRONG — SQL injection risk:
session.execute(text(f"SELECT * FROM contracts WHERE reference = '{ref}'"))

# CORRECT:
session.execute(
    text("SELECT * FROM contracts WHERE reference = :ref"),
    {"ref": ref}
)
# Or use ORM:
session.execute(select(Contract).where(Contract.reference == ref))
```

---

### 10. FULL_REPLACE Must Be Implemented for Every Loader

Every loader must handle all three ingestion modes: APPEND,
INCREMENTAL_UPDATE, and FULL_REPLACE. A loader that silently ignores
FULL_REPLACE will fall through to APPEND behaviour — users who select
FULL_REPLACE will not get the orphan cleanup they expect.

If FULL_REPLACE is not appropriate for a specific template (rare),
document the reason in a code comment and return a validation error
if FULL_REPLACE is selected for that template type.

---

### 11. mypy and pytest Are Acceptance Criteria

Every ingestion session must end with:

```bash
mypy backend/app/domains/ingestion/
pytest tests/ingestion/ -v
```

Both must pass with zero errors before the session is complete.

If mypy is not yet configured, add to `pyproject.toml`:
```toml
[tool.mypy]
python_version = "3.12"
strict = false
ignore_missing_imports = true
plugins = ["sqlalchemy.ext.mypy.plugin"]
```

---

### 12. Schema Change Checklist

Before adding any column, enum value, or new template to the ingestion
domain, consult:
  `backend/app/domains/ingestion/SCHEMA_CHANGE_CHECKLIST.md`

This file maps every DB table to its template type(s) and lists the
exact files to touch for each type of schema change.
