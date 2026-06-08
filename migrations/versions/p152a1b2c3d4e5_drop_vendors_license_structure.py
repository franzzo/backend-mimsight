"""Drop vendors.license_structure column (p152).

vendors.license_structure was added in p121 under the assumption that a vendor
has a single umbrella license structure. Real-world research (adversarially
verified against Cboe, Argus, Wood Mackenzie, CME) confirms this is incorrect:
license structure operates at the Contract + Product level, not the Vendor level.
A single vendor (e.g. Cboe) has Display, Non-Display, Redistribution, and AI
licensing categories simultaneously across its products — a single FK on vendors
cannot represent this.

The correct placements (vendor_products.license_structure and
subscriptions.license_structure, added in p103 and p122) are retained.

Revision ID: p152a1b2c3d4e5
Revises: p151a1b2c3d4e5
"""

from __future__ import annotations

from alembic import op

revision: str = "p152a1b2c3d4e5"
down_revision: str | tuple | None = "p151a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    op.drop_constraint("vendors_license_structure_fkey", "vendors", type_="foreignkey")
    op.drop_column("vendors", "license_structure")


def downgrade() -> None:
    import sqlalchemy as sa
    op.add_column(
        "vendors",
        sa.Column(
            "license_structure",
            sa.String(100),
            sa.ForeignKey("taxonomy_license_structures.code", ondelete="RESTRICT"),
            nullable=True,
        ),
    )
