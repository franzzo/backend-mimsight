"""Fix enum drift and add renewalrisklevel / escalationflag DB types.

Priority 1 fixes from the DB audit report:

1. confidencelevel — add ESTIMATED and NONE values that exist in Python enum
   but are missing from the PostgreSQL type.  NONE is a business rule signal
   ("do not show utilisation metrics"); ESTIMATED is used by spend_forecasts
   and usage ingestion.  Without these the write path crashes on any API call
   that submits these values.

2. datasource — add SYSTEM_TRACKED, USER_PROVIDED, INFERRED values that exist
   in Python enum but are missing from the PostgreSQL type.

3. usagetype — add QUERY_COUNT, SEATS_USED, REPORTS_GENERATED,
   PEAK_CONCURRENT_USERS values that exist in Python enum but are missing from
   the PostgreSQL type.  API calls inserting any of these usage types currently
   crash at the PostgreSQL layer.

4. renewalrisklevel — create the PostgreSQL type (was never created; the Python
   enum exists but the DB type does not).  Needed by migration p16 which adds
   the risk_level column to renewal_milestones.

5. escalationflag — create the PostgreSQL type (was never created; the Python
   enum exists but the DB type does not).  Needed by migration p16 which adds
   the escalation_flag column to subscription_cost_histories.

Rule: enum expansion MUST use ALTER TYPE ... ADD VALUE IF NOT EXISTS, never
rely on create_type=False assuming values already exist.

Revision ID: p15a1b2c3d4e5
Revises: p14a1b2c3d4e5
Create Date: 2026-02-22
"""

from typing import Union

import sqlalchemy as sa
from alembic import op

revision: str = "p15a1b2c3d4e5"
down_revision: Union[str, tuple, None] = "p14a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # PostgreSQL requires ALTER TYPE ADD VALUE outside a transaction block
    op.execute(sa.text("COMMIT"))

    # ── 1. confidencelevel ─────────────────────────────────────────────────
    # ESTIMATED is used by spend_forecasts.confidence; NONE is a business-rule
    # signal used in usage read path and has write-path exposure via ingestion.
    op.execute(sa.text("ALTER TYPE confidencelevel ADD VALUE IF NOT EXISTS 'ESTIMATED'"))
    op.execute(sa.text("ALTER TYPE confidencelevel ADD VALUE IF NOT EXISTS 'NONE'"))

    # ── 2. datasource ──────────────────────────────────────────────────────
    op.execute(sa.text("ALTER TYPE datasource ADD VALUE IF NOT EXISTS 'SYSTEM_TRACKED'"))
    op.execute(sa.text("ALTER TYPE datasource ADD VALUE IF NOT EXISTS 'USER_PROVIDED'"))
    op.execute(sa.text("ALTER TYPE datasource ADD VALUE IF NOT EXISTS 'INFERRED'"))

    # ── 3. usagetype ───────────────────────────────────────────────────────
    op.execute(sa.text("ALTER TYPE usagetype ADD VALUE IF NOT EXISTS 'QUERY_COUNT'"))
    op.execute(sa.text("ALTER TYPE usagetype ADD VALUE IF NOT EXISTS 'SEATS_USED'"))
    op.execute(sa.text("ALTER TYPE usagetype ADD VALUE IF NOT EXISTS 'REPORTS_GENERATED'"))
    op.execute(sa.text("ALTER TYPE usagetype ADD VALUE IF NOT EXISTS 'PEAK_CONCURRENT_USERS'"))

    # ── 4. renewalrisklevel (new type) ─────────────────────────────────────
    # Check-then-create pattern for idempotency.
    op.execute("""
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_type WHERE typname = 'renewalrisklevel'
            ) THEN
                CREATE TYPE renewalrisklevel AS ENUM (
                    'CRITICAL', 'HIGH', 'MEDIUM', 'LOW'
                );
            END IF;
        END
        $$;
    """)

    # ── 5. escalationflag (new type) ───────────────────────────────────────
    op.execute("""
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_type WHERE typname = 'escalationflag'
            ) THEN
                CREATE TYPE escalationflag AS ENUM (
                    'NONE', 'ABOVE_MARKET', 'SIGNIFICANT'
                );
            END IF;
        END
        $$;
    """)


def downgrade() -> None:
    # ALTER TYPE ... DROP VALUE is not supported in PostgreSQL ≤15; and dropping
    # the type requires removing all columns that reference it first.
    # Downgrade is intentionally a no-op — the additions are non-destructive.
    # To fully roll back: manually remove the added enum values (PG16+) or
    # recreate the types after dropping dependent columns.
    pass
