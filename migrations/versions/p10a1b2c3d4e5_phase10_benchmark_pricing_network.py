"""Phase 10: Benchmark Pricing Network (Moat 1)

Changes:
  - Creates benchmark_contributions table (anonymised per-tenant pricing data)
  - Creates benchmark_aggregates table (cross-tenant statistical aggregates)
  - Creates tenant_benchmark_profiles table (per-tenant opt-in configuration)
  - Adds CompanySizeBand enum type

Revision ID: p10a1b2c3d4e5
Revises: p9a1b2c3d4e5
Create Date: 2026-02-20
"""

from typing import Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = 'p10a1b2c3d4e5'
down_revision: Union[str, tuple, None] = 'p9a1b2c3d4e5'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── Create companysizeband enum ──────────────────────────────────────────
    company_size_band_enum = postgresql.ENUM(
        'SME', 'MID', 'LARGE', 'ENTERPRISE',
        name='companysizeband',
        create_type=False,
    )
    company_size_band_enum.create(op.get_bind(), checkfirst=True)

    # ── Create benchmark_contributions table ─────────────────────────────────
    op.create_table(
        'benchmark_contributions',
        sa.Column('contribution_id', sa.Uuid(), nullable=False),
        sa.Column('tenant_id', sa.Uuid(), nullable=False),
        sa.Column('product_id', sa.Uuid(), nullable=False),
        sa.Column('annual_cost_normalised', sa.Numeric(precision=15, scale=2), nullable=False),
        sa.Column('per_seat_cost', sa.Numeric(precision=15, scale=2), nullable=True),
        sa.Column('seat_count', sa.Integer(), nullable=True),
        sa.Column('industry_sector', sa.String(length=100), nullable=True),
        sa.Column('company_size_band', postgresql.ENUM(
            'SME', 'MID', 'LARGE', 'ENTERPRISE',
            name='companysizeband',
            create_type=False,
        ), nullable=True),
        sa.Column('region', sa.String(length=100), nullable=True),
        sa.Column('per_commodity_cost', sa.Numeric(precision=15, scale=2), nullable=True),
        sa.Column('per_geography_cost', sa.Numeric(precision=15, scale=2), nullable=True),
        sa.Column('contributed_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.text('true')),
        sa.Column('contract_duration_months', sa.Integer(), nullable=True),
        sa.Column('has_multi_year_discount', sa.Boolean(), nullable=True),
        sa.Column('is_opted_in', sa.Boolean(), nullable=False, server_default=sa.text('true')),
        sa.Column('escalation_rate', sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column('discount_from_list', sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['product_id'], ['vendor_products.product_id'], ),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.tenant_id'], ),
        sa.PrimaryKeyConstraint('contribution_id'),
        sa.UniqueConstraint('tenant_id', 'product_id', name='uq_benchmark_contribution_tenant_product'),
    )
    op.create_index(
        op.f('ix_benchmark_contributions_tenant_id'),
        'benchmark_contributions', ['tenant_id'], unique=False,
    )
    op.create_index(
        op.f('ix_benchmark_contributions_product_id'),
        'benchmark_contributions', ['product_id'], unique=False,
    )

    # ── Create benchmark_aggregates table ────────────────────────────────────
    op.create_table(
        'benchmark_aggregates',
        sa.Column('aggregate_id', sa.Uuid(), nullable=False),
        sa.Column('product_id', sa.Uuid(), nullable=False),
        sa.Column('time_period', sa.String(length=10), nullable=False),
        sa.Column('contributor_count', sa.Integer(), nullable=False),
        sa.Column('median_per_seat_cost', sa.Numeric(precision=15, scale=2), nullable=True),
        sa.Column('p25_per_seat_cost', sa.Numeric(precision=15, scale=2), nullable=True),
        sa.Column('p75_per_seat_cost', sa.Numeric(precision=15, scale=2), nullable=True),
        sa.Column('median_annual_cost', sa.Numeric(precision=15, scale=2), nullable=True),
        sa.Column('avg_discount_from_list', sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column('avg_escalation_rate', sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column('median_per_commodity_cost', sa.Numeric(precision=15, scale=2), nullable=True),
        sa.Column('median_per_geography_cost', sa.Numeric(precision=15, scale=2), nullable=True),
        sa.Column('common_contract_terms', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('computed_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['product_id'], ['vendor_products.product_id'], ),
        sa.PrimaryKeyConstraint('aggregate_id'),
        sa.UniqueConstraint('product_id', 'time_period', name='uq_benchmark_aggregate_product_period'),
    )
    op.create_index(
        op.f('ix_benchmark_aggregates_product_id'),
        'benchmark_aggregates', ['product_id'], unique=False,
    )

    # ── Create tenant_benchmark_profiles table ───────────────────────────────
    op.create_table(
        'tenant_benchmark_profiles',
        sa.Column('profile_id', sa.Uuid(), nullable=False),
        sa.Column('tenant_id', sa.Uuid(), nullable=False),
        sa.Column('is_contributor', sa.Boolean(), nullable=False, server_default=sa.text('false')),
        sa.Column('industry_sector', sa.String(length=100), nullable=True),
        sa.Column('company_size_band', postgresql.ENUM(
            'SME', 'MID', 'LARGE', 'ENTERPRISE',
            name='companysizeband',
            create_type=False,
        ), nullable=True),
        sa.Column('primary_region', sa.String(length=100), nullable=True),
        sa.Column('contributed_subscriptions', postgresql.ARRAY(sa.Uuid()), nullable=True),
        sa.Column('last_contribution_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('contribution_consent_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.tenant_id'], ),
        sa.PrimaryKeyConstraint('profile_id'),
        sa.UniqueConstraint('tenant_id', name='uq_tenant_benchmark_profile'),
    )
    op.create_index(
        op.f('ix_tenant_benchmark_profiles_tenant_id'),
        'tenant_benchmark_profiles', ['tenant_id'], unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f('ix_tenant_benchmark_profiles_tenant_id'),
        table_name='tenant_benchmark_profiles',
    )
    op.drop_table('tenant_benchmark_profiles')

    op.drop_index(
        op.f('ix_benchmark_aggregates_product_id'),
        table_name='benchmark_aggregates',
    )
    op.drop_table('benchmark_aggregates')

    op.drop_index(
        op.f('ix_benchmark_contributions_product_id'),
        table_name='benchmark_contributions',
    )
    op.drop_index(
        op.f('ix_benchmark_contributions_tenant_id'),
        table_name='benchmark_contributions',
    )
    op.drop_table('benchmark_contributions')

    # Drop enum
    postgresql.ENUM(name='companysizeband').drop(op.get_bind(), checkfirst=True)
