"""Rename stale taxonomy_pricing_markets_* index and constraint names.

Postgres RENAME TABLE (p111) preserves the names of all indexes and constraints
on the renamed table. Three objects were left with the old name:

  taxonomy_pricing_markets_pkey          → taxonomy_geographic_markets_pkey
  taxonomy_pricing_markets_code_key      → taxonomy_geographic_markets_code_key
  fk_taxonomy_pricing_markets_region_code → fk_taxonomy_geographic_markets_region_code

For PK and UNIQUE constraints, ALTER INDEX renames both the index and its
backing constraint in one step. The FK constraint has no backing index, so it
uses ALTER TABLE ... RENAME CONSTRAINT.
"""

from alembic import op

revision = "p113a1b2c3d4e5"
down_revision = "p112a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # PK index + constraint (same name in Postgres)
    op.execute(
        "ALTER INDEX taxonomy_pricing_markets_pkey "
        "RENAME TO taxonomy_geographic_markets_pkey"
    )
    # UNIQUE index + constraint (same name in Postgres)
    op.execute(
        "ALTER INDEX taxonomy_pricing_markets_code_key "
        "RENAME TO taxonomy_geographic_markets_code_key"
    )
    # FK constraint only (no backing index)
    op.execute(
        "ALTER TABLE taxonomy_geographic_markets "
        "RENAME CONSTRAINT fk_taxonomy_pricing_markets_region_code "
        "TO fk_taxonomy_geographic_markets_region_code"
    )


def downgrade() -> None:
    op.execute(
        "ALTER INDEX taxonomy_geographic_markets_pkey "
        "RENAME TO taxonomy_pricing_markets_pkey"
    )
    op.execute(
        "ALTER INDEX taxonomy_geographic_markets_code_key "
        "RENAME TO taxonomy_pricing_markets_code_key"
    )
    op.execute(
        "ALTER TABLE taxonomy_geographic_markets "
        "RENAME CONSTRAINT fk_taxonomy_geographic_markets_region_code "
        "TO fk_taxonomy_pricing_markets_region_code"
    )
