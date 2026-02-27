# Schema Change Checklist — Ingestion Domain

Use this document whenever you modify the database schema for any table the
ingestion domain writes to. Complete every checkbox before merging.

---

## Section 1: Table-to-Template Mapping

| DB Table                           | Template Type(s)                    |
|-----------------------------------|-------------------------------------|
| `business_units`                  | BUSINESS_UNITS                      |
| `contracts`                       | SUBSCRIPTIONS                       |
| `subscriptions`                   | SUBSCRIPTIONS                       |
| `subscription_cost_histories`     | SUBSCRIPTIONS, COST_UPDATE          |
| `usage_records`                   | USAGE_DATA                          |
| `tenant_vendor_notes`             | VENDOR_NOTES                        |
| `subscription_user_assignments`   | USER_ASSIGNMENTS                    |
| `vendor_contacts`                 | VENDOR_CONTACTS                     |
| `vendor_relationship_scores`      | VENDOR_RELATIONSHIP_SCORES          |
| `contract_clauses`                | CONTRACT_ENRICHMENT                 |
| `contract_escalation_terms`       | CONTRACT_ENRICHMENT                 |
| `subscription_dependencies`       | SUBSCRIPTION_DEPENDENCIES           |
| `data_ingestion_batches`          | All templates (batch metadata)      |

---

## Section 2: When You Add a Nullable Column

Complete all items for the table(s) the column is added to.

### Example: nullable column added to `contracts` / `subscriptions` (SUBSCRIPTIONS template)

- [ ] `templates/subscriptions.py` — Add `ColumnDef(..., required=False)`
- [ ] `row_models/subscriptions.py` — Add field as `Optional[T] = None`
- [ ] `validators/subscriptions.py` — Add optional validation rule (if any)
- [ ] `loaders/subscriptions.py` — Pass field to `Contract(...)` or `Subscription(...)` constructor
- [ ] `tests/ingestion/test_subscriptions.py` — Update or add assertions

### Example: nullable column added to `usage_records` (USAGE_DATA template)

- [ ] `templates/usage_data.py` — Add `ColumnDef(..., required=False)`
- [ ] `row_models/usage_data.py` — Add field as `Optional[T] = None`
- [ ] `validators/usage_data.py` — Add optional validation rule (if any)
- [ ] `loaders/usage_data.py` — Pass field to `UsageRecord(...)` constructor
- [ ] `tests/ingestion/test_usage_data.py` — Update or add assertions

### Example: nullable column added to `tenant_vendor_notes` (VENDOR_NOTES template)

- [ ] `templates/vendor_notes.py` — Add `ColumnDef(..., required=False)`
- [ ] `row_models/vendor_notes.py` — Add field as `Optional[T] = None`
- [ ] `validators/vendor_notes.py` — Add optional validation rule (if any)
- [ ] `loaders/vendor_notes.py` — Pass field to `TenantVendorNote(...)` constructor
- [ ] `tests/ingestion/test_vendor_notes.py` — Update or add assertions

### Example: nullable column added to `subscription_cost_histories` (COST_UPDATE template)

- [ ] `templates/cost_update.py` — Add `ColumnDef(..., required=False)`
- [ ] `row_models/cost_update.py` — Add field as `Optional[T] = None`
- [ ] `validators/cost_update.py` — Add optional validation rule (if any)
- [ ] `loaders/cost_update.py` — Pass field to `SubscriptionCostHistory(...)` constructor
- [ ] `tests/ingestion/test_cost_update.py` — Update or add assertions

---

## Section 3: When You Add a Non-Nullable Column

All steps from Section 2, **plus**:

- [ ] Add field to `ValidatedXxxRow` as **required** (no default value)
- [ ] Add as **required** `ColumnDef` in template file (`required=True`)
- [ ] Alembic migration must include a `server_default` for existing rows
  (non-nullable column with no default will fail on existing data)
- [ ] Verify the validator enforces the field as required (raises REQUIRED error
  when missing)

---

## Section 4: When You Add a New Enum Value

