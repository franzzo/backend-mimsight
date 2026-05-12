"""Production-grade taxonomy_pricing_markets seed — 28 new markets + AFRICA region.

Grounded to the 54-vendor universe (Argus, Platts, Bloomberg, ICIS, Fastmarkets,
Kpler, Wood Mackenzie, CME Group, ICE, LME, FGE, Quantum, Vortexa, etc.).

Changes:
  taxonomy_regions   — ADD: AFRICA (display_order=8)
  taxonomy_pricing_markets — FIX labels/display_order on existing 9 markets
  taxonomy_pricing_markets — ADD: 28 new production-grade markets

New markets by region:
  EUROPE        (7)  NORTH_SEA, MEDITERRANEAN, TTF, NBP, NWE_CHEMICALS,
                     LME_LONDON, EUROPEAN_POWER
  NORTH_AMERICA (6)  US_GULF_COAST, HENRY_HUB, CUSHING_WTI, US_EAST_COAST,
                     CBOT_CHICAGO, COMEX_NYMEX
  ASIA_PACIFIC  (5)  JKM_ASIA, JAPAN, SHFE_SHANGHAI, SOUTH_KOREA, AUSTRALIA_LNG
  MIDDLE_EAST   (3)  SAUDI_ARABIA, QATAR_LNG, IRAQ
  CIS_RUSSIA    (2)  URALS, ESPO
  LATIN_AMERICA (2)  MEXICO, COLOMBIA
  AFRICA        (2)  WEST_AFRICA, NORTH_AFRICA
  GLOBAL        (1)  FREIGHT_GLOBAL

Follows the p51 ON CONFLICT (code) DO NOTHING pattern per taxonomy/CLAUDE.md.

Revision ID: p99a1b2c3d4e5
Revises: p98a1b2c3d4e5
"""

import uuid
import sqlalchemy as sa
from alembic import op

revision = "p99a1b2c3d4e5"
down_revision = "p98a1b2c3d4e5"
branch_labels = None
depends_on = None

# ── New pricing market codes added in this migration ──────────────────────────
_NEW_MARKET_CODES = [
    # EUROPE
    "NORTH_SEA", "MEDITERRANEAN", "TTF", "NBP",
    "NWE_CHEMICALS", "LME_LONDON", "EUROPEAN_POWER",
    # NORTH_AMERICA
    "US_GULF_COAST", "HENRY_HUB", "CUSHING_WTI",
    "US_EAST_COAST", "CBOT_CHICAGO", "COMEX_NYMEX",
    # ASIA_PACIFIC
    "JKM_ASIA", "JAPAN", "SHFE_SHANGHAI", "SOUTH_KOREA", "AUSTRALIA_LNG",
    # MIDDLE_EAST
    "SAUDI_ARABIA", "QATAR_LNG", "IRAQ",
    # CIS_RUSSIA
    "URALS", "ESPO",
    # LATIN_AMERICA
    "MEXICO", "COLOMBIA",
    # AFRICA
    "WEST_AFRICA", "NORTH_AFRICA",
    # GLOBAL
    "FREIGHT_GLOBAL",
]


