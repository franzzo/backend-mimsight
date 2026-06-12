"""Seed 4 delivery methods, 4 market hubs, and 3 subsegments for LSEG vendor seeding.

STEP 5A taxonomy gap fix — LSEG parent vendor seeding.

Gaps 1 through 4 were identified during LSEG seeding.  Gap 1 (FINANCIAL_MULTI_ASSET
vendor_type) required no new taxonomy row — MULTI_ASSET was adequate.  This
migration resolves Gaps 2, 3, and 4.

─── Gap 2: Four missing delivery method codes ────────────────────────────────

Verbatim text (LSEG Commodities Data product page facets):
  "SFTP (25), RSS Feed (14), SQL (6), Deployed/Onsite Servers (12)"

No existing delivery method code covers these channels:
  SFTP         — Secure File Transfer Protocol; distinct from FTP (unsecured)
                 and FILE_FEED (generic). 25 products explicitly name SFTP.
  RSS_FEED     — RSS syndication channel; distinct from API (REST/HTTP), EMAIL,
                 or FILE_FEED. 14 products explicitly name RSS Feed.
  SQL_DIRECT   — Direct SQL/database connection; distinct from API (HTTP endpoint)
                 or FILE_FEED (flat file). 6 products explicitly name SQL.
  ON_PREMISE   — Deployed/onsite server installation at the client site; distinct
                 from TERMINAL (vendor-hosted) and CLOUD (vendor-managed). 12
                 products explicitly name Deployed/Onsite Servers.

─── Gap 3: Four missing market hub codes ─────────────────────────────────────

Verbatim text (LSEG Commodities Data product page):
  "ICE, CME Group, INE, Norexeco"

3a. ICE — Intercontinental Exchange (multi-commodity)
    Verbatim: "ICE"
    Global multi-commodity futures exchange covering energy, agricultural
    commodities, FX, and financial instruments.
    Region: GLOBAL.  Domain: Commodities.  Sector: Multi-Commodity Exchange.
    Type: Exchange.

3b. CME_GROUP — CME Group (parent holding, not a specific sub-exchange)
    Verbatim: "CME Group"
    CME Group Inc., the parent holding company encompassing CME, CBOT, NYMEX,
    and COMEX. Referenced as a data distribution partner, not a specific venue.
    Region: NORTH_AMERICA.  Domain: Commodities.  Sector: Multi-Commodity Exchange.
    Type: Exchange.

3c. INE_SHANGHAI — Shanghai International Energy Exchange
    Verbatim: "INE"
    Shanghai International Energy Exchange (INE / 上海国际能源交易中心). China's
    primary international energy futures exchange, listing crude oil (SC),
    LNG, and refined product futures.
    Region: ASIA_PACIFIC.  Domain: Commodities.  Sector: Energy.  Type: Exchange.

3d. NOREXECO — Norexeco (Nordic commodity exchange)
    Verbatim: "Norexeco"
    Norexeco ASA — Nordic exchange for forest products futures (pulp, paper,
    recovered paper). Based in Oslo/Stockholm region. Covers timber and
    forest industry risk management instruments.
    Region: EUROPE.  Domain: Commodities.  Sector: Forest Products.  Type: Exchange.

─── Gap 4: Three missing subsegment codes ────────────────────────────────────

4a. FUND_PERFORMANCE → FINANCIAL_MULTI_ASSET
    Verbatim (LSEG Lipper product page):
      "fund performance research, fund ratings"
    No existing subsegment covers mutual fund / ETF performance analytics
    and ratings under the FINANCIAL_MULTI_ASSET segment.

4b. FIXED_INCOME_ANALYTICS → FINANCIAL_MULTI_ASSET
    Verbatim (Yield Book product page):
      "fixed income analytics"
    No existing subsegment covers fixed income analytics (bond pricing,
    duration, convexity, yield curve modelling) under FINANCIAL_MULTI_ASSET.

4c. CAPITAL_MARKETS_INTELLIGENCE → FINANCIAL_MULTI_ASSET
    Verbatim (Deals Intelligence product page):
      "M&A and capital markets intelligence"
    No existing subsegment covers M&A / ECM / DCM deal intelligence and
    capital markets advisory data under FINANCIAL_MULTI_ASSET.

Pre-migration safety checks:
  - taxonomy_delivery_methods: no rows with codes SFTP, RSS_FEED, SQL_DIRECT,
    ON_PREMISE.
  - taxonomy_market_hubs: no rows with codes ICE, CME_GROUP, INE_SHANGHAI,
    NOREXECO.
  - taxonomy_subsegments: no rows with codes FUND_PERFORMANCE,
    FIXED_INCOME_ANALYTICS, CAPITAL_MARKETS_INTELLIGENCE.
  - display_order for delivery methods: 14–17 (max existing = 13 CLOUD).
  - display_orders for market hubs: 1590–1620 (max existing = 1580 NEAT_COAL).
  - display_orders for subsegments: 124–126 (max existing = 123 LEVERAGED_LOAN_PRICING).

All INSERTs use ON CONFLICT (code) DO NOTHING for idempotency.
Neither taxonomy_delivery_methods nor taxonomy_market_hubs nor taxonomy_subsegments
are tenant-scoped — no RLS policies needed.

Revision ID: p166a1b2c3d4e5
Revises: p165a1b2c3d4e5
Create Date: 2026-06-12
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p166a1b2c3d4e5"
down_revision: str | tuple | None = "p165a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    # ── Gap 2a: SFTP delivery method ─────────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_delivery_methods
            (id, code, label, description, display_order, is_active, created_at, updated_at)
        VALUES (
            gen_random_uuid(),
            'SFTP',
            'SFTP',
            'Secure File Transfer Protocol — encrypted file-based delivery over '
            'SSH/SFTP. Distinct from legacy FTP (unencrypted) and generic FILE_FEED. '
            'Client authenticates via key or password and pulls files from a '
            'vendor-managed SFTP server on a scheduled or on-demand basis.',
            14,
            true,
            now(),
            now()
        )
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Gap 2b: RSS_FEED delivery method ──────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_delivery_methods
            (id, code, label, description, display_order, is_active, created_at, updated_at)
        VALUES (
            gen_random_uuid(),
            'RSS_FEED',
            'RSS Feed',
            'RSS (Really Simple Syndication) feed delivery — structured XML/Atom '
            'push channel for news, price updates, or market commentary. Distinct '
            'from API (REST/HTTP polling), EMAIL_REPORT, and FILE_FEED. Consumer '
            'subscribes to a feed URL; updates are pushed as new items are published.',
            15,
            true,
            now(),
            now()
        )
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Gap 2c: SQL_DIRECT delivery method ────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_delivery_methods
            (id, code, label, description, display_order, is_active, created_at, updated_at)
        VALUES (
            gen_random_uuid(),
            'SQL_DIRECT',
            'SQL/Direct Database',
            'Direct SQL or database connection — data accessed via a relational '
            'database connection (e.g. ODBC, JDBC, or native DB driver). Client '
            'queries the vendor''s database directly. Distinct from API (HTTP '
            'endpoint), FILE_FEED (flat file pull), and SFTP (file transfer).',
            16,
            true,
            now(),
            now()
        )
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Gap 2d: ON_PREMISE delivery method ────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_delivery_methods
            (id, code, label, description, display_order, is_active, created_at, updated_at)
        VALUES (
            gen_random_uuid(),
            'ON_PREMISE',
            'Deployed/On-Premise Servers',
            'On-premise or deployed server installation — data infrastructure '
            'physically installed and operated within the client''s own data centre '
            'or network environment. Distinct from CLOUD (vendor-managed hosting), '
            'TERMINAL (vendor-hosted desktop), and SaaS-based delivery. Covers '
            'vendor-managed onsite deployments and self-hosted licence installations.',
            17,
            true,
            now(),
            now()
        )
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Gap 3a: ICE market hub ────────────────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_market_hubs
            (id, code, label, short_label, domain, sector, hub_type,
             region_code, description, display_order, is_active, created_at, updated_at)
        VALUES (
            gen_random_uuid(),
            'ICE',
            'ICE (Intercontinental Exchange)',
            'ICE',
            'Commodities',
            'Multi-Commodity Exchange',
            'Exchange',
            'GLOBAL',
            'Intercontinental Exchange (ICE) — global multi-commodity and financial '
            'exchange group headquartered in Atlanta, USA. Operates futures and '
            'options markets covering energy (Brent crude, TTF gas, gasoil), '
            'agricultural (coffee, cocoa, cotton, sugar), environmental (EUA, RGGI), '
            'FX, and fixed income instruments across regulated and OTC venues.',
            1590,
            true,
            now(),
            now()
        )
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Gap 3b: CME_GROUP market hub ──────────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_market_hubs
            (id, code, label, short_label, domain, sector, hub_type,
             region_code, description, display_order, is_active, created_at, updated_at)
        VALUES (
            gen_random_uuid(),
            'CME_GROUP',
            'CME Group',
            'CME Group',
            'Commodities',
            'Multi-Commodity Exchange',
            'Exchange',
            'NORTH_AMERICA',
            'CME Group Inc. — parent holding company for the CME (Chicago Mercantile '
            'Exchange), CBOT (Chicago Board of Trade), NYMEX (New York Mercantile '
            'Exchange), and COMEX exchanges. Referenced as a data distribution and '
            'licensing partner at the group level, not as a specific sub-exchange '
            'venue. Covers the full CME Group product universe including energy, '
            'agricultural, metals, interest rates, equity indices, and FX futures.',
            1600,
            true,
            now(),
            now()
        )
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Gap 3c: INE_SHANGHAI market hub ───────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_market_hubs
            (id, code, label, short_label, domain, sector, hub_type,
             region_code, description, display_order, is_active, created_at, updated_at)
        VALUES (
            gen_random_uuid(),
            'INE_SHANGHAI',
            'INE (Shanghai International Energy Exchange)',
            'INE',
            'Commodities',
            'Energy',
            'Exchange',
            'ASIA_PACIFIC',
            'Shanghai International Energy Exchange (INE / 上海国际能源交易中心) — '
            'China''s primary international energy futures exchange, a wholly-owned '
            'subsidiary of the Shanghai Futures Exchange (SHFE). Lists crude oil '
            'futures (SC contract), LNG futures, and refined product contracts '
            'denominated in RMB and open to qualified foreign investors.',
            1610,
            true,
            now(),
            now()
        )
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Gap 3d: NOREXECO market hub ───────────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_market_hubs
            (id, code, label, short_label, domain, sector, hub_type,
             region_code, description, display_order, is_active, created_at, updated_at)
        VALUES (
            gen_random_uuid(),
            'NOREXECO',
            'Norexeco',
            'Norexeco',
            'Commodities',
            'Forest Products',
            'Exchange',
            'EUROPE',
            'Norexeco ASA — Nordic exchange for forest product derivatives. '
            'Operates cleared futures and forward contracts for pulp (BHKP, BSKP), '
            'paper, and recovered paper/OCC. Headquartered in the Nordic region '
            '(Oslo/Stockholm). Serves timber and forest industry participants '
            'seeking risk management instruments for fibre and paper markets.',
            1620,
            true,
            now(),
            now()
        )
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Gap 4a: FUND_PERFORMANCE subsegment ───────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_subsegments
            (id, code, label, description, display_order, is_active,
             segment_code, created_at, updated_at)
        VALUES (
            gen_random_uuid(),
            'FUND_PERFORMANCE',
            'Fund Performance & Ratings',
            'Analytics and ratings covering mutual fund, ETF, and investment fund '
            'performance. Includes risk-adjusted return metrics, fund ratings, '
            'manager track records, peer group comparisons, and fund classification '
            'databases used by asset managers, distributors, and wealth platforms. '
            'Distinct from EQUITY_FUNDAMENTALS (single-stock analysis) and '
            'INDEX_DATA (benchmark index computation).',
            124,
            true,
            'FINANCIAL_MULTI_ASSET',
            now(),
            now()
        )
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Gap 4b: FIXED_INCOME_ANALYTICS subsegment ─────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_subsegments
            (id, code, label, description, display_order, is_active,
             segment_code, created_at, updated_at)
        VALUES (
            gen_random_uuid(),
            'FIXED_INCOME_ANALYTICS',
            'Fixed Income Analytics',
            'Analytics platforms and data services covering fixed income instruments '
            'including government bonds, corporate bonds, MBS, ABS, and structured '
            'products. Covers bond pricing, duration, convexity, OAS, yield curve '
            'modelling, scenario analysis, and risk factor attribution for fixed '
            'income portfolios. Distinct from LEVERAGED_LOAN_PRICING (loan-specific) '
            'and DERIVATIVES_ANALYTICS (derivatives valuation focus).',
            125,
            true,
            'FINANCIAL_MULTI_ASSET',
            now(),
            now()
        )
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Gap 4c: CAPITAL_MARKETS_INTELLIGENCE subsegment ───────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_subsegments
            (id, code, label, description, display_order, is_active,
             segment_code, created_at, updated_at)
        VALUES (
            gen_random_uuid(),
            'CAPITAL_MARKETS_INTELLIGENCE',
            'Capital Markets Intelligence (M&A/ECM/DCM)',
            'Deal intelligence and league table data for M&A (mergers and '
            'acquisitions), ECM (equity capital markets), and DCM (debt capital '
            'markets). Covers announced and completed transaction databases, deal '
            'volumes, advisors, rankings, and market share analytics used by '
            'investment banks, law firms, and corporate development teams.',
            126,
            true,
            'FINANCIAL_MULTI_ASSET',
            now(),
            now()
        )
        ON CONFLICT (code) DO NOTHING
    """))


