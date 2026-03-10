"""add_vendor_taxonomy_tables

Revision ID: 3c8f2d17a4d0
Revises: p28a1b2c3d4e5
Create Date: 2026-03-08 22:58:36.398269

Creates 9 platform-managed taxonomy tables (shared, no RLS) and seeds
initial values migrated from the former Python enums.

Also converts 3 taxonomy classification columns that were stored as
PostgreSQL native ENUM types to varchar — so taxonomy values can be
added via the /taxonomy/ API without migrations or redeployments:
  - vendors.vendor_type            ENUM vendortype    → varchar(50)
  - vendor_products.product_category ENUM productcategory → varchar(50)
  - vendor_switching_difficulty_conditions.usage_context ENUM usagecontext → varchar(100)

Note: p28a1b2c3d4e5 already wrote the Python model annotations as
Mapped[str]. This migration applies the matching DB column type changes.

Tables created (not tenant-scoped — no RLS):
  taxonomy_segments, taxonomy_subsegments, taxonomy_vendor_types,
  taxonomy_product_categories, taxonomy_delivery_methods,
  taxonomy_pricing_models, taxonomy_criticalities,
  taxonomy_embeddedness_indicators, taxonomy_usage_contexts
"""
from typing import Sequence, Union
import uuid

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic
revision: str = '3c8f2d17a4d0'
down_revision: Union[str, None] = 'p28a1b2c3d4e5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# ── Seed data — initial values migrated from the former Python enums ──────────

