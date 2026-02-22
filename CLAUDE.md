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

**Last Updated:** 2026-02-21
**Architecture Version:** Hybrid Properties Pattern (Production)

For questions about this architecture, refer to the commit:
`da2029e - fix: resolve frontend-backend schema mismatches using hybrid properties pattern`
