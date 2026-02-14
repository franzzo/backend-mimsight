"""Seed reference data: Commodity categories/commodities, Geography regions/sub-regions,
Data types, and System roles — all from the ER spec."""

import asyncio
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import settings
from app.core.database import Base
from app.core.logging_config import get_logger, setup_logging
from app.domains.tenants.models import Role
from app.shared.reference_data import (
    Commodity,
    CommodityCategory,
    DataType,
    Geography,
    GeographyRegion,
)

logger = get_logger(__name__)


# ─── Commodity Categories & Commodities ──────────────────────────────────────

COMMODITY_DATA: dict[tuple[str, str], list[tuple[str, str]]] = {
    ("CRUDE_OIL", "Crude Oil"): [
        ("BRENT", "Brent"),
        ("WTI", "WTI"),
        ("DUBAI_OMAN", "Dubai/Oman"),
        ("URALS", "Urals"),
        ("MURBAN", "Murban"),
    ],
    ("REF_PRODUCTS", "Refined Products"): [
        ("GASOLINE", "Gasoline"),
        ("DIESEL_GASOIL", "Diesel/Gasoil"),
        ("JET_FUEL", "Jet Fuel"),
        ("FUEL_OIL", "Fuel Oil"),
        ("NAPHTHA", "Naphtha"),
    ],
    ("NATURAL_GAS", "Natural Gas"): [
        ("HENRY_HUB", "Henry Hub"),
        ("TTF", "TTF"),
        ("JKM", "JKM"),
        ("NBP", "NBP"),
        ("AECO", "AECO"),
    ],
    ("LNG", "LNG"): [
        ("LNG_JKM", "JKM LNG"),
        ("LNG_DES_NWE", "DES NW Europe"),
        ("LNG_DES_SAM", "DES South America"),
    ],
    ("COAL", "Coal"): [
        ("NEWCASTLE", "Newcastle"),
        ("RICHARDS_BAY", "Richards Bay"),
        ("ARA_COAL", "ARA"),
        ("FOB_INDO", "FOB Indonesia"),
    ],
    ("POWER", "Power & Electricity"): [
        ("PJM", "PJM"),
        ("ERCOT", "ERCOT"),
        ("NORD_POOL", "Nord Pool"),
        ("EEX", "EEX"),
    ],
    ("CARBON", "Carbon & Emissions"): [
        ("EU_ETS", "EU ETS"),
        ("UK_ETS", "UK ETS"),
        ("RGGI", "RGGI"),
        ("CCA", "CCA"),
        ("VOL_CREDITS", "Voluntary Credits"),
    ],
    ("PREC_METALS", "Precious Metals"): [
        ("GOLD", "Gold"),
        ("SILVER", "Silver"),
        ("PLATINUM", "Platinum"),
        ("PALLADIUM", "Palladium"),
    ],
    ("BASE_METALS", "Base Metals"): [
        ("COPPER", "Copper"),
        ("ALUMINIUM", "Aluminium"),
        ("ZINC", "Zinc"),
        ("NICKEL", "Nickel"),
        ("LEAD", "Lead"),
        ("TIN", "Tin"),
    ],
    ("STEEL", "Steel & Ferrous"): [
        ("HRC", "HRC"),
        ("CRC", "CRC"),
        ("REBAR", "Rebar"),
        ("IRON_ORE", "Iron Ore"),
        ("COKING_COAL", "Coking Coal"),
        ("SCRAP", "Scrap"),
    ],
    ("MINOR_METALS", "Minor & Battery Metals"): [
        ("LITHIUM", "Lithium"),
        ("COBALT", "Cobalt"),
        ("NICKEL_SULPH", "Nickel Sulphate"),
        ("MANGANESE", "Manganese"),
        ("RARE_EARTHS", "Rare Earths"),
    ],
    ("GRAINS", "Grains & Oilseeds"): [
        ("WHEAT", "Wheat"),
        ("CORN", "Corn"),
        ("SOYBEANS", "Soybeans"),
        ("RICE", "Rice"),
        ("RAPESEED", "Rapeseed"),
        ("PALM_OIL", "Palm Oil"),
    ],
    ("SOFTS", "Soft Commodities"): [
        ("COFFEE", "Coffee"),
        ("COCOA", "Cocoa"),
        ("SUGAR", "Sugar"),
        ("COTTON", "Cotton"),
        ("RUBBER", "Rubber"),
    ],
    ("LIVESTOCK", "Livestock"): [
        ("LIVE_CATTLE", "Live Cattle"),
        ("LEAN_HOGS", "Lean Hogs"),
        ("FEEDER_CATTLE", "Feeder Cattle"),
    ],
    ("FERTILIZERS", "Fertilizers"): [
        ("UREA", "Urea"),
        ("DAP", "DAP"),
        ("MAP", "MAP"),
        ("MOP", "MOP"),
        ("AMMONIA", "Ammonia"),
        ("PHOSPHATE", "Phosphate"),
    ],
    ("PETROCHEMS", "Petrochemicals"): [
        ("ETHYLENE", "Ethylene"),
        ("PROPYLENE", "Propylene"),
        ("POLYETHYLENE", "Polyethylene"),
        ("PVC", "PVC"),
        ("METHANOL", "Methanol"),
    ],
    ("FX", "Foreign Exchange"): [
        ("FX_MAJOR", "Major Pairs"),
        ("FX_EM", "EM Pairs"),
        ("FX_COMMODITY", "Commodity Currencies"),
    ],
    ("RATES", "Interest Rates"): [
        ("SOFR", "SOFR"),
        ("EURIBOR", "EURIBOR"),
        ("SONIA", "SONIA"),
        ("GOV_BONDS", "Government Bonds"),
        ("IRS_SWAPS", "Interest Rate Swaps"),
    ],
    ("EQUITIES", "Equities"): [
        ("EQ_INDICES", "Indices"),
        ("EQ_SECTOR", "Sector Data"),
        ("EQ_STOCKS", "Single Stocks"),
    ],
    ("CREDIT", "Credit & Fixed Income"): [
        ("CDS", "CDS"),
        ("CORP_BONDS", "Corporate Bonds"),
        ("IG_HY_SPREADS", "IG/HY Spreads"),
    ],
    ("FREIGHT", "Freight & Shipping"): [
        ("BDI", "Baltic Dry Index"),
        ("TANKER_RATES", "Tanker Rates"),
        ("CONTAINER_RATES", "Container Rates"),
    ],
}

