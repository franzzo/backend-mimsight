"""negotiation_events and negotiation_outcomes currency_code NOT NULL

Revision ID: p39a1b2c3d4e5
Revises: p38a1b2c3d4e5
Create Date: 2026-03-16 00:00:00.000000

Phase 5 storage layer fix:
- negotiation_events.currency_code: nullable=True → NOT NULL.
  NULL rows are back-filled from the linked contract's currency_code.
- negotiation_outcomes.currency_code: nullable=True → NOT NULL.
  NULL rows are back-filled from the linked contract's currency_code.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic
revision: str = 'p39a1b2c3d4e5'
down_revision: Union[str, None] = 'p38a1b2c3d4e5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ── negotiation_events ───────────────────────────────────────────────────

    # Step 1: set server_default for new inserts
    op.alter_column(
        "negotiation_events",
        "currency_code",
        server_default="USD",
    )

    # Step 2: back-fill NULL rows from the linked contract's currency_code
    op.execute("""
        UPDATE negotiation_events ne
        SET currency_code = c.currency_code
        FROM contracts c
        WHERE ne.contract_id = c.contract_id
          AND ne.currency_code IS NULL
          AND c.currency_code IS NOT NULL
    """)

    # Step 3: any remaining NULLs → 'USD' safe fallback
    op.execute("""
        UPDATE negotiation_events
        SET currency_code = 'USD'
        WHERE currency_code IS NULL
    """)

    # Step 4: apply NOT NULL constraint
    op.alter_column(
        "negotiation_events",
        "currency_code",
        nullable=False,
        existing_type=sa.String(3),
        existing_server_default="USD",
    )

    # ── negotiation_outcomes ─────────────────────────────────────────────────

    # Step 5: set server_default for new inserts
    op.alter_column(
        "negotiation_outcomes",
        "currency_code",
        server_default="USD",
    )

    # Step 6: back-fill NULL rows from the linked contract's currency_code
    op.execute("""
        UPDATE negotiation_outcomes no
        SET currency_code = c.currency_code
        FROM contracts c
        WHERE no.contract_id = c.contract_id
          AND no.currency_code IS NULL
          AND c.currency_code IS NOT NULL
    """)

    # Step 7: any remaining NULLs → 'USD' safe fallback
    op.execute("""
        UPDATE negotiation_outcomes
        SET currency_code = 'USD'
        WHERE currency_code IS NULL
    """)

    # Step 8: apply NOT NULL constraint
    op.alter_column(
        "negotiation_outcomes",
        "currency_code",
        nullable=False,
        existing_type=sa.String(3),
        existing_server_default="USD",
    )


def downgrade() -> None:
    op.alter_column(
        "negotiation_outcomes",
        "currency_code",
        nullable=True,
        existing_type=sa.String(3),
        existing_server_default="USD",
    )
    op.alter_column(
        "negotiation_events",
        "currency_code",
        nullable=True,
        existing_type=sa.String(3),
        existing_server_default="USD",
    )
