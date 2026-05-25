"""Add vendors.license_structure column (p121).

vendors.license_structure captures the vendor's primary commercial licensing
framework arrangement at the vendor level, independent of individual product
license terms stored in vendor_products.license_structure (p103).

This is an independent field — not a fallback or default — reflecting that the
vendor's umbrella commercial arrangement is a distinct concept from per-product
license terms, and may differ from what a specific tenant negotiates
(captured in subscriptions.license_structure, p122).

FK: taxonomy_license_structures.code (ON DELETE RESTRICT) — prevents deactivating
a license structure code still in use by any vendor.

Revision ID: p121a1b2c3d4e5
Revises: p120a1b2c3d4e5
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p121a1b2c3d4e5"
down_revision: str | tuple | None = "p120a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    op.add_column(
        "vendors",
        sa.Column(
            "license_structure",
            sa.String(100),
            sa.ForeignKey("taxonomy_license_structures.code", ondelete="RESTRICT"),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("vendors", "license_structure")
