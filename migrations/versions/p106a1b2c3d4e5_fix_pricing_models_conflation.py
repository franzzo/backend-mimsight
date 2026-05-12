"""Fix taxonomy_pricing_models conflation: soft-deactivate ENTERPRISE_LICENSE
and migrate the 2 affected vendor_products rows to the new license_structure field.

Structural Error 1 from prompt-enhance-fix-taxonomy:
- ENTERPRISE_LICENSE in taxonomy_pricing_models is license-access in nature,
  not pricing-formula in nature. Now that taxonomy_license_structures exists
  (added in p103), this code is redundant and misleading.
- The 2 products using ENTERPRISE_LICENSE as pricing_model:
    - Bloomberg Data License → license_structure = ENTERPRISE_WIDE, pricing_model = NULL
    - Wood Mackenzie Lens    → license_structure = ENTERPRISE_WIDE, pricing_model = NULL
  Both represent enterprise-wide access agreements. The actual pricing formula
  is not captured in the CSV source and is left NULL rather than guessing.
- Zero data is lost: both products end up correctly classified in license_structure.

Depends on p103 (taxonomy_license_structures + vendor_products.license_structure column).

Revision ID: p106a1b2c3d4e5
Revises: p105a1b2c3d4e5
"""

import sqlalchemy as sa
from alembic import op

revision = "p106a1b2c3d4e5"
down_revision = "p105a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── Step 1: Migrate vendor_products rows from ENTERPRISE_LICENSE ──────────
    # Set license_structure = ENTERPRISE_WIDE and clear the (misclassified)
    # pricing_model value so no stale reference to the deactivated code remains.
    op.execute(
        sa.text("""
            UPDATE vendor_products
            SET license_structure = 'ENTERPRISE_WIDE',
                pricing_model = NULL,
                updated_at = NOW()
            WHERE pricing_model = 'ENTERPRISE_LICENSE'
              AND deleted_at IS NULL
        """)
    )

    # ── Step 2: Soft-deactivate ENTERPRISE_LICENSE in taxonomy_pricing_models ─
    op.execute(
        sa.text("""
            UPDATE taxonomy_pricing_models
            SET is_active = false,
                updated_at = NOW()
            WHERE code = 'ENTERPRISE_LICENSE'
        """)
    )


def downgrade() -> None:
    # Re-activate ENTERPRISE_LICENSE
    op.execute(
        sa.text("""
            UPDATE taxonomy_pricing_models
            SET is_active = true,
                updated_at = NOW()
            WHERE code = 'ENTERPRISE_LICENSE'
        """)
    )

    # Restore pricing_model for the migrated rows (best-effort — uses vendor_id lookup)
    # Note: Bloomberg Data License and Wood Mackenzie Lens are identified by name.
    # A full restore would require knowing the original pricing_model; we restore
    # to ENTERPRISE_LICENSE as that was the original value.
    op.execute(
        sa.text("""
            UPDATE vendor_products
            SET pricing_model = 'ENTERPRISE_LICENSE',
                license_structure = NULL,
                updated_at = NOW()
            WHERE license_structure = 'ENTERPRISE_WIDE'
              AND pricing_model IS NULL
              AND product_name IN ('Bloomberg Data License', 'Wood Mackenzie Lens')
              AND deleted_at IS NULL
        """)
    )
