"""Add product_criticality and embeddedness_indicators to vendor_products table.

Adds taxonomy Criticality Layer (F) and Embeddedness Indicator Layer (G)
from the Structured Vendor Taxonomy to the VendorProduct model:
- product_criticality: single enum value (productcriticality PostgreSQL type), nullable
- embeddedness_indicators: ARRAY(String) for multi-indicator products, nullable

Same ARRAY(String) pattern as delivery_method — enum validation at the Pydantic layer.
vendor_products is NOT tenant-scoped — no RLS needed.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "p4b_criticality_embeddedness"
down_revision: str | tuple | None = "p2a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None

PRODUCTCRITICALITY_VALUES = [
    "CONTRACT_BENCHMARK",
    "OPERATIONAL_SIGNAL",
    "RESEARCH_ONLY",
    "STRATEGIC_PLANNING",
    "COMPLIANCE_REQUIRED",
    "NICE_TO_HAVE",
]


def upgrade() -> None:
    # 1. Create the PostgreSQL enum type
    productcriticality = postgresql.ENUM(*PRODUCTCRITICALITY_VALUES, name="productcriticality")
    productcriticality.create(op.get_bind(), checkfirst=True)

    # 2. Add product_criticality column (nullable enum)
    op.add_column(
        "vendor_products",
        sa.Column(
            "product_criticality",
            sa.Enum(*PRODUCTCRITICALITY_VALUES, name="productcriticality"),
            nullable=True,
        ),
    )

    # 3. Add embeddedness_indicators column (nullable ARRAY of String)
    op.add_column(
        "vendor_products",
        sa.Column("embeddedness_indicators", postgresql.ARRAY(sa.String(50)), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("vendor_products", "embeddedness_indicators")
    op.drop_column("vendor_products", "product_criticality")

    productcriticality = postgresql.ENUM(*PRODUCTCRITICALITY_VALUES, name="productcriticality")
    productcriticality.drop(op.get_bind(), checkfirst=True)