# ─── Geography Regions & Sub-Regions ─────────────────────────────────────────

GEOGRAPHY_DATA: dict[tuple[str, str], list[tuple[str, str]]] = {
    ("NAMERICA", "North America"): [
        ("US_GULF", "US Gulf Coast"),
        ("US_MIDWEST", "US Midwest"),
        ("US_WESTCOAST", "US West Coast"),
        ("US_EASTCOAST", "US East Coast"),
        ("CA_WEST", "Canada West"),
        ("CA_EAST", "Canada East"),
    ],
    ("LATAM", "Latin America"): [
        ("BRAZIL", "Brazil"),
        ("ARGENTINA", "Argentina"),
        ("CARIBBEAN", "Caribbean"),
        ("ANDEAN", "Andean"),
        ("CENTRAL_AM", "Central America"),
    ],
    ("NW_EUROPE", "NW Europe"): [
        ("UK", "UK"),
        ("NETHERLANDS", "Netherlands"),
        ("GERMANY", "Germany"),
        ("SCANDINAVIA", "Scandinavia"),
        ("BELGIUM", "Belgium"),
        ("FRANCE", "France"),
    ],
    ("MED_EUROPE", "Med Europe"): [
        ("ITALY", "Italy"),
        ("SPAIN", "Spain"),
        ("GREECE", "Greece"),
        ("TURKEY", "Turkey"),
    ],
    ("CEE", "Central & Eastern Europe"): [
        ("POLAND", "Poland"),
        ("CZECH", "Czech Republic"),
        ("ROMANIA", "Romania"),
        ("HUNGARY", "Hungary"),
        ("BALKANS", "Balkans"),
    ],
    ("CIS", "CIS / FSU"): [
        ("RUSSIA", "Russia"),
        ("KAZAKHSTAN", "Kazakhstan"),
        ("UZBEKISTAN", "Uzbekistan"),
        ("UKRAINE", "Ukraine"),
    ],
    ("MIDDLE_EAST", "Middle East"): [
        ("UAE", "UAE"),
        ("SAUDI", "Saudi Arabia"),
        ("QATAR", "Qatar"),
        ("KUWAIT", "Kuwait"),
        ("OMAN", "Oman"),
        ("IRAQ", "Iraq"),
        ("IRAN", "Iran"),
    ],
    ("AFRICA", "Africa"): [
        ("W_AFRICA", "West Africa"),
        ("E_AFRICA", "East Africa"),
        ("N_AFRICA", "North Africa"),
        ("S_AFRICA", "South Africa"),
    ],
    ("SOUTH_ASIA", "South Asia"): [
        ("INDIA", "India"),
        ("PAKISTAN", "Pakistan"),
        ("BANGLADESH", "Bangladesh"),
    ],
    ("SE_ASIA", "Southeast Asia"): [
        ("SINGAPORE", "Singapore"),
        ("INDONESIA", "Indonesia"),
        ("MALAYSIA", "Malaysia"),
        ("THAILAND", "Thailand"),
        ("VIETNAM", "Vietnam"),
    ],
    ("EAST_ASIA", "East Asia"): [
        ("CHINA", "China"),
        ("JAPAN", "Japan"),
        ("S_KOREA", "South Korea"),
        ("TAIWAN", "Taiwan"),
    ],
    ("OCEANIA", "Oceania"): [
        ("AUSTRALIA", "Australia"),
        ("NEW_ZEALAND", "New Zealand"),
    ],
    ("GLOBAL", "Global"): [
        ("GLOBAL_CROSS", "Cross-regional"),
        ("GLOBAL_BENCH", "Global Benchmarks"),
    ],
}