- [ ] Add the value to the enum class in `backend/app/shared/enums.py`
- [ ] **Validators using `frozenset(e.value for e in XxxEnum)`**: nothing to do —
  the frozenset rebuilds at import time and will include the new value
- [ ] **ColumnDef descriptions using `", ".join(e.value for e in XxxEnum)`**
  (Goal 3 — auto-generated): nothing to do — description regenerates at import time
- [ ] **Any remaining hardcoded descriptions**: grep for the enum class name in
  `templates/` and update any hardcoded strings that were not converted to
  auto-generation
  ```
  grep -r "XxxEnum\|OLD_VALUE_STRING" backend/app/domains/ingestion/templates/
  ```
- [ ] **Frontend Zod schemas**: update `z.enum([...])` in
  `frontend/src/lib/api/types/ingestion.ts` if the enum appears there
- [ ] **Alembic migration**: `ALTER TYPE enumname ADD VALUE 'NEW_VALUE'`
  (PostgreSQL enum additions **cannot run inside a transaction** — use
  `op.execute("ALTER TYPE ... ADD VALUE ...")` outside any `with op.begin_nested()`)

---

## Section 5: When You Rename a Column

- [ ] Alembic migration: `op.alter_column(table, 'old_name', new_column_name='new_name')`
- [ ] Rename field in `ValidatedXxxRow` model in `row_models/`
  — mypy will immediately flag all loader usages of the old attribute name
- [ ] Rename the validator output assignment:
  `validated["new_name"] = ...` (was `validated["old_name"] = ...`)
- [ ] Rename in loader constructor call:
  `SomeModel(new_name=row.new_name)` (was `old_name=row.old_name`)
- [ ] Rename `ColumnDef` name in the template file:
  `ColumnDef("new_name", ...)` (was `"old_name"`)
- [ ] Run type checker to confirm zero errors:
  ```
  mypy backend/app/domains/ingestion/
  ```
- [ ] Run tests to confirm all pass:
  ```
  pytest tests/ingestion/ -v
  ```

---

## Section 6: When You Add a Completely New Table (new template type)

Follow this sequence in order — each step depends on the previous ones.

- [ ] Create `templates/<new_type>.py` with `COLUMNS`, `EXAMPLES`, and register
  in `TEMPLATE_REGISTRY`
- [ ] Update `templates/__init__.py` — add `import app.domains.ingestion.templates.<new_type>`
- [ ] Create `row_models/<new_type>.py` with `ValidatedXxxRow(BaseModel)` model
- [ ] Update `row_models/__init__.py` — re-export the new model
- [ ] Create `validators/<new_type>.py` with `validate_xxx_rows()` public function
- [ ] Update `validators/__init__.py` — re-export the new validator
- [ ] Create `loaders/<new_type>.py` with `_load_xxx()` loader function
- [ ] Update `loaders/__init__.py` — re-export as `load_xxx`
- [ ] Add `TemplateType.NEW_TYPE = "NEW_TYPE"` to `shared/enums.py`
- [ ] Alembic migration: `ALTER TYPE templatetype ADD VALUE 'NEW_TYPE'`
  (**must run outside a transaction** — see Section 4 note)
- [ ] Add dispatch branch in `service.py` → `upload_and_validate()`:
  ```python
  elif template_type == TemplateType.NEW_TYPE:
      validated_rows, errors = await validate_xxx_rows(session, rows)
  ```
- [ ] Add dispatch branch in `service.py` → `load_batch()`:
  ```python
  elif batch.template_type == TemplateType.NEW_TYPE:
      typed_rows = [ValidatedXxxRow(**r) for r in raw_rows_to_load]
      result = await load_xxx(session, typed_rows, batch, current_user)
  ```
- [ ] Add frontend template card in `template-selector.tsx`
- [ ] Update `frontend/src/lib/api/types/ingestion.ts` with new template type
  and any new enum values
- [ ] Write integration test in `tests/ingestion/test_<new_type>.py`
  covering: valid row, missing required field, referential integrity failure,
  business rule violation, end-to-end validate + load
