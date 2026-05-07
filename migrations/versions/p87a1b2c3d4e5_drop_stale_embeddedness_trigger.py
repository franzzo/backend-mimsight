"""Drop stale vendor_products embeddedness_indicators trigger and function.

Migration p71 dropped vendor_products.embeddedness_indicators but did not
drop the trigger (trg_validate_vendor_product_taxonomy_arrays) or its
backing function (validate_vendor_product_taxonomy_arrays()) that were
created in p53 and last updated in p58. The trigger fires on every INSERT
and UPDATE to vendor_products, immediately raising:

    UndefinedColumnError: record "new" has no field "embeddedness_indicators"

The column was replaced by the product_embeddedness_ratings junction table
(p79). The trigger has no remaining purpose.

Revision ID: p87a1b2c3d4e5
Revises: p86a1b2c3d4e5
Create Date: 2026-05-07
"""

from alembic import op

revision = "p87a1b2c3d4e5"
down_revision = "p86a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS trg_validate_vendor_product_taxonomy_arrays "
        "ON vendor_products;"
    )
    op.execute("DROP FUNCTION IF EXISTS validate_vendor_product_taxonomy_arrays();")


def downgrade() -> None:
    # Recreate the function and trigger as they existed after p58 (the last
    # version before p71 dropped the column).  This is only useful if
    # rolling back past p71 to restore embeddedness_indicators.
    op.execute("""
        CREATE OR REPLACE FUNCTION validate_vendor_product_taxonomy_arrays()
        RETURNS TRIGGER LANGUAGE plpgsql AS $$
        DECLARE
            invalid_embed text[];
        BEGIN
            -- Validate embeddedness_indicators (delivery_method is now a junction table)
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
        $$;
    """)
    op.execute("""
        DROP TRIGGER IF EXISTS trg_validate_vendor_product_taxonomy_arrays
            ON vendor_products;
        CREATE TRIGGER trg_validate_vendor_product_taxonomy_arrays
            BEFORE INSERT OR UPDATE ON vendor_products
            FOR EACH ROW
            EXECUTE FUNCTION validate_vendor_product_taxonomy_arrays();
    """)