def _seed_rows() -> list[tuple[str, list[dict]]]:
    """Return (table_name, rows) pairs for seeding all 9 taxonomy tables."""

    def _r(code: str, label: str, order: int, description: str | None = None, **extra) -> dict:
        row = {
            "id": str(uuid.uuid4()),
            "code": code,
            "label": label,
            "description": description,
            "display_order": order,
            "is_active": True,
            "created_at": "2026-01-01 00:00:00+00",
            "updated_at": "2026-01-01 00:00:00+00",
        }
        row.update(extra)
        return row

    segments = [
        _r("BENCHMARK_PRICE_REPORTING", "Benchmark Price Reporting", 1),
        _r("FUNDAMENTAL_ENERGY", "Fundamental Energy", 2),
        _r("FINANCIAL_MULTI_ASSET", "Financial Multi Asset", 3),
        _r("FLOWS_PHYSICAL_INTELLIGENCE", "Flows Physical Intelligence", 4),
        _r("CHEMICALS_DOWNSTREAM", "Chemicals Downstream", 5),
        _r("SHIPPING_FREIGHT", "Shipping Freight", 6),
        _r("POWER_GAS", "Power Gas", 7),
        _r("ALTERNATIVE_SATELLITE", "Alternative Satellite", 8),
        _r("DERIVATIVES_RISK_ANALYTICS", "Derivatives Risk Analytics", 9),
        _r("NICHE_REGIONAL", "Niche Regional", 10),
    ]

    subsegments = [
        _r("OIL_BENCHMARKS", "Oil Benchmarks", 1, segment_code="BENCHMARK_PRICE_REPORTING"),
        _r("LNG_BENCHMARKS", "LNG Benchmarks", 2, segment_code="BENCHMARK_PRICE_REPORTING"),
        _r("PETROCHEM_BENCHMARKS", "Petrochem Benchmarks", 3, segment_code="BENCHMARK_PRICE_REPORTING"),
        _r("FUEL_BENCHMARKS", "Fuel Benchmarks", 4, segment_code="BENCHMARK_PRICE_REPORTING"),
        _r("METALS_BENCHMARKS", "Metals Benchmarks", 5, segment_code="BENCHMARK_PRICE_REPORTING"),
        _r("LNG_TRACKING", "LNG Tracking", 10, segment_code="FUNDAMENTAL_ENERGY"),
        _r("SUPPLY_DEMAND_MODELING", "Supply Demand Modeling", 11, segment_code="FUNDAMENTAL_ENERGY"),
        _r("UPSTREAM_ANALYTICS", "Upstream Analytics", 12, segment_code="FUNDAMENTAL_ENERGY"),
        _r("FORWARD_CURVES", "Forward Curves", 13, segment_code="FUNDAMENTAL_ENERGY"),
        _r("CROSS_ASSET_TERMINALS", "Cross Asset Terminals", 20, segment_code="FINANCIAL_MULTI_ASSET"),
        _r("DERIVATIVES_ANALYTICS", "Derivatives Analytics", 21, segment_code="FINANCIAL_MULTI_ASSET"),
        _r("EQUITY_FUNDAMENTALS", "Equity Fundamentals", 22, segment_code="FINANCIAL_MULTI_ASSET"),
        _r("FREIGHT_DERIVATIVES", "Freight Derivatives", 23, segment_code="FINANCIAL_MULTI_ASSET"),
        _r("VESSEL_CARGO_TRACKING", "Vessel Cargo Tracking", 30, segment_code="FLOWS_PHYSICAL_INTELLIGENCE"),
        _r("SATELLITE_ANALYTICS", "Satellite Analytics", 31, segment_code="FLOWS_PHYSICAL_INTELLIGENCE"),
        _r("REFINERY_INTELLIGENCE", "Refinery Intelligence", 32, segment_code="FLOWS_PHYSICAL_INTELLIGENCE"),
        _r("PETROCHEM_PRICING", "Petrochem Pricing", 40, segment_code="CHEMICALS_DOWNSTREAM"),
        _r("REFINING_MARGINS", "Refining Margins", 41, segment_code="CHEMICALS_DOWNSTREAM"),
        _r("LPG_NGL_MARKETS", "LPG NGL Markets", 42, segment_code="CHEMICALS_DOWNSTREAM"),
        _r("TANKER_MARKETS", "Tanker Markets", 50, segment_code="SHIPPING_FREIGHT"),
        _r("DRY_BULK_MARKETS", "Dry Bulk Markets", 51, segment_code="SHIPPING_FREIGHT"),
        _r("POWER_MARKETS", "Power Markets", 60, segment_code="POWER_GAS"),
        _r("GAS_MARKETS", "Gas Markets", 61, segment_code="POWER_GAS"),
        _r("REFINERY_MONITORING", "Refinery Monitoring", 62, segment_code="POWER_GAS"),
        _r("SATELLITE_OIL_STORAGE", "Satellite Oil Storage", 70, segment_code="ALTERNATIVE_SATELLITE"),
        _r("METHANE_DETECTION", "Methane Detection", 71, segment_code="ALTERNATIVE_SATELLITE"),
        _r("AIS_TRACKING", "AIS Tracking", 72, segment_code="ALTERNATIVE_SATELLITE"),
        _r("OPTIONS_PRICING", "Options Pricing", 80, segment_code="DERIVATIVES_RISK_ANALYTICS"),
        _r("STRUCTURED_PRODUCTS", "Structured Products", 81, segment_code="DERIVATIVES_RISK_ANALYTICS"),
        _r("MIDDLE_EAST_INTELLIGENCE", "Middle East Intelligence", 90, segment_code="NICHE_REGIONAL"),
        _r("LNG_NICHE", "LNG Niche", 91, segment_code="NICHE_REGIONAL"),
        _r("COMMODITY_WORKFLOW", "Commodity Workflow", 92, segment_code="NICHE_REGIONAL"),
        _r("METALS_COST_CURVES", "Metals Cost Curves", 100, segment_code=None),
        _r("CARBON_MARKETS", "Carbon Markets", 101, segment_code=None),
    ]

    vendor_types = [
        _r("PURE_PLAY_COMMODITY", "Pure Play Commodity", 1),
        _r("PURE_PLAY_FINANCIAL", "Pure Play Financial", 2),
        _r("MULTI_ASSET", "Multi Asset", 3),
        _r("NICHE_SPECIALIST", "Niche Specialist", 4),
        _r("EXCHANGE", "Exchange", 5),
        _r("ANALYTICS_PLATFORM", "Analytics Platform", 6),
    ]

    product_categories = [
        _r("PRICE_ASSESSMENT", "Price Assessment", 1),
        _r("MARKET_NEWS", "Market News", 2),
        _r("ANALYTICS_PLATFORM", "Analytics Platform", 3),
        _r("DATA_FEED_API", "Data Feed API", 4),
        _r("RESEARCH_REPORTS", "Research Reports", 5),
        _r("INDEX_BENCHMARK", "Index Benchmark", 6),
        _r("FORECASTING", "Forecasting", 7),
        _r("CARGO_TRACKING", "Cargo Tracking", 8),
        _r("TERMINAL_PLATFORM", "Terminal Platform", 9),
    ]

    delivery_methods = [
        _r("TERMINAL", "Terminal", 1),
        _r("WEB_PLATFORM", "Web Platform", 2),
        _r("API", "API", 3),
        _r("EXCEL_ADDIN", "Excel Add-In", 4),
        _r("EMAIL_REPORT", "Email Report", 5),
        _r("MOBILE_APP", "Mobile App", 6),
        _r("FTP", "FTP", 7),
        _r("FILE_FEED", "File Feed", 8),
        _r("PDF_REPORT", "PDF Report", 9),
        _r("SAAS_WORKFLOW_TOOL", "SaaS Workflow Tool", 10),
    ]

    pricing_models = [
        _r("PER_SEAT", "Per Seat", 1),
        _r("ENTERPRISE_LICENSE", "Enterprise License", 2),
        _r("PER_DATASET", "Per Dataset", 3),
        _r("PER_API_CALL", "Per API Call", 4),
        _r("TIERED", "Tiered", 5),
        _r("BUNDLED", "Bundled", 6),
        _r("MODULE_BASED", "Module Based", 7),
        _r("BENCHMARK_LICENSING", "Benchmark Licensing", 8),
        _r("DATA_FEED_LICENSING", "Data Feed Licensing", 9),
        _r("REGIONAL_BASED", "Regional Based", 10),
    ]

    criticalities = [
        _r("CONTRACT_BENCHMARK", "Contract Benchmark", 1),
        _r("OPERATIONAL_SIGNAL", "Operational Signal", 2),
        _r("RESEARCH_ONLY", "Research Only", 3),
        _r("STRATEGIC_PLANNING", "Strategic Planning", 4),
        _r("COMPLIANCE_REQUIRED", "Compliance Required", 5),
        _r("NICE_TO_HAVE", "Nice To Have", 6),
    ]

    embeddedness_indicators = [
        _r("API_INTEGRATED", "API Integrated", 1),
        _r("USED_IN_TRADING_MODEL", "Used In Trading Model", 2),
        _r("USED_IN_ERP", "Used In ERP", 3),
        _r("USED_IN_BOARD_REPORTING", "Used In Board Reporting", 4),
        _r("USED_IN_RISK_REPORTING", "Used In Risk Reporting", 5),
        _r("STANDALONE", "Standalone", 6),
    ]

    usage_contexts = [
        _r("EMBEDDED_IN_SYSTEM", "Embedded In System", 1,
           description="Wired into trading systems or ERP"),
        _r("CONTRACT_BENCHMARK_USE", "Contract Benchmark Use", 2,
           description="Used for physical contract price indexation"),
        _r("RESEARCH_ONLY", "Research Only", 3,
           description="Analyst / research consumption only"),
        _r("TRADING_MODEL_INPUT", "Trading Model Input", 4,
           description="Feeds into trading or pricing models"),
        _r("STRATEGIC_PLANNING", "Strategic Planning", 5,
           description="Long-term strategy and board-level use"),
        _r("SHORT_TERM_TRADING", "Short Term Trading", 6,
           description="Tactical / intraday trading desk use"),
        _r("PRICING_VALUATION", "Pricing Valuation", 7,
           description="Internal valuation models"),
        _r("OPERATIONAL_WORKFLOW", "Operational Workflow", 8,
           description="Daily operational processes"),
    ]

    return [
        ("taxonomy_segments", segments),
        ("taxonomy_subsegments", subsegments),
        ("taxonomy_vendor_types", vendor_types),
        ("taxonomy_product_categories", product_categories),
        ("taxonomy_delivery_methods", delivery_methods),
        ("taxonomy_pricing_models", pricing_models),
        ("taxonomy_criticalities", criticalities),
        ("taxonomy_embeddedness_indicators", embeddedness_indicators),
        ("taxonomy_usage_contexts", usage_contexts),
    ]


