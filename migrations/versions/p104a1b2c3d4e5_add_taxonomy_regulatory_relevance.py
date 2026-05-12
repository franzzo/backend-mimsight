"""Add taxonomy_regulatory_relevance table with 6 seed codes and
subscriptions.regulatory_relevance nullable FK column.

Gap 2 from prompt-enhance-fix-taxonomy: Regulatory Relevance classifies what
compliance obligation a subscription serves for the tenant. It must sit on the
subscription (not the product) because different tenants use the same product
for different compliance purposes. The subscriptions table already has RLS;
no new RLS policy is needed for the taxonomy table itself.

Revision ID: p104a1b2c3d4e5
Revises: p103a1b2c3d4e5
"""

import sqlalchemy as sa
from alembic import op

revision = "p104a1b2c3d4e5"
down_revision = "p103a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── Step 1: Create taxonomy_regulatory_relevance table ───────────────────
    op.create_table(
        "taxonomy_regulatory_relevance",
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

    # ── Step 2: Seed 6 initial regulatory relevance codes ────────────────────
    op.execute(
        sa.text("""
            INSERT INTO taxonomy_regulatory_relevance
                (id, code, label, description, display_order, is_active, created_at, updated_at)
            VALUES
              (gen_random_uuid(), 'NONE',            'None',
               'No specific regulatory obligation. Used for internal analytics, research, or trading decision support only.',
               1, true, NOW(), NOW()),
              (gen_random_uuid(), 'EMIR',            'EMIR',
               'European Market Infrastructure Regulation. Derivatives trade reporting and clearing obligations.',
               2, true, NOW(), NOW()),
              (gen_random_uuid(), 'MIFID_II',        'MiFID II',
               'Markets in Financial Instruments Directive II. Transaction reporting, best execution, and research unbundling.',
               3, true, NOW(), NOW()),
              (gen_random_uuid(), 'REMIT',           'REMIT',
               'Regulation on Wholesale Energy Market Integrity and Transparency. Energy market trade reporting.',
               4, true, NOW(), NOW()),
              (gen_random_uuid(), 'IOSCO_PRA',       'IOSCO PRA',
               'IOSCO Principles for Oil Price Reporting Agencies. Required for IOSCO-compliant benchmark assessment use.',
               5, true, NOW(), NOW()),
              (gen_random_uuid(), 'MULTI_REGULATORY', 'Multi-Regulatory',
               'Subscription serves multiple regulatory frameworks simultaneously.',
               6, true, NOW(), NOW())
            ON CONFLICT (code) DO NOTHING
        """)
    )

    # ── Step 3: Add regulatory_relevance FK column to subscriptions ───────────
    # No new RLS policy needed — subscriptions already has RLS; this column
    # is covered by the existing tenant_isolation_policy on that table.
    op.add_column(
        "subscriptions",
        sa.Column("regulatory_relevance", sa.String(100), nullable=True),
    )
    op.create_foreign_key(
        "fk_subscriptions_regulatory_relevance",
        "subscriptions",
        "taxonomy_regulatory_relevance",
        ["regulatory_relevance"],
        ["code"],
        ondelete="RESTRICT",
    )


def downgrade() -> None:
    # Remove FK and column from subscriptions
    op.drop_constraint(
        "fk_subscriptions_regulatory_relevance", "subscriptions", type_="foreignkey"
    )
    op.drop_column("subscriptions", "regulatory_relevance")

    # Drop the taxonomy table
    op.drop_table("taxonomy_regulatory_relevance")
