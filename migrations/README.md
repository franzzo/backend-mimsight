# Migration Guide

## Running migrations

```bash
uv run alembic current          # show applied revision
uv run alembic upgrade head     # apply all pending migrations
uv run alembic downgrade -1     # roll back one migration
```

---

## Mandatory: RLS for every new tenant-scoped table

### Why

This platform uses **shared-schema multi-tenancy** — all tenants' rows live in
the same tables, distinguished only by `tenant_id`.  Two independent layers
enforce isolation:

1. **Application layer** — every service query filters `WHERE tenant_id = X`.
2. **Database layer** — PostgreSQL Row Level Security (RLS) enforces the same
   rule at the engine level, so a bug or omission in layer 1 cannot silently
   expose one tenant's data to another.

Layer 2 (RLS) is non-negotiable.  The gap that existed in Phase 9+ tables
(fixed in `p12a1b2c3d4e5`) happened because new tables were added without
applying RLS in the same migration.  This guide exists to prevent recurrence.

### The rule

> **If a model uses `TenantScopedMixin` (i.e., has a `tenant_id` column),
> the migration that creates its table MUST apply RLS in the same file.**

Never add the RLS as a follow-up migration.  By the time you notice it is
missing, the table is in production and rows may already exist without the
safety net.

### Canonical pattern (copy-paste)

```python
# In upgrade() — immediately after op.create_table(...)
for table in ["your_new_table", "another_new_table"]:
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
for table in ["your_new_table", "another_new_table"]:
    op.execute(f"DROP POLICY IF EXISTS superuser_bypass_policy ON {table};")
    op.execute(f"DROP POLICY IF EXISTS tenant_isolation_policy ON {table};")
    op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY;")
    op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY;")
```

### Why each line matters

| Statement | Reason |
|-----------|--------|
| `ENABLE ROW LEVEL SECURITY` | Activates RLS on the table |
| `FORCE ROW LEVEL SECURITY` | Applies policies to the table owner too; without this, the `mktintel` role (which runs migrations) bypasses RLS silently |
| `tenant_isolation_policy` with `current_setting(..., true)` | The `true` second argument returns `NULL` when the variable is not set, causing zero rows to be returned — safe denial by default rather than an error |
| `WITH CHECK` clause | Blocks `INSERT`/`UPDATE` into the wrong tenant's rows, not just reads |
| `superuser_bypass_policy TO mktintel` | Grants the migration role unrestricted access; required because `FORCE ROW LEVEL SECURITY` would otherwise break migrations and seed scripts |
| `DROP POLICY IF EXISTS` in downgrade | Makes downgrade idempotent and safe to re-run |

### How the session variable is set at runtime

`app/core/database.py → get_tenant_session()` issues:

```sql
SET LOCAL app.current_tenant_id = '<tenant_uuid>'
```

`SET LOCAL` scopes the variable to the current transaction — it is
automatically cleared at transaction end, so there is no cross-request leakage.

- **API requests**: `app/core/dependencies.py → get_current_tenant_session()`
  calls `get_tenant_session` on every authenticated request.
- **Background workers**: `app/worker.py → _get_worker_session()` calls
  `get_tenant_session` for every per-tenant task iteration.

### Verification after migration

```bash
# Confirm all tenant-scoped tables have RLS enabled and both policies present
docker exec mktintel_postgres psql -U mktintel -d market_intelligence -c "
SELECT t.tablename, t.rowsecurity AS rls_enabled,
       STRING_AGG(p.policyname, ', ' ORDER BY p.policyname) AS policies
FROM pg_tables t
LEFT JOIN pg_policies p
  ON p.tablename = t.tablename AND p.schemaname = 'public'
WHERE t.schemaname = 'public'
GROUP BY t.tablename, t.rowsecurity
HAVING t.rowsecurity = false
   AND t.tablename NOT IN (
     -- shared catalogue tables: no tenant_id, no RLS needed
     'alembic_version','commodities','commodity_categories',
     'data_types','geographies','geography_regions',
     'overlap_coverage_details','product_capabilities',
     'product_commodity_coverages','product_datatype_coverages',
     'product_geography_coverages','roles','tenants',
     'vendor_products','vendors'
   )
ORDER BY t.tablename;
"
# Expected: 0 rows (no unprotected tenant-scoped tables)
```

### Reference implementations

- Canonical pattern: `versions/a1b2c3d4e5f6_phase2_rls_auth.py`
- Retroactive fix for 22 missed tables: `versions/p12a1b2c3d4e5_rls_phase9_plus_tables.py`