def downgrade() -> None:
    # Delivery methods — safe only if no product rows reference these codes
    for dm_code in ('SFTP', 'RSS_FEED', 'SQL_DIRECT', 'ON_PREMISE'):
        op.execute(sa.text(f"""
            DELETE FROM taxonomy_delivery_methods
            WHERE code = '{dm_code}'
              AND NOT EXISTS (
                  SELECT 1 FROM product_delivery_methods
                  WHERE delivery_method_code = '{dm_code}'
              )
        """))

    # Market hubs — safe only if no product coverage rows reference these codes
    for hub_code in ('ICE', 'CME_GROUP', 'INE_SHANGHAI', 'NOREXECO'):
        op.execute(sa.text(f"""
            DELETE FROM taxonomy_market_hubs
            WHERE code = '{hub_code}'
              AND NOT EXISTS (
                  SELECT 1 FROM product_market_coverages
                  WHERE market_hub_code = '{hub_code}'
              )
        """))

    # Subsegments — safe only if no vendor_products rows reference these codes
    for sub_code in ('FUND_PERFORMANCE', 'FIXED_INCOME_ANALYTICS', 'CAPITAL_MARKETS_INTELLIGENCE'):
        op.execute(sa.text(f"""
            DELETE FROM taxonomy_subsegments
            WHERE code = '{sub_code}'
              AND NOT EXISTS (
                  SELECT 1 FROM vendor_products
                  WHERE product_subsegment = '{sub_code}'
              )
        """))
