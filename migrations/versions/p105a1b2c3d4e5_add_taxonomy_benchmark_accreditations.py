"""Add taxonomy_benchmark_accreditations table with 4 seed codes and
vendor_products.benchmark_accreditation nullable FK column.

Gap 3 from prompt-enhance-fix-taxonomy: Benchmark Accreditation classifies a
product's own regulatory or industry accreditation status as a benchmark.
This is the highest-value missing dimension for the platform USP — certain
price assessments are IOSCO-compliant regulated benchmarks referenced in
physical commodity contracts. The column is nullable because most products
are not benchmarks.

Revision ID: p105a1b2c3d4e5
Revises: p104a1b2c3d4e5
"""

import sqlalchemy as sa
from alembic import op

revision = "p105a1b2c3d4e5"
down_revision = "p104a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── Step 1: Create taxonomy_benchmark_accreditations table ───────────────
    op.create_table(
        "taxonomy_benchmark_accreditations",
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

    # ── Step 2: Seed 4 initial benchmark accreditation codes ──────────────────
    op.execute(
        sa.text("""
            INSERT INTO taxonomy_benchmark_accreditations
                (id, code, label, description, display_order, is_active, created_at, updated_at)
            VALUES
              (gen_random_uuid(), 'NON_REGULATED',   'Non-Regulated',
               'Price assessment or index with no formal regulatory or industry accreditation. Switching risk is purely data quality.',
               1, true, NOW(), NOW()),
              (gen_random_uuid(), 'IOSCO_COMPLIANT', 'IOSCO-Compliant',
               'Complies with IOSCO Principles for Financial Benchmarks or Principles for Oil PRAs. '
               'Used in physical commodity contracts. Switching risk includes contract renegotiation.',
               2, true, NOW(), NOW()),
              (gen_random_uuid(), 'EU_BMR_REGULATED', 'EU BMR Regulated',
               'Authorised or registered under the EU Benchmarks Regulation (BMR). '
               'Used in financial derivatives and structured products. Replacement requires regulatory approval.',
               3, true, NOW(), NOW()),
              (gen_random_uuid(), 'MULTI_ACCREDITED', 'Multi-Accredited',
               'Holds multiple accreditations (e.g. both IOSCO-compliant and EU BMR regulated). '
               'Applies to major global benchmarks referenced across multiple regulatory jurisdictions.',
               4, true, NOW(), NOW())
            ON CONFLICT (code) DO NOTHING
        """)
    )

    # ── Step 3: Add benchmark_accreditation FK column to vendor_products ──────
    op.add_column(
        "vendor_products",
        sa.Column("benchmark_accreditation", sa.String(100), nullable=True),
    )
    op.create_foreign_key(
        "fk_vendor_products_benchmark_accreditation",
        "vendor_products",
        "taxonomy_benchmark_accreditations",
        ["benchmark_accreditation"],
        ["code"],
        ondelete="RESTRICT",
    )


def downgrade() -> None:
    # Remove FK and column from vendor_products
    op.drop_constraint(
        "fk_vendor_products_benchmark_accreditation", "vendor_products", type_="foreignkey"
    )
    op.drop_column("vendor_products", "benchmark_accreditation")

    # Drop the taxonomy table
    op.drop_table("taxonomy_benchmark_accreditations")
