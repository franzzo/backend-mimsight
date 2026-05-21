"""Backfill overlap_coverage_details: rename stale GEOGRAPHY dimension to MARKET.

Revision ID: p117a1b2c3d4e5
Revises: p116a1b2c3d4e5
Create Date: 2026-05-21

Root cause:
    Migration p98 renamed OverlapDimension.GEOGRAPHY -> MARKET in the Python
    enum and extended the PostgreSQL overlapdimension type with MARKET, but
    violated the Schema Change Checklist (backend/CLAUDE.md) by not issuing a
    data backfill for existing overlap_coverage_details rows that stored the
    old GEOGRAPHY value. SQLAlchemy raises LookupError when deserialising those
    rows because GEOGRAPHY is no longer a member of the Python enum.

Fix:
    UPDATE the 2 stale rows to MARKET, which is the correct current value for
    geographic market coverage dimension items.

Downgrade note:
    Safe no-op. Rows legitimately written as MARKET after p98 cannot be
    distinguished from backfilled rows, so reverting to GEOGRAPHY would corrupt
    post-p98 data. The GEOGRAPHY value itself is retained in the PostgreSQL
    enum (removing enum values is unsupported in PostgreSQL) but the application
    layer no longer produces or consumes it.
"""

from alembic import op

revision = "p117a1b2c3d4e5"
down_revision = "p116a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "UPDATE overlap_coverage_details"
        " SET dimension = 'MARKET'"
        " WHERE dimension = 'GEOGRAPHY'"
    )


def downgrade() -> None:
    # Cannot safely reverse: post-p98 MARKET rows are indistinguishable
    # from backfilled rows. Downgrade is intentionally a no-op.
    pass
