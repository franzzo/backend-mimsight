"""Create taxonomy_market_hubs table and seed all 153 market hub entries.

Introduces the Market Hub taxonomy dimension — a unified classification
covering commodity pricing hubs and financial market exchanges/benchmarks.
Intended to replace the role of taxonomy_geographic_markets for product
market coverage classification. taxonomy_geographic_markets is NOT removed
here; re-wiring of product_market_coverages is deferred to a later migration.

Tier-1 taxonomy seed data per backend/CLAUDE.md Three-tier Data Architecture.

Domain split:   Commodities (96 entries) + Financial Markets (57 entries)
Sectors (commodities):  Crude Oil, Natural Gas, LNG Markets, Power & Electricity,
                         Carbon & Emissions, Metals, Agriculture & Softs,
                         Chemicals & Petrochemicals, Fertilizers, Steel & Iron Ore,
                         Freight & Shipping, Geographic Markets
Sectors (financial):    Equity Markets, Fixed Income, FX & Currencies,
                         Interest Rate Markets, Equity Derivatives & Volatility,
                         Credit Markets, Fund & Investment Data, Money Markets,
                         Market Indices & Benchmarks, Alternative & Digital Assets
Hub types:      Price Benchmark, Exchange, Trading Hub, Market Zone,
                Geographic Region, Price Index

Revision ID: p150a1b2c3d4e5
Revises:     p149a1b2c3d4e5
Create Date: 2026-06-07
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p150a1b2c3d4e5"
down_revision: str | tuple | None = "p149a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None

_INSERT_COLS = """(id, code, label, exchange_mic, domain, sector, hub_type,
                   region_code, display_order, is_active, created_at, updated_at)"""


def upgrade() -> None:
    # ── DDL ────────────────────────────────────────────────────────────────
    op.execute(sa.text("""
        CREATE TABLE taxonomy_market_hubs (
            id            UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
            code          VARCHAR(100) NOT NULL UNIQUE,
            label         VARCHAR(255) NOT NULL,
            short_label   VARCHAR(80),
            domain        VARCHAR(50)  NOT NULL
                              CHECK (domain IN ('Commodities', 'Financial Markets')),
            sector        VARCHAR(100) NOT NULL,
            hub_type      VARCHAR(50)  NOT NULL
                              CHECK (hub_type IN (
                                  'Price Benchmark', 'Exchange', 'Trading Hub',
                                  'Market Zone', 'Geographic Region', 'Price Index')),
            region_code   VARCHAR(100) NOT NULL REFERENCES taxonomy_regions(code),
            description   TEXT,
            exchange_mic  VARCHAR(10),
            aliases       JSONB,
            display_order INTEGER      NOT NULL DEFAULT 0,
            is_active     BOOLEAN      NOT NULL DEFAULT TRUE,
            deleted_at    TIMESTAMPTZ,
            created_at    TIMESTAMPTZ  NOT NULL DEFAULT now(),
            updated_at    TIMESTAMPTZ  NOT NULL DEFAULT now()
        )
    """))
    op.execute(sa.text("CREATE INDEX ix_tmh_domain   ON taxonomy_market_hubs (domain)"))
    op.execute(sa.text("CREATE INDEX ix_tmh_sector   ON taxonomy_market_hubs (sector)"))
    op.execute(sa.text("CREATE INDEX ix_tmh_region   ON taxonomy_market_hubs (region_code)"))
    op.execute(sa.text("CREATE INDEX ix_tmh_hub_type ON taxonomy_market_hubs (hub_type)"))

    # ── Seed: Crude Oil — Benchmarks & Grade Hubs (16) ─────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_market_hubs
            (id, code, label, exchange_mic, domain, sector, hub_type,
             region_code, display_order, is_active, created_at, updated_at)
        VALUES
            (gen_random_uuid(),'NORTH_SEA_DATED_BRENT','North Sea / Dated Brent',NULL,'Commodities','Crude Oil','Price Benchmark','EUROPE',10,true,now(),now()),
            (gen_random_uuid(),'CUSHING_WTI','Cushing / WTI',NULL,'Commodities','Crude Oil','Price Benchmark','NORTH_AMERICA',20,true,now(),now()),
            (gen_random_uuid(),'DUBAI_OMAN_CRUDE','Dubai / Oman Crude',NULL,'Commodities','Crude Oil','Price Benchmark','MIDDLE_EAST',30,true,now(),now()),
            (gen_random_uuid(),'URALS_CRUDE','Urals Crude',NULL,'Commodities','Crude Oil','Price Benchmark','CIS_RUSSIA',40,true,now(),now()),
            (gen_random_uuid(),'ESPO_CRUDE','ESPO Crude',NULL,'Commodities','Crude Oil','Price Benchmark','CIS_RUSSIA',50,true,now(),now()),
            (gen_random_uuid(),'IRAQ_BASRA','Iraq / Basra',NULL,'Commodities','Crude Oil','Price Benchmark','MIDDLE_EAST',60,true,now(),now()),
            (gen_random_uuid(),'KIRKUK_KURDISTAN','Kirkuk / Kurdistan',NULL,'Commodities','Crude Oil','Price Benchmark','MIDDLE_EAST',70,true,now(),now()),
            (gen_random_uuid(),'MARS_CRUDE_ASCI','Mars Crude / ASCI',NULL,'Commodities','Crude Oil','Price Benchmark','NORTH_AMERICA',80,true,now(),now()),
            (gen_random_uuid(),'WESTERN_CANADIAN_SELECT','Western Canadian Select (WCS)',NULL,'Commodities','Crude Oil','Price Benchmark','NORTH_AMERICA',90,true,now(),now()),
            (gen_random_uuid(),'BAKKEN_CRUDE','Bakken Crude',NULL,'Commodities','Crude Oil','Price Benchmark','NORTH_AMERICA',100,true,now(),now()),
            (gen_random_uuid(),'EAGLE_FORD_LIGHT_SWEET','Eagle Ford / US Light Sweet Export',NULL,'Commodities','Crude Oil','Price Benchmark','NORTH_AMERICA',110,true,now(),now()),
            (gen_random_uuid(),'BONNY_LIGHT_NIGERIA','Bonny Light / Nigeria',NULL,'Commodities','Crude Oil','Price Benchmark','AFRICA',120,true,now(),now()),
            (gen_random_uuid(),'ANGOLAN_CRUDE','Angolan Crude',NULL,'Commodities','Crude Oil','Price Benchmark','AFRICA',130,true,now(),now()),
            (gen_random_uuid(),'LIBYA_ES_SIDER','Libya / Es Sider',NULL,'Commodities','Crude Oil','Price Benchmark','AFRICA',140,true,now(),now()),
            (gen_random_uuid(),'CPC_BLEND_CASPIAN','CPC Blend / Caspian',NULL,'Commodities','Crude Oil','Price Benchmark','CIS_RUSSIA',150,true,now(),now()),
            (gen_random_uuid(),'AZERI_LIGHT_BTC','Azeri Light / BTC Crude',NULL,'Commodities','Crude Oil','Price Benchmark','CIS_RUSSIA',160,true,now(),now())
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Seed: Natural Gas — Hubs (10) ───────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_market_hubs
            (id, code, label, exchange_mic, domain, sector, hub_type,
             region_code, display_order, is_active, created_at, updated_at)
        VALUES
            (gen_random_uuid(),'HENRY_HUB','Henry Hub',NULL,'Commodities','Natural Gas','Trading Hub','NORTH_AMERICA',170,true,now(),now()),
            (gen_random_uuid(),'TTF','TTF (European Gas Hub)',NULL,'Commodities','Natural Gas','Trading Hub','EUROPE',180,true,now(),now()),
            (gen_random_uuid(),'NBP','NBP (UK Gas Hub)',NULL,'Commodities','Natural Gas','Trading Hub','EUROPE',190,true,now(),now()),
            (gen_random_uuid(),'THE_TRADING_HUB_EUROPE','THE / Trading Hub Europe',NULL,'Commodities','Natural Gas','Trading Hub','EUROPE',200,true,now(),now()),
            (gen_random_uuid(),'PSV_ITALIAN_GAS','PSV (Italian Gas Hub)',NULL,'Commodities','Natural Gas','Trading Hub','EUROPE',210,true,now(),now()),
            (gen_random_uuid(),'PEG_FRENCH_GAS','PEG (French Gas Hub)',NULL,'Commodities','Natural Gas','Trading Hub','EUROPE',220,true,now(),now()),
            (gen_random_uuid(),'CEGH_CENTRAL_EUROPE_GAS','CEGH (Central European Gas Hub)',NULL,'Commodities','Natural Gas','Trading Hub','EUROPE',230,true,now(),now()),
            (gen_random_uuid(),'ZEEBRUGGE_GAS','Zeebrugge (Belgium Gas Hub)',NULL,'Commodities','Natural Gas','Trading Hub','EUROPE',240,true,now(),now()),
            (gen_random_uuid(),'WAHA_HUB_PERMIAN','Waha Hub (Permian Basin Gas)',NULL,'Commodities','Natural Gas','Trading Hub','NORTH_AMERICA',250,true,now(),now()),
            (gen_random_uuid(),'APPALACHIAN_GAS','Appalachian Gas / Eastern Gas South',NULL,'Commodities','Natural Gas','Trading Hub','NORTH_AMERICA',260,true,now(),now())
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Seed: LNG — Markets & Price Markers (7) ─────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_market_hubs
            (id, code, label, exchange_mic, domain, sector, hub_type,
             region_code, display_order, is_active, created_at, updated_at)
        VALUES
            (gen_random_uuid(),'JKM','JKM (Asian LNG)',NULL,'Commodities','LNG Markets','Price Benchmark','ASIA_PACIFIC',270,true,now(),now()),
            (gen_random_uuid(),'WIM_WEST_INDIA','WIM (West India Marker)',NULL,'Commodities','LNG Markets','Price Benchmark','ASIA_PACIFIC',280,true,now(),now()),
            (gen_random_uuid(),'GCM_US_GULF_LNG','GCM (US Gulf Coast LNG)',NULL,'Commodities','LNG Markets','Price Benchmark','NORTH_AMERICA',290,true,now(),now()),
            (gen_random_uuid(),'NWE_MARKER_LNG','NWE Marker (Northwest Europe LNG)',NULL,'Commodities','LNG Markets','Price Benchmark','EUROPE',300,true,now(),now()),
            (gen_random_uuid(),'MIDDLE_EAST_LNG_QATAR','Middle East LNG / Qatar',NULL,'Commodities','LNG Markets','Geographic Region','MIDDLE_EAST',310,true,now(),now()),
            (gen_random_uuid(),'AUSTRALIA_PACIFIC_LNG','Australia / Pacific LNG',NULL,'Commodities','LNG Markets','Geographic Region','ASIA_PACIFIC',320,true,now(),now()),
            (gen_random_uuid(),'EAST_AFRICA_LNG_MOZAMBIQUE','East Africa LNG / Mozambique',NULL,'Commodities','LNG Markets','Geographic Region','AFRICA',330,true,now(),now())
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Seed: Power & Electricity — Market Zones (9) ────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_market_hubs
            (id, code, label, exchange_mic, domain, sector, hub_type,
             region_code, display_order, is_active, created_at, updated_at)
        VALUES
            (gen_random_uuid(),'PJM_POWER','PJM (US Mid-Atlantic Power)',NULL,'Commodities','Power & Electricity','Market Zone','NORTH_AMERICA',340,true,now(),now()),
            (gen_random_uuid(),'ERCOT_POWER','ERCOT (Texas Power)',NULL,'Commodities','Power & Electricity','Market Zone','NORTH_AMERICA',350,true,now(),now()),
            (gen_random_uuid(),'CAISO_POWER','CAISO (California Power)',NULL,'Commodities','Power & Electricity','Market Zone','NORTH_AMERICA',360,true,now(),now()),
            (gen_random_uuid(),'MISO_POWER','MISO (US Midwest Power)',NULL,'Commodities','Power & Electricity','Market Zone','NORTH_AMERICA',370,true,now(),now()),
            (gen_random_uuid(),'NYISO_POWER','NYISO (New York Power)',NULL,'Commodities','Power & Electricity','Market Zone','NORTH_AMERICA',380,true,now(),now()),
            (gen_random_uuid(),'ISO_NE_POWER','ISO-NE (New England Power)',NULL,'Commodities','Power & Electricity','Market Zone','NORTH_AMERICA',390,true,now(),now()),
            (gen_random_uuid(),'SPP_POWER','SPP (US Great Plains Power)',NULL,'Commodities','Power & Electricity','Market Zone','NORTH_AMERICA',400,true,now(),now()),
            (gen_random_uuid(),'NORD_POOL_NORDIC','Nord Pool / Nordic Power',NULL,'Commodities','Power & Electricity','Market Zone','EUROPE',410,true,now(),now()),
            (gen_random_uuid(),'EPEX_EEX_POWER','EPEX Spot / EEX (Central Europe Power)',NULL,'Commodities','Power & Electricity','Market Zone','EUROPE',420,true,now(),now())
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Seed: Carbon & Emissions Markets (4) ────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_market_hubs
            (id, code, label, exchange_mic, domain, sector, hub_type,
             region_code, display_order, is_active, created_at, updated_at)
        VALUES
            (gen_random_uuid(),'EU_ETS','EU ETS (European Carbon)',NULL,'Commodities','Carbon & Emissions','Price Benchmark','EUROPE',430,true,now(),now()),
            (gen_random_uuid(),'CALIFORNIA_CARB','California Cap-and-Trade (CARB)',NULL,'Commodities','Carbon & Emissions','Market Zone','NORTH_AMERICA',440,true,now(),now()),
            (gen_random_uuid(),'RGGI_US_NORTHEAST','RGGI (US Northeast Carbon)',NULL,'Commodities','Carbon & Emissions','Market Zone','NORTH_AMERICA',450,true,now(),now()),
            (gen_random_uuid(),'VOLUNTARY_CARBON_VCM','Voluntary Carbon Markets (VCM)',NULL,'Commodities','Carbon & Emissions','Price Benchmark','GLOBAL',460,true,now(),now())
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Seed: Metals — Exchanges & Hubs (8) ─────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_market_hubs
            (id, code, label, exchange_mic, domain, sector, hub_type,
             region_code, display_order, is_active, created_at, updated_at)
        VALUES
            (gen_random_uuid(),'LME','London Metal Exchange (LME)','XLME','Commodities','Metals','Exchange','EUROPE',470,true,now(),now()),
            (gen_random_uuid(),'COMEX','COMEX (CME Metals)','XCEC','Commodities','Metals','Exchange','NORTH_AMERICA',480,true,now(),now()),
            (gen_random_uuid(),'NYMEX','NYMEX (CME Energy)','XNYM','Commodities','Metals','Exchange','NORTH_AMERICA',490,true,now(),now()),
            (gen_random_uuid(),'SHFE_SHANGHAI','SHFE Shanghai',NULL,'Commodities','Metals','Exchange','ASIA_PACIFIC',500,true,now(),now()),
            (gen_random_uuid(),'DCE_DALIAN','DCE Dalian',NULL,'Commodities','Metals','Exchange','ASIA_PACIFIC',510,true,now(),now()),
            (gen_random_uuid(),'SGE_SHANGHAI_GOLD','Shanghai Gold Exchange (SGE)',NULL,'Commodities','Metals','Exchange','ASIA_PACIFIC',520,true,now(),now()),
            (gen_random_uuid(),'MCX_INDIA','MCX India',NULL,'Commodities','Metals','Exchange','ASIA_PACIFIC',530,true,now(),now()),
            (gen_random_uuid(),'TOCOM_JPX_OSAKA','TOCOM / JPX Osaka',NULL,'Commodities','Metals','Exchange','ASIA_PACIFIC',540,true,now(),now())
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Seed: Agriculture, Grains & Softs (6) ───────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_market_hubs
            (id, code, label, exchange_mic, domain, sector, hub_type,
             region_code, display_order, is_active, created_at, updated_at)
        VALUES
            (gen_random_uuid(),'CBOT_CHICAGO','CBOT Chicago','XCBT','Commodities','Agriculture & Softs','Exchange','NORTH_AMERICA',550,true,now(),now()),
            (gen_random_uuid(),'ICE_FUTURES_SOFTS','ICE Futures (Softs)',NULL,'Commodities','Agriculture & Softs','Exchange','GLOBAL',560,true,now(),now()),
            (gen_random_uuid(),'ZCE_ZHENGZHOU','ZCE Zhengzhou',NULL,'Commodities','Agriculture & Softs','Exchange','ASIA_PACIFIC',570,true,now(),now()),
            (gen_random_uuid(),'BURSA_MALAYSIA_BMD','Bursa Malaysia / BMD (Palm Oil)',NULL,'Commodities','Agriculture & Softs','Exchange','ASIA_PACIFIC',580,true,now(),now()),
            (gen_random_uuid(),'BLACK_SEA_GRAINS','Black Sea (Grains)',NULL,'Commodities','Agriculture & Softs','Price Benchmark','EUROPE',590,true,now(),now()),
            (gen_random_uuid(),'US_GULF_NOLA_GRAINS','US Gulf NOLA (Grain Exports)',NULL,'Commodities','Agriculture & Softs','Trading Hub','NORTH_AMERICA',600,true,now(),now())
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Seed: Chemicals & Petrochemicals (7) ────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_market_hubs
            (id, code, label, exchange_mic, domain, sector, hub_type,
             region_code, display_order, is_active, created_at, updated_at)
        VALUES
            (gen_random_uuid(),'NW_EUROPE_CHEMICALS','Northwest Europe Chemicals',NULL,'Commodities','Chemicals & Petrochemicals','Market Zone','EUROPE',610,true,now(),now()),
            (gen_random_uuid(),'ASIAN_PETROCHEM_NE_ASIA','Asian Petrochemicals (NE Asia)',NULL,'Commodities','Chemicals & Petrochemicals','Market Zone','ASIA_PACIFIC',620,true,now(),now()),
            (gen_random_uuid(),'SE_ASIA_PETROCHEM','Southeast Asia Petrochemicals',NULL,'Commodities','Chemicals & Petrochemicals','Market Zone','ASIA_PACIFIC',630,true,now(),now()),
            (gen_random_uuid(),'MIDDLE_EAST_PETROCHEM','Middle East Petrochemicals',NULL,'Commodities','Chemicals & Petrochemicals','Market Zone','MIDDLE_EAST',640,true,now(),now()),
            (gen_random_uuid(),'US_GULF_PETROCHEM','US Gulf Coast Petrochemicals',NULL,'Commodities','Chemicals & Petrochemicals','Market Zone','NORTH_AMERICA',650,true,now(),now()),
            (gen_random_uuid(),'MONT_BELVIEU_NGL','Mont Belvieu (US NGL / Ethane Hub)',NULL,'Commodities','Chemicals & Petrochemicals','Trading Hub','NORTH_AMERICA',660,true,now(),now()),
            (gen_random_uuid(),'ARA_HUB_ROTTERDAM','ARA Hub / Rotterdam (Oil Products)',NULL,'Commodities','Chemicals & Petrochemicals','Trading Hub','EUROPE',670,true,now(),now())
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Seed: Fertilizers (3) ───────────────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_market_hubs
            (id, code, label, exchange_mic, domain, sector, hub_type,
             region_code, display_order, is_active, created_at, updated_at)
        VALUES
            (gen_random_uuid(),'MIDDLE_EAST_UREA_FOB','Middle East Urea (FOB)',NULL,'Commodities','Fertilizers','Price Benchmark','MIDDLE_EAST',680,true,now(),now()),
            (gen_random_uuid(),'BLACK_SEA_FERTILIZER','Black Sea Fertilizer',NULL,'Commodities','Fertilizers','Price Benchmark','EUROPE',690,true,now(),now()),
            (gen_random_uuid(),'US_NOLA_CORN_BELT_FERTILIZER','US NOLA / Corn Belt Fertilizer',NULL,'Commodities','Fertilizers','Price Benchmark','NORTH_AMERICA',700,true,now(),now())
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Seed: Steel & Iron Ore (3) ──────────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_market_hubs
            (id, code, label, exchange_mic, domain, sector, hub_type,
             region_code, display_order, is_active, created_at, updated_at)
        VALUES
            (gen_random_uuid(),'CFR_CHINA_IRON_ORE_IODEX','CFR China (Iron Ore / IODEX)',NULL,'Commodities','Steel & Iron Ore','Price Benchmark','ASIA_PACIFIC',710,true,now(),now()),
            (gen_random_uuid(),'US_MIDWEST_HRC_STEEL','US Midwest HRC (Steel)',NULL,'Commodities','Steel & Iron Ore','Price Benchmark','NORTH_AMERICA',720,true,now(),now()),
            (gen_random_uuid(),'CFR_TURKEY_STEEL_SCRAP','CFR Turkey (Steel Scrap)',NULL,'Commodities','Steel & Iron Ore','Price Benchmark','EUROPE',730,true,now(),now())
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Seed: Freight & Shipping (5) ────────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_market_hubs
            (id, code, label, exchange_mic, domain, sector, hub_type,
             region_code, display_order, is_active, created_at, updated_at)
        VALUES
            (gen_random_uuid(),'GLOBAL_SHIPPING_FREIGHT','Global Shipping / Freight',NULL,'Commodities','Freight & Shipping','Geographic Region','GLOBAL',740,true,now(),now()),
            (gen_random_uuid(),'BALTIC_DRY_FREIGHT_BDI','Baltic Dry Freight (BDI)',NULL,'Commodities','Freight & Shipping','Price Index','EUROPE',750,true,now(),now()),
            (gen_random_uuid(),'VLCC_TANKER_ROUTES','VLCC Tanker Routes (Crude)',NULL,'Commodities','Freight & Shipping','Price Benchmark','GLOBAL',760,true,now(),now()),
            (gen_random_uuid(),'CLEAN_TANKER_ROUTES','Clean Tanker Routes (Products)',NULL,'Commodities','Freight & Shipping','Price Benchmark','GLOBAL',770,true,now(),now()),
            (gen_random_uuid(),'BALTIC_LNG_FREIGHT','Baltic LNG Freight',NULL,'Commodities','Freight & Shipping','Price Index','EUROPE',780,true,now(),now())
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Seed: Geographic Markets — Country / Region (18) ────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_market_hubs
            (id, code, label, exchange_mic, domain, sector, hub_type,
             region_code, display_order, is_active, created_at, updated_at)
        VALUES
            (gen_random_uuid(),'BRAZIL','Brazil',NULL,'Commodities','Geographic Markets','Geographic Region','LATIN_AMERICA',790,true,now(),now()),
            (gen_random_uuid(),'CHINA','China',NULL,'Commodities','Geographic Markets','Geographic Region','ASIA_PACIFIC',800,true,now(),now()),
            (gen_random_uuid(),'INDIA','India',NULL,'Commodities','Geographic Markets','Geographic Region','ASIA_PACIFIC',810,true,now(),now()),
            (gen_random_uuid(),'JAPAN','Japan',NULL,'Commodities','Geographic Markets','Geographic Region','ASIA_PACIFIC',820,true,now(),now()),
            (gen_random_uuid(),'SOUTH_KOREA','South Korea',NULL,'Commodities','Geographic Markets','Geographic Region','ASIA_PACIFIC',830,true,now(),now()),
            (gen_random_uuid(),'SINGAPORE','Singapore',NULL,'Commodities','Geographic Markets','Geographic Region','ASIA_PACIFIC',840,true,now(),now()),
            (gen_random_uuid(),'SAUDI_ARABIA','Saudi Arabia',NULL,'Commodities','Geographic Markets','Geographic Region','MIDDLE_EAST',850,true,now(),now()),
            (gen_random_uuid(),'UAE_ABU_DHABI','UAE / Abu Dhabi',NULL,'Commodities','Geographic Markets','Geographic Region','MIDDLE_EAST',860,true,now(),now()),
            (gen_random_uuid(),'WEST_AFRICA','West Africa',NULL,'Commodities','Geographic Markets','Geographic Region','AFRICA',870,true,now(),now()),
            (gen_random_uuid(),'NORTH_AFRICA','North Africa',NULL,'Commodities','Geographic Markets','Geographic Region','AFRICA',880,true,now(),now()),
            (gen_random_uuid(),'MEDITERRANEAN','Mediterranean',NULL,'Commodities','Geographic Markets','Geographic Region','EUROPE',890,true,now(),now()),
            (gen_random_uuid(),'COLOMBIA','Colombia',NULL,'Commodities','Geographic Markets','Geographic Region','LATIN_AMERICA',900,true,now(),now()),
            (gen_random_uuid(),'MEXICO','Mexico',NULL,'Commodities','Geographic Markets','Geographic Region','LATIN_AMERICA',910,true,now(),now()),
            (gen_random_uuid(),'CANADA_ALBERTA','Canada / Alberta',NULL,'Commodities','Geographic Markets','Geographic Region','NORTH_AMERICA',920,true,now(),now()),
            (gen_random_uuid(),'KAZAKHSTAN_CASPIAN','Kazakhstan / Caspian',NULL,'Commodities','Geographic Markets','Geographic Region','CIS_RUSSIA',930,true,now(),now()),
            (gen_random_uuid(),'TURKEY','Turkey',NULL,'Commodities','Geographic Markets','Geographic Region','EUROPE',940,true,now(),now()),
            (gen_random_uuid(),'SOUTHEAST_ASIA_REGIONAL','Southeast Asia (Regional)',NULL,'Commodities','Geographic Markets','Geographic Region','ASIA_PACIFIC',950,true,now(),now()),
            (gen_random_uuid(),'US_GULF_COAST','US Gulf Coast',NULL,'Commodities','Geographic Markets','Geographic Region','NORTH_AMERICA',960,true,now(),now())
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Seed: Equity Markets — Exchanges & Regions (14) ─────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_market_hubs
            (id, code, label, exchange_mic, domain, sector, hub_type,
             region_code, display_order, is_active, created_at, updated_at)
        VALUES
            (gen_random_uuid(),'NYSE','NYSE (US Equities)','XNYS','Financial Markets','Equity Markets','Exchange','NORTH_AMERICA',970,true,now(),now()),
            (gen_random_uuid(),'NASDAQ','NASDAQ (US)','XNAS','Financial Markets','Equity Markets','Exchange','NORTH_AMERICA',980,true,now(),now()),
            (gen_random_uuid(),'LSE','London Stock Exchange (LSE)','XLON','Financial Markets','Equity Markets','Exchange','EUROPE',990,true,now(),now()),
            (gen_random_uuid(),'EURONEXT','Euronext (Pan-European)',NULL,'Financial Markets','Equity Markets','Exchange','EUROPE',1000,true,now(),now()),
            (gen_random_uuid(),'DEUTSCHE_BOERSE_XETRA','Deutsche Boerse / Xetra','XETR','Financial Markets','Equity Markets','Exchange','EUROPE',1010,true,now(),now()),
            (gen_random_uuid(),'JPX_TSE','JPX / Tokyo Stock Exchange','XTKS','Financial Markets','Equity Markets','Exchange','ASIA_PACIFIC',1020,true,now(),now()),
            (gen_random_uuid(),'HKEX','HKEX (Hong Kong Equities)','XHKG','Financial Markets','Equity Markets','Exchange','ASIA_PACIFIC',1030,true,now(),now()),
            (gen_random_uuid(),'SSE_SZSE_CHINA_ASHARES','SSE / SZSE (China A-Shares)',NULL,'Financial Markets','Equity Markets','Exchange','ASIA_PACIFIC',1040,true,now(),now()),
            (gen_random_uuid(),'SGX_EQUITIES','SGX Equities (Singapore)','XSES','Financial Markets','Equity Markets','Exchange','ASIA_PACIFIC',1050,true,now(),now()),
            (gen_random_uuid(),'ASX','ASX (Australia)','XASX','Financial Markets','Equity Markets','Exchange','ASIA_PACIFIC',1060,true,now(),now()),
            (gen_random_uuid(),'KRX','KRX (Korea Exchange)','XKRX','Financial Markets','Equity Markets','Exchange','ASIA_PACIFIC',1070,true,now(),now()),
            (gen_random_uuid(),'BSE_NSE_INDIA','BSE / NSE (India Equities)',NULL,'Financial Markets','Equity Markets','Exchange','ASIA_PACIFIC',1080,true,now(),now()),
            (gen_random_uuid(),'TSX_CANADA','TSX (Canada Equities)','XTSE','Financial Markets','Equity Markets','Exchange','NORTH_AMERICA',1090,true,now(),now()),
            (gen_random_uuid(),'B3_BRAZIL','B3 (Brazil Equities)','BVMF','Financial Markets','Equity Markets','Exchange','LATIN_AMERICA',1100,true,now(),now())
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Seed: Fixed Income Markets (9) ──────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_market_hubs
            (id, code, label, exchange_mic, domain, sector, hub_type,
             region_code, display_order, is_active, created_at, updated_at)
        VALUES
            (gen_random_uuid(),'US_TREASURIES','US Treasuries',NULL,'Financial Markets','Fixed Income','Price Benchmark','NORTH_AMERICA',1110,true,now(),now()),
            (gen_random_uuid(),'UK_GILTS','UK Gilts',NULL,'Financial Markets','Fixed Income','Price Benchmark','EUROPE',1120,true,now(),now()),
            (gen_random_uuid(),'GERMAN_BUNDS_EUROZONE','German Bunds / Eurozone Sovereigns',NULL,'Financial Markets','Fixed Income','Price Benchmark','EUROPE',1130,true,now(),now()),
            (gen_random_uuid(),'JAPAN_GOVT_BONDS_JGB','Japan Government Bonds (JGBs)',NULL,'Financial Markets','Fixed Income','Price Benchmark','ASIA_PACIFIC',1140,true,now(),now()),
            (gen_random_uuid(),'EM_BONDS_USD','EM Bonds (USD-Denominated)',NULL,'Financial Markets','Fixed Income','Price Benchmark','GLOBAL',1150,true,now(),now()),
            (gen_random_uuid(),'EM_BONDS_LOCAL_CURRENCY','EM Bonds (Local Currency)',NULL,'Financial Markets','Fixed Income','Price Benchmark','GLOBAL',1160,true,now(),now()),
            (gen_random_uuid(),'US_CORPORATE_BONDS_IG','US Corporate Bonds (Investment Grade)',NULL,'Financial Markets','Fixed Income','Price Benchmark','NORTH_AMERICA',1170,true,now(),now()),
            (gen_random_uuid(),'US_HIGH_YIELD_LEVERAGED_LOANS','US High Yield / Leveraged Loans',NULL,'Financial Markets','Fixed Income','Price Benchmark','NORTH_AMERICA',1180,true,now(),now()),
            (gen_random_uuid(),'EUROPEAN_CORPORATE_BONDS','European Corporate Bonds',NULL,'Financial Markets','Fixed Income','Price Benchmark','EUROPE',1190,true,now(),now())
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Seed: FX & Currency Markets (5) ─────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_market_hubs
            (id, code, label, exchange_mic, domain, sector, hub_type,
             region_code, display_order, is_active, created_at, updated_at)
        VALUES
            (gen_random_uuid(),'G10_FX_MAJOR_PAIRS','G10 FX (Major Pairs)',NULL,'Financial Markets','FX & Currencies','Trading Hub','GLOBAL',1200,true,now(),now()),
            (gen_random_uuid(),'EM_FX','Emerging Market FX',NULL,'Financial Markets','FX & Currencies','Market Zone','GLOBAL',1210,true,now(),now()),
            (gen_random_uuid(),'CNY_RENMINBI_CNH','CNY / Renminbi (Onshore + Offshore CNH)',NULL,'Financial Markets','FX & Currencies','Market Zone','ASIA_PACIFIC',1220,true,now(),now()),
            (gen_random_uuid(),'NON_DELIVERABLE_FORWARDS_NDF','Non-Deliverable Forwards (NDFs)',NULL,'Financial Markets','FX & Currencies','Market Zone','GLOBAL',1230,true,now(),now()),
            (gen_random_uuid(),'FX_OPTIONS_VOLATILITY','FX Options & Volatility Surfaces',NULL,'Financial Markets','FX & Currencies','Price Benchmark','GLOBAL',1240,true,now(),now())
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Seed: Interest Rate Markets (5) ─────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_market_hubs
            (id, code, label, exchange_mic, domain, sector, hub_type,
             region_code, display_order, is_active, created_at, updated_at)
        VALUES
            (gen_random_uuid(),'SOFR_USD','SOFR (US Dollar Rate Benchmark)',NULL,'Financial Markets','Interest Rate Markets','Price Benchmark','NORTH_AMERICA',1250,true,now(),now()),
            (gen_random_uuid(),'EURIBOR_ESTR','EURIBOR / ESTR (Euro Rate Benchmarks)',NULL,'Financial Markets','Interest Rate Markets','Price Benchmark','EUROPE',1260,true,now(),now()),
            (gen_random_uuid(),'SONIA_GBP','SONIA (UK Sterling Rate Benchmark)',NULL,'Financial Markets','Interest Rate Markets','Price Benchmark','EUROPE',1270,true,now(),now()),
            (gen_random_uuid(),'TONAR_JPY','TONAR (Japan Rate Benchmark)',NULL,'Financial Markets','Interest Rate Markets','Price Benchmark','ASIA_PACIFIC',1280,true,now(),now()),
            (gen_random_uuid(),'INTEREST_RATE_INFLATION_SWAPS','Interest Rate Swaps / Inflation Swaps',NULL,'Financial Markets','Interest Rate Markets','Price Benchmark','GLOBAL',1290,true,now(),now())
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Seed: Equity Derivatives & Volatility (4) ───────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_market_hubs
            (id, code, label, exchange_mic, domain, sector, hub_type,
             region_code, display_order, is_active, created_at, updated_at)
        VALUES
            (gen_random_uuid(),'CBOE_VIX','CBOE (VIX / US Equity Options)','XCBO','Financial Markets','Equity Derivatives & Volatility','Exchange','NORTH_AMERICA',1300,true,now(),now()),
            (gen_random_uuid(),'EUREX','Eurex (European Equity & Rate Derivatives)','XEUR','Financial Markets','Equity Derivatives & Volatility','Exchange','EUROPE',1310,true,now(),now()),
            (gen_random_uuid(),'EQUITY_INDEX_FUTURES_GLOBAL','Equity Index Futures (Global)',NULL,'Financial Markets','Equity Derivatives & Volatility','Price Benchmark','GLOBAL',1320,true,now(),now()),
            (gen_random_uuid(),'STRUCTURED_PRODUCTS_EQUITY_LINKED','Structured Products / Equity-Linked',NULL,'Financial Markets','Equity Derivatives & Volatility','Market Zone','GLOBAL',1330,true,now(),now())
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Seed: Credit Markets (5) ────────────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_market_hubs
            (id, code, label, exchange_mic, domain, sector, hub_type,
             region_code, display_order, is_active, created_at, updated_at)
        VALUES
            (gen_random_uuid(),'CDS_CDX_US','CDS / CDX (US Credit Default Swaps)',NULL,'Financial Markets','Credit Markets','Price Benchmark','NORTH_AMERICA',1340,true,now(),now()),
            (gen_random_uuid(),'ITRAXX_EUROPEAN_CDS','iTraxx (European Credit Default Swaps)',NULL,'Financial Markets','Credit Markets','Price Benchmark','EUROPE',1350,true,now(),now()),
            (gen_random_uuid(),'EM_SOVEREIGN_CREDIT_CDS','EM Sovereign Credit (CDS)',NULL,'Financial Markets','Credit Markets','Price Benchmark','GLOBAL',1360,true,now(),now()),
            (gen_random_uuid(),'STRUCTURED_CREDIT_ABS_MBS_CLO','Structured Credit (ABS / MBS / CLO)',NULL,'Financial Markets','Credit Markets','Price Benchmark','GLOBAL',1370,true,now(),now()),
            (gen_random_uuid(),'LEVERAGED_FINANCE_PRIVATE_CREDIT','Leveraged Finance & Private Credit',NULL,'Financial Markets','Credit Markets','Price Benchmark','GLOBAL',1380,true,now(),now())
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Seed: Fund & Investment Data (5) ────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_market_hubs
            (id, code, label, exchange_mic, domain, sector, hub_type,
             region_code, display_order, is_active, created_at, updated_at)
        VALUES
            (gen_random_uuid(),'GLOBAL_MUTUAL_FUNDS','Global Mutual Funds',NULL,'Financial Markets','Fund & Investment Data','Market Zone','GLOBAL',1390,true,now(),now()),
            (gen_random_uuid(),'GLOBAL_ETFS','Global ETFs',NULL,'Financial Markets','Fund & Investment Data','Market Zone','GLOBAL',1400,true,now(),now()),
            (gen_random_uuid(),'HEDGE_FUNDS_MANAGED_FUTURES','Hedge Funds / Managed Futures',NULL,'Financial Markets','Fund & Investment Data','Market Zone','GLOBAL',1410,true,now(),now()),
            (gen_random_uuid(),'PRIVATE_EQUITY_VENTURE_CAPITAL','Private Equity & Venture Capital',NULL,'Financial Markets','Fund & Investment Data','Market Zone','GLOBAL',1420,true,now(),now()),
            (gen_random_uuid(),'REAL_ESTATE_REITS','Real Estate / REITs',NULL,'Financial Markets','Fund & Investment Data','Market Zone','GLOBAL',1430,true,now(),now())
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Seed: Money Markets (4) ──────────────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_market_hubs
            (id, code, label, exchange_mic, domain, sector, hub_type,
             region_code, display_order, is_active, created_at, updated_at)
        VALUES
            (gen_random_uuid(),'REPO_REVERSE_REPO','Repo / Reverse Repo Markets',NULL,'Financial Markets','Money Markets','Market Zone','GLOBAL',1440,true,now(),now()),
            (gen_random_uuid(),'COMMERCIAL_PAPER_SHORT_TERM','Commercial Paper & Short-Term Credit',NULL,'Financial Markets','Money Markets','Price Benchmark','GLOBAL',1450,true,now(),now()),
            (gen_random_uuid(),'MONEY_MARKET_FUNDS','Money Market Funds',NULL,'Financial Markets','Money Markets','Market Zone','GLOBAL',1460,true,now(),now()),
            (gen_random_uuid(),'TBILLS_GOVT_SHORT_TERM','T-Bills / Government Short-Term',NULL,'Financial Markets','Money Markets','Price Benchmark','GLOBAL',1470,true,now(),now())
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Seed: Market Indices & Benchmarks (4) ───────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_market_hubs
            (id, code, label, exchange_mic, domain, sector, hub_type,
             region_code, display_order, is_active, created_at, updated_at)
        VALUES
            (gen_random_uuid(),'EQUITY_INDICES_GLOBAL','Equity Indices (Global)',NULL,'Financial Markets','Market Indices & Benchmarks','Price Index','GLOBAL',1480,true,now(),now()),
            (gen_random_uuid(),'FIXED_INCOME_INDICES','Fixed Income Indices',NULL,'Financial Markets','Market Indices & Benchmarks','Price Index','GLOBAL',1490,true,now(),now()),
            (gen_random_uuid(),'COMMODITY_INDICES','Commodity Indices',NULL,'Financial Markets','Market Indices & Benchmarks','Price Index','GLOBAL',1500,true,now(),now()),
            (gen_random_uuid(),'ESG_DATA_INDICES','ESG Data & Indices',NULL,'Financial Markets','Market Indices & Benchmarks','Price Index','GLOBAL',1510,true,now(),now())
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Seed: Alternative & Digital Assets (2) ──────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_market_hubs
            (id, code, label, exchange_mic, domain, sector, hub_type,
             region_code, display_order, is_active, created_at, updated_at)
        VALUES
            (gen_random_uuid(),'DIGITAL_ASSETS_CRYPTO','Digital Assets / Cryptocurrency',NULL,'Financial Markets','Alternative & Digital Assets','Market Zone','GLOBAL',1520,true,now(),now()),
            (gen_random_uuid(),'INFRASTRUCTURE_REAL_ASSETS','Infrastructure & Real Assets',NULL,'Financial Markets','Alternative & Digital Assets','Market Zone','GLOBAL',1530,true,now(),now())
        ON CONFLICT (code) DO NOTHING
    """))


def downgrade() -> None:
    op.execute(sa.text("DROP TABLE IF EXISTS taxonomy_market_hubs"))