# ─── Data Types ──────────────────────────────────────────────────────────────

DATA_TYPES: list[tuple[str, str, str]] = [
    ("PRICE_ASSESS", "Price Assessments", "Spot/forward prices, benchmarks"),
    ("PRICE_INDEX", "Price Indices", "Composite indices, basket prices"),
    ("FUNDAMENTALS", "Supply/Demand Fundamentals", "Production, consumption, inventory, trade flow data"),
    ("FORECASTS", "Price & Market Forecasts", "Short/medium/long-term outlook, price forecasts"),
    ("NEWS", "Market News & Commentary", "Breaking news, analysis, market commentary"),
    ("RESEARCH", "Research & Reports", "Deep-dive research, strategy, thematic reports"),
    ("CARGO_TRACK", "Cargo & Vessel Tracking", "AIS-based cargo tracking, vessel movements, trade flows"),
    ("ANALYTICS", "Analytics & Tools", "Dashboards, modelling tools, calculators"),
    ("COMPLIANCE", "Compliance & Regulatory", "Regulation tracking, compliance data, sanctions"),
    ("ESG", "ESG & Sustainability", "Carbon footprint, ESG scores, sustainability metrics"),
    ("REF_DATA", "Reference Data", "Instrument definitions, contract specs, entity data"),
    ("HIST_DATA", "Historical Data", "Time-series archives, historical prices"),
    ("REAL_TIME", "Real-Time Feeds", "Streaming prices, live market data"),
]

# ─── System Roles ────────────────────────────────────────────────────────────

