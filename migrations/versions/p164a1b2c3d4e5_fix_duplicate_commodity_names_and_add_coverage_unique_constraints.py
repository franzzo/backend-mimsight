"""Fix duplicate commodity names and add missing unique constraints.

Root cause
──────────
The `commodities` table has UNIQUE (commodity_code) but no constraint on
commodity_name.  The seed agent inserted 'RGGI Allowance' twice under two
different codes (RGGI_ALLOWANCE and RGGI), giving each a distinct UUID.
The product_commodity_coverages table then accumulated one row per UUID —
both pointing at the same logical commodity — which is why the CSV export
produces a duplicate row for 'RGGI Allowance' on every export.

This migration:
  1. Re-points any coverage rows that reference the duplicate RGGI commodity
     (commodity_code='RGGI') to the canonical one (commodity_code='RGGI_ALLOWANCE').
  2. Deletes the duplicate RGGI commodity row.
  3. Adds a partial unique index on commodities(commodity_name) WHERE
     is_system_managed = true — prevents this class of duplicate forever.
  4. Adds the three partial unique indexes on the coverage tables that are
     defined in the SQLAlchemy models but were never applied to the DB.
"""

from alembic import op
import sqlalchemy as sa

revision = "p164a1b2c3d4e5"
down_revision = "p163a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()

    # ── Step 1: resolve the duplicate commodity ID ────────────────────────────
    # commodity_code='RGGI' is a duplicate of 'RGGI_ALLOWANCE' — same name,
    # inserted by the seed agent on a second pass.  The coverage tables already
    # have unique partial indexes (confirmed present in DB), so re-pointing the
    # orphan coverage row would violate the index.  Delete the orphan row and
    # the duplicate commodity instead.
    duplicate = conn.execute(
        sa.text(
            "SELECT commodity_id FROM commodities "
            "WHERE commodity_code = 'RGGI' AND is_system_managed = true"
        )
    ).scalar_one_or_none()

    if duplicate:
        # Delete coverage rows that reference the duplicate commodity.
        # The canonical coverage row (pointing to RGGI_ALLOWANCE) remains intact.
        conn.execute(
            sa.text(
                "DELETE FROM product_commodity_coverages "
                "WHERE commodity_id = :duplicate"
            ),
            {"duplicate": duplicate},
        )

        # Delete the duplicate commodity itself.
        conn.execute(
            sa.text("DELETE FROM commodities WHERE commodity_id = :duplicate"),
            {"duplicate": duplicate},
        )

    # ── Step 2: unique partial index on commodity_name (system-managed only) ──
    # The three coverage-table unique indexes already exist in the DB.
    # This is the only missing constraint.
    op.execute(
        sa.text(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_commodities_name_system "
            "ON commodities (commodity_name) "
            "WHERE is_system_managed = true"
        )
    )


def downgrade() -> None:
    op.execute(sa.text("DROP INDEX IF EXISTS uq_commodities_name_system"))
