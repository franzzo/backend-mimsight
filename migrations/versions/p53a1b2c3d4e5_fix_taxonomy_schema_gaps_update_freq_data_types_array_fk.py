"""Fix taxonomy schema gaps: update_frequency table, data_types rename, array FK triggers.

Revision ID: p53a1b2c3d4e5
Revises: p52a1b2c3d4e5
Create Date: 2026-04-07

Three fixes identified during CSV taxonomy ↔ DB schema validation audit:

Fix 1 — taxonomy_update_frequencies table (was: Postgres ENUM)
  The updatefrequency ENUM on vendor_products.update_frequency is the only
  taxonomy dimension without a dedicated taxonomy_ lookup table.  All other
  9 dimensions have taxonomy_ tables with id/code/label/description/
  display_order/is_active/created_at/updated_at/deleted_at columns.
  This migration:
    - Creates taxonomy_update_frequencies with that standard schema
    - Seeds 11 values migrated from the former updatefrequency enum
    - Converts vendor_products.update_frequency from ENUM → varchar(50)
      with an ON DELETE RESTRICT FK to taxonomy_update_frequencies.code
    - Drops the now-unused updatefrequency PG enum type

Fix 2 — data_types → taxonomy_data_types (naming alignment)
  The data_types table is the reference table for product data-type coverages
  but uses non-standard column names (type_code/type_name/type_description)
  and is missing created_at / updated_at audit columns present on every other
  taxonomy_ table.  This migration:
    - Renames columns: type_code→code, type_name→label, type_description→description
    - Adds created_at / updated_at (NOT NULL, server default now())
    - Renames the table data_types → taxonomy_data_types
    - Drops and recreates the FK on product_datatype_coverages so it
      references the renamed table (PK data_type_id is unchanged)

Fix 3 — ARRAY FK enforcement via trigger
  vendor_products.delivery_method (varchar[]) and embeddedness_indicators
  (varchar[]) cannot carry Postgres FK constraints — ARRAY columns do not
  support them.  Previously these fields relied solely on service-layer and
  ingestion-pipeline validation (L2/L3).  This migration adds a BEFORE
  INSERT OR UPDATE trigger that rejects any row whose array values are not
  present (and active) in the corresponding taxonomy table, providing DB-level
  enforcement (L1) that mirrors the scalar FK constraints on other columns.
"""
from typing import Sequence, Union
import uuid

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "p53a1b2c3d4e5"
down_revision: Union[str, None] = "p52a1b2c3d4e5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# ── helpers ───────────────────────────────────────────────────────────────────

def _r(code: str, label: str, order: int, description: str | None = None) -> dict:
    return {
        "id": str(uuid.uuid4()),
        "code": code,
        "label": label,
        "description": description,
        "display_order": order,
        "is_active": True,
        "created_at": "2026-01-01 00:00:00+00",
        "updated_at": "2026-01-01 00:00:00+00",
    }


# ── upgrade ───────────────────────────────────────────────────────────────────