def upgrade() -> None:
    # ── Step 1: Add AFRICA taxonomy region ───────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_regions (id, code, label, description, display_order, is_active)
        VALUES (
            gen_random_uuid(),
            'AFRICA',
            'Africa',
            'African crude oil and commodities markets — West Africa (Nigeria, Angola) '
            'and North Africa (Libya, Algeria) crude assessment zones.',
            8,
            true
        )
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Step 2: Fix labels and display_order on the 9 existing markets ────────
    # These were seeded from the old geography reference data with generic
    # country names and display_order=0. Production labels reflect the actual
    # commodity market hubs each entry represents.
    op.execute(sa.text("""
        UPDATE taxonomy_pricing_markets SET
            label        = 'UK / NBP',
            description  = 'UK National Balancing Point (NBP) gas hub and North Sea '
                           'crude loading zone. ICE NBP futures, Platts UK gas, Curve Series.',
            display_order = 1
        WHERE code = 'UK'
    """))
    op.execute(sa.text("""
        UPDATE taxonomy_pricing_markets SET
            label        = 'ARA Hub',
            description  = 'Amsterdam-Rotterdam-Antwerp — European refined products '
                           'benchmark hub (gasoil, gasoline, naphtha). Platts ARA assessments, '
                           'Argus ARA, ICIS petrochemicals, TankTerminals.',
            display_order = 2
        WHERE code = 'NETHERLANDS'
    """))
    op.execute(sa.text("""
        UPDATE taxonomy_pricing_markets SET
            label        = 'Germany / EEX',
            description  = 'German energy markets: EEX power exchange, NCG/THE gas hub. '
                           'Montel, Curve Series, DBX Commodities, Platts Gas.',
            display_order = 3
        WHERE code = 'GERMANY'
    """))
    op.execute(sa.text("""
        UPDATE taxonomy_pricing_markets SET
            label        = 'UAE / Dubai Oman',
            description  = 'Dubai/Oman crude benchmark — primary Middle East OSP '
                           'reference and DME Oman futures. Platts Dubai window, MEES.',
            display_order = 1
        WHERE code = 'UAE'
    """))
    op.execute(sa.text("""
        UPDATE taxonomy_pricing_markets SET
            label        = 'US Midwest / PADD 2',
            description  = 'PADD 2 petroleum administration district. WTI-adjacent crude '
                           'storage and refining hub. Corn belt agricultural market.',
            display_order = 1
        WHERE code = 'US_MIDWEST'
    """))
    op.execute(sa.text("""
        UPDATE taxonomy_pricing_markets SET display_order = 1 WHERE code = 'SINGAPORE'
    """))
    op.execute(sa.text("""
        UPDATE taxonomy_pricing_markets SET display_order = 2 WHERE code = 'CHINA'
    """))
    op.execute(sa.text("""
        UPDATE taxonomy_pricing_markets SET display_order = 3 WHERE code = 'INDIA'
    """))
    op.execute(sa.text("""
        UPDATE taxonomy_pricing_markets SET display_order = 1 WHERE code = 'BRAZIL'
    """))

    # ── Step 3: Seed 28 new production-grade pricing markets ──────────────────

    # ── EUROPE ─────────────────────────────────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_pricing_markets
            (id, code, label, region_code, description, display_order, is_active)
        VALUES (
            gen_random_uuid(), 'NORTH_SEA', 'North Sea / Dated Brent', 'EUROPE',
            'BFOE (Brent-Forties-Oseberg-Ekofisk) crude benchmark zone — the world''s '
            'most referenced crude oil benchmark. Argus Crude, Platts Crude Oil, '
            'Energy Aspects, Vortexa, Sparta Commodities, Kpler.',
            4, true
        ) ON CONFLICT (code) DO NOTHING
    """))
    op.execute(sa.text("""
        INSERT INTO taxonomy_pricing_markets
            (id, code, label, region_code, description, display_order, is_active)
        VALUES (
            gen_random_uuid(), 'MEDITERRANEAN', 'Mediterranean', 'EUROPE',
            'Mediterranean crude and refined products market: Urals CIF Med, West '
            'African crudes into European refineries. Argus Mediterranean crude, '
            'Platts CIF Med, Sparta Commodities.',
            5, true
        ) ON CONFLICT (code) DO NOTHING
    """))
    op.execute(sa.text("""
        INSERT INTO taxonomy_pricing_markets
            (id, code, label, region_code, description, display_order, is_active)
        VALUES (
            gen_random_uuid(), 'TTF', 'TTF (European Gas Hub)', 'EUROPE',
            'Dutch Title Transfer Facility — primary European natural gas benchmark. '
            'ICE TTF futures, Platts Gas Assessment, Montel, Curve Series, DBX.',
            6, true
        ) ON CONFLICT (code) DO NOTHING
    """))
    op.execute(sa.text("""
        INSERT INTO taxonomy_pricing_markets
            (id, code, label, region_code, description, display_order, is_active)
        VALUES (
            gen_random_uuid(), 'NBP', 'NBP (UK Gas Hub)', 'EUROPE',
            'UK National Balancing Point — distinct from North Sea crude. Virtual '
            'gas trading hub. ICE NBP futures, Platts, Curve Series, Montel.',
            7, true
        ) ON CONFLICT (code) DO NOTHING
    """))
    op.execute(sa.text("""
        INSERT INTO taxonomy_pricing_markets
            (id, code, label, region_code, description, display_order, is_active)
        VALUES (
            gen_random_uuid(), 'NWE_CHEMICALS', 'Northwest Europe Chemicals', 'EUROPE',
            'NWE petrochemicals contract and spot market: ethylene, propylene, '
            'benzene, polyethylene, polypropylene. ICIS NWE assessments — primary '
            'European chemicals pricing reference.',
            8, true
        ) ON CONFLICT (code) DO NOTHING
    """))
    op.execute(sa.text("""
        INSERT INTO taxonomy_pricing_markets
            (id, code, label, region_code, description, display_order, is_active)
        VALUES (
            gen_random_uuid(), 'LME_LONDON', 'London Metal Exchange', 'EUROPE',
            'LME official prices for base metals: copper, aluminium, zinc, nickel, '
            'tin, lead. Fastmarkets LME-based assessments, CRU Group, LME official '
            'data. Global benchmark for non-ferrous metals.',
            9, true
        ) ON CONFLICT (code) DO NOTHING
    """))
    op.execute(sa.text("""
        INSERT INTO taxonomy_pricing_markets
            (id, code, label, region_code, description, display_order, is_active)
        VALUES (
            gen_random_uuid(), 'EUROPEAN_POWER', 'European Power Markets', 'EUROPE',
            'EEX/Epex European power and carbon markets: German baseload, French '
            'baseload, EU ETS carbon (EUAs). ICE, Montel, Curve Series, DBX '
            'Commodities, Energy Exemplar PLEXOS modelling.',
            10, true
        ) ON CONFLICT (code) DO NOTHING
    """))

    # ── NORTH_AMERICA ──────────────────────────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_pricing_markets
            (id, code, label, region_code, description, display_order, is_active)
        VALUES (
            gen_random_uuid(), 'US_GULF_COAST', 'US Gulf Coast', 'NORTH_AMERICA',
            'Primary US crude and refined products market: WTI Midland, LLS, Mars, '
            'WCS. Platts USGC assessments, Argus Americas crude and products, OPIS '
            'refined products, IIR industrial projects, Kpler and Vortexa cargo flows.',
            2, true
        ) ON CONFLICT (code) DO NOTHING
    """))
    op.execute(sa.text("""
        INSERT INTO taxonomy_pricing_markets
            (id, code, label, region_code, description, display_order, is_active)
        VALUES (
            gen_random_uuid(), 'HENRY_HUB', 'Henry Hub', 'NORTH_AMERICA',
            'US natural gas benchmark hub, Erath, Louisiana. CME NYMEX Henry Hub '
            'futures (world''s most liquid gas contract), Platts Gas, OPIS/Dow Jones '
            'natural gas, Morningstar Commodities, Curve Series forward curves.',
            3, true
        ) ON CONFLICT (code) DO NOTHING
    """))
    op.execute(sa.text("""
        INSERT INTO taxonomy_pricing_markets
            (id, code, label, region_code, description, display_order, is_active)
        VALUES (
            gen_random_uuid(), 'CUSHING_WTI', 'Cushing / WTI', 'NORTH_AMERICA',
            'Cushing, Oklahoma — WTI crude oil delivery and storage hub. CME NYMEX '
            'WTI futures settlement point. Platts WTI price assessments, IIR pipeline '
            'and storage data.',
            4, true
        ) ON CONFLICT (code) DO NOTHING
    """))
    op.execute(sa.text("""
        INSERT INTO taxonomy_pricing_markets
            (id, code, label, region_code, description, display_order, is_active)
        VALUES (
            gen_random_uuid(), 'US_EAST_COAST', 'US East Coast / PADD 1', 'NORTH_AMERICA',
            'PADD 1 petroleum district: heating oil, gasoline, distillates. OPIS '
            'retail and rack pricing, Platts USAC products assessments, Bloomberg '
            'terminal refined products.',
            5, true
        ) ON CONFLICT (code) DO NOTHING
    """))
    op.execute(sa.text("""
        INSERT INTO taxonomy_pricing_markets
            (id, code, label, region_code, description, display_order, is_active)
        VALUES (
            gen_random_uuid(), 'CBOT_CHICAGO', 'CBOT Chicago', 'NORTH_AMERICA',
            'CME Group / CBOT agricultural futures: corn, soybeans, soybean meal, '
            'soybean oil, wheat, oats. Global benchmark for agricultural commodity '
            'pricing. Vesper, General Index agricultural coverage anchors here.',
            6, true
        ) ON CONFLICT (code) DO NOTHING
    """))
    op.execute(sa.text("""
        INSERT INTO taxonomy_pricing_markets
            (id, code, label, region_code, description, display_order, is_active)
        VALUES (
            gen_random_uuid(), 'COMEX_NYMEX', 'COMEX / NYMEX', 'NORTH_AMERICA',
            'CME Group exchange venues: COMEX (gold, silver, copper, precious metals '
            'futures), NYMEX (crude oil, natural gas, refined products futures). '
            'Bloomberg, FactSet, LSEG/Refinitiv, ICE all distribute these benchmarks.',
            7, true
        ) ON CONFLICT (code) DO NOTHING
    """))

    # ── ASIA_PACIFIC ──────────────────────────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_pricing_markets
            (id, code, label, region_code, description, display_order, is_active)
        VALUES (
            gen_random_uuid(), 'JKM_ASIA', 'JKM (Asian LNG)', 'ASIA_PACIFIC',
            'Japan Korea Marker — the benchmark price for spot LNG delivered to '
            'Northeast Asia. Platts JKM assessment, Facts Global Energy (FGE), '
            'Quantum Commodity Intelligence, Kpler LNG flows, Vortexa.',
            4, true
        ) ON CONFLICT (code) DO NOTHING
    """))
    op.execute(sa.text("""
        INSERT INTO taxonomy_pricing_markets
            (id, code, label, region_code, description, display_order, is_active)
        VALUES (
            gen_random_uuid(), 'JAPAN', 'Japan', 'ASIA_PACIFIC',
            'Japanese energy markets: JEPX power spot market (MPX Japan Power), '
            'Japanese LNG import terminal prices, TOCOM commodity futures. FGE Japan '
            'LNG outlook, Bloomberg, Platts.',
            5, true
        ) ON CONFLICT (code) DO NOTHING
    """))
    op.execute(sa.text("""
        INSERT INTO taxonomy_pricing_markets
            (id, code, label, region_code, description, display_order, is_active)
        VALUES (
            gen_random_uuid(), 'SHFE_SHANGHAI', 'SHFE Shanghai', 'ASIA_PACIFIC',
            'Shanghai Futures Exchange — Chinese base metals pricing: copper, '
            'aluminium, zinc, nickel, tin, lead, gold, silver. Mysteel Global '
            '(ferrous), Fastmarkets (base metals SHFE prices).',
            6, true
        ) ON CONFLICT (code) DO NOTHING
    """))
    op.execute(sa.text("""
        INSERT INTO taxonomy_pricing_markets
            (id, code, label, region_code, description, display_order, is_active)
        VALUES (
            gen_random_uuid(), 'SOUTH_KOREA', 'South Korea', 'ASIA_PACIFIC',
            'Korean LNG terminal spot prices (KOGAS), POSCO steel benchmarks, '
            'Korean petrochemicals import prices. FGE, Platts, Kpler LNG flows.',
            7, true
        ) ON CONFLICT (code) DO NOTHING
    """))
    op.execute(sa.text("""
        INSERT INTO taxonomy_pricing_markets
            (id, code, label, region_code, description, display_order, is_active)
        VALUES (
            gen_random_uuid(), 'AUSTRALIA_LNG', 'Australia LNG', 'ASIA_PACIFIC',
            'Australian LNG export markets: Woodside (NWS, Pluto), Shell QGC, '
            'Santos GLNG, Ichthys (INPEX). Facts Global Energy (FGE), Wood '
            'Mackenzie, Kpler cargo tracking.',
            8, true
        ) ON CONFLICT (code) DO NOTHING
    """))

    # ── MIDDLE_EAST ───────────────────────────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_pricing_markets
            (id, code, label, region_code, description, display_order, is_active)
        VALUES (
            gen_random_uuid(), 'SAUDI_ARABIA', 'Saudi Arabia', 'MIDDLE_EAST',
            'Aramco Official Selling Prices (OSPs): Arab Light, Arab Medium, Arab '
            'Heavy. Sets benchmark prices for all crude supplied to Asian refiners. '
            'MEES, Platts, Argus. Most consequential crude pricing decision globally.',
            2, true
        ) ON CONFLICT (code) DO NOTHING
    """))
    op.execute(sa.text("""
        INSERT INTO taxonomy_pricing_markets
            (id, code, label, region_code, description, display_order, is_active)
        VALUES (
            gen_random_uuid(), 'QATAR_LNG', 'Qatar LNG', 'MIDDLE_EAST',
            'Qatargas and RasGas LNG pricing — world''s largest single-country LNG '
            'exporter. Long-term contract benchmarks + spot. Quantum Commodity '
            'Intelligence, Facts Global Energy (FGE), MEES, Platts.',
            3, true
        ) ON CONFLICT (code) DO NOTHING
    """))
    op.execute(sa.text("""
        INSERT INTO taxonomy_pricing_markets
            (id, code, label, region_code, description, display_order, is_active)
        VALUES (
            gen_random_uuid(), 'IRAQ', 'Iraq / Basra', 'MIDDLE_EAST',
            'SOMO Official Selling Prices: Basra Light and Basra Heavy. Major crude '
            'supplier to European and Asian refiners. Platts, Argus, MEES, Kpler '
            'and Vortexa cargo tracking.',
            4, true
        ) ON CONFLICT (code) DO NOTHING
    """))

    # ── CIS_RUSSIA ────────────────────────────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_pricing_markets
            (id, code, label, region_code, description, display_order, is_active)
        VALUES (
            gen_random_uuid(), 'URALS', 'Urals Crude', 'CIS_RUSSIA',
            'Russian flagship crude export benchmark: Urals CIF Rotterdam and CIF '
            'Augusta (Mediterranean). Argus Urals assessments (primary price '
            'reference for Russian crude), Platts Urals differential, Kpler flows.',
            1, true
        ) ON CONFLICT (code) DO NOTHING
    """))
    op.execute(sa.text("""
        INSERT INTO taxonomy_pricing_markets
            (id, code, label, region_code, description, display_order, is_active)
        VALUES (
            gen_random_uuid(), 'ESPO', 'ESPO Crude', 'CIS_RUSSIA',
            'East Siberia Pacific Ocean crude — Kozmino terminal exports to Asia. '
            'Argus ESPO assessment, Platts. Primary Russian crude route to Chinese '
            'and other Asian refiners.',
            2, true
        ) ON CONFLICT (code) DO NOTHING
    """))

    # ── LATIN_AMERICA ─────────────────────────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_pricing_markets
            (id, code, label, region_code, description, display_order, is_active)
        VALUES (
            gen_random_uuid(), 'MEXICO', 'Mexico', 'LATIN_AMERICA',
            'Pemex Official Selling Prices: Maya (heavy), Isthmus (medium), Olmeca '
            '(light). Major heavy crude supplier to US Gulf Coast refineries. '
            'Platts, Argus, Welligence Energy Analytics, Kpler.',
            2, true
        ) ON CONFLICT (code) DO NOTHING
    """))
    op.execute(sa.text("""
        INSERT INTO taxonomy_pricing_markets
            (id, code, label, region_code, description, display_order, is_active)
        VALUES (
            gen_random_uuid(), 'COLOMBIA', 'Colombia', 'LATIN_AMERICA',
            'Colombian crude exports: Castilla Blend and Vasconia. Argus Latin '
            'American crude assessments, Platts, Kpler cargo flows. Core coverage '
            'for Welligence Energy Analytics.',
            3, true
        ) ON CONFLICT (code) DO NOTHING
    """))

    # ── AFRICA (new region) ───────────────────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_pricing_markets
            (id, code, label, region_code, description, display_order, is_active)
        VALUES (
            gen_random_uuid(), 'WEST_AFRICA', 'West Africa', 'AFRICA',
            'West African crude exports: Nigeria (Bonny Light, Forcados, Brass River), '
            'Angola (Girassol, Dalia, Pazflor), Congo. Major crude origin for European '
            'and Asian refiners. Argus West African crude, Platts, Kpler, Vortexa.',
            1, true
        ) ON CONFLICT (code) DO NOTHING
    """))
    op.execute(sa.text("""
        INSERT INTO taxonomy_pricing_markets
            (id, code, label, region_code, description, display_order, is_active)
        VALUES (
            gen_random_uuid(), 'NORTH_AFRICA', 'North Africa', 'AFRICA',
            'North African crude exports: Libya (Es Sider, Sharara), Algeria (Saharan '
            'Blend, Zarzaitine). Feeds Mediterranean refineries. Platts, Argus, '
            'Kpler vessel tracking.',
            2, true
        ) ON CONFLICT (code) DO NOTHING
    """))

    # ── GLOBAL ────────────────────────────────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_pricing_markets
            (id, code, label, region_code, description, display_order, is_active)
        VALUES (
            gen_random_uuid(), 'FREIGHT_GLOBAL', 'Global Shipping / Freight', 'GLOBAL',
            'Baltic Exchange freight indices: Baltic Dry Index (BDI), Capesize, '
            'Panamax, Supramax, Handysize. Global tanker rates (VLCC, Suezmax, '
            'Aframax). Clarksons Research, Braemar Securities, Kpler freight data.',
            2, true
        ) ON CONFLICT (code) DO NOTHING
    """))