def _insert_seeds() -> None:
    """Insert seed rows into all taxonomy tables. Idempotent via ON CONFLICT DO NOTHING."""
    for table_name, rows in _seed_rows():
        for row in rows:
            cols = list(row.keys())
            vals: list[str] = []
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
            col_clause = ", ".join(cols)
            val_clause = ", ".join(vals)
            op.execute(sa.text(
                f"INSERT INTO {table_name} ({col_clause}) VALUES ({val_clause}) "
                f"ON CONFLICT (code) DO NOTHING"
            ))


# ── Migration ─────────────────────────────────────────────────────────────────

def upgrade() -> None:
    # ── Create 9 taxonomy tables ──────────────────────────────────────────────
    # Not tenant-scoped — no RLS applied (shared platform vocabulary).
    op.create_table('taxonomy_criticalities',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('code', sa.String(length=100), nullable=False),
        sa.Column('label', sa.String(length=255), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('display_order', sa.Integer(), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('code'),
    )
    op.create_table('taxonomy_delivery_methods',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('code', sa.String(length=100), nullable=False),
        sa.Column('label', sa.String(length=255), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('display_order', sa.Integer(), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('code'),
    )
    op.create_table('taxonomy_embeddedness_indicators',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('code', sa.String(length=100), nullable=False),
        sa.Column('label', sa.String(length=255), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('display_order', sa.Integer(), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('code'),
    )
    op.create_table('taxonomy_pricing_models',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('code', sa.String(length=100), nullable=False),
        sa.Column('label', sa.String(length=255), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('display_order', sa.Integer(), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('code'),
    )
    op.create_table('taxonomy_product_categories',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('code', sa.String(length=100), nullable=False),
        sa.Column('label', sa.String(length=255), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('display_order', sa.Integer(), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('code'),
    )
    op.create_table('taxonomy_segments',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('code', sa.String(length=100), nullable=False),
        sa.Column('label', sa.String(length=255), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('display_order', sa.Integer(), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('code'),
    )
    op.create_table('taxonomy_subsegments',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('code', sa.String(length=100), nullable=False),
        sa.Column('label', sa.String(length=255), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('display_order', sa.Integer(), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False),
        sa.Column('segment_code', sa.String(length=100), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('code'),
    )
    op.create_table('taxonomy_usage_contexts',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('code', sa.String(length=100), nullable=False),
        sa.Column('label', sa.String(length=255), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('display_order', sa.Integer(), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('code'),
    )
    op.create_table('taxonomy_vendor_types',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('code', sa.String(length=100), nullable=False),
        sa.Column('label', sa.String(length=255), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('display_order', sa.Integer(), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('code'),
    )

    # ── Convert 3 taxonomy columns from PostgreSQL ENUM to varchar ────────────
    # The unique index on vendor_switching_difficulty_conditions must be
    # dropped before the type change and recreated after.
    op.drop_index(
        op.f('uq_vendor_switching_conditions_active'),
        table_name='vendor_switching_difficulty_conditions',
        postgresql_where='(deleted_at IS NULL)',
    )
    op.alter_column(
        'vendor_products', 'product_category',
        existing_type=postgresql.ENUM(
            'PRICE_ASSESSMENT', 'MARKET_NEWS', 'ANALYTICS_PLATFORM', 'DATA_FEED_API',
            'RESEARCH_REPORTS', 'INDEX_BENCHMARK', 'FORECASTING', 'CARGO_TRACKING',
            'TERMINAL_PLATFORM', name='productcategory',
        ),
        type_=sa.String(length=50),
        postgresql_using='product_category::varchar',
        existing_nullable=False,
    )
    op.alter_column(
        'vendor_switching_difficulty_conditions', 'usage_context',
        existing_type=postgresql.ENUM(
            'EMBEDDED_IN_SYSTEM', 'CONTRACT_BENCHMARK_USE', 'RESEARCH_ONLY',
            'TRADING_MODEL_INPUT', 'STRATEGIC_PLANNING', 'SHORT_TERM_TRADING',
            'PRICING_VALUATION', 'OPERATIONAL_WORKFLOW', name='usagecontext',
        ),
        type_=sa.String(length=100),
        postgresql_using='usage_context::varchar',
        existing_nullable=False,
    )
    op.alter_column(
        'vendors', 'vendor_type',
        existing_type=postgresql.ENUM(
            'PURE_PLAY_COMMODITY', 'PURE_PLAY_FINANCIAL', 'MULTI_ASSET',
            'NICHE_SPECIALIST', 'EXCHANGE', 'ANALYTICS_PLATFORM', name='vendortype',
        ),
        type_=sa.String(length=50),
        postgresql_using='vendor_type::varchar',
        existing_nullable=False,
    )
    # Recreate unique index after usage_context type change
    op.create_index(
        op.f('uq_vendor_switching_conditions_active'),
        'vendor_switching_difficulty_conditions',
        ['vendor_id', 'usage_context'],
        unique=True,
        postgresql_where='(deleted_at IS NULL)',
    )

    # ── Seed initial taxonomy values ──────────────────────────────────────────
    _insert_seeds()


def downgrade() -> None:
    # Drop seed data and taxonomy tables.
    # Note: reverting the ENUM type changes is not implemented because
    # PostgreSQL cannot re-create an enum from a varchar column without
    # complex DDL. To roll back, restore from a DB backup taken before upgrade.
    op.drop_index(
        op.f('uq_vendor_switching_conditions_active'),
        table_name='vendor_switching_difficulty_conditions',
        postgresql_where='(deleted_at IS NULL)',
    )
    op.alter_column(
        'vendors', 'vendor_type',
        existing_type=sa.String(length=50),
        type_=postgresql.ENUM(
            'PURE_PLAY_COMMODITY', 'PURE_PLAY_FINANCIAL', 'MULTI_ASSET',
            'NICHE_SPECIALIST', 'EXCHANGE', 'ANALYTICS_PLATFORM', name='vendortype',
        ),
        postgresql_using='vendor_type::vendortype',
        existing_nullable=False,
    )
    op.alter_column(
        'vendor_switching_difficulty_conditions', 'usage_context',
        existing_type=sa.String(length=100),
        type_=postgresql.ENUM(
            'EMBEDDED_IN_SYSTEM', 'CONTRACT_BENCHMARK_USE', 'RESEARCH_ONLY',
            'TRADING_MODEL_INPUT', 'STRATEGIC_PLANNING', 'SHORT_TERM_TRADING',
            'PRICING_VALUATION', 'OPERATIONAL_WORKFLOW', name='usagecontext',
        ),
        postgresql_using='usage_context::usagecontext',
        existing_nullable=False,
    )
    op.alter_column(
        'vendor_products', 'product_category',
        existing_type=sa.String(length=50),
        type_=postgresql.ENUM(
            'PRICE_ASSESSMENT', 'MARKET_NEWS', 'ANALYTICS_PLATFORM', 'DATA_FEED_API',
            'RESEARCH_REPORTS', 'INDEX_BENCHMARK', 'FORECASTING', 'CARGO_TRACKING',
            'TERMINAL_PLATFORM', name='productcategory',
        ),
        postgresql_using='product_category::productcategory',
        existing_nullable=False,
    )
    op.create_index(
        op.f('uq_vendor_switching_conditions_active'),
        'vendor_switching_difficulty_conditions',
        ['vendor_id', 'usage_context'],
        unique=True,
        postgresql_where='(deleted_at IS NULL)',
    )
    op.drop_table('taxonomy_vendor_types')
    op.drop_table('taxonomy_usage_contexts')
    op.drop_table('taxonomy_subsegments')
    op.drop_table('taxonomy_segments')
    op.drop_table('taxonomy_product_categories')
    op.drop_table('taxonomy_pricing_models')
    op.drop_table('taxonomy_embeddedness_indicators')
    op.drop_table('taxonomy_delivery_methods')
    op.drop_table('taxonomy_criticalities')
