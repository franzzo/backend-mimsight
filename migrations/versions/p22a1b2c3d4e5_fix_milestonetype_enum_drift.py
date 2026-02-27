"""Fix milestonetype enum drift: backfill legacy values and purge stale DB enum members.

Background
----------
The initial schema (176c0bf8e533) defined the PostgreSQL `milestonetype` enum with
three concrete window variants:

    RENEWAL_WINDOW_90 | RENEWAL_WINDOW_60 | RENEWAL_WINDOW_30

Phase 5 (c3d4e5f6a7b8) refactored this into a single generic value:

    RENEWAL_WINDOW  (the window size is carried by the window_days integer column)

That migration added the new value and the window_days column but omitted two things:

  1. A data migration to UPDATE existing rows from the old values to RENEWAL_WINDOW.
  2. Removal of the now-invalid old values from the PostgreSQL enum type.

PostgreSQL silently accepts INSERTs of the old values (they still exist in the DB
type), but SQLAlchemy crashes at READ time because the Python MilestoneType enum no
longer defines those members — producing:

    LookupError: 'RENEWAL_WINDOW_90' is not among the defined enum values.

This migration closes both gaps permanently.

What this migration does
------------------------
Step 1 — Backfill data
  UPDATE renewal_milestones rows that still carry the old milestone_type values,
  setting milestone_type = 'RENEWAL_WINDOW' and preserving the correct window_days
  (which the legacy enum name encoded implicitly).

Step 2 — Recreate the PostgreSQL enum type without the stale members
  PostgreSQL < 16 does not support ALTER TYPE ... DROP VALUE, so the standard
  technique is used:
    a. Create milestonetype_new with only the three valid values.
    b. ALTER TABLE ... ALTER COLUMN ... USING <cast> to migrate the column type.
    c. DROP the old milestonetype.
    d. RENAME milestonetype_new → milestonetype.

After this migration it is impossible to INSERT 'RENEWAL_WINDOW_90/60/30' into the
column — the database itself will reject it with a type error, preventing the
Python/DB mismatch from ever silently recurring.

Revision ID: p22a1b2c3d4e5
Revises: p21a1b2c3d4e5
Create Date: 2026-02-23
"""

from typing import Union

from alembic import op

revision: str = "p22a1b2c3d4e5"
down_revision: Union[str, None] = "p21a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── Step 1: Backfill legacy rows ────────────────────────────────────────
    # Cast through text to avoid the enum type check during the UPDATE itself.
    # window_days is already set correctly on rows that came from the original
    # seed/inserts (90/60/30), so we only need to fix milestone_type.
    op.execute("""
        UPDATE renewal_milestones
        SET
            milestone_type = 'RENEWAL_WINDOW',
            window_days = CASE
                WHEN milestone_type::text = 'RENEWAL_WINDOW_90' THEN 90
                WHEN milestone_type::text = 'RENEWAL_WINDOW_60' THEN 60
                WHEN milestone_type::text = 'RENEWAL_WINDOW_30' THEN 30
                ELSE window_days
            END
        WHERE milestone_type::text IN (
            'RENEWAL_WINDOW_90',
            'RENEWAL_WINDOW_60',
            'RENEWAL_WINDOW_30'
        )
    """)

    # ── Step 2a: Create the clean replacement enum type ─────────────────────
    op.execute("""
        CREATE TYPE milestonetype_new AS ENUM (
            'NOTICE_DEADLINE',
            'RENEWAL_WINDOW',
            'CONTRACT_EXPIRY'
        )
    """)

    # ── Step 2b: Migrate the column to the new type ─────────────────────────
    # The USING clause casts: old enum → text → new enum.
    # After Step 1 there are no rows with the stale values, so the cast is safe.
    op.execute("""
        ALTER TABLE renewal_milestones
            ALTER COLUMN milestone_type TYPE milestonetype_new
            USING milestone_type::text::milestonetype_new
    """)

    # ── Step 2c: Drop the old enum type ────────────────────────────────────
    op.execute("DROP TYPE milestonetype")

    # ── Step 2d: Rename the new type to the canonical name ──────────────────
    op.execute("ALTER TYPE milestonetype_new RENAME TO milestonetype")


def downgrade() -> None:
    # Restore the old enum type with the legacy values and revert the column.
    # Note: any rows that were backfilled to RENEWAL_WINDOW will remain as
    # RENEWAL_WINDOW — the legacy window_days values are preserved so this is
    # semantically correct even if the old enum names are not restored in data.
    op.execute("""
        CREATE TYPE milestonetype_old AS ENUM (
            'NOTICE_DEADLINE',
            'RENEWAL_WINDOW_90',
            'RENEWAL_WINDOW_60',
            'RENEWAL_WINDOW_30',
            'CONTRACT_EXPIRY',
            'RENEWAL_WINDOW'
        )
    """)

    op.execute("""
        ALTER TABLE renewal_milestones
            ALTER COLUMN milestone_type TYPE milestonetype_old
            USING milestone_type::text::milestonetype_old
    """)

    op.execute("DROP TYPE milestonetype")
    op.execute("ALTER TYPE milestonetype_old RENAME TO milestonetype")
