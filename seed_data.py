"""
Comprehensive Seed Data Script for Market Intelligence Platform
Populates database with realistic commodity and financial market intelligence data
"""
import sys
import uuid
from datetime import datetime, date, timedelta
from decimal import Decimal
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
import os
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Import models
from app.models import (
    Tenant, BusinessUnit, UserAccount, Role,
    Vendor, VendorProduct, Commodity, CommodityCategory,
    Geography, GeographyRegion, DataType,
    Contract, Subscription, SubscriptionCostHistory, SubscriptionUserAssignment,
    UsageRecord, UsageMetric, OverlapAnalysis, OptimisationScenario, ScenarioAction,
    TenantConfiguration, TenantVendorNote,
    ProductCommodityCoverage, ProductGeographyCoverage, ProductDataTypeCoverage
)

# Database connection - use sync URL for seeding
DATABASE_URL = os.getenv("DATABASE_URL_SYNC", "postgresql+psycopg://mktintel:mktintel_dev@localhost:5434/market_intelligence")
engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(bind=engine)


class SeedDataGenerator:
    """Comprehensive seed data generator for market intelligence platform"""

    def __init__(self):
        self.session = SessionLocal()
        self.tenant_id = None
        self.role_mapping = {}
        self.vendor_mapping = {}
        self.product_mapping = {}
        self.commodity_mapping = {}
        self.geography_mapping = {}
        self.datatype_mapping = {}
        self.business_unit_mapping = {}
        self.user_mapping = {}

    def clear_existing_data(self):
        """Clear existing data (optional - for testing)"""
        print("⚠️  Clearing existing data...")
        # Note: Be careful with this in production!
        # This is commented out by default for safety
        # self.session.query(OverlapAnalysis).delete()
        # self.session.query(UsageRecord).delete()
        # self.session.query(Subscription).delete()
        # self.session.query(Contract).delete()
        # self.session.query(UserAccount).delete()
        # self.session.query(BusinessUnit).delete()
        # self.session.query(TenantConfiguration).delete()
        # self.session.query(Tenant).delete()
        # self.session.commit()
        print("✅ Data cleared")

    def seed_roles(self):
        """Seed system roles"""
        print("\n📋 Seeding Roles...")

        roles_data = [
            ("PLATFORM_ADMIN", "Platform administrator - full system access", True),
            ("TENANT_ADMIN", "Tenant administrator - full tenant access", True),
            ("PROCUREMENT_MANAGER", "Procurement manager - full procurement operations", True),
            ("PROCUREMENT_ANALYST", "Procurement analyst - analysis and research", True),
            ("FINANCE_REVIEWER", "Finance reviewer - cost review and analysis", True),
            ("EXECUTIVE_VIEWER", "Executive viewer - high-level dashboards only", True),
            ("BUSINESS_UNIT_VIEWER", "Business unit viewer - limited to assigned units", True),
        ]

        for role_name, description, is_system in roles_data:
            role = Role(
                role_id=uuid.uuid4(),
                role_name=role_name,
                role_description=description,
                is_system_role=is_system
            )
            self.session.add(role)
            self.role_mapping[role_name] = role.role_id

        self.session.commit()
        print(f"✅ Created {len(roles_data)} roles")

    def seed_commodity_categories_and_commodities(self):
        """Seed commodity categories and commodities"""
        print("\n🏭 Seeding Commodities...")

        categories_data = {
            "CRUDE_OIL": ("Crude Oil", ["Brent Crude", "WTI", "Dubai/Oman", "Urals", "Murban"]),
            "REF_PRODUCTS": ("Refined Products", ["Gasoline", "Diesel/Gasoil", "Jet Fuel", "Fuel Oil", "Naphtha"]),
            "NATURAL_GAS": ("Natural Gas", ["Henry Hub", "TTF", "JKM", "NBP", "AECO"]),
            "LNG": ("LNG", ["JKM", "DES NW Europe", "DES South America"]),
            "COAL": ("Coal", ["Newcastle", "Richards Bay", "ARA", "FOB Indonesia"]),
            "POWER": ("Power & Electricity", ["PJM", "ERCOT", "Nord Pool", "EEX"]),
            "CARBON": ("Carbon & Emissions", ["EU ETS", "UK ETS", "RGGI", "CCA"]),
            "PREC_METALS": ("Precious Metals", ["Gold", "Silver", "Platinum", "Palladium"]),
            "BASE_METALS": ("Base Metals", ["Copper", "Aluminium", "Zinc", "Nickel", "Lead", "Tin"]),
            "STEEL": ("Steel & Ferrous", ["HRC", "CRC", "Rebar", "Iron Ore", "Coking Coal", "Scrap"]),
            "MINOR_METALS": ("Minor & Battery Metals", ["Lithium", "Cobalt", "Nickel Sulphate", "Manganese"]),
            "GRAINS": ("Grains & Oilseeds", ["Wheat", "Corn", "Soybeans", "Rice", "Rapeseed"]),
            "SOFTS": ("Soft Commodities", ["Coffee", "Cocoa", "Sugar", "Cotton", "Rubber"]),
            "FERTILIZERS": ("Fertilizers", ["Urea", "DAP", "MAP", "MOP", "Ammonia", "Phosphate"]),
            "PETROCHEMS": ("Petrochemicals", ["Ethylene", "Propylene", "Polyethylene", "PVC", "Methanol"]),
        }

        for code, (name, commodities) in categories_data.items():
            category = CommodityCategory(
                category_id=uuid.uuid4(),
                category_code=code,
                category_name=name
            )
            self.session.add(category)
            self.session.flush()

            for comm_name in commodities:
                commodity_code = f"{code}_{comm_name.upper().replace(' ', '_').replace('/', '_')}"
                commodity = Commodity(
                    commodity_id=uuid.uuid4(),
                    category_id=category.category_id,
                    commodity_name=comm_name,
                    commodity_code=commodity_code,
                    is_system_managed=True,
                    tenant_id=None
                )
                self.session.add(commodity)
                self.commodity_mapping[commodity_code] = commodity.commodity_id

        self.session.commit()
        print(f"✅ Created {len(categories_data)} categories and {len(self.commodity_mapping)} commodities")

    def seed_geography_regions_and_geographies(self):
        """Seed geography regions and sub-regions"""
        print("\n🌍 Seeding Geographies...")

        regions_data = {
            "NAMERICA": ("North America", ["US Gulf Coast", "US Midwest", "US West Coast", "Canada"]),
            "LATAM": ("Latin America", ["Brazil", "Argentina", "Caribbean", "Andean"]),
            "NW_EUROPE": ("NW Europe", ["UK", "Netherlands", "Germany", "Scandinavia", "Belgium"]),
            "MED_EUROPE": ("Med Europe", ["Italy", "Spain", "Greece", "Turkey"]),
            "MIDDLE_EAST": ("Middle East", ["UAE", "Saudi Arabia", "Qatar", "Kuwait", "Oman"]),
            "AFRICA": ("Africa", ["West Africa", "East Africa", "North Africa", "South Africa"]),
            "SOUTH_ASIA": ("South Asia", ["India", "Pakistan", "Bangladesh"]),
            "SE_ASIA": ("Southeast Asia", ["Singapore", "Indonesia", "Malaysia", "Thailand"]),
            "EAST_ASIA": ("East Asia", ["China", "Japan", "South Korea", "Taiwan"]),
            "OCEANIA": ("Oceania", ["Australia", "New Zealand"]),
            "GLOBAL": ("Global", ["Global"]),
        }

        for code, (name, sub_regions) in regions_data.items():
            region = GeographyRegion(
                region_id=uuid.uuid4(),
                region_code=code,
                region_name=name
            )
            self.session.add(region)
            self.session.flush()

            for sub_name in sub_regions:
                geo_code = f"{code}_{sub_name.upper().replace(' ', '_')}"
                geography = Geography(
                    geography_id=uuid.uuid4(),
                    region_id=region.region_id,
                    geography_name=sub_name,
                    geography_code=geo_code
                )
                self.session.add(geography)
                self.geography_mapping[geo_code] = geography.geography_id

        self.session.commit()
        print(f"✅ Created {len(regions_data)} regions and {len(self.geography_mapping)} geographies")

    def seed_data_types(self):
        """Seed data types"""
        print("\n📊 Seeding Data Types...")

        data_types = [
            ("PRICE_ASSESS", "Price Assessments", "Spot/forward prices, benchmarks"),
            ("PRICE_INDEX", "Price Indices", "Composite indices, basket prices"),
            ("FUNDAMENTALS", "Supply/Demand Fundamentals", "Production, consumption, inventory data"),
            ("FORECASTS", "Price & Market Forecasts", "Short/medium/long-term outlooks"),
            ("NEWS", "Market News & Commentary", "Breaking news, analysis, commentary"),
            ("RESEARCH", "Research & Reports", "Deep-dive research, strategy reports"),
            ("CARGO_TRACK", "Cargo & Vessel Tracking", "AIS-based cargo tracking"),
            ("ANALYTICS", "Analytics & Tools", "Dashboards, modelling tools"),
            ("COMPLIANCE", "Compliance & Regulatory", "Regulation tracking"),
            ("ESG", "ESG & Sustainability", "Carbon footprint, ESG scores"),
            ("REF_DATA", "Reference Data", "Instrument definitions, contract specs"),
            ("HIST_DATA", "Historical Data", "Time-series archives"),
            ("REAL_TIME", "Real-Time Feeds", "Streaming prices, live data"),
        ]

        for code, name, desc in data_types:
            data_type = DataType(
                data_type_id=uuid.uuid4(),
                type_code=code,
                type_name=name,
                type_description=desc
            )
            self.session.add(data_type)
            self.datatype_mapping[code] = data_type.data_type_id

        self.session.commit()
        print(f"✅ Created {len(data_types)} data types")

    def seed_vendors(self):
        """Seed major market intelligence vendors"""
        print("\n🏢 Seeding Vendors...")

        vendors_data = [
            {
                "name": "S&P Global Commodity Insights",
                "aliases": ["Platts", "S&P Global Platts"],
                "type": "PURE_PLAY_COMMODITY",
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
                "type": "PURE_PLAY_COMMODITY",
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
                "aliases": ["ICIS Pricing", "IHS Markit Petrochemicals"],
                "type": "PURE_PLAY_COMMODITY",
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
                "aliases": ["Metal Bulletin", "AMM", "Fastmarkets MB"],
                "type": "PURE_PLAY_COMMODITY",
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
                "type": "MULTI_ASSET",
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
                "type": "MULTI_ASSET",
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
                "aliases": ["Reuters", "Thomson Reuters", "LSEG Data & Analytics"],
                "type": "MULTI_ASSET",
                "country": "GB",
                "website": "https://www.refinitiv.com",
                "founded": 1851,
                "parent": "London Stock Exchange Group",
                "description": "Financial markets data and infrastructure",
                "positioning": "Major cross-asset data provider, Eikon/Workspace platform",
                "strengths": "Broad financial data, news, regulatory content",
                "limitations": "Commodity depth less than pure-play providers"
            },
            {
                "name": "Kpler",
                "aliases": [],
                "type": "NICHE_SPECIALIST",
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
                "type": "PURE_PLAY_COMMODITY",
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
                "type": "NICHE_SPECIALIST",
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

        for vendor_data in vendors_data:
            vendor = Vendor(
                vendor_id=uuid.uuid4(),
                vendor_name=vendor_data["name"],
                vendor_aliases=vendor_data["aliases"],
                vendor_type=vendor_data["type"],
                headquarters_country=vendor_data["country"],
                website_url=vendor_data["website"],
                year_founded=vendor_data["founded"],
                parent_company=vendor_data.get("parent"),
                vendor_description=vendor_data["description"],
                market_positioning=vendor_data["positioning"],
                key_strengths=vendor_data["strengths"],
                key_limitations=vendor_data["limitations"],
                is_active=True,
                created_at=datetime.utcnow(),
                updated_at=datetime.utcnow()
            )
            self.session.add(vendor)
            self.vendor_mapping[vendor_data["name"]] = vendor.vendor_id

        self.session.commit()
        print(f"✅ Created {len(vendors_data)} vendors")

    def seed_vendor_products(self):
        """Seed vendor products with coverage mappings"""
        print("\n📦 Seeding Vendor Products...")

        # S&P Global Commodity Insights Products
        sp_products = [
            {
                "name": "Platts Oil Benchmarks",
                "code": "PLTS-OIL-BENCH",
                "category": "PRICE_ASSESSMENT",
                "description": "Global crude oil and refined products price assessments",
                "delivery": ["WEB_PLATFORM", "API", "EMAIL_REPORT"],
                "frequency": "DAILY",
                "target_users": "Traders, Risk Managers, Procurement",
                "pricing": "PER_DATASET",
                "price_range": "$25,000-$75,000 per dataset/year",
                "commodities": ["CRUDE_OIL_BRENT_CRUDE", "CRUDE_OIL_WTI", "REF_PRODUCTS_DIESEL/GASOIL"],
                "geographies": ["GLOBAL_GLOBAL", "NW_EUROPE_UK", "NAMERICA_US_GULF_COAST"],
                "data_types": ["PRICE_ASSESS", "PRICE_INDEX", "FUNDAMENTALS"]
            },
            {
                "name": "Platts Metals",
                "code": "PLTS-METALS",
                "category": "PRICE_ASSESSMENT",
                "description": "Steel, ferrous, and non-ferrous metals price assessments",
                "delivery": ["WEB_PLATFORM", "API"],
                "frequency": "DAILY",
                "target_users": "Metals Traders, Procurement",
                "pricing": "PER_DATASET",
                "price_range": "$20,000-$60,000 per dataset/year",
                "commodities": ["BASE_METALS_COPPER", "BASE_METALS_ALUMINIUM", "STEEL_HRC"],
                "geographies": ["EAST_ASIA_CHINA", "NW_EUROPE_GERMANY"],
                "data_types": ["PRICE_ASSESS", "FUNDAMENTALS"]
            },
            {
                "name": "S&P Global Market Intelligence Platform",
                "code": "SPGI-PLATFORM",
                "category": "ANALYTICS_PLATFORM",
                "description": "Integrated commodity market intelligence and analytics",
                "delivery": ["WEB_PLATFORM", "API", "EXCEL_ADDIN"],
                "frequency": "REAL_TIME",
                "target_users": "Analysts, Traders, Risk Managers",
                "pricing": "PER_SEAT",
                "price_range": "$35,000-$50,000 per seat/year",
                "commodities": ["CRUDE_OIL_BRENT_CRUDE", "NATURAL_GAS_HENRY_HUB", "BASE_METALS_COPPER"],
                "geographies": ["GLOBAL_GLOBAL"],
                "data_types": ["PRICE_ASSESS", "NEWS", "ANALYTICS", "FORECASTS"]
            }
        ]

        # Bloomberg Products
        bloomberg_products = [
            {
                "name": "Bloomberg Terminal",
                "code": "BBGTERM",
                "category": "TERMINAL_PLATFORM",
                "description": "Integrated financial markets platform with commodity coverage",
                "delivery": ["TERMINAL"],
                "frequency": "REAL_TIME",
                "target_users": "Traders, Portfolio Managers, Analysts",
                "pricing": "PER_SEAT",
                "price_range": "$24,000-$27,000 per seat/year",
                "commodities": ["CRUDE_OIL_BRENT_CRUDE", "CRUDE_OIL_WTI", "NATURAL_GAS_HENRY_HUB",
                                "BASE_METALS_COPPER", "PREC_METALS_GOLD"],
                "geographies": ["GLOBAL_GLOBAL"],
                "data_types": ["PRICE_ASSESS", "REAL_TIME", "NEWS", "ANALYTICS", "HIST_DATA"]
            },
            {
                "name": "Bloomberg Data License",
                "code": "BBG-DATA-LIC",
                "category": "DATA_FEED_API",
                "description": "Enterprise data feeds for commodities and financials",
                "delivery": ["API", "FTP"],
                "frequency": "REAL_TIME",
                "target_users": "IT, Quantitative Analysts, Risk Systems",
                "pricing": "ENTERPRISE_LICENSE",
                "price_range": "$50,000-$200,000+/year",
                "commodities": ["CRUDE_OIL_BRENT_CRUDE", "NATURAL_GAS_TTF", "BASE_METALS_ALUMINIUM"],
                "geographies": ["GLOBAL_GLOBAL"],
                "data_types": ["REAL_TIME", "HIST_DATA", "REF_DATA"]
            }
        ]

        # Argus Products
        argus_products = [
            {
                "name": "Argus Crude",
                "code": "ARG-CRUDE",
                "category": "PRICE_ASSESSMENT",
                "description": "Independent crude oil price assessments and market reports",
                "delivery": ["WEB_PLATFORM", "EMAIL_REPORT", "API"],
                "frequency": "DAILY",
                "target_users": "Oil Traders, Procurement",
                "pricing": "PER_DATASET",
                "price_range": "$18,000-$45,000 per dataset/year",
                "commodities": ["CRUDE_OIL_BRENT_CRUDE", "CRUDE_OIL_URALS"],
                "geographies": ["NW_EUROPE_UK", "MIDDLE_EAST_UAE"],
                "data_types": ["PRICE_ASSESS", "NEWS", "FUNDAMENTALS"]
            },
            {
                "name": "Argus Fertilizer",
                "code": "ARG-FERT",
                "category": "PRICE_ASSESSMENT",
                "description": "Global fertilizer price assessments and analytics",
                "delivery": ["WEB_PLATFORM", "EMAIL_REPORT"],
                "frequency": "WEEKLY",
                "target_users": "Fertilizer Traders, Agricultural Buyers",
                "pricing": "PER_DATASET",
                "price_range": "$15,000-$35,000 per dataset/year",
                "commodities": ["FERTILIZERS_UREA", "FERTILIZERS_DAP"],
                "geographies": ["GLOBAL_GLOBAL", "SOUTH_ASIA_INDIA"],
                "data_types": ["PRICE_ASSESS", "FUNDAMENTALS"]
            }
        ]

        # ICIS Products
        icis_products = [
            {
                "name": "ICIS Petrochemicals",
                "code": "ICIS-PETROCHEM",
                "category": "PRICE_ASSESSMENT",
                "description": "Comprehensive petrochemical price assessments and news",
                "delivery": ["WEB_PLATFORM", "EMAIL_REPORT", "API"],
                "frequency": "DAILY",
                "target_users": "Petrochemical Traders, Supply Chain",
                "pricing": "PER_DATASET",
                "price_range": "$22,000-$55,000 per dataset/year",
                "commodities": ["PETROCHEMS_ETHYLENE", "PETROCHEMS_POLYETHYLENE", "PETROCHEMS_PVC"],
                "geographies": ["EAST_ASIA_CHINA", "NW_EUROPE_NETHERLANDS"],
                "data_types": ["PRICE_ASSESS", "NEWS", "FUNDAMENTALS"]
            }
        ]

        # Fastmarkets Products
        fastmarkets_products = [
            {
                "name": "Fastmarkets Base Metals",
                "code": "FM-BASE-METALS",
                "category": "PRICE_ASSESSMENT",
                "description": "Non-ferrous metals price assessments and market analysis",
                "delivery": ["WEB_PLATFORM", "API"],
                "frequency": "DAILY",
                "target_users": "Metals Traders, Mining Companies",
                "pricing": "PER_DATASET",
                "price_range": "$20,000-$50,000 per dataset/year",
                "commodities": ["BASE_METALS_COPPER", "BASE_METALS_ALUMINIUM", "BASE_METALS_ZINC"],
                "geographies": ["GLOBAL_GLOBAL", "EAST_ASIA_CHINA"],
                "data_types": ["PRICE_ASSESS", "FUNDAMENTALS"]
            }
        ]

        # Kpler Product
        kpler_products = [
            {
                "name": "Kpler Commodities",
                "code": "KPLER-COMM",
                "category": "CARGO_TRACKING",
                "description": "Real-time cargo tracking and trade flow analytics",
                "delivery": ["WEB_PLATFORM", "API"],
                "frequency": "REAL_TIME",
                "target_users": "Traders, Analysts, Supply Chain",
                "pricing": "PER_SEAT",
                "price_range": "$30,000-$60,000 per seat/year",
                "commodities": ["CRUDE_OIL_BRENT_CRUDE", "LNG_JKM"],
                "geographies": ["GLOBAL_GLOBAL"],
                "data_types": ["CARGO_TRACK", "FUNDAMENTALS", "ANALYTICS"]
            }
        ]

        # Wood Mackenzie Product
        woodmac_products = [
            {
                "name": "Wood Mackenzie Lens",
                "code": "WMAC-LENS",
                "category": "RESEARCH_REPORTS",
                "description": "Strategic research and long-term forecasts across energy",
                "delivery": ["WEB_PLATFORM"],
                "frequency": "QUARTERLY",
                "target_users": "Strategy, Corporate Planning, Analysts",
                "pricing": "ENTERPRISE_LICENSE",
                "price_range": "$75,000-$250,000+/year",
                "commodities": ["CRUDE_OIL_BRENT_CRUDE", "NATURAL_GAS_HENRY_HUB", "COAL_NEWCASTLE"],
                "geographies": ["GLOBAL_GLOBAL"],
                "data_types": ["RESEARCH", "FORECASTS", "FUNDAMENTALS"]
            }
        ]

        all_products = (
            sp_products + bloomberg_products + argus_products +
            icis_products + fastmarkets_products + kpler_products + woodmac_products
        )

        for product_data in all_products:
            # Determine vendor
            vendor_id = None
            if "PLTS" in product_data["code"] or "SPGI" in product_data["code"]:
                vendor_id = self.vendor_mapping["S&P Global Commodity Insights"]
            elif "BBG" in product_data["code"]:
                vendor_id = self.vendor_mapping["Bloomberg"]
            elif "ARG" in product_data["code"]:
                vendor_id = self.vendor_mapping["Argus Media"]
            elif "ICIS" in product_data["code"]:
                vendor_id = self.vendor_mapping["ICIS"]
            elif "FM" in product_data["code"]:
                vendor_id = self.vendor_mapping["Fastmarkets"]
            elif "KPLER" in product_data["code"]:
                vendor_id = self.vendor_mapping["Kpler"]
            elif "WMAC" in product_data["code"]:
                vendor_id = self.vendor_mapping["Wood Mackenzie"]

            product = VendorProduct(
                product_id=uuid.uuid4(),
                vendor_id=vendor_id,
                product_name=product_data["name"],
                product_code=product_data["code"],
                product_category=product_data["category"],
                product_description=product_data["description"],
                delivery_method=product_data["delivery"],
                update_frequency=product_data.get("frequency"),
                target_user_group=product_data["target_users"],
                pricing_model=product_data["pricing"],
                indicative_price_range=product_data["price_range"],
                is_active=True,
                created_at=datetime.utcnow(),
                updated_at=datetime.utcnow()
            )
            self.session.add(product)
            self.session.flush()

            self.product_mapping[product_data["code"]] = product.product_id

            # Add commodity coverage
            for commodity_code in product_data["commodities"]:
                if commodity_code in self.commodity_mapping:
                    coverage = ProductCommodityCoverage(
                        id=uuid.uuid4(),
                        product_id=product.product_id,
                        commodity_id=self.commodity_mapping[commodity_code],
                        coverage_depth="STANDARD"
                    )
                    self.session.add(coverage)

            # Add geography coverage
            for geo_code in product_data["geographies"]:
                if geo_code in self.geography_mapping:
                    coverage = ProductGeographyCoverage(
                        id=uuid.uuid4(),
                        product_id=product.product_id,
                        geography_id=self.geography_mapping[geo_code],
                        coverage_depth="STANDARD"
                    )
                    self.session.add(coverage)

            # Add data type coverage
            for dt_code in product_data["data_types"]:
                if dt_code in self.datatype_mapping:
                    coverage = ProductDataTypeCoverage(
                        id=uuid.uuid4(),
                        product_id=product.product_id,
                        data_type_id=self.datatype_mapping[dt_code]
                    )
                    self.session.add(coverage)

        self.session.commit()
        print(f"✅ Created {len(all_products)} products with coverage mappings")

    def seed_tenant_and_business_units(self):
        """Create a realistic tenant (commodity trading company) with business units"""
        print("\n🏢 Seeding Tenant and Business Units...")

        # Create tenant
        tenant = Tenant(
            tenant_id=uuid.uuid4(),
            tenant_name="Global Energy Trading Corporation",
            display_name="GETC",
            industry_sector="Oil & Gas Trading",
            reporting_currency="USD",
            timezone="UTC",
            subscription_tier="PROFESSIONAL",
            max_users=50,
            max_tracked_subscriptions=100,
            onboarding_status="ACTIVE",
            contract_start_date=date(2025, 1, 1),
            contract_end_date=date(2027, 12, 31),
            billing_email="finance@getc.example.com",
            data_retention_months=36,
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow()
        )
        self.session.add(tenant)
        self.session.flush()
        self.tenant_id = tenant.tenant_id

        # Create tenant configuration with default business rules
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
        self.session.add(config)

        # Create business units hierarchy
        business_units_data = [
            ("Commodities Trading Division", "CT-DIV", "DIVISION", None),
            ("Energy Trading Desk", "ENERGY-DESK", "DESK", "Commodities Trading Division"),
            ("Metals Trading Desk", "METALS-DESK", "DESK", "Commodities Trading Division"),
            ("Procurement & Supply Chain", "PROC-DIV", "DIVISION", None),
            ("Energy Procurement", "ENERGY-PROC", "DEPARTMENT", "Procurement & Supply Chain"),
            ("Materials Procurement", "MAT-PROC", "DEPARTMENT", "Procurement & Supply Chain"),
            ("Risk Management", "RISK-DIV", "DIVISION", None),
            ("Market Intelligence", "MKT-INTEL", "DEPARTMENT", "Risk Management"),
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
                is_active=True,
                created_at=datetime.utcnow(),
                updated_at=datetime.utcnow()
            )
            self.session.add(bu)
            self.session.flush()

            parent_mapping[unit_name] = bu.business_unit_id
            self.business_unit_mapping[unit_name] = bu.business_unit_id

        self.session.commit()
        print(f"✅ Created tenant 'Global Energy Trading Corporation' with {len(business_units_data)} business units")

    def seed_users(self):
        """Create users for the tenant"""
        print("\n👥 Seeding Users...")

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
                role_id=self.role_mapping[role_name],
                is_active=True,
                last_login_at=datetime.utcnow() - timedelta(days=1),
                created_at=datetime.utcnow(),
                updated_at=datetime.utcnow()
            )
            self.session.add(user)
            self.user_mapping[email] = user.user_id

        self.session.commit()
        print(f"✅ Created {len(users_data)} users")

    def seed_contracts_and_subscriptions(self):
        """Create realistic contracts and subscriptions"""
        print("\n📝 Seeding Contracts and Subscriptions...")

        # Contract 1: S&P Global
        sp_contract = Contract(
            contract_id=uuid.uuid4(),
            tenant_id=self.tenant_id,
            vendor_id=self.vendor_mapping["S&P Global Commodity Insights"],
            contract_reference="SP-2025-001",
            contract_status="ACTIVE",
            contract_start_date=date(2025, 1, 1),
            contract_end_date=date(2025, 12, 31),
            total_contract_value=Decimal("185000.00"),
            annual_contract_value=Decimal("185000.00"),
            currency_code="USD",
            payment_frequency="ANNUAL",
            auto_renewal=True,
            auto_renewal_term_months=12,
            notice_period_days=90,
            notice_deadline_date=date(2025, 10, 3),
            price_escalation_clause="CPI + 3% annual increase",
            internal_owner_id=self.user_mapping["john.smith@getc.example.com"],
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow()
        )
        self.session.add(sp_contract)
        self.session.flush()

        # Subscriptions under S&P contract
        sp_subscriptions = [
            {
                "product_code": "PLTS-OIL-BENCH",
                "business_unit": "Energy Trading Desk",
                "licensed_seats": None,
                "actual_users": 8,
                "annual_cost": Decimal("95000.00"),
                "justification": "Core crude oil price benchmarks for trading operations"
            },
            {
                "product_code": "SPGI-PLATFORM",
                "business_unit": "Market Intelligence",
                "licensed_seats": 3,
                "actual_users": 2,
                "annual_cost": Decimal("90000.00"),
                "justification": "Analytics platform for market analysis and research"
            }
        ]

        for sub_data in sp_subscriptions:
            subscription = Subscription(
                subscription_id=uuid.uuid4(),
                tenant_id=self.tenant_id,
                contract_id=sp_contract.contract_id,
                product_id=self.product_mapping[sub_data["product_code"]],
                business_unit_id=self.business_unit_mapping[sub_data["business_unit"]],
                subscription_status="ACTIVE",
                licensed_seats=sub_data["licensed_seats"],
                actual_users=sub_data["actual_users"],
                annual_cost=sub_data["annual_cost"],
                currency_code="USD",
                cost_allocation_method="DIRECT",
                start_date=date(2025, 1, 1),
                end_date=date(2025, 12, 31),
                internal_owner_id=self.user_mapping["john.smith@getc.example.com"],
                business_justification=sub_data["justification"],
                created_at=datetime.utcnow(),
                updated_at=datetime.utcnow()
            )
            self.session.add(subscription)

        # Contract 2: Bloomberg
        bloomberg_contract = Contract(
            contract_id=uuid.uuid4(),
            tenant_id=self.tenant_id,
            vendor_id=self.vendor_mapping["Bloomberg"],
            contract_reference="BBG-2024-003",
            contract_status="ACTIVE",
            contract_start_date=date(2024, 4, 1),
            contract_end_date=date(2026, 3, 31),
            total_contract_value=Decimal("648000.00"),
            annual_contract_value=Decimal("324000.00"),
            currency_code="USD",
            payment_frequency="SEMI_ANNUAL",
            auto_renewal=True,
            auto_renewal_term_months=24,
            notice_period_days=120,
            notice_deadline_date=date(2025, 11, 1),
            price_escalation_clause="4.5% fixed annual increase",
            internal_owner_id=self.user_mapping["john.smith@getc.example.com"],
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow()
        )
        self.session.add(bloomberg_contract)
        self.session.flush()

        # Bloomberg subscriptions
        bloomberg_subscriptions = [
            {
                "product_code": "BBGTERM",
                "business_unit": "Energy Trading Desk",
                "licensed_seats": 12,
                "actual_users": 10,
                "annual_cost": Decimal("300000.00"),
                "justification": "Primary trading platform for real-time market data"
            },
            {
                "product_code": "BBG-DATA-LIC",
                "business_unit": "Risk Management",
                "licensed_seats": None,
                "actual_users": None,
                "annual_cost": Decimal("24000.00"),
                "justification": "Data feeds for risk management systems"
            }
        ]

        for sub_data in bloomberg_subscriptions:
            subscription = Subscription(
                subscription_id=uuid.uuid4(),
                tenant_id=self.tenant_id,
                contract_id=bloomberg_contract.contract_id,
                product_id=self.product_mapping[sub_data["product_code"]],
                business_unit_id=self.business_unit_mapping[sub_data["business_unit"]],
                subscription_status="ACTIVE",
                licensed_seats=sub_data["licensed_seats"],
                actual_users=sub_data["actual_users"],
                annual_cost=sub_data["annual_cost"],
                currency_code="USD",
                cost_allocation_method="DIRECT",
                start_date=date(2024, 4, 1),
                end_date=date(2026, 3, 31),
                internal_owner_id=self.user_mapping["john.smith@getc.example.com"],
                business_justification=sub_data["justification"],
                created_at=datetime.utcnow(),
                updated_at=datetime.utcnow()
            )
            self.session.add(subscription)

        # Contract 3: Argus Media
        argus_contract = Contract(
            contract_id=uuid.uuid4(),
            tenant_id=self.tenant_id,
            vendor_id=self.vendor_mapping["Argus Media"],
            contract_reference="ARG-2025-002",
            contract_status="ACTIVE",
            contract_start_date=date(2025, 3, 1),
            contract_end_date=date(2026, 2, 28),
            total_contract_value=Decimal("55000.00"),
            annual_contract_value=Decimal("55000.00"),
            currency_code="USD",
            payment_frequency="ANNUAL",
            auto_renewal=True,
            auto_renewal_term_months=12,
            notice_period_days=60,
            notice_deadline_date=date(2025, 12, 30),
            price_escalation_clause="3% annual increase",
            internal_owner_id=self.user_mapping["maria.garcia@getc.example.com"],
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow()
        )
        self.session.add(argus_contract)
        self.session.flush()

        # Argus subscription
        argus_subscription = Subscription(
            subscription_id=uuid.uuid4(),
            tenant_id=self.tenant_id,
            contract_id=argus_contract.contract_id,
            product_id=self.product_mapping["ARG-CRUDE"],
            business_unit_id=self.business_unit_mapping["Energy Procurement"],
            subscription_status="ACTIVE",
            licensed_seats=None,
            actual_users=4,
            annual_cost=Decimal("55000.00"),
            currency_code="USD",
            cost_allocation_method="DIRECT",
            start_date=date(2025, 3, 1),
            end_date=date(2026, 2, 28),
            internal_owner_id=self.user_mapping["maria.garcia@getc.example.com"],
            business_justification="Alternative crude price benchmarks for procurement",
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow()
        )
        self.session.add(argus_subscription)

        # Contract 4: Kpler
        kpler_contract = Contract(
            contract_id=uuid.uuid4(),
            tenant_id=self.tenant_id,
            vendor_id=self.vendor_mapping["Kpler"],
            contract_reference="KPLER-2024-001",
            contract_status="ACTIVE",
            contract_start_date=date(2024, 7, 1),
            contract_end_date=date(2025, 6, 30),
            total_contract_value=Decimal("120000.00"),
            annual_contract_value=Decimal("120000.00"),
            currency_code="USD",
            payment_frequency="QUARTERLY",
            auto_renewal=False,
            notice_period_days=90,
            notice_deadline_date=date(2025, 4, 2),
            internal_owner_id=self.user_mapping["robert.wilson@getc.example.com"],
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow()
        )
        self.session.add(kpler_contract)
        self.session.flush()

        # Kpler subscription
        kpler_subscription = Subscription(
            subscription_id=uuid.uuid4(),
            tenant_id=self.tenant_id,
            contract_id=kpler_contract.contract_id,
            product_id=self.product_mapping["KPLER-COMM"],
            business_unit_id=self.business_unit_mapping["Energy Trading Desk"],
            subscription_status="ACTIVE",
            licensed_seats=4,
            actual_users=3,
            annual_cost=Decimal("120000.00"),
            currency_code="USD",
            cost_allocation_method="DIRECT",
            start_date=date(2024, 7, 1),
            end_date=date(2025, 6, 30),
            internal_owner_id=self.user_mapping["robert.wilson@getc.example.com"],
            business_justification="Cargo tracking for oil and LNG trade flows",
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow()
        )
        self.session.add(kpler_subscription)

        self.session.commit()
        print(f"✅ Created 4 contracts with 6 subscriptions")

    def seed_usage_data(self):
        """Add sample usage data for subscriptions"""
        print("\n📊 Seeding Usage Data...")

        # Get some subscriptions
        subscriptions = self.session.query(Subscription).filter_by(tenant_id=self.tenant_id).all()

        usage_count = 0
        for subscription in subscriptions:
            if subscription.licensed_seats:
                # Create monthly usage records for the past 6 months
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
                        usage_type="ACTIVE_USERS",
                        usage_value=Decimal(str(usage_value)),
                        licensed_capacity=Decimal(str(subscription.licensed_seats)),
                        utilisation_pct=Decimal(str(usage_pct)),
                        data_source="CLIENT_PROVIDED",
                        confidence_level="HIGH",
                        created_at=datetime.utcnow()
                    )
                    self.session.add(usage)
                    usage_count += 1

        self.session.commit()
        print(f"✅ Created {usage_count} usage records")

    def seed_subscription_user_assignments(self):
        """Add sample user assignments for subscriptions"""
        print("\n👥 Seeding Subscription User Assignments...")

        # Get all subscriptions
        subscriptions = self.session.query(Subscription).filter_by(tenant_id=self.tenant_id).all()

        assignment_count = 0
        for subscription in subscriptions:
            if subscription.licensed_seats:
                # Assign users up to actual_users count
                num_users = subscription.actual_users or int(subscription.licensed_seats * 0.7)

                for i in range(num_users):
                    # Generate realistic user data
                    user_num = i + 1
                    is_active = i < (num_users * 0.75)  # 75% are active
                    is_dormant = i >= (num_users * 0.85)  # 15% are dormant

                    # Determine access frequency
                    if is_dormant:
                        access_freq = "NEVER"
                        last_access = None
                    elif i < (num_users * 0.3):
                        access_freq = "DAILY"
                        last_access = date.today() - timedelta(days=1)
                    elif i < (num_users * 0.6):
                        access_freq = "WEEKLY"
                        last_access = date.today() - timedelta(days=5)
                    else:
                        access_freq = "MONTHLY"
                        last_access = date.today() - timedelta(days=25)

                    assignment = SubscriptionUserAssignment(
                        assignment_id=uuid.uuid4(),
                        tenant_id=self.tenant_id,
                        subscription_id=subscription.subscription_id,
                        user_identifier=f"USR{user_num:04d}",
                        user_name=f"User {user_num}",
                        user_email=f"user{user_num}@getc.example.com",
                        user_department="Trading" if i % 2 == 0 else "Risk Management",
                        business_unit_id=subscription.business_unit_id,
                        assigned_date=date(2025, 1, 1),
                        removed_date=None,
                        last_access_date=last_access,
                        access_frequency=access_freq,
                        is_primary_user=(i < 2),  # First 2 users are primary
                        created_at=datetime.utcnow(),
                        updated_at=datetime.utcnow()
                    )
                    self.session.add(assignment)
                    assignment_count += 1

        self.session.commit()
        print(f"✅ Created {assignment_count} user assignments")

    def seed_usage_metrics(self):
        """Add sample granular usage metrics"""
        print("\n📈 Seeding Usage Metrics...")

        # Get subscriptions with user assignments
        subscriptions = self.session.query(Subscription).filter_by(tenant_id=self.tenant_id).limit(3).all()

        metric_count = 0
        for subscription in subscriptions:
            # Get user assignments for this subscription
            assignments = self.session.query(SubscriptionUserAssignment).filter_by(
                subscription_id=subscription.subscription_id
            ).limit(5).all()

            # Create daily metrics for the past 30 days
            for day_offset in range(30):
                period_date = date.today() - timedelta(days=day_offset)

                # Subscription-level daily metrics
                daily_logins = Decimal(str(40 + (day_offset % 10)))
                metric = UsageMetric(
                    metric_id=uuid.uuid4(),
                    tenant_id=self.tenant_id,
                    subscription_id=subscription.subscription_id,
                    user_assignment_id=None,
                    metric_type="LOGIN_COUNT",
                    period_type="DAILY",
                    period_date=period_date,
                    metric_value=daily_logins,
                    data_source="SYSTEM_TRACKED",
                    confidence_level="HIGH",
                    confidence_reason="Data tracked automatically by internal monitoring systems with high accuracy.",
                    created_at=datetime.utcnow(),
                    updated_at=datetime.utcnow()
                )
                self.session.add(metric)
                metric_count += 1

                # User-level metrics for first 3 assignments (sample)
                for assignment in assignments[:3]:
                    if assignment.access_frequency in ["DAILY", "WEEKLY"]:
                        user_logins = Decimal(str(2 + (day_offset % 3)))
                        user_metric = UsageMetric(
                            metric_id=uuid.uuid4(),
                            tenant_id=self.tenant_id,
                            subscription_id=subscription.subscription_id,
                            user_assignment_id=assignment.assignment_id,
                            metric_type="LOGIN_COUNT",
                            period_type="DAILY",
                            period_date=period_date,
                            metric_value=user_logins,
                            breakdown_dimension="user",
                            breakdown_value=assignment.user_name,
                            data_source="SYSTEM_TRACKED",
                            confidence_level="HIGH",
                            confidence_reason="User-level tracking from authentication logs.",
                            created_at=datetime.utcnow(),
                            updated_at=datetime.utcnow()
                        )
                        self.session.add(user_metric)
                        metric_count += 1

        self.session.commit()
        print(f"✅ Created {metric_count} usage metrics")

    def run_all(self):
        """Run all seeding operations"""
        print("="*60)
        print("🚀 STARTING COMPREHENSIVE DATA SEEDING")
        print("="*60)

        try:
            self.seed_roles()
            self.seed_commodity_categories_and_commodities()
            self.seed_geography_regions_and_geographies()
            self.seed_data_types()
            self.seed_vendors()
            self.seed_vendor_products()
            self.seed_tenant_and_business_units()
            self.seed_users()
            self.seed_contracts_and_subscriptions()
            self.seed_usage_data()
            self.seed_subscription_user_assignments()
            self.seed_usage_metrics()

            self.session.commit()

            print("\n" + "="*60)
            print("✅ DATA SEEDING COMPLETED SUCCESSFULLY!")
            print("="*60)
            print(f"\n📊 Summary:")
            print(f"   • Tenant: Global Energy Trading Corporation")
            print(f"   • Vendors: {len(self.vendor_mapping)}")
            print(f"   • Products: {len(self.product_mapping)}")
            print(f"   • Commodities: {len(self.commodity_mapping)}")
            print(f"   • Geographies: {len(self.geography_mapping)}")
            print(f"   • Business Units: {len(self.business_unit_mapping)}")
            print(f"   • Users: {len(self.user_mapping)}")
            print(f"   • Contracts: 4")
            print(f"   • Subscriptions: 6")
            print("\n🎯 You can now test the application with realistic data!")
            print("="*60)

        except Exception as e:
            self.session.rollback()
            print(f"\n❌ ERROR: {str(e)}")
            import traceback
            traceback.print_exc()
            sys.exit(1)
        finally:
            self.session.close()


def main():
    """Main entry point"""
    print("\n🌟 Market Intelligence Platform - Data Seeding Script\n")

    response = input("This will populate your database with seed data. Continue? (yes/no): ")
    if response.lower() not in ['yes', 'y']:
        print("❌ Aborted by user")
        sys.exit(0)

    generator = SeedDataGenerator()
    generator.run_all()


if __name__ == "__main__":
    main()
