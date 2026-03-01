"""
Comprehensive Seed Data Script for Market Intelligence Platform
Populates database with realistic commodity and financial market intelligence data

Usage:
    uv run python -m app.seeds.comprehensive_market_data
"""
import asyncio
import uuid
from datetime import datetime, date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import settings
from app.core.database import Base
from app.core.logging_config import get_logger, setup_logging
from app.core.security import hash_password

logger = get_logger(__name__)

# Import models from their respective domains
from app.domains.tenants.models import (
    Tenant, BusinessUnit, UserAccount, Role, TenantConfiguration
)
from app.domains.vendors.models import (
    Vendor, VendorProduct, TenantVendorNote,
    ProductCommodityCoverage, ProductGeographyCoverage, ProductDatatypeCoverage
)
from app.domains.contracts.models import Contract, Subscription, SubscriptionCostHistory
from app.domains.usage.models import UsageRecord
from app.domains.overlaps.models import OverlapAnalysis
from app.domains.scenarios.models import OptimisationScenario, ScenarioAction
from app.domains.renewals.models import RenewalMilestone  # Required for SQLAlchemy relationship resolution
from app.shared.reference_data import (
    Commodity, CommodityCategory, Geography, GeographyRegion, DataType
)
from app.shared.enums import (
    SubscriptionTier, OnboardingStatus, BusinessUnitType,
    VendorType, ProductCategory, UpdateFrequency, PricingModel,
    ContractStatus, SubscriptionStatus, PaymentFrequency,
    UsageType, DataSource, ConfidenceLevel,
    CostAllocationMethod, CostChangeReason
)


