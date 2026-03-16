"""fix overlap_analyses and overlap_clusters currency_code NOT NULL

Revision ID: p38a1b2c3d4e5
Revises: 52ef30694b2f
Create Date: 2026-03-16 00:00:00.000000

Phase 2 storage layer fix:
- overlap_analyses.currency_code: nullable=True → NOT NULL (server_default 'USD').
  NULL rows are back-filled from subscription_a's currency_code before the NOT NULL
  constraint is applied. Any rows with no matching subscription fall back to 'USD'.
- overlap_clusters.currency_code: nullable=True → NOT NULL (server_default 'USD').
  Clusters span multiple subscriptions (complex JOIN); 'USD' safe fallback is used.
- overlap_clusters.total_combined_cost: column is already NUMERIC(15,2) in the DB;
  no DDL change required — Mapped[Decimal] annotation in models.py is the fix.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic
revision: str = 'p38a1b2c3d4e5'
down_revision: Union[str, None] = '52ef30694b2f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ── overlap_analyses ────────────────────────────────────────────────────

    # Step 1: set server_default for new inserts
    op.alter_column(
        "overlap_analyses",
        "currency_code",
        server_default="USD",
    )

    # Step 2: back-fill NULL rows from subscription_a's currency_code
    op.execute("""
        UPDATE overlap_analyses oa
        SET currency_code = s.currency_code
        FROM subscriptions s
        WHERE oa.subscription_a_id = s.subscription_id
          AND oa.currency_code IS NULL
          AND s.currency_code IS NOT NULL
    """)

    # Step 3: any remaining NULLs → 'USD' safe fallback
    op.execute("""
        UPDATE overlap_analyses
        SET currency_code = 'USD'
        WHERE currency_code IS NULL
    """)

    # Step 4: apply NOT NULL constraint
    op.alter_column(
        "overlap_analyses",
        "currency_code",
        nullable=False,
        existing_type=sa.String(3),
        existing_server_default="USD",
    )

    # ── overlap_clusters ────────────────────────────────────────────────────

    # Step 5: set server_default for new inserts
    op.alter_column(
        "overlap_clusters",
        "currency_code",
        server_default="USD",
    )

    # Step 6: fill NULL rows with 'USD' (cluster spans multiple subscriptions;
    # JOIN is complex, so use safe fallback per Phase 2 spec)
    op.execute("""
        UPDATE overlap_clusters
        SET currency_code = 'USD'
        WHERE currency_code IS NULL
    """)

    # Step 7: apply NOT NULL constraint
    op.alter_column(
        "overlap_clusters",
        "currency_code",
        nullable=False,
        existing_type=sa.String(3),
        existing_server_default="USD",
    )


def downgrade() -> None:
    op.alter_column(
        "overlap_clusters",
        "currency_code",
        nullable=True,
        existing_type=sa.String(3),
        existing_server_default="USD",
    )
    op.alter_column(
        "overlap_analyses",
        "currency_code",
        nullable=True,
        existing_type=sa.String(3),
        existing_server_default="USD",
    )
