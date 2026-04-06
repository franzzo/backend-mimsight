"""CSV taxonomy schema alignment — Fix 1, 2, 3.

Fix 1 — vendor_secondary_segments junction table:
  Replace vendors.secondary_segments ARRAY column (no FK enforcement) with a
  proper junction table vendor_secondary_segments keyed on taxonomy_segments.code.
  Existing array data is migrated row-by-row before the column is dropped.

Fix 2 — geography_regions.taxonomy_region_code NOT NULL + ON DELETE RESTRICT:
  The Americas region had a NULL taxonomy_region_code (no taxonomy parent).
  Map it to GLOBAL, then enforce NOT NULL and change the FK action from
  SET NULL to RESTRICT — guaranteeing every operational region resolves to
  a taxonomy region.

Fix 3 — rename taxonomy_vendor_types → taxonomy_categories:
  CSV Section A is labelled "Category", not "Vendor Type".
  Rename table and update the FK on vendors.vendor_type.

Revision ID: p52a1b2c3d4e5
Revises: p51a1b2c3d4e5
Create Date: 2026-04-07
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import text

revision: str = "p52a1b2c3d4e5"
down_revision: Union[str, None] = "p51a1b2c3d4e5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ── Fix 1: vendor_secondary_segments junction table ───────────────────────

    # Create the junction table with FK enforcement on both sides.
    op.create_table(
        "vendor_secondary_segments",
        sa.Column("vendor_id", sa.Uuid(), nullable=False),
        sa.Column("segment_code", sa.String(100), nullable=False),
        sa.PrimaryKeyConstraint("vendor_id", "segment_code", name="pk_vendor_secondary_segments"),
        sa.ForeignKeyConstraint(
            ["vendor_id"], ["vendors.vendor_id"],
            name="fk_vss_vendor_id", ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["segment_code"], ["taxonomy_segments.code"],
            name="fk_vss_segment_code", ondelete="RESTRICT",
        ),
    )
    op.create_index("ix_vss_vendor_id", "vendor_secondary_segments", ["vendor_id"])

    # Migrate existing array data → junction rows.
    op.execute(text("""
        INSERT INTO vendor_secondary_segments (vendor_id, segment_code)
        SELECT vendor_id, unnest(secondary_segments)
        FROM vendors
        WHERE secondary_segments IS NOT NULL
          AND array_length(secondary_segments, 1) > 0
        ON CONFLICT DO NOTHING
    """))

    # Drop the old unconstrained array column.
    op.drop_column("vendors", "secondary_segments")

    # ── Fix 2: geography_regions.taxonomy_region_code NOT NULL + RESTRICT ─────

    # Resolve the one NULL: Americas had no taxonomy parent — map to GLOBAL.
    op.execute(text("""
        UPDATE geography_regions
        SET taxonomy_region_code = 'GLOBAL'
        WHERE region_code = 'AMERICAS'
          AND taxonomy_region_code IS NULL
    """))

    # Drop the existing nullable SET NULL FK.
    op.drop_constraint("fk_geo_regions_taxonomy_region", "geography_regions", type_="foreignkey")

    # Enforce NOT NULL now that there are no NULLs left.
    op.alter_column("geography_regions", "taxonomy_region_code", nullable=False)

    # Re-add the FK with RESTRICT so taxonomy regions cannot be deleted while
    # any operational region references them.
    op.create_foreign_key(
        "fk_geo_regions_taxonomy_region",
        "geography_regions", "taxonomy_regions",
        ["taxonomy_region_code"], ["code"],
        ondelete="RESTRICT",
    )

    # ── Fix 3: rename taxonomy_vendor_types → taxonomy_categories ─────────────

    op.rename_table("taxonomy_vendor_types", "taxonomy_categories")

    # Rename primary key and unique constraints carried over from the old table.
    op.execute(text(
        "ALTER INDEX taxonomy_vendor_types_pkey RENAME TO taxonomy_categories_pkey"
    ))
    op.execute(text(
        "ALTER INDEX taxonomy_vendor_types_code_key RENAME TO taxonomy_categories_code_key"
    ))

    # Drop old FK on vendors.vendor_type → taxonomy_vendor_types and recreate
    # pointing to taxonomy_categories.
    op.drop_constraint("fk_vendors_vendor_type", "vendors", type_="foreignkey")
    op.create_foreign_key(
        "fk_vendors_vendor_type",
        "vendors", "taxonomy_categories",
        ["vendor_type"], ["code"],
        ondelete="RESTRICT",
    )


def downgrade() -> None:
    # ── Fix 3 (reverse) ───────────────────────────────────────────────────────
    op.drop_constraint("fk_vendors_vendor_type", "vendors", type_="foreignkey")
    op.create_foreign_key(
        "fk_vendors_vendor_type",
        "vendors", "taxonomy_vendor_types",
        ["vendor_type"], ["code"],
        ondelete="RESTRICT",
    )
    op.execute(text(
        "ALTER INDEX taxonomy_categories_code_key RENAME TO taxonomy_vendor_types_code_key"
    ))
    op.execute(text(
        "ALTER INDEX taxonomy_categories_pkey RENAME TO taxonomy_vendor_types_pkey"
    ))
    op.rename_table("taxonomy_categories", "taxonomy_vendor_types")

    # ── Fix 2 (reverse) ───────────────────────────────────────────────────────
    op.drop_constraint("fk_geo_regions_taxonomy_region", "geography_regions", type_="foreignkey")
    op.alter_column("geography_regions", "taxonomy_region_code", nullable=True)
    op.create_foreign_key(
        "fk_geo_regions_taxonomy_region",
        "geography_regions", "taxonomy_regions",
        ["taxonomy_region_code"], ["code"],
        ondelete="SET NULL",
    )
    # Note: Americas is left mapped to GLOBAL after downgrade (data change not reversed).

    # ── Fix 1 (reverse) ───────────────────────────────────────────────────────
    op.add_column(
        "vendors",
        sa.Column("secondary_segments", sa.ARRAY(sa.String(50)), nullable=True),
    )
    # Restore array data from junction table.
    op.execute(text("""
        UPDATE vendors v
        SET secondary_segments = sub.segs
        FROM (
            SELECT vendor_id, array_agg(segment_code) AS segs
            FROM vendor_secondary_segments
            GROUP BY vendor_id
        ) sub
        WHERE v.vendor_id = sub.vendor_id
    """))
    op.drop_index("ix_vss_vendor_id", table_name="vendor_secondary_segments")
    op.drop_table("vendor_secondary_segments")
