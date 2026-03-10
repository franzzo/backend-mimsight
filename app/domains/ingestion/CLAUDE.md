# Ingestion Domain — Standing Requirements

These 12 rules are non-negotiable for every session touching `app/domains/ingestion/`.

---

### 1. Never Run Migrations During a Coding Session
Generate only: `alembic revision --autogenerate -m "description"`, then review in `migrations/versions/`.
Migration execution is the operator's responsibility — stop before `alembic upgrade`.

---

### 2. PostgreSQL Enum Migrations Must Run Outside a Transaction
`ALTER TYPE ... ADD VALUE` cannot run inside a transaction. Use this exact pattern:

```python
def upgrade() -> None:
    op.execute(sa.text("COMMIT"))  # exit Alembic's transaction
    op.execute(sa.text("ALTER TYPE templatetype ADD VALUE IF NOT EXISTS 'NEW_VALUE'"))

def downgrade() -> None:
    pass  # PostgreSQL does not support removing enum values
```

---

### 3. Typed Intermediate Row Models (ValidatedXxxRow)
- Every validator returns `list[ValidatedXxxRow]`, never `list[dict]`.
- Every loader consumes `list[ValidatedXxxRow]`, never `list[dict]`.
- Create `row_models/<type>.py` first when adding a new template — it is the typed contract.
- When adding a field: update `ValidatedXxxRow` → validator output → loader constructor → run `mypy`.

---

### 4. Auto-Generated Enum Descriptions in Templates
Never hardcode enum values in `ColumnDef` descriptions — they go stale:

```python
# WRONG:
ColumnDef("usage_type", True, "text", "LOGIN_COUNT, ACTIVE_USERS, ...")

# CORRECT:
ColumnDef("usage_type", True, "text", ", ".join(e.value for e in UsageType))
```

---

### 5. RLS Context in Background Jobs
Background jobs bypass FastAPI middleware — set the RLS session variable explicitly:

```python
async with SessionLocal() as session:
    async with session.begin():
        validated_tid = str(UUID(str(tenant_id)))  # validate before interpolating
        await session.execute(
            text(f"SET LOCAL app.current_tenant_id = '{validated_tid}'")
        )
        # Now tenant-scoped queries are safe
```

`SET LOCAL` does not support bind parameters — the string literal is intentional.
Omitting this causes all RLS-protected queries to return zero rows silently.

---

### 6. Background Job Session Lifecycle
Manage your own session with explicit transaction boundaries. Never reuse a request-scoped session.

```python
async def run_ingestion_job(batch_id: UUID, tenant_id: UUID) -> None:
    async with SessionLocal() as session:
        async with session.begin():
            try:
                validated_tid = str(UUID(str(tenant_id)))
                await session.execute(
                    text(f"SET LOCAL app.current_tenant_id = '{validated_tid}'")
                )
                # do work
                await session.commit()
            except Exception as e:
                await session.rollback()
                async with SessionLocal() as err_session:  # new session — current is rolled back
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
`job_error` on `DataIngestionBatch` is returned to the frontend — never expose internals:

```python
# WRONG:
batch.job_error = str(e)  # may expose paths, SQL

# CORRECT:
batch.job_error = f"Validation failed: {type(e).__name__}"
logger.exception("Full traceback", batch_id=batch_id)
```

---

### 8. Tenant Isolation — Session Only, Never Request Parameters
`tenant_id` must always come from `current_user.tenant_id` — never from query/path/body params:

```python
# WRONG — security hole:
async def get_config(tenant_id: UUID = Query(...)):

# CORRECT:
async def get_config(current_user: User = Depends(get_current_user)):
    tenant_id = current_user.tenant_id
```

---

### 9. Parameterized Queries for All User-Supplied Values
Never interpolate user input into query strings — use bound parameters:

```python
# WRONG — SQL injection:
session.execute(text(f"SELECT * FROM contracts WHERE reference = '{ref}'"))

# CORRECT:
session.execute(text("SELECT * FROM contracts WHERE reference = :ref"), {"ref": ref})
# or ORM: select(Contract).where(Contract.reference == ref)
```

---

### 10. FULL_REPLACE Must Be Implemented for Every Loader
Every loader must handle APPEND, INCREMENTAL_UPDATE, and FULL_REPLACE.
A loader that ignores FULL_REPLACE silently falls through to APPEND — users lose orphan cleanup.
If FULL_REPLACE is genuinely not appropriate, document why and return a validation error when selected.

---

### 11. mypy and pytest Are Acceptance Criteria
Every ingestion session must end with both passing:

```bash
mypy backend/app/domains/ingestion/
pytest tests/ingestion/ -v
```

---

### 12. Schema Change Checklist
Before adding any column, enum value, or new template, consult:
`backend/app/domains/ingestion/SCHEMA_CHANGE_CHECKLIST.md`

This file maps every DB table to its template type(s) and lists the exact files to touch.
