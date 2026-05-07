"""Drop dead scoring columns left over from the pre-p64 scoring design.

These three columns were part of an additive-score approach that was replaced
by the taxonomy_rating_levels H/M/L model (migration p64) and the
product_embeddedness_profiles table (migration p66).  No application code
references them; all rows hold only the column default (0.00).

  taxonomy_criticalities.bc_score
      → replaced by taxonomy_criticalities.numeric_value (live, read via SQL JOIN)

  taxonomy_embeddedness_indicators.additive_score
  taxonomy_embeddedness_indicators.numeric_value
      → replaced by product_embeddedness_profiles + taxonomy_rating_levels

Revision ID: p75a1b2c3d4e5
Revises: p74a1b2c3d4e5
Create Date: 2026-04-27
"""
from alembic import op
import sqlalchemy as sa

revision = "p75a1b2c3d4e5"
down_revision = "p74a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # bc_score and additive_score were legacy columns not captured in any prior migration;
    # if_exists=True makes this safe on both fresh installs and existing DBs that have them.
    op.drop_column("taxonomy_criticalities", "bc_score", if_exists=True)
    op.drop_column("taxonomy_embeddedness_indicators", "additive_score", if_exists=True)
    op.drop_column("taxonomy_embeddedness_indicators", "numeric_value")


def downgrade() -> None:
    op.add_column(
        "taxonomy_embeddedness_indicators",
        sa.Column("numeric_value", sa.Numeric(), nullable=True),
    )
    op.add_column(
        "taxonomy_embeddedness_indicators",
        sa.Column("additive_score", sa.Numeric(), nullable=False, server_default="0.0"),
    )
    op.add_column(
        "taxonomy_criticalities",
        sa.Column("bc_score", sa.Numeric(), nullable=False, server_default="0.0"),
    )
