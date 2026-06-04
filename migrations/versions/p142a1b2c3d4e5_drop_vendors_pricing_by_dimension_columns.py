"""Drop vendor-level pricing_by_* dimension columns from public.vendors.

These four columns were added to vendors as a vendor-level attribute but
belong as classification dimensions on taxonomy_pricing_models, not as
denormalised FK columns on the vendor row. All four were always NULL in
production. Removing them here; the taxonomy dimension is the correct home.

Revision ID: p142a1b2c3d4e5
Revises: p141a1b2c3d4e5
"""

from alembic import op

revision: str = "p142a1b2c3d4e5"
down_revision: str | tuple | None = "p141a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("fk_vendors_pricing_by_market_data", "vendors", type_="foreignkey")
    op.drop_constraint("fk_vendors_pricing_by_terminal", "vendors", type_="foreignkey")
    op.drop_constraint("fk_vendors_pricing_by_region", "vendors", type_="foreignkey")
    op.drop_constraint("fk_vendors_pricing_by_enterprise", "vendors", type_="foreignkey")
    op.drop_column("vendors", "pricing_by_market_data")
    op.drop_column("vendors", "pricing_by_terminal")
    op.drop_column("vendors", "pricing_by_region")
    op.drop_column("vendors", "pricing_by_enterprise")


def downgrade() -> None:
    import sqlalchemy as sa
    op.add_column("vendors", sa.Column("pricing_by_enterprise", sa.String(100), nullable=True))
    op.add_column("vendors", sa.Column("pricing_by_region", sa.String(100), nullable=True))
    op.add_column("vendors", sa.Column("pricing_by_terminal", sa.String(100), nullable=True))
    op.add_column("vendors", sa.Column("pricing_by_market_data", sa.String(100), nullable=True))
    op.create_foreign_key(
        "fk_vendors_pricing_by_market_data", "vendors", "taxonomy_pricing_models",
        ["pricing_by_market_data"], ["code"], ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_vendors_pricing_by_terminal", "vendors", "taxonomy_pricing_models",
        ["pricing_by_terminal"], ["code"], ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_vendors_pricing_by_region", "vendors", "taxonomy_pricing_models",
        ["pricing_by_region"], ["code"], ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_vendors_pricing_by_enterprise", "vendors", "taxonomy_pricing_models",
        ["pricing_by_enterprise"], ["code"], ondelete="RESTRICT",
    )
