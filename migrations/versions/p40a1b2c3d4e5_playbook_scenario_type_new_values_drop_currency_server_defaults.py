"""Add STANDARD_RENEWAL/COMPETITIVE_BID to playbookscenariotype; drop orphan server_defaults

Revision ID: p40a1b2c3d4e5
Revises: p39a1b2c3d4e5
Create Date: 2026-03-16 00:00:00.000000

Changes:
1. Extend playbookscenariotype PostgreSQL enum with STANDARD_RENEWAL and COMPETITIVE_BID.
   These values are used by SYSTEM_PLAYBOOK_TEMPLATES in negotiation/service.py but were
   absent from the enum, causing a runtime error on tenant seeding.

2. Drop the server_default='USD' left on negotiation_events.currency_code and
   negotiation_outcomes.currency_code after migration p39. The NOT NULL constraint
   is already in place; the server_default is no longer needed and causes schema drift
   (autogenerate would emit a spurious alter_column on every future revision).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'p40a1b2c3d4e5'
down_revision: Union[str, None] = 'p39a1b2c3d4e5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ── 1. Extend playbookscenariotype enum ──────────────────────────────────
    # PostgreSQL requires ADD VALUE outside a transaction for enum changes.
    # Alembic handles this automatically when execute_if is used or when
    # the statement is issued via op.execute with COMMIT-safe DDL.
    # IF NOT EXISTS guards against re-running on an already-patched DB.
    op.execute("ALTER TYPE playbookscenariotype ADD VALUE IF NOT EXISTS 'STANDARD_RENEWAL'")
    op.execute("ALTER TYPE playbookscenariotype ADD VALUE IF NOT EXISTS 'COMPETITIVE_BID'")

    # ── 2. Drop orphan server_defaults on negotiation currency columns ────────
    op.alter_column(
        "negotiation_events",
        "currency_code",
        server_default=None,
        existing_type=sa.String(3),
        existing_nullable=False,
    )
    op.alter_column(
        "negotiation_outcomes",
        "currency_code",
        server_default=None,
        existing_type=sa.String(3),
        existing_nullable=False,
    )


def downgrade() -> None:
    # ── 2. Restore server_defaults (mirrors p39 post-state) ──────────────────
    op.alter_column(
        "negotiation_outcomes",
        "currency_code",
        server_default="USD",
        existing_type=sa.String(3),
        existing_nullable=False,
    )
    op.alter_column(
        "negotiation_events",
        "currency_code",
        server_default="USD",
        existing_type=sa.String(3),
        existing_nullable=False,
    )

    # ── 1. PostgreSQL cannot remove enum values — downgrade is a no-op ───────
    # ALTER TYPE ... DROP VALUE is not supported. Rolling back to p39 leaves
    # STANDARD_RENEWAL and COMPETITIVE_BID in the enum, which is harmless.