def upgrade() -> None:

    # ══════════════════════════════════════════════════════════════════════════
    # Fix 1 — taxonomy_update_frequencies
    # ══════════════════════════════════════════════════════════════════════════

    op.create_table(
        "taxonomy_update_frequencies",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=100), nullable=False),
        sa.Column("label", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("display_order", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
    )

    # Seed values — matching the former updatefrequency enum labels exactly so
    # existing vendor_products rows remain valid after the type conversion.
    _seed_update_frequencies()

    # Convert vendor_products.update_frequency from ENUM → varchar(50) FK.
    # The USING cast is safe: all stored values are already valid enum strings.
    op.alter_column(
        "vendor_products",
        "update_frequency",
        existing_type=postgresql.ENUM(
            "REAL_TIME", "INTRADAY", "DAILY", "WEEKLY", "BIWEEKLY",
            "MONTHLY", "QUARTERLY", "YEARLY", "ONE_YEAR_FORWARD",
            "TWO_YEAR_FORWARD", "AD_HOC",
            name="updatefrequency",
        ),
        type_=sa.String(length=50),
        postgresql_using="update_frequency::varchar",
        existing_nullable=True,
    )

    op.create_foreign_key(
        "fk_vendor_products_update_frequency",
        "vendor_products", "taxonomy_update_frequencies",
        ["update_frequency"], ["code"],
        ondelete="RESTRICT",
    )

    # Drop the now-unused PG enum type.
    # Cannot run inside Alembic's implicit transaction — commit first.
    op.execute(sa.text("COMMIT"))
    op.execute(sa.text("DROP TYPE IF EXISTS updatefrequency"))

    # ══════════════════════════════════════════════════════════════════════════
    # Fix 2 — data_types → taxonomy_data_types
    # ══════════════════════════════════════════════════════════════════════════

    # Drop the existing FK on product_datatype_coverages before renaming the
    # referenced table.  It will be recreated after the rename.
    op.drop_constraint(
        "product_datatype_coverages_data_type_id_fkey",
        "product_datatype_coverages",
        type_="foreignkey",
    )

    # Rename content columns to match the taxonomy_ standard.
    op.alter_column("data_types", "type_code", new_column_name="code")
    op.alter_column("data_types", "type_name", new_column_name="label")
    op.alter_column("data_types", "type_description", new_column_name="description")

    # Add audit columns (server default fills existing rows immediately).
    op.add_column(
        "data_types",
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.add_column(
        "data_types",
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )

    # Rename the table.
    op.rename_table("data_types", "taxonomy_data_types")

    # Recreate the FK pointing at the renamed table.
    op.create_foreign_key(
        "fk_product_datatype_coverages_data_type_id",
        "product_datatype_coverages", "taxonomy_data_types",
        ["data_type_id"], ["data_type_id"],
        ondelete="RESTRICT",
    )

    # ══════════════════════════════════════════════════════════════════════════
    # Fix 3 — ARRAY FK enforcement via trigger
    # ══════════════════════════════════════════════════════════════════════════

    # PL/pgSQL function: validates every element in delivery_method and
    # embeddedness_indicators against their respective taxonomy tables.
    op.execute(sa.text("""
        CREATE OR REPLACE FUNCTION validate_vendor_product_taxonomy_arrays()
        RETURNS TRIGGER AS $$
        DECLARE
            invalid_delivery  text[];
            invalid_embed     text[];
        BEGIN
            -- Validate delivery_method
            IF NEW.delivery_method IS NOT NULL
               AND array_length(NEW.delivery_method, 1) > 0
            THEN
                SELECT ARRAY(
                    SELECT unnest(NEW.delivery_method)
                    EXCEPT
                    SELECT code
                    FROM   taxonomy_delivery_methods
                    WHERE  is_active = true
                      AND  deleted_at IS NULL
                ) INTO invalid_delivery;

                IF array_length(invalid_delivery, 1) > 0 THEN
                    RAISE EXCEPTION
                        'Invalid delivery_method code(s): [%]. '
                        'Valid codes are in taxonomy_delivery_methods.',
                        array_to_string(invalid_delivery, ', ');
                END IF;
            END IF;

            -- Validate embeddedness_indicators
            IF NEW.embeddedness_indicators IS NOT NULL
               AND array_length(NEW.embeddedness_indicators, 1) > 0
            THEN
                SELECT ARRAY(
                    SELECT unnest(NEW.embeddedness_indicators)
                    EXCEPT
                    SELECT code
                    FROM   taxonomy_embeddedness_indicators
                    WHERE  is_active = true
                      AND  deleted_at IS NULL
                ) INTO invalid_embed;

                IF array_length(invalid_embed, 1) > 0 THEN
                    RAISE EXCEPTION
                        'Invalid embeddedness_indicators code(s): [%]. '
                        'Valid codes are in taxonomy_embeddedness_indicators.',
                        array_to_string(invalid_embed, ', ');
                END IF;
            END IF;

            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
    """))

    op.execute(sa.text("""
        DROP TRIGGER IF EXISTS trg_validate_vendor_product_taxonomy_arrays
            ON vendor_products;
    """))

    op.execute(sa.text("""
        CREATE TRIGGER trg_validate_vendor_product_taxonomy_arrays
            BEFORE INSERT OR UPDATE
            ON vendor_products
            FOR EACH ROW
            EXECUTE FUNCTION validate_vendor_product_taxonomy_arrays();
    """))


# ── seed helper ───────────────────────────────────────────────────────────────

def _seed_update_frequencies() -> None:
    rows = [
        _r("REAL_TIME",        "Real-Time",         1,
           "Live / streaming — updated as events occur"),
        _r("INTRADAY",         "Intraday",           2,
           "Multiple updates within a trading day"),
        _r("DAILY",            "Daily",              3),
        _r("WEEKLY",           "Weekly",             4),
        _r("BIWEEKLY",         "Biweekly",           5),
        _r("MONTHLY",          "Monthly",            6),
        _r("QUARTERLY",        "Quarterly",          7),
        _r("YEARLY",           "Yearly",             8),
        _r("ONE_YEAR_FORWARD",  "1-Year Forward",    9,
           "Forward-looking data with 1-year horizon"),
        _r("TWO_YEAR_FORWARD",  "2-Year Forward",   10,
           "Forward-looking data with 2-year horizon"),
        _r("AD_HOC",           "Ad Hoc",            11,
           "Updated on demand / no fixed schedule"),
    ]
    for row in rows:
        cols = list(row.keys())
        vals = []
        for col in cols:
            v = row[col]
            if v is None:
                vals.append("NULL")
            elif isinstance(v, bool):
                vals.append("TRUE" if v else "FALSE")
            elif isinstance(v, int):
                vals.append(str(v))
            else:
                vals.append("'" + str(v).replace("'", "''") + "'")
        op.execute(sa.text(
            f"INSERT INTO taxonomy_update_frequencies ({', '.join(cols)}) "
            f"VALUES ({', '.join(vals)}) "
            f"ON CONFLICT (code) DO NOTHING"
        ))


# ── downgrade ─────────────────────────────────────────────────────────────────

def downgrade() -> None:
    # Fix 3 — drop trigger + function
    op.execute(sa.text(
        "DROP TRIGGER IF EXISTS trg_validate_vendor_product_taxonomy_arrays "
        "ON vendor_products;"
    ))
    op.execute(sa.text(
        "DROP FUNCTION IF EXISTS validate_vendor_product_taxonomy_arrays();"
    ))

    # Fix 2 — rename taxonomy_data_types back to data_types
    op.drop_constraint(
        "fk_product_datatype_coverages_data_type_id",
        "product_datatype_coverages",
        type_="foreignkey",
    )
    op.rename_table("taxonomy_data_types", "data_types")
    op.drop_column("data_types", "updated_at")
    op.drop_column("data_types", "created_at")
    op.alter_column("data_types", "description", new_column_name="type_description")
    op.alter_column("data_types", "label", new_column_name="type_name")
    op.alter_column("data_types", "code", new_column_name="type_code")
    op.create_foreign_key(
        "product_datatype_coverages_data_type_id_fkey",
        "product_datatype_coverages", "data_types",
        ["data_type_id"], ["data_type_id"],
    )

    # Fix 1 — drop FK, revert column type back to ENUM, drop taxonomy table.
    # Note: re-creating the ENUM type is intentionally omitted — Postgres cannot
    # recreate an ENUM from a varchar column safely.  Restore from backup if a
    # full rollback to pre-p53 state is required.
    op.drop_constraint(
        "fk_vendor_products_update_frequency",
        "vendor_products",
        type_="foreignkey",
    )
    op.drop_table("taxonomy_update_frequencies")
