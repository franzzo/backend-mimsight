"""Add contracts.pricing_structure and subscriptions.contract_amount

Root cause
──────────
contract-subscription-relationship.xlsx defines two contract pricing scenarios:
ITEMIZED (each subscription's fee, prorated to its own [start_date, end_date],
sums to the contract's annual_contract_value) and LUMP_SUM (a single negotiated
total; subscriptions are priced $0 and never drive it). Neither the toggle nor
the per-subscription prorated amount existed before this migration —
annual_contract_value was a plain user-typed field with no distinction between
the two scenarios.

- contracts.pricing_structure: NOT NULL, defaults to ITEMIZED (2(a) is the
  default scenario per the business requirement).
- subscriptions.contract_amount: nullable NUMERIC(15,2), mirroring
  annual_cost's own nullability (see p183) — populated by the service layer,
  never user-set directly.

Revision ID: p184a1b2c3d4e5
Revises: p183a1b2c3d4e5
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ENUM

revision = "p184a1b2c3d4e5"
down_revision = "p183a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE TYPE contractpricingstructure AS ENUM ('ITEMIZED', 'LUMP_SUM')")
    op.add_column(
        "contracts",
        sa.Column(
            "pricing_structure",
            ENUM("ITEMIZED", "LUMP_SUM", name="contractpricingstructure", create_type=False),
            nullable=False,
            server_default="ITEMIZED",
        ),
    )
    op.add_column(
        "subscriptions",
        sa.Column("contract_amount", sa.Numeric(15, 2), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("subscriptions", "contract_amount")
    op.drop_column("contracts", "pricing_structure")
    op.execute("DROP TYPE IF EXISTS contractpricingstructure")