SYSTEM_ROLES: list[tuple[str, str]] = [
    ("PLATFORM_ADMIN", "Internal operations team — full platform access"),
    ("TENANT_ADMIN", "Customer primary administrator — tenant-scoped full access"),
    ("PROCUREMENT_MANAGER", "Runs renewals, negotiations, optimisations — full cost visibility"),
    ("PROCUREMENT_ANALYST", "Supports procurement with research and analysis — full cost visibility"),
    ("FINANCE_REVIEWER", "Reviews cost data and optimisation scenarios — view only"),
    ("EXECUTIVE_VIEWER", "Senior stakeholders — summary dashboards and reports only"),
    ("BUSINESS_UNIT_VIEWER", "Business unit users — see only own unit subscriptions"),
]


async def _seed_commodities(session: AsyncSession) -> None:
    existing = (await session.execute(select(CommodityCategory.category_code))).scalars().all()
    if existing:
        logger.info("Commodity categories already seeded (%d found), skipping", len(existing))
        return

    for (cat_code, cat_name), commodities in COMMODITY_DATA.items():
        cat = CommodityCategory(
            category_id=uuid.uuid4(),
            category_code=cat_code,
            category_name=cat_name,
        )
        session.add(cat)
        for comm_code, comm_name in commodities:
            session.add(Commodity(
                commodity_id=uuid.uuid4(),
                category_id=cat.category_id,
                commodity_name=comm_name,
                commodity_code=comm_code,
                is_system_managed=True,
                tenant_id=None,
            ))
    await session.flush()
    total_comm = sum(len(v) for v in COMMODITY_DATA.values())
    logger.info("Seeded %d commodity categories, %d commodities", len(COMMODITY_DATA), total_comm)


async def _seed_geographies(session: AsyncSession) -> None:
    existing = (await session.execute(select(GeographyRegion.region_code))).scalars().all()
    if existing:
        logger.info("Geography regions already seeded (%d found), skipping", len(existing))
        return

    for (reg_code, reg_name), sub_regions in GEOGRAPHY_DATA.items():
        region = GeographyRegion(
            region_id=uuid.uuid4(),
            region_code=reg_code,
            region_name=reg_name,
        )
        session.add(region)
        for geo_code, geo_name in sub_regions:
            session.add(Geography(
                geography_id=uuid.uuid4(),
                region_id=region.region_id,
                geography_name=geo_name,
                geography_code=geo_code,
            ))
    await session.flush()
    total_geo = sum(len(v) for v in GEOGRAPHY_DATA.values())
    logger.info("Seeded %d geography regions, %d sub-regions", len(GEOGRAPHY_DATA), total_geo)


async def _seed_data_types(session: AsyncSession) -> None:
    existing = (await session.execute(select(DataType.type_code))).scalars().all()
    if existing:
        logger.info("Data types already seeded (%d found), skipping", len(existing))
        return

    for code, name, description in DATA_TYPES:
        session.add(DataType(
            data_type_id=uuid.uuid4(),
            type_code=code,
            type_name=name,
            type_description=description,
        ))
    await session.flush()
    logger.info("Seeded %d data types", len(DATA_TYPES))


async def _seed_roles(session: AsyncSession) -> None:
    existing = (await session.execute(select(Role.role_name))).scalars().all()
    if existing:
        logger.info("Roles already seeded (%d found), skipping", len(existing))
        return

    for name, description in SYSTEM_ROLES:
        session.add(Role(
            role_id=uuid.uuid4(),
            role_name=name,
            role_description=description,
            is_system_role=True,
        ))
    await session.flush()
    logger.info("Seeded %d system roles", len(SYSTEM_ROLES))


async def seed_all() -> None:
    """Run all seed functions."""
    setup_logging()
    engine = create_async_engine(settings.async_database_url)
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    logger.info("Seeding reference data...")
    async with factory() as session:
        async with session.begin():
            await _seed_commodities(session)
            await _seed_geographies(session)
            await _seed_data_types(session)
            await _seed_roles(session)
    await engine.dispose()
    logger.info("Seeding complete")


if __name__ == "__main__":
    asyncio.run(seed_all())
