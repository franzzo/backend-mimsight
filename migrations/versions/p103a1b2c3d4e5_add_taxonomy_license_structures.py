"""Add taxonomy_license_structures table with 5 seed codes and
vendor_products.license_structure nullable FK column.

Gap 1 from prompt-enhance-fix-taxonomy: License Structure is a distinct
classification dimension — how product access is granted — orthogonal to
the pricing formula captured in taxonomy_pricing_models.

Revision ID: p103a1b2c3d4e5
Revises: p102a1b2c3d4e5
"""

import sqlalchemy as sa
from alembic import op

revision = "p103a1b2c3d4e5"
down_revision = "p102a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── Step 1: Create taxonomy_license_structures table ─────────────────────
    op.create_table(
        "taxonomy_license_structures",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(100), nullable=False),
        sa.Column("label", sa.String(255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("display_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
    )

    # ── Step 2: Seed 5 initial license structure codes ────────────────────────
    op.execute(
        sa.text("""
            INSERT INTO taxonomy_license_structures
                (id, code, label, description, display_order, is_active, created_at, updated_at)
            VALUES
              (gen_random_uuid(), 'NAMED_USER',     'Named User',
               'Access tied to a fixed list of named individuals. Most restrictive; each seat is a specific person.',
               1, true, NOW(), NOW()),
              (gen_random_uuid(), 'CONCURRENT_USER', 'Concurrent User',
               'A pool of licences shared across a larger user base; only N users may be logged in simultaneously.',
               2, true, NOW(), NOW()),
              (gen_random_uuid(), 'ENTERPRISE_WIDE', 'Enterprise-Wide',
               'Unlimited access for all employees within the subscribing organisation. No per-seat counting.',
               3, true, NOW(), NOW()),
              (gen_random_uuid(), 'DEPARTMENTAL',    'Departmental',
               'Access scoped to a defined department or business unit rather than the whole organisation.',
               4, true, NOW(), NOW()),
              (gen_random_uuid(), 'PROJECT_BASED',   'Project-Based',
               'Access granted for the duration of a specific project; terminates when the project closes.',
               5, true, NOW(), NOW())
            ON CONFLICT (code) DO NOTHING
        """)
    )

    # ── Step 3: Add license_structure FK column to vendor_products ────────────
    op.add_column(
        "vendor_products",
        sa.Column("license_structure", sa.String(100), nullable=True),
    )
    op.create_foreign_key(
        "fk_vendor_products_license_structure",
        "vendor_products",
        "taxonomy_license_structures",
        ["license_structure"],
        ["code"],
        ondelete="RESTRICT",
    )


def downgrade() -> None:
    # Remove FK and column from vendor_products
    op.drop_constraint(
        "fk_vendor_products_license_structure", "vendor_products", type_="foreignkey"
    )
    op.drop_column("vendor_products", "license_structure")

    # Drop the taxonomy table
    op.drop_table("taxonomy_license_structures")
