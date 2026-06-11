"""Seed CLOUD delivery method + 5 LNG/coal/refined-products market hubs.

STEP 5A taxonomy gap fix — S&P Global / Platts vendor seeding.

Two dimensions were left NULL during Platts seeding because required taxonomy
codes did not exist.  No INSERT statements were executed without this migration.

─── Gap 1: CLOUD delivery method ────────────────────────────────────────────

Verbatim text (all 18 Platts product pages, "How We Deliver Data" section):
  "API Solutions, Cloud, Data Feed, Desktop & Mobile"

CLOUD represents S&P Global Platts' managed cloud hosting layer — data
delivered via a vendor-hosted cloud environment, distinct from a direct
FILE_FEED (client pulls a flat file from a server) or API (client calls an
endpoint directly).  It is a stand-alone delivery channel stated alongside
API and FILE_FEED on every Platts product page.

No existing delivery method code covers this:
  API       — direct API endpoint call; not the same as cloud-hosted delivery
  FILE_FEED — client-side file pull; not the same as cloud-hosted delivery
  WEB_PLATFORM — browser UI; not the same as cloud-hosted infrastructure

Affected: all 18 Platts vendor_products rows.

─── Gap 2: Five missing market hub codes ─────────────────────────────────────

2a. SEAM_LNG — Platts South-East Asia Marker (SEAM)
    Verbatim (LNG Market Data product page):
      "Platts South-East Asia Marker (SEAM)"
    Region: ASIA_PACIFIC.  Sector: LNG Markets.  Type: Price Benchmark.

2b. EMM_LNG — Platts East-Mediterranean Marker (EMM)
    Verbatim (LNG Market Data product page):
      "Platts East-Mediterranean Marker (EMM)"
    Region: EUROPE (consistent with MEDITERRANEAN → EUROPE).
    Sector: LNG Markets.  Type: Price Benchmark.

2c. MOPFUJ_FUJAIRAH — MOPFUJ Fujairah refined products hub
    Verbatim (Fuels & Refined Products Market Data product page):
      "MOPFUJ Fujairah refined products"
    MOP = Mean of Platts, FUJ = Fujairah (UAE). Key Middle-East refined
    products assessment hub covering fuel oil, diesel, naphtha.
    Region: MIDDLE_EAST.  Sector: Refined Products.  Type: Price Benchmark.

2d. SEAT_COAL — Southeast Asia Thermal Coal Marker (SEAT)
    Verbatim (APAC Gas & Power Market Data product page):
      "the Southeast Asia Thermal Coal Marker (SEAT)"
    Region: ASIA_PACIFIC.  Sector: Coal.  Type: Price Index.

2e. NEAT_COAL — Northeast Asia Thermal Coal Index (NEAT)
    Verbatim (APAC Gas & Power Market Data product page):
      "the Northeast Asia Thermal Coal Index (NEAT)"
    Region: ASIA_PACIFIC.  Sector: Coal.  Type: Price Index.

Pre-migration safety checks:
  - taxonomy_delivery_methods: no row with code CLOUD.
  - taxonomy_market_hubs: no rows with codes SEAM_LNG, EMM_LNG,
    MOPFUJ_FUJAIRAH, SEAT_COAL, NEAT_COAL.
  - product_delivery_methods and product_market_coverages: no existing
    rows referencing these codes (FK would have rejected them).
  - display_order for CLOUD = 13 (max existing = 12 HISTORICAL_ARCHIVES).
  - display_orders for market hubs = 1540–1580 (max existing = 1530).

All INSERTs use ON CONFLICT (code) DO NOTHING for idempotency.
Neither table is tenant-scoped — no RLS policies needed.

Revision ID: p162a1b2c3d4e5
Revises: p161a1b2c3d4e5
Create Date: 2026-06-11
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p162a1b2c3d4e5"
down_revision: str | tuple | None = "p161a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    # ── Gap 1: CLOUD delivery method ─────────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_delivery_methods
            (id, code, label, description, display_order, is_active, created_at, updated_at)
        VALUES (
            gen_random_uuid(),
            'CLOUD',
            'Cloud',
            'Vendor-managed cloud hosting layer — data delivered via a cloud '
            'environment operated and maintained by the vendor, distinct from '
            'a direct FILE_FEED (client-side file pull) or API (direct endpoint '
            'call). Covers managed cloud platforms such as S&P Global Platts '
            'cloud delivery infrastructure where the vendor controls the hosting, '
            'scaling, and access management.',
            13,
            true,
            now(),
            now()
        )
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Gap 2a: SEAM_LNG ─────────────────────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_market_hubs
            (id, code, label, short_label, domain, sector, hub_type,
             region_code, description, display_order, is_active, created_at, updated_at)
        VALUES (
            gen_random_uuid(),
            'SEAM_LNG',
            'Platts South-East Asia Marker (SEAM)',
            'SEAM',
            'Commodities',
            'LNG Markets',
            'Price Benchmark',
            'ASIA_PACIFIC',
            'S&P Global Platts South-East Asia LNG Marker (SEAM). Named price '
            'benchmark for LNG delivered into Southeast Asian markets. Published '
            'by Platts as part of its Asia-Pacific LNG price assessment suite.',
            1540,
            true,
            now(),
            now()
        )
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Gap 2b: EMM_LNG ──────────────────────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_market_hubs
            (id, code, label, short_label, domain, sector, hub_type,
             region_code, description, display_order, is_active, created_at, updated_at)
        VALUES (
            gen_random_uuid(),
            'EMM_LNG',
            'Platts East-Mediterranean Marker (EMM)',
            'EMM',
            'Commodities',
            'LNG Markets',
            'Price Benchmark',
            'EUROPE',
            'S&P Global Platts East-Mediterranean LNG Marker (EMM). Named price '
            'benchmark for LNG delivered into the East Mediterranean basin. '
            'Region assigned EUROPE consistent with the existing MEDITERRANEAN '
            'hub (European energy market context).',
            1550,
            true,
            now(),
            now()
        )
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Gap 2c: MOPFUJ_FUJAIRAH ──────────────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_market_hubs
            (id, code, label, short_label, domain, sector, hub_type,
             region_code, description, display_order, is_active, created_at, updated_at)
        VALUES (
            gen_random_uuid(),
            'MOPFUJ_FUJAIRAH',
            'MOPFUJ Fujairah (Refined Products)',
            'MOPFUJ',
            'Commodities',
            'Refined Products',
            'Price Benchmark',
            'MIDDLE_EAST',
            'Mean of Platts Fujairah (MOPFUJ) — S&P Global Platts price '
            'assessment hub for refined petroleum products (fuel oil, diesel, '
            'naphtha, jet fuel) at the Fujairah bunkering and storage hub in '
            'the UAE. Key reference point for Middle East refined products trade.',
            1560,
            true,
            now(),
            now()
        )
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Gap 2d: SEAT_COAL ────────────────────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_market_hubs
            (id, code, label, short_label, domain, sector, hub_type,
             region_code, description, display_order, is_active, created_at, updated_at)
        VALUES (
            gen_random_uuid(),
            'SEAT_COAL',
            'Southeast Asia Thermal Coal Marker (SEAT)',
            'SEAT',
            'Commodities',
            'Coal',
            'Price Index',
            'ASIA_PACIFIC',
            'S&P Global Platts Southeast Asia Thermal Coal Marker (SEAT). '
            'Price index for thermal coal delivered into Southeast Asian '
            'import markets, covering countries such as Vietnam, Philippines, '
            'Malaysia, and Thailand.',
            1570,
            true,
            now(),
            now()
        )
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Gap 2e: NEAT_COAL ────────────────────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_market_hubs
            (id, code, label, short_label, domain, sector, hub_type,
             region_code, description, display_order, is_active, created_at, updated_at)
        VALUES (
            gen_random_uuid(),
            'NEAT_COAL',
            'Northeast Asia Thermal Coal Index (NEAT)',
            'NEAT',
            'Commodities',
            'Coal',
            'Price Index',
            'ASIA_PACIFIC',
            'S&P Global Platts Northeast Asia Thermal Coal Index (NEAT). '
            'Price index for thermal coal delivered into Northeast Asian '
            'import markets, covering Japan, South Korea, and Taiwan.',
            1580,
            true,
            now(),
            now()
        )
        ON CONFLICT (code) DO NOTHING
    """))


def downgrade() -> None:
    # Safe only if no product rows reference these codes.
    op.execute(sa.text("""
        DELETE FROM taxonomy_delivery_methods
        WHERE code = 'CLOUD'
          AND NOT EXISTS (
              SELECT 1 FROM product_delivery_methods
              WHERE delivery_method_code = 'CLOUD'
          )
    """))
    for hub_code in ('SEAM_LNG', 'EMM_LNG', 'MOPFUJ_FUJAIRAH', 'SEAT_COAL', 'NEAT_COAL'):
        op.execute(sa.text(f"""
            DELETE FROM taxonomy_market_hubs
            WHERE code = '{hub_code}'
              AND NOT EXISTS (
                  SELECT 1 FROM product_market_coverages
                  WHERE market_hub_code = '{hub_code}'
              )
        """))
