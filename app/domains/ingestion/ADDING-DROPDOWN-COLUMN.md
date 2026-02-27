# Adding a Dropdown Column to Any Ingestion Template

## Overview

Dropdown columns in the `.xlsx` template are fully automated via `ColumnDef.enum_values`.
There are exactly two steps. `generate_template_xlsx()` in `templates/base.py` does
everything else automatically — no changes needed there.

---

## Step 1 — Ensure the enum class exists in shared/enums.py

If the valid values are already an enum, skip to Step 2.

If not, add a new enum class:

```python
# backend/app/shared/enums.py
class PaymentFrequency(str, Enum):
    MONTHLY   = "MONTHLY"
    QUARTERLY = "QUARTERLY"
    ANNUAL    = "ANNUAL"
```

---

## Step 2 — Set enum_values on the ColumnDef

In the relevant template file (e.g. `templates/subscriptions.py`), set
`enum_values` on the `ColumnDef` for that column:

```python
ColumnDef(
    name="payment_frequency",
    label="Payment Frequency",
    required=False,
    data_type="text",
    description="How often the subscription is billed",
    enum_values=tuple(e.value for e in PaymentFrequency)
)
```

That is all. The next time `GET /ingestion/templates/{template_type}` is
called, the downloaded `.xlsx` file will have a working dropdown for that
column restricting input to the enum values.

---

## What generate_template_xlsx() does automatically

- Detects `col.enum_values` is non-empty
- Builds the Excel dropdown formula: `"MONTHLY,QUARTERLY,ANNUAL"`
- Applies `DataValidation(type="list")` to rows 4–10000 for that column
- Sets `allow_blank=True` for optional columns, `allow_blank=False` for required

For `data_type="boolean"` columns, the dropdown `("TRUE", "FALSE")` is applied
automatically even without setting `enum_values` — no action needed.

---

## Rules

**Always use the auto-generated pattern — never hardcode enum values:**
```python
# CORRECT — stays in sync when enum values are added
enum_values=tuple(e.value for e in PaymentFrequency)

# WRONG — goes stale when enum values are added or renamed
enum_values=("MONTHLY", "QUARTERLY", "ANNUAL")
```

**255-character Excel limit:** If the joined enum values exceed 255 characters,
`generate_template_xlsx()` automatically skips the dropdown and falls back to
the description row. It logs a code comment explaining the skip. No action needed
— the column still validates correctly on upload via the backend validator.

**CSV fallback:** The `?format=csv` template download does not support dropdowns.
The `enum_values` still populate the description row hint for CSV users.
Backend validation enforces the allowed values regardless of format.

---

## Adding a new value to an existing enum

If you add a new value to an existing enum in `shared/enums.py`, the dropdown
in the next downloaded `.xlsx` automatically includes the new value.
No changes needed to `ColumnDef`, `generate_template_xlsx()`, or any other file.

---

## Checklist

```
[ ] Enum class exists in backend/app/shared/enums.py
[ ] ColumnDef has enum_values=tuple(e.value for e in YourEnum)
[ ] ColumnDef has label= set (required on all ColumnDefs)
[ ] Backend validator validates against the same enum values
[ ] mypy backend/app/domains/ingestion/ passes with zero errors
```