class ComprehensiveDataSeeder:
    """Seeds realistic commodity trading and financial market intelligence data"""

    def __init__(self):
        self.engine = create_async_engine(settings.async_database_url)
        self.async_session = async_sessionmaker(self.engine, expire_on_commit=False)
        self.tenant_id = None
        self.mappings = {
            "roles": {},
            "vendors": {},
            "products": {},
            "commodities": {},
            "geographies": {},
            "datatypes": {},
            "business_units": {},
            "users": {},
            "contracts": {},
            "subscriptions": {}
        }

    async def seed_major_vendors(self, session: AsyncSession):
        """Seed major market intelligence vendors"""
        logger.info("Seeding major market intelligence vendors...")

        vendors_data = [
            {
                "name": "S&P Global Commodity Insights",
                "aliases": ["Platts", "S&P Global Platts"],
                "type": VendorType.PURE_PLAY_COMMODITY,
                "country": "US",
                "website": "https://www.spglobal.com/commodityinsights",
                "founded": 1909,
                "parent": "S&P Global Inc.",
                "description": "Leading provider of energy and commodities information",
                "positioning": "Market leader in oil, gas, petrochemicals, metals, and agriculture price assessments",
                "strengths": "Comprehensive global coverage, benchmark prices, deep market intelligence",
                "limitations": "Premium pricing, complex licensing terms"
            },
            {
                "name": "Argus Media",
                "aliases": ["Argus"],
                "type": VendorType.PURE_PLAY_COMMODITY,
                "country": "GB",
                "website": "https://www.argusmedia.com",
                "founded": 1970,
                "parent": None,
                "description": "Independent provider of energy and commodity price information",
                "positioning": "Strong in European energy markets, fertilizers, and metals",
                "strengths": "Independent price assessments, strong regional coverage",
                "limitations": "Less comprehensive than S&P in some commodities"
            },
            {
                "name": "ICIS",
                "aliases": ["ICIS Pricing"],
                "type": VendorType.PURE_PLAY_COMMODITY,
                "country": "GB",
                "website": "https://www.icis.com",
                "founded": 2001,
                "parent": "RELX Group",
                "description": "Petrochemical, energy, and fertilizer market intelligence",
                "positioning": "Dominant in petrochemicals, strong in fertilizers",
                "strengths": "Deep petrochemical coverage, supply/demand analytics",
                "limitations": "Limited coverage outside core markets"
            },
            {
                "name": "Fastmarkets",
                "aliases": ["Metal Bulletin", "Fastmarkets MB"],
                "type": VendorType.PURE_PLAY_COMMODITY,
                "country": "GB",
                "website": "https://www.fastmarkets.com",
                "founded": 1882,
                "parent": "Euromoney Institutional Investor",
                "description": "Metals, mining, and forest products price reporting",
                "positioning": "Leader in metals and mining intelligence",
                "strengths": "Comprehensive metals coverage, pricing benchmarks",
                "limitations": "Narrow focus outside metals"
            },
            {
                "name": "Wood Mackenzie",
                "aliases": ["WoodMac"],
                "type": VendorType.MULTI_ASSET,
                "country": "GB",
                "website": "https://www.woodmac.com",
                "founded": 1923,
                "parent": "Verisk Analytics",
                "description": "Energy, chemicals, and metals research and consultancy",
                "positioning": "Premium research and forecasting across energy value chain",
                "strengths": "Long-term forecasts, asset-level analysis, strategic research",
                "limitations": "High cost, not a primary price source"
            },
            {
                "name": "Bloomberg",
                "aliases": ["Bloomberg L.P.", "Bloomberg Terminal"],
                "type": VendorType.MULTI_ASSET,
                "country": "US",
                "website": "https://www.bloomberg.com",
                "founded": 1981,
                "parent": None,
                "description": "Cross-asset financial data, news, and analytics platform",
                "positioning": "Industry standard terminal, comprehensive cross-asset coverage",
                "strengths": "Real-time data, news, analytics, massive dataset",
                "limitations": "Expensive, commodity coverage not as deep as specialists"
            },
            {
                "name": "Refinitiv",
                "aliases": ["Reuters", "LSEG Data & Analytics"],
                "type": VendorType.MULTI_ASSET,
                "country": "GB",
                "website": "https://www.lseg.com",
                "founded": 1851,
                "parent": "London Stock Exchange Group",
                "description": "Financial markets data and infrastructure",
                "positioning": "Major cross-asset data provider, Workspace platform",
                "strengths": "Broad financial data, news, regulatory content",
                "limitations": "Commodity depth less than pure-play providers"
            },
            {
                "name": "Kpler",
                "aliases": [],
                "type": VendorType.NICHE_SPECIALIST,
                "country": "FR",
                "website": "https://www.kpler.com",
                "founded": 2014,
                "parent": None,
                "description": "Commodity flow and cargo tracking intelligence",
                "positioning": "Leader in vessel tracking and trade flow analytics",
                "strengths": "Real-time cargo tracking, trade flow insights",
                "limitations": "Narrow scope - tracking only, not pricing"
            },
            {
                "name": "CRU Group",
                "aliases": ["CRU"],
                "type": VendorType.PURE_PLAY_COMMODITY,
                "country": "GB",
                "website": "https://www.crugroup.com",
                "founded": 1969,
                "parent": None,
                "description": "Metals, mining, and fertilizers analysis",
                "positioning": "Respected metals and fertilizer research house",
                "strengths": "In-depth cost analysis, supply chain intelligence",
                "limitations": "Limited real-time pricing, research-focused"
            },
            {
                "name": "Vortexa",
                "aliases": [],
                "type": VendorType.NICHE_SPECIALIST,
                "country": "GB",
                "website": "https://www.vortexa.com",
                "founded": 2016,
                "parent": None,
                "description": "Oil and LNG cargo tracking and analytics",
                "positioning": "AI-powered energy cargo intelligence",
                "strengths": "Advanced analytics, oil/LNG focus",
                "limitations": "Narrow commodity scope"
            },
        ]

        for vdata in vendors_data:
            vendor = Vendor(
                vendor_id=uuid.uuid4(),
                vendor_name=vdata["name"],
                vendor_aliases=vdata["aliases"],
                vendor_type=vdata["type"],
                headquarters_country=vdata["country"],
                website_url=vdata["website"],
                year_founded=vdata["founded"],
                parent_company=vdata.get("parent"),
                vendor_description=vdata["description"],
                market_positioning=vdata["positioning"],
                key_strengths=vdata["strengths"],
                key_limitations=vdata["limitations"],
                is_active=True
            )
            session.add(vendor)
            await session.flush()
            self.mappings["vendors"][vdata["name"]] = vendor.vendor_id

        logger.info("Created %d vendors", len(vendors_data))

    async def seed_vendor_products(self, session: AsyncSession):
        """Seed vendor products with coverage mappings"""
        logger.info("Seeding vendor products with coverage...")

        # Get reference data
        commodities_result = await session.execute(select(Commodity))
        commodities = {c.commodity_code: c.commodity_id for c in commodities_result.scalars().all()}

        geographies_result = await session.execute(select(Geography))
        geographies = {g.geography_code: g.geography_id for g in geographies_result.scalars().all()}

        datatypes_result = await session.execute(select(DataType))
        datatypes = {dt.type_code: dt.data_type_id for dt in datatypes_result.scalars().all()}

        # Product definitions with realistic coverage
        products_data = [
            # S&P Global Products
            {
                "vendor": "S&P Global Commodity Insights",
                "name": "Platts Oil Benchmarks",
                "code": "PLTS-OIL-BENCH",
                "category": ProductCategory.PRICE_ASSESSMENT,
                "description": "Global crude oil and refined products price assessments including Dated Brent, WTI, and regional benchmarks",
                "delivery": ["WEB_PLATFORM", "API", "EMAIL_REPORT"],
                "frequency": UpdateFrequency.DAILY,
                "target_users": "Traders, Risk Managers, Procurement Teams",
                "pricing": PricingModel.PER_DATASET,
                "price_range": "$25,000-$75,000 per dataset/year",
                "commodities": ["BRENT", "WTI", "GASOLINE", "DIESEL_GASOIL"],
                "geographies": ["GLOBAL", "UK", "US_GULF_COAST", "SINGAPORE"],
                "datatypes": ["PRICE_ASSESS", "PRICE_INDEX", "FUNDAMENTALS"]
            },
            {
                "vendor": "S&P Global Commodity Insights",
                "name": "Platts Metals",
                "code": "PLTS-METALS",
                "category": ProductCategory.PRICE_ASSESSMENT,
                "description": "Steel, ferrous, and non-ferrous metals price assessments",
                "delivery": ["WEB_PLATFORM", "API"],
                "frequency": UpdateFrequency.DAILY,
                "target_users": "Metals Traders, Steel Procurement",
                "pricing": PricingModel.PER_DATASET,
                "price_range": "$20,000-$60,000 per dataset/year",
                "commodities": ["COPPER", "ALUMINIUM", "HRC", "IRON_ORE"],
                "geographies": ["CHINA", "GERMANY", "US_MIDWEST"],
                "datatypes": ["PRICE_ASSESS", "FUNDAMENTALS"]
            },
            {
                "vendor": "S&P Global Commodity Insights",
                "name": "S&P Global Market Intelligence Platform",
                "code": "SPGI-PLATFORM",
                "category": ProductCategory.ANALYTICS_PLATFORM,
                "description": "Integrated commodity market intelligence and analytics platform",
                "delivery": ["WEB_PLATFORM", "API", "EXCEL_ADDIN"],
                "frequency": UpdateFrequency.REAL_TIME,
                "target_users": "Analysts, Traders, Risk Managers",
                "pricing": PricingModel.PER_SEAT,
                "price_range": "$35,000-$50,000 per seat/year",
                "commodities": ["BRENT", "HENRY_HUB", "COPPER", "GOLD"],
                "geographies": ["GLOBAL"],
                "datatypes": ["PRICE_ASSESS", "NEWS", "ANALYTICS", "FORECASTS", "REAL_TIME"]
            },
            # Bloomberg Products
            {
                "vendor": "Bloomberg",
                "name": "Bloomberg Terminal",
                "code": "BBGTERM",
                "category": ProductCategory.TERMINAL_PLATFORM,
                "description": "Integrated financial markets platform with comprehensive commodity coverage",
                "delivery": ["TERMINAL"],
                "frequency": UpdateFrequency.REAL_TIME,
                "target_users": "Traders, Portfolio Managers, Analysts",
                "pricing": PricingModel.PER_SEAT,
                "price_range": "$24,000-$27,000 per seat/year",
                "commodities": ["BRENT", "WTI", "HENRY_HUB", "COPPER", "GOLD", "WHEAT"],
                "geographies": ["GLOBAL"],
                "datatypes": ["PRICE_ASSESS", "REAL_TIME", "NEWS", "ANALYTICS", "HIST_DATA", "REF_DATA"]
            },
            {
                "vendor": "Bloomberg",
                "name": "Bloomberg Data License",
                "code": "BBG-DATA-LIC",
                "category": ProductCategory.DATA_FEED_API,
                "description": "Enterprise data feeds for commodities and financials",
                "delivery": ["API", "FTP"],
                "frequency": UpdateFrequency.REAL_TIME,
                "target_users": "IT, Quantitative Analysts, Risk Systems",
                "pricing": PricingModel.ENTERPRISE_LICENSE,
                "price_range": "$50,000-$200,000+/year",
                "commodities": ["BRENT", "TTF", "ALUMINIUM", "GOLD"],
                "geographies": ["GLOBAL"],
                "datatypes": ["REAL_TIME", "HIST_DATA", "REF_DATA"]
            },
            # Argus Products
            {
                "vendor": "Argus Media",
                "name": "Argus Crude",
                "code": "ARG-CRUDE",
                "category": ProductCategory.PRICE_ASSESSMENT,
                "description": "Independent crude oil price assessments and market reports",
                "delivery": ["WEB_PLATFORM", "EMAIL_REPORT", "API"],
                "frequency": UpdateFrequency.DAILY,
                "target_users": "Oil Traders, Procurement",
                "pricing": PricingModel.PER_DATASET,
                "price_range": "$18,000-$45,000 per dataset/year",
                "commodities": ["BRENT", "URALS", "WTI"],
                "geographies": ["UK", "UAE", "US_GULF_COAST"],
                "datatypes": ["PRICE_ASSESS", "NEWS", "FUNDAMENTALS"]
            },
            {
                "vendor": "Argus Media",
                "name": "Argus Fertilizer",
                "code": "ARG-FERT",
                "category": ProductCategory.PRICE_ASSESSMENT,
                "description": "Global fertilizer price assessments and analytics",
                "delivery": ["WEB_PLATFORM", "EMAIL_REPORT"],
                "frequency": UpdateFrequency.WEEKLY,
                "target_users": "Fertilizer Traders, Agricultural Buyers",
                "pricing": PricingModel.PER_DATASET,
                "price_range": "$15,000-$35,000 per dataset/year",
                "commodities": ["UREA", "DAP"],
                "geographies": ["GLOBAL", "INDIA", "BRAZIL"],
                "datatypes": ["PRICE_ASSESS", "FUNDAMENTALS"]
            },
            # ICIS Product
            {
                "vendor": "ICIS",
                "name": "ICIS Petrochemicals",
                "code": "ICIS-PETROCHEM",
                "category": ProductCategory.PRICE_ASSESSMENT,
                "description": "Comprehensive petrochemical price assessments and news",
                "delivery": ["WEB_PLATFORM", "EMAIL_REPORT", "API"],
                "frequency": UpdateFrequency.DAILY,
                "target_users": "Petrochemical Traders, Supply Chain",
                "pricing": PricingModel.PER_DATASET,
                "price_range": "$22,000-$55,000 per dataset/year",
                "commodities": ["ETHYLENE", "PROPYLENE", "POLYETHYLENE"],
                "geographies": ["CHINA", "NETHERLANDS", "US_GULF_COAST"],
                "datatypes": ["PRICE_ASSESS", "NEWS", "FUNDAMENTALS"]
            },
            # Fastmarkets Product
            {
                "vendor": "Fastmarkets",
                "name": "Fastmarkets Base Metals",
                "code": "FM-BASE-METALS",
                "category": ProductCategory.PRICE_ASSESSMENT,
                "description": "Non-ferrous metals price assessments and market analysis",
                "delivery": ["WEB_PLATFORM", "API"],
                "frequency": UpdateFrequency.DAILY,
                "target_users": "Metals Traders, Mining Companies",
                "pricing": PricingModel.PER_DATASET,
                "price_range": "$20,000-$50,000 per dataset/year",
                "commodities": ["COPPER", "ALUMINIUM", "ZINC", "NICKEL"],
                "geographies": ["GLOBAL", "CHINA", "UK"],
                "datatypes": ["PRICE_ASSESS", "FUNDAMENTALS"]
            },
            # Kpler Product
            {
                "vendor": "Kpler",
                "name": "Kpler Commodities",
                "code": "KPLER-COMM",
                "category": ProductCategory.CARGO_TRACKING,
                "description": "Real-time cargo tracking and trade flow analytics",
                "delivery": ["WEB_PLATFORM", "API"],
                "frequency": UpdateFrequency.REAL_TIME,
                "target_users": "Traders, Analysts, Supply Chain",
                "pricing": PricingModel.PER_SEAT,
                "price_range": "$30,000-$60,000 per seat/year",
                "commodities": ["BRENT", "WTI", "LNG_JKM"],
                "geographies": ["GLOBAL"],
                "datatypes": ["CARGO_TRACK", "FUNDAMENTALS", "ANALYTICS"]
            },
            # Wood Mackenzie Product
            {
                "vendor": "Wood Mackenzie",
                "name": "Wood Mackenzie Lens",
                "code": "WMAC-LENS",
                "category": ProductCategory.RESEARCH_REPORTS,
                "description": "Strategic research and long-term forecasts across energy",
                "delivery": ["WEB_PLATFORM"],
                "frequency": UpdateFrequency.QUARTERLY,
                "target_users": "Strategy, Corporate Planning, Analysts",
                "pricing": PricingModel.ENTERPRISE_LICENSE,
                "price_range": "$75,000-$250,000+/year",
                "commodities": ["BRENT", "HENRY_HUB", "NEWCASTLE", "COPPER"],
                "geographies": ["GLOBAL"],
                "datatypes": ["RESEARCH", "FORECASTS", "FUNDAMENTALS"]
            },
        ]

        for pdata in products_data:
            product = VendorProduct(
                product_id=uuid.uuid4(),
                vendor_id=self.mappings["vendors"][pdata["vendor"]],
                product_name=pdata["name"],
                product_code=pdata["code"],
                product_category=pdata["category"],
                product_description=pdata["description"],
                delivery_method=pdata["delivery"],
                update_frequency=pdata["frequency"],
                target_user_group=pdata["target_users"],
                pricing_model=pdata["pricing"],
                indicative_price_range=pdata["price_range"],
                is_active=True
            )
            session.add(product)
            await session.flush()
            self.mappings["products"][pdata["code"]] = product.product_id

            # Add commodity coverage
            for comm_code in pdata["commodities"]:
                if comm_code in commodities:
                    coverage = ProductCommodityCoverage(
                        id=uuid.uuid4(),
                        product_id=product.product_id,
                        commodity_id=commodities[comm_code],
                        coverage_depth="STANDARD"
                    )
                    session.add(coverage)

            # Add geography coverage
            for geo_code in pdata["geographies"]:
                if geo_code in geographies:
                    coverage = ProductGeographyCoverage(
                        id=uuid.uuid4(),
                        product_id=product.product_id,
                        geography_id=geographies[geo_code],
                        coverage_depth="STANDARD"
                    )
                    session.add(coverage)

            # Add datatype coverage
            for dt_code in pdata["datatypes"]:
                if dt_code in datatypes:
                    coverage = ProductDatatypeCoverage(
                        id=uuid.uuid4(),
                        product_id=product.product_id,
                        data_type_id=datatypes[dt_code]
                    )
                    session.add(coverage)

        logger.info("Created %d products with coverage mappings", len(products_data))

    async def seed_tenant_and_business_units(self, session: AsyncSession):
        """Create realistic tenant (commodity trading company) with business units"""
        logger.info("Seeding tenant and business units...")

        # Create tenant
        tenant = Tenant(
            tenant_id=uuid.uuid4(),
            tenant_name="Global Energy Trading Corporation",
            display_name="GETC",
            industry_sector="Oil & Gas Trading",
            reporting_currency="USD",
            timezone="UTC",
            subscription_tier=SubscriptionTier.PROFESSIONAL,
            max_users=50,
            max_tracked_subscriptions=100,
            onboarding_status=OnboardingStatus.ACTIVE,
            contract_start_date=date(2025, 1, 1),
            contract_end_date=date(2027, 12, 31),
            billing_email="finance@getc.example.com",
            data_retention_months=36
        )
        session.add(tenant)
        await session.flush()
        self.tenant_id = tenant.tenant_id

        # Create tenant configuration
        config = TenantConfiguration(
            tenant_id=self.tenant_id,
            renewal_window_days=[90, 60, 30],
            notice_deadline_alert_days=[60, 30, 14, 7],
            alert_channel="BOTH",
            alert_assignee_strategy="CONTRACT_OWNER",
            under_utilised_threshold_pct=50,
            dormant_threshold_months=6,
            usage_decline_alert_pct=25,
            overlap_commodity_weight=Decimal("0.45"),
            overlap_geography_weight=Decimal("0.30"),
            overlap_datatype_weight=Decimal("0.25"),
            overlap_critical_threshold=75,
            overlap_high_threshold=60,
            overlap_high_cost_threshold=Decimal("50000.00"),
            escalation_days=7,
            fx_rate_source="SYSTEM",
            cost_visibility_executive="SUMMARY_ONLY",
            data_ingestion_default_mode="INCREMENTAL_UPDATE"
        )
        session.add(config)

        # Create business units
        business_units_data = [
            ("Commodities Trading Division", "CT-DIV", BusinessUnitType.DIVISION, None),
            ("Energy Trading Desk", "ENERGY-DESK", BusinessUnitType.DESK, "Commodities Trading Division"),
            ("Metals Trading Desk", "METALS-DESK", BusinessUnitType.DESK, "Commodities Trading Division"),
            ("Procurement & Supply Chain", "PROC-DIV", BusinessUnitType.DIVISION, None),
            ("Energy Procurement", "ENERGY-PROC", BusinessUnitType.DEPARTMENT, "Procurement & Supply Chain"),
            ("Materials Procurement", "MAT-PROC", BusinessUnitType.DEPARTMENT, "Procurement & Supply Chain"),
            ("Risk Management", "RISK-DIV", BusinessUnitType.DIVISION, None),
            ("Market Intelligence", "MKT-INTEL", BusinessUnitType.DEPARTMENT, "Risk Management"),
        ]

        parent_mapping = {}
        for unit_name, unit_code, unit_type, parent_name in business_units_data:
            parent_id = parent_mapping.get(parent_name) if parent_name else None

            bu = BusinessUnit(
                business_unit_id=uuid.uuid4(),
                tenant_id=self.tenant_id,
                parent_unit_id=parent_id,
                unit_name=unit_name,
                unit_code=unit_code,
                unit_type=unit_type,
                is_active=True
            )
            session.add(bu)
            await session.flush()

            parent_mapping[unit_name] = bu.business_unit_id
            self.mappings["business_units"][unit_name] = bu.business_unit_id

        logger.info("Created tenant with %d business units", len(business_units_data))

    async def seed_users(self, session: AsyncSession):
        """Create users for the tenant"""
        logger.info("Seeding users...")

        # Get roles
        roles_result = await session.execute(select(Role))
        roles = {r.role_name: r.role_id for r in roles_result.scalars().all()}

        users_data = [
            ("admin@getc.example.com", "Sarah Chen", "Chief Procurement Officer", "TENANT_ADMIN"),
            ("john.smith@getc.example.com", "John Smith", "Procurement Manager - Energy", "PROCUREMENT_MANAGER"),
            ("maria.garcia@getc.example.com", "Maria Garcia", "Procurement Analyst", "PROCUREMENT_ANALYST"),
            ("david.kim@getc.example.com", "David Kim", "Finance Controller", "FINANCE_REVIEWER"),
            ("emily.johnson@getc.example.com", "Emily Johnson", "Chief Financial Officer", "EXECUTIVE_VIEWER"),
            ("robert.wilson@getc.example.com", "Robert Wilson", "Head of Energy Trading", "BUSINESS_UNIT_VIEWER"),
        ]

        for email, full_name, job_title, role_name in users_data:
            user = UserAccount(
                user_id=uuid.uuid4(),
                tenant_id=self.tenant_id,
                email=email,
                full_name=full_name,
                job_title=job_title,
                role_id=roles[role_name],
                password_hash=hash_password("password123"),
                is_active=True,
                last_login_at=datetime.utcnow() - timedelta(days=1)
            )
            session.add(user)
            await session.flush()
            self.mappings["users"][email] = user.user_id

        logger.info("Created %d users", len(users_data))

    async def seed_contracts_and_subscriptions(self, session: AsyncSession):
        """Create realistic contracts and subscriptions"""
        logger.info("Seeding contracts and subscriptions...")

        contracts_data = [
            {
                "vendor": "S&P Global Commodity Insights",
                "reference": "SP-2025-001",
                "status": ContractStatus.ACTIVE,
                "start": date(2025, 1, 1),
                "end": date(2025, 12, 31),
                "annual_value": Decimal("185000.00"),
                "auto_renewal": True,
                "notice_days": 90,
                "owner": "john.smith@getc.example.com",
                "subscriptions": [
                    {
                        "product": "PLTS-OIL-BENCH",
                        "business_unit": "Energy Trading Desk",
                        "seats": None,
                        "actual_users": 8,
                        "annual_cost": Decimal("95000.00"),
                        "justification": "Core crude oil price benchmarks for trading operations"
                    },
                    {
                        "product": "SPGI-PLATFORM",
                        "business_unit": "Market Intelligence",
                        "seats": 3,
                        "actual_users": 2,
                        "annual_cost": Decimal("90000.00"),
                        "justification": "Analytics platform for market analysis"
                    }
                ]
            },
            {
                "vendor": "Bloomberg",
                "reference": "BBG-2024-003",
                "status": ContractStatus.ACTIVE,
                "start": date(2024, 4, 1),
                "end": date(2026, 3, 31),
                "annual_value": Decimal("324000.00"),
                "auto_renewal": True,
                "notice_days": 120,
                "owner": "john.smith@getc.example.com",
                "subscriptions": [
                    {
                        "product": "BBGTERM",
                        "business_unit": "Energy Trading Desk",
                        "seats": 12,
                        "actual_users": 10,
                        "annual_cost": Decimal("300000.00"),
                        "justification": "Primary trading platform for real-time market data"
                    },
                    {
                        "product": "BBG-DATA-LIC",
                        "business_unit": "Risk Management",
                        "seats": None,
                        "actual_users": None,
                        "annual_cost": Decimal("24000.00"),
                        "justification": "Data feeds for risk management systems"
                    }
                ]
            },
            {
                "vendor": "Argus Media",
                "reference": "ARG-2025-002",
                "status": ContractStatus.ACTIVE,
                "start": date(2025, 3, 1),
                "end": date(2026, 2, 28),
                "annual_value": Decimal("55000.00"),
                "auto_renewal": True,
                "notice_days": 60,
                "owner": "maria.garcia@getc.example.com",
                "subscriptions": [
                    {
                        "product": "ARG-CRUDE",
                        "business_unit": "Energy Procurement",
                        "seats": None,
                        "actual_users": 4,
                        "annual_cost": Decimal("55000.00"),
                        "justification": "Alternative crude price benchmarks for procurement"
                    }
                ]
            },
            {
                "vendor": "Kpler",
                "reference": "KPLER-2024-001",
                "status": ContractStatus.ACTIVE,
                "start": date(2024, 7, 1),
                "end": date(2025, 6, 30),
                "annual_value": Decimal("120000.00"),
                "auto_renewal": False,
                "notice_days": 90,
                "owner": "robert.wilson@getc.example.com",
                "subscriptions": [
                    {
                        "product": "KPLER-COMM",
                        "business_unit": "Energy Trading Desk",
                        "seats": 4,
                        "actual_users": 3,
                        "annual_cost": Decimal("120000.00"),
                        "justification": "Cargo tracking for oil and LNG trade flows"
                    }
                ]
            }
        ]

        for cdata in contracts_data:
            notice_deadline = cdata["end"] - timedelta(days=cdata["notice_days"]) if cdata["auto_renewal"] else None

            contract = Contract(
                contract_id=uuid.uuid4(),
                tenant_id=self.tenant_id,
                vendor_id=self.mappings["vendors"][cdata["vendor"]],
                contract_reference=cdata["reference"],
                contract_status=cdata["status"],
                contract_start_date=cdata["start"],
                contract_end_date=cdata["end"],
                total_contract_value=cdata["annual_value"],
                annual_contract_value=cdata["annual_value"],
                currency_code="USD",
                payment_frequency=PaymentFrequency.ANNUAL,
                auto_renewal=cdata["auto_renewal"],
                auto_renewal_term_months=12 if cdata["auto_renewal"] else None,
                notice_period_days=cdata["notice_days"] if cdata["auto_renewal"] else None,
                notice_deadline_date=notice_deadline,
                price_escalation_clause="3-4% annual increase" if cdata["auto_renewal"] else None,
                internal_owner_id=self.mappings["users"][cdata["owner"]]
            )
            session.add(contract)
            await session.flush()
            self.mappings["contracts"][cdata["reference"]] = contract.contract_id

            # Create subscriptions
            for sdata in cdata["subscriptions"]:
                subscription = Subscription(
                    subscription_id=uuid.uuid4(),
                    tenant_id=self.tenant_id,
                    contract_id=contract.contract_id,
                    product_id=self.mappings["products"][sdata["product"]],
                    business_unit_id=self.mappings["business_units"][sdata["business_unit"]],
                    subscription_status=SubscriptionStatus.ACTIVE,
                    licensed_seats=sdata["seats"],
                    actual_users=sdata["actual_users"],
                    annual_cost=sdata["annual_cost"],
                    currency_code="USD",
                    cost_allocation_method=CostAllocationMethod.DIRECT,
                    start_date=cdata["start"],
                    end_date=cdata["end"],
                    internal_owner_id=self.mappings["users"][cdata["owner"]],
                    business_justification=sdata["justification"]
                )
                session.add(subscription)
                await session.flush()
                self.mappings["subscriptions"][sdata["product"]] = subscription.subscription_id

        logger.info("Created %d contracts with subscriptions", len(contracts_data))

    async def seed_usage_data(self, session: AsyncSession):
        """Add sample usage data"""
        logger.info("Seeding usage data...")

        subscriptions_result = await session.execute(
            select(Subscription).where(Subscription.tenant_id == self.tenant_id)
        )
        subscriptions = subscriptions_result.scalars().all()

        usage_count = 0
        for subscription in subscriptions:
            if subscription.licensed_seats:
                # Create monthly usage records for past 6 months
                for month_offset in range(6):
                    period_end = date.today() - timedelta(days=30 * month_offset)
                    period_start = period_end - timedelta(days=30)

                    # Simulate declining usage
                    usage_pct = 85 - (month_offset * 5)
                    usage_value = int(subscription.licensed_seats * (usage_pct / 100))

                    usage = UsageRecord(
                        usage_record_id=uuid.uuid4(),
                        tenant_id=self.tenant_id,
                        subscription_id=subscription.subscription_id,
                        period_start=period_start,
                        period_end=period_end,
                        usage_type=UsageType.ACTIVE_USERS,
                        usage_value=Decimal(str(usage_value)),
                        licensed_capacity=Decimal(str(subscription.licensed_seats)),
                        utilisation_pct=Decimal(str(usage_pct)),
                        data_source=DataSource.CLIENT_PROVIDED,
                        confidence_level=ConfidenceLevel.HIGH
                    )
                    session.add(usage)
                    usage_count += 1

        logger.info("Created %d usage records", usage_count)

    async def seed_cost_history_data(self, session: AsyncSession):
        """Add quarterly cost history for trend analysis"""
        logger.info("Seeding subscription cost history...")

        subscriptions_result = await session.execute(
            select(Subscription).where(Subscription.tenant_id == self.tenant_id)
        )
        subscriptions = subscriptions_result.scalars().all()

        cost_history_count = 0
        for subscription in subscriptions:
            # Create quarterly cost history for past 4 quarters (1 year)
            # This enables the "Spend Trend" chart to display data
            for quarter_offset in range(4):
                # Calculate quarter boundaries
                # quarter_offset=0 is current quarter, 1 is previous quarter, etc.
                months_back = 3 * quarter_offset
                quarter_end = date.today() - timedelta(days=30 * months_back)
                quarter_start = quarter_end - timedelta(days=90)

                # Simulate realistic cost variations:
                # - Small price increases over time (escalation clauses)
                # - Random fluctuations for seat changes or scope adjustments
                import random
                from decimal import Decimal

                # Older quarters have slightly lower costs (3-5% annual escalation)
                escalation_factor = Decimal(str(1.0 - (quarter_offset * 0.01)))  # 1% per quarter decline going back

                # Add small random variation (±3%)
                random_variation = Decimal(str(1.0 + random.uniform(-0.03, 0.03)))

                quarterly_cost = subscription.annual_cost * escalation_factor * random_variation

                # Determine change reason based on quarter
                if quarter_offset == 3:
                    # Oldest quarter = initial cost
                    change_reason = CostChangeReason.NEW
                elif quarter_offset == 2:
                    # Mid-year renewal/renegotiation
                    change_reason = CostChangeReason.RENEWAL
                else:
                    # Recent quarters = escalation or scope changes
                    change_reason = random.choice([
                        CostChangeReason.ESCALATION,
                        CostChangeReason.SCOPE_CHANGE,
                    ])

                cost_history = SubscriptionCostHistory(
                    cost_history_id=uuid.uuid4(),
                    tenant_id=self.tenant_id,
                    subscription_id=subscription.subscription_id,
                    period_start=quarter_start,
                    period_end=quarter_end,
                    annual_cost=quarterly_cost,
                    currency_code=subscription.currency_code,
                    change_reason=change_reason,
                )
                session.add(cost_history)
                cost_history_count += 1

        logger.info("Created %d cost history records across %d quarters",
                   cost_history_count, 4)

    async def run_all(self):
        """Execute all seeding operations"""
        logger.info("=" * 70)
        logger.info("COMPREHENSIVE MARKET INTELLIGENCE DATA SEEDING")
        logger.info("=" * 70)

        async with self.async_session() as session:
            try:
                # Idempotency check — skip if GETC tenant already exists
                existing = (
                    await session.execute(
                        select(Tenant).where(Tenant.display_name == "GETC")
                    )
                ).scalar_one_or_none()
                if existing:
                    logger.info("GETC tenant already seeded, skipping")
                    await self.engine.dispose()
                    return

                await self.seed_major_vendors(session)
                await self.seed_vendor_products(session)
                await self.seed_tenant_and_business_units(session)
                await self.seed_users(session)
                await self.seed_contracts_and_subscriptions(session)
                await self.seed_cost_history_data(session)
                await self.seed_usage_data(session)

                await session.commit()

                logger.info("=" * 70)
                logger.info("DATA SEEDING COMPLETED SUCCESSFULLY")
                logger.info("=" * 70)
                logger.info("Summary:")
                logger.info("  Tenant: Global Energy Trading Corporation")
                logger.info("  Vendors: %d", len(self.mappings['vendors']))
                logger.info("  Products: %d", len(self.mappings['products']))
                logger.info("  Business Units: %d", len(self.mappings['business_units']))
                logger.info("  Users: %d", len(self.mappings['users']))
                logger.info("  Contracts: %d", len(self.mappings['contracts']))
                logger.info("  Subscriptions: %d", len(self.mappings['subscriptions']))
                logger.info("  Cost History Records: ~%d (4 quarters per subscription)",
                           len(self.mappings['subscriptions']) * 4)
                logger.info("Database now contains realistic commodity trading data")
                logger.info("=" * 70)

            except Exception as e:
                await session.rollback()
                logger.error("Seeding failed: %s", str(e))
                import traceback
                traceback.print_exc()
                raise


async def main():
    """Main entry point"""
    setup_logging()
    logger.info("Market Intelligence Platform - Comprehensive Data Seeding")

    seeder = ComprehensiveDataSeeder()
    await seeder.run_all()


if __name__ == "__main__":
    asyncio.run(main())