def downgrade() -> None:
    # Remove new pricing markets
    op.execute(sa.text(f"""
        DELETE FROM taxonomy_pricing_markets
        WHERE code IN ({','.join(f"'{c}'" for c in _NEW_MARKET_CODES)})
    """))

    # Restore original labels and display_order on existing markets
    op.execute(sa.text("""
        UPDATE taxonomy_pricing_markets SET label='UK',           description=NULL, display_order=0 WHERE code='UK'
    """))
    op.execute(sa.text("""
        UPDATE taxonomy_pricing_markets SET label='Netherlands',  description=NULL, display_order=0 WHERE code='NETHERLANDS'
    """))
    op.execute(sa.text("""
        UPDATE taxonomy_pricing_markets SET label='Germany',      description=NULL, display_order=0 WHERE code='GERMANY'
    """))
    op.execute(sa.text("""
        UPDATE taxonomy_pricing_markets SET label='UAE',          description=NULL, display_order=0 WHERE code='UAE'
    """))
    op.execute(sa.text("""
        UPDATE taxonomy_pricing_markets SET label='US Midwest',   description=NULL, display_order=0 WHERE code='US_MIDWEST'
    """))
    op.execute(sa.text("""
        UPDATE taxonomy_pricing_markets SET display_order=0 WHERE code IN ('SINGAPORE','CHINA','INDIA','BRAZIL')
    """))

    # Remove AFRICA region (no pricing markets referencing it remain)
    op.execute(sa.text("DELETE FROM taxonomy_regions WHERE code = 'AFRICA'"))
