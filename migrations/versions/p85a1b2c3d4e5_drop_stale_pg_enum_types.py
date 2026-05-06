"""Drop stale PG ENUM types left over from PG ENUM → taxonomy FK migrations.

Four enum types were orphaned when their columns were migrated to VARCHAR FKs:
  - dependencytype  → subscription_dependencies.dependency_type now VARCHAR FK
  - criticality     → subscription_dependencies.criticality now VARCHAR FK
  - productcategory → vendor_products.product_category now VARCHAR FK
  - usagecontext    → product_embeddedness_profiles.usage_context was already VARCHAR;
                       table itself dropped in p84

Zero live columns use any of these types (confirmed via pg_attribute query).
DROP TYPE is transactional — no COMMIT required.

Revision ID: p85a1b2c3d4e5
Revises: p84a1b2c3d4e5
"""

import sqlalchemy as sa
from alembic import op

revision = "p85a1b2c3d4e5"
down_revision = "p84a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(sa.text("DROP TYPE IF EXISTS dependencytype"))
    op.execute(sa.text("DROP TYPE IF EXISTS criticality"))
    op.execute(sa.text("DROP TYPE IF EXISTS productcategory"))
    op.execute(sa.text("DROP TYPE IF EXISTS usagecontext"))


def downgrade() -> None:
    op.execute(sa.text("COMMIT"))
    op.execute(sa.text("""
        DO $$ BEGIN
            CREATE TYPE dependencytype AS ENUM (
                'PRICING_BENCHMARK', 'REGULATORY_REQUIREMENT', 'TRADING_WORKFLOW',
                'RISK_MODEL_INPUT', 'REPORTING_REQUIREMENT', 'CLIENT_DELIVERABLE',
                'VALUATION_SOURCE', 'AUDIT_REQUIREMENT'
            );
        EXCEPTION WHEN duplicate_object THEN NULL;
        END $$
    """))
    op.execute(sa.text("""
        DO $$ BEGIN
            CREATE TYPE criticality AS ENUM (
                'MISSION_CRITICAL', 'IMPORTANT', 'NICE_TO_HAVE'
            );
        EXCEPTION WHEN duplicate_object THEN NULL;
        END $$
    """))
    op.execute(sa.text("""
        DO $$ BEGIN
            CREATE TYPE productcategory AS ENUM (
                'PRICE_ASSESSMENT', 'MARKET_NEWS', 'ANALYTICS_PLATFORM',
                'DATA_FEED_API', 'RESEARCH_REPORTS', 'INDEX_BENCHMARK',
                'FORECASTING', 'CARGO_TRACKING', 'TERMINAL_PLATFORM'
            );
        EXCEPTION WHEN duplicate_object THEN NULL;
        END $$
    """))
    op.execute(sa.text("""
        DO $$ BEGIN
            CREATE TYPE usagecontext AS ENUM (
                'EMBEDDED_IN_SYSTEM', 'CONTRACT_BENCHMARK_USE', 'RESEARCH_ONLY',
                'TRADING_MODEL_INPUT', 'STRATEGIC_PLANNING', 'SHORT_TERM_TRADING',
                'PRICING_VALUATION', 'OPERATIONAL_WORKFLOW'
            );
        EXCEPTION WHEN duplicate_object THEN NULL;
        END $$
    """))
