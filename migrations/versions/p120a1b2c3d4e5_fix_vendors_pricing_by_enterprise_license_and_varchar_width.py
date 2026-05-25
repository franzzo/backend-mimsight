"""Fix vendors.pricing_by_* columns: clear stale ENTERPRISE_LICENSE values
and widen VARCHAR(50) → VARCHAR(100) to match taxonomy FK column standard.

Root cause:
    Migration p106 soft-deactivated ENTERPRISE_LICENSE from taxonomy_pricing_models
    and cleaned vendor_products.pricing_model, but did not clean the 4
    vendors.pricing_by_* columns, which also FK to taxonomy_pricing_models.
    19 rows across 11 vendors were left holding the now-inactive code.

    The vendors.pricing_by_* columns were also created as VARCHAR(50) before
    the taxonomy VARCHAR(100) standard was established — schema drift that
    must be corrected before real production data is ingested.

Fixes:
    1. NULL out all vendors.pricing_by_* values equal to 'ENTERPRISE_LICENSE'.
       NULL is the correct representation of "no pricing model recorded at this
       dimension" — the vendor-level license structure is now captured via
       vendor_products.license_structure → taxonomy_license_structures.

    2. ALTER vendors.pricing_by_enterprise, pricing_by_market_data,
       pricing_by_region, pricing_by_terminal from VARCHAR(50) → VARCHAR(100)
       to align with every other taxonomy FK column in the schema.

Note: vendor and product tables are currently seeded test data. Real production
data will be loaded via the Tier 2 ingestion pipeline, which already validates
against active-only taxonomy codes (include_inactive=False in preflight).

Downgrade note:
    VARCHAR width: safely reversible (no existing code exceeds 50 chars).
    Data NULLing: intentionally a no-op — restoring ENTERPRISE_LICENSE would
    re-introduce references to an inactive taxonomy code.

Revision ID: p120a1b2c3d4e5
Revises: p119a1b2c3d4e5
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p120a1b2c3d4e5"
down_revision: str | tuple | None = "p119a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None

_PRICING_BY_COLS = (
    "pricing_by_enterprise",
    "pricing_by_market_data",
    "pricing_by_region",
    "pricing_by_terminal",
)


def upgrade() -> None:
    # ── Step 1: NULL out stale ENTERPRISE_LICENSE in all pricing_by_* columns ─
    for col in _PRICING_BY_COLS:
        op.execute(sa.text(f"""
            UPDATE vendors
               SET {col} = NULL,
                   updated_at = NOW()
             WHERE {col} = 'ENTERPRISE_LICENSE'
               AND deleted_at IS NULL
        """))

    # ── Step 2: Widen VARCHAR(50) → VARCHAR(100) to match taxonomy FK standard ─
    for col in _PRICING_BY_COLS:
        op.alter_column(
            "vendors",
            col,
            type_=sa.String(100),
            existing_type=sa.String(50),
            existing_nullable=True,
        )


def downgrade() -> None:
    # ── Reverse Step 2: VARCHAR(100) → VARCHAR(50) ────────────────────────────
    # Safe: no existing code exceeds 50 chars.
    for col in _PRICING_BY_COLS:
        op.alter_column(
            "vendors",
            col,
            type_=sa.String(50),
            existing_type=sa.String(100),
            existing_nullable=True,
        )

    # ── Step 1 is intentionally not reversed ──────────────────────────────────
    # Restoring ENTERPRISE_LICENSE would re-introduce references to an
    # inactive taxonomy code. Data NULLing is a one-way cleanup.
