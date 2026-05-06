"""Add FK constraints on created_by/updated_by for tenant_embeddedness_weight_overrides.

Migration p77 created the table without FK constraints on created_by/updated_by,
inconsistent with every other tenant-scoped table in portfolio_insights which
declares ForeignKey("user_accounts.user_id") on these audit columns.

Revision ID: p78a1b2c3d4e5
Revises: p77a1b2c3d4e5
"""

from alembic import op

revision = "p78a1b2c3d4e5"
down_revision = "p77a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_foreign_key(
        "fk_tenant_embed_weight_created_by",
        "tenant_embeddedness_weight_overrides",
        "user_accounts",
        ["created_by"],
        ["user_id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_tenant_embed_weight_updated_by",
        "tenant_embeddedness_weight_overrides",
        "user_accounts",
        ["updated_by"],
        ["user_id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_tenant_embed_weight_updated_by",
        "tenant_embeddedness_weight_overrides",
        type_="foreignkey",
    )
    op.drop_constraint(
        "fk_tenant_embed_weight_created_by",
        "tenant_embeddedness_weight_overrides",
        type_="foreignkey",
    )
