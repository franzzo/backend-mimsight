"""Replace tenant_embeddedness_weight_overrides unique constraint with a partial index.

Same defect as p177a1b2c3d4e5: UNIQUE(tenant_id, indicator_code) with no WHERE clause
counts soft-deleted rows, so clearing an override then setting a new one for the same
indicator hits a UniqueViolation on INSERT. Scope uniqueness to active rows.

Schema-only change. Does not touch existing row data.

Revision ID: p178a1b2c3d4e5
Revises: p177a1b2c3d4e5
Create Date: 2026-07-16
"""

import sqlalchemy as sa
from alembic import op

revision = "p178a1b2c3d4e5"
down_revision = "p177a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint(
        "uq_tenant_embeddedness_weight_active",
        "tenant_embeddedness_weight_overrides",
        type_="unique",
    )
    op.create_index(
        "uq_tenant_embeddedness_weight_active",
        "tenant_embeddedness_weight_overrides",
        ["tenant_id", "indicator_code"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_tenant_embeddedness_weight_active",
        table_name="tenant_embeddedness_weight_overrides",
    )
    op.create_unique_constraint(
        "uq_tenant_embeddedness_weight_active",
        "tenant_embeddedness_weight_overrides",
        ["tenant_id", "indicator_code"],
    )
