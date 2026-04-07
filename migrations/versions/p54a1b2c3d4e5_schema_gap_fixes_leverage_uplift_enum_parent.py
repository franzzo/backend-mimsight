"""Schema gap fixes: consolidate leverage fields, add uplift notes, extend switching enum, add parent vendor FK.

Changes:
1. Consolidate negotiation_leverage_notes + procurement_leverage_notes
   → single procurement_negotiation_leverage_notes (data migrated, old columns dropped).
2. Add typical_annual_uplift_notes TEXT — for qualitative uplift context (e.g. WoodMac
   "Often tied to scope expansion rather than flat %").
3. Extend switchingdifficulty enum with LOW_MEDIUM and MEDIUM_HIGH — covers CSV values
   that couldn't map cleanly to LOW / MEDIUM / HIGH / VERY_HIGH.
4. Add parent_vendor_id UUID FK → vendors(vendor_id) — typed parent-child relationship
   for vendor divisions (e.g. S&P Global IHS, Wood Mackenzie Genscape).

Note: ALTER TYPE ... ADD VALUE cannot run inside a transaction (PostgreSQL restriction).
The upgrade() explicitly COMMITs before the ALTER TYPE statements.
Downgrade() cannot remove enum values — it is a no-op for those steps.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision: str = "p54a1b2c3d4e5"
down_revision: str | tuple | None = "p53a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    # ── Step 1: Extend switchingdifficulty enum (must run outside a transaction) ─
    op.execute(sa.text("COMMIT"))
    op.execute(sa.text("ALTER TYPE switchingdifficulty ADD VALUE IF NOT EXISTS 'LOW_MEDIUM'"))
    op.execute(sa.text("ALTER TYPE switchingdifficulty ADD VALUE IF NOT EXISTS 'MEDIUM_HIGH'"))

    # ── Step 2: Add new columns ───────────────────────────────────────────────────
    op.add_column(
        "vendors",
        sa.Column("typical_annual_uplift_notes", sa.Text(), nullable=True),
    )
    op.add_column(
        "vendors",
        sa.Column("procurement_negotiation_leverage_notes", sa.Text(), nullable=True),
    )
    op.add_column(
        "vendors",
        sa.Column(
            "parent_vendor_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("vendors.vendor_id", ondelete="SET NULL"),
            nullable=True,
            index=True,
        ),
    )

    # ── Step 3: Migrate existing leverage data ────────────────────────────────────
    # Concatenate both old fields with a blank-line separator when both are present.
    op.execute(sa.text("""
        UPDATE vendors
        SET procurement_negotiation_leverage_notes = CASE
            WHEN negotiation_leverage_notes IS NOT NULL AND procurement_leverage_notes IS NOT NULL
                THEN negotiation_leverage_notes || E'\\n\\n' || procurement_leverage_notes
            WHEN negotiation_leverage_notes IS NOT NULL
                THEN negotiation_leverage_notes
            WHEN procurement_leverage_notes IS NOT NULL
                THEN procurement_leverage_notes
            ELSE NULL
        END
        WHERE negotiation_leverage_notes IS NOT NULL
           OR procurement_leverage_notes IS NOT NULL
    """))

    # ── Step 4: Drop old columns ──────────────────────────────────────────────────
    op.drop_column("vendors", "negotiation_leverage_notes")
    op.drop_column("vendors", "procurement_leverage_notes")


def downgrade() -> None:
    # Restore the two old columns (data is not restored — migration is destructive by design)
    op.add_column(
        "vendors",
        sa.Column("negotiation_leverage_notes", sa.Text(), nullable=True),
    )
    op.add_column(
        "vendors",
        sa.Column("procurement_leverage_notes", sa.Text(), nullable=True),
    )
    # Move consolidated data back into negotiation_leverage_notes only
    op.execute(sa.text("""
        UPDATE vendors
        SET negotiation_leverage_notes = procurement_negotiation_leverage_notes
        WHERE procurement_negotiation_leverage_notes IS NOT NULL
    """))
    op.drop_column("vendors", "procurement_negotiation_leverage_notes")
    op.drop_column("vendors", "typical_annual_uplift_notes")
    op.drop_column("vendors", "parent_vendor_id")
    # Note: enum values LOW_MEDIUM and MEDIUM_HIGH cannot be removed from PostgreSQL enums.
