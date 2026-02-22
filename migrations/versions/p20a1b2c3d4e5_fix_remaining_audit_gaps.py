"""Fix remaining audit gaps: updated_at on 2 tables, soft-delete on 4 tables.

Addresses the gaps identified in db-fix-gaps.txt that were not resolved by
migrations p15–p19:

GAP 2 — RenewalMilestone.updated_at missing
  ERM §1.1: "Every mutable entity carries created_at, updated_at."
  renewal_milestones had created_at (inline) but no updated_at. p19 added
  created_by/updated_by but did not add the missing updated_at column.

GAP 3 — OverlapAnalysis.updated_at missing
  Same pattern: overlap_analyses had created_at and last_computed_at inline
  but no updated_at. Not addressed by any prior migration.

GAP 6 — deleted_at missing on 4 tables
  p18 applied soft-delete to 15 tables. The following were omitted and
  require it per the spec:

  tenant_vendor_notes      — user-authored business notes; hard-delete
                             permanently destroys vendor intelligence notes
  overlap_coverage_details — analytical snapshot rows; should be superseded
                             (deleted_at = NULL = current), not destroyed
  tenant_benchmark_profiles — user-configurable opt-in profile; archivable
                              rather than permanently deletable
  report_exports           — user-initiated report history; preservable

NOT applied:
  notifications            — status transitions (DISMISSED) are sufficient;
                             dedup partial indexes add complexity with deleted_at
  data_ingestion_batches   — operational log; low hard-delete risk

Revision ID: p20a1b2c3d4e5
Revises: p19a1b2c3d4e5
Create Date: 2026-02-22
"""

from typing import Union

import sqlalchemy as sa
from alembic import op

revision: str = "p20a1b2c3d4e5"
down_revision: Union[str, tuple, None] = "p19a1b2c3d4e5"
branch_labels = None
depends_on = None

# Tables receiving updated_at (NOT NULL; server_default covers existing rows)
_UPDATED_AT_TABLES = [
    "renewal_milestones",
    "overlap_analyses",
]

# Tables receiving deleted_at soft-delete
_SOFT_DELETE_TABLES = [
    "tenant_vendor_notes",
    "overlap_coverage_details",
    "tenant_benchmark_profiles",
    "report_exports",
]


def upgrade() -> None:
    # ── GAP 2 & 3: add updated_at ────────────────────────────────────────────
    for table in _UPDATED_AT_TABLES:
        op.add_column(
            table,
            sa.Column(
                "updated_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.text("NOW()"),
                comment="Last-modified timestamp. ERM §1.1: every mutable entity carries updated_at.",
            ),
        )

    # ── GAP 6: add deleted_at (soft-delete) ──────────────────────────────────
    for table in _SOFT_DELETE_TABLES:
        op.add_column(
            table,
            sa.Column(
                "deleted_at",
                sa.DateTime(timezone=True),
                nullable=True,
                comment=(
                    "Soft-delete timestamp. NULL = active record. "
                    "ERM §1.1: hard-delete is forbidden on business entities."
                ),
            ),
        )
        # Partial index makes the common .where(deleted_at.is_(None)) filter efficient
        op.create_index(
            f"ix_{table}_deleted_at",
            table,
            ["deleted_at"],
            postgresql_where=sa.text("deleted_at IS NULL"),
        )


def downgrade() -> None:
    for table in reversed(_SOFT_DELETE_TABLES):
        op.drop_index(f"ix_{table}_deleted_at", table_name=table)
        op.drop_column(table, "deleted_at")

    for table in reversed(_UPDATED_AT_TABLES):
        op.drop_column(table, "updated_at")
