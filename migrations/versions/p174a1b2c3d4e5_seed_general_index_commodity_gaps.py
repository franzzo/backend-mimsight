"""Seed 6 system-managed commodity codes for General Index vendor seeding.

STEP 5A taxonomy gap fix — General Index vendor seeding.

Six commodity codes were identified as missing during General Index seeding.
No product_commodity_coverages rows were inserted for these commodities until
this migration resolves them. All six are explicitly named on General Index
product pages (Rule B: "add only for commodities explicitly named on the
product page").

Consistent with the Tier-1 rule: taxonomy seed data (including system-managed
commodities) belongs in Alembic migrations — p145, p149, p155, p157, p163,
p165 are all precedents for this pattern.

─── Gap 1: HVO (Hydrotreated Vegetable Oil) ─────────────────────────────────

Verbatim (Biofuels Price Indexes product page):
  "RED-compliant FAME, RME, UCOME and HVO"

HVO (Hydrotreated Vegetable Oil) is a paraffinic renewable diesel produced by
hydrotreatment of vegetable oils or animal fats. It is classified under
REFINED_PRODUCTS alongside BIODIESEL and SAF — all three are drop-in
renewable fuels assessed alongside conventional refined product benchmarks.
Distinct from BIODIESEL (FAME-based, fatty acid methyl ester), though both
serve the renewable transport fuel market.

Affected: General Index Biofuels Price Indexes (product_id:
25552218-f2e9-476d-aefa-e3db50f3ac0c).

─── Gap 2: BONNY_LIGHT (Nigerian crude grade) ───────────────────────────────

Verbatim (West African (WAF) Crude Benchmarks product page):
  "assessments for Bonny Light, Qua Iboe" and related Nigerian crude grades.

Bonny Light is Nigeria's flagship export crude, a light sweet crude (API ~36,
sulphur ~0.14%) produced by Shell and partners in the Niger Delta. It is one
of the most actively traded African crude grades, used as a quality benchmark
for West African light sweet crude pricing. Distinct from Brent (North Sea)
and WTI (North American) benchmarks.

Affected: General Index West African (WAF) Crude Benchmarks (product_id:
b2507587-06d0-4e9a-95c9-17d180c0d9f0).

─── Gap 3: DUBAI_CRUDE (Dubai crude) ───────────────────────────────────────

Verbatim (Middle East Crude Benchmarks product page):
  "Dubai, Oman, Murban, Upper Zakum" — explicitly listed as assessed grades.

Dubai crude (also called Fateh) is the benchmark crude for Middle East
production destined for Asian markets. Along with Oman, it underpins the
DME Oman/Dubai Average (ODA) pricing mechanism used by Saudi Aramco and
other NOCs to price crude to Asia. API ~31, sulphur ~2%.

Affected: General Index Middle East Crude Benchmarks (product_id:
4879ea25-00c1-47f5-8af7-abdabb2bd661).

─── Gap 4: OMAN_CRUDE (Oman crude) ─────────────────────────────────────────

Verbatim (Middle East Crude Benchmarks product page):
  "Dubai, Oman, Murban, Upper Zakum" — explicitly listed as assessed grades.

Oman crude is the primary benchmark crude traded on the Dubai Mercantile
Exchange (DME). Together with Dubai, it forms the basis for Middle Eastern
crude pricing to Asia. API ~31–33, sulphur ~1.1%. Produced by PDO (Petroleum
Development Oman) and listed separately from Dubai despite similar quality.

Affected: General Index Middle East Crude Benchmarks (product_id:
4879ea25-00c1-47f5-8af7-abdabb2bd661).

─── Gap 5: MURBAN (ADNOC Murban crude) ──────────────────────────────────────

Verbatim (Middle East Crude Benchmarks product page):
  "Dubai, Oman, Murban, Upper Zakum" — explicitly listed as assessed grades.

Murban is Abu Dhabi National Oil Company's (ADNOC) flagship light crude
(API ~40, sulphur ~0.78%). It has been an official futures benchmark since
ADNOC launched Murban Futures on ICE in 2021, making it the first
exchange-traded Middle Eastern crude benchmark. Primary pricing grade for
Abu Dhabi crude exports to Asia.

Affected: General Index Middle East Crude Benchmarks (product_id:
4879ea25-00c1-47f5-8af7-abdabb2bd661).

─── Gap 6: UPPER_ZAKUM (ADNOC Upper Zakum crude) ────────────────────────────

Verbatim (Middle East Crude Benchmarks product page):
  "Dubai, Oman, Murban, Upper Zakum" — explicitly listed as assessed grades.

Upper Zakum is Abu Dhabi's second most important crude grade, a medium sour
crude (API ~34, sulphur ~1.75%) produced from the Upper Zakum offshore field
— one of the world's largest offshore oilfields. Sold by ADNOC under Official
Selling Prices (OSPs) as a supplement to Murban; assessed separately due to
different quality and pricing dynamics.

Affected: General Index Middle East Crude Benchmarks (product_id:
4879ea25-00c1-47f5-8af7-abdabb2bd661).

Pre-migration safety checks:
  - commodities: none of the 6 codes exist (confirmed before migration).
  - product_commodity_coverages: no rows reference these codes (FK would
    have rejected any such insert).
  - All category_codes referenced (REFINED_PRODUCTS, CRUDE_OIL) exist.

All INSERTs use ON CONFLICT (commodity_code) DO NOTHING for idempotency.

Revision ID: p174a1b2c3d4e5
Revises: p173a1b2c3d4e5
Create Date: 2026-06-21
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p174a1b2c3d4e5"
down_revision: str | tuple | None = "p173a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    # ── Gap 1: HVO ────────────────────────────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO commodities
            (commodity_id, category_id, commodity_name, commodity_code,
             is_system_managed, tenant_id)
        VALUES (
            gen_random_uuid(),
            (SELECT category_id FROM commodity_categories
             WHERE category_code = 'REFINED_PRODUCTS'),
            'Hydrotreated Vegetable Oil (HVO)',
            'HVO',
            true,
            NULL
        )
        ON CONFLICT (commodity_code) DO NOTHING
    """))

    # ── Gap 2: BONNY_LIGHT ────────────────────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO commodities
            (commodity_id, category_id, commodity_name, commodity_code,
             is_system_managed, tenant_id)
        VALUES (
            gen_random_uuid(),
            (SELECT category_id FROM commodity_categories
             WHERE category_code = 'CRUDE_OIL'),
            'Bonny Light (Nigerian crude)',
            'BONNY_LIGHT',
            true,
            NULL
        )
        ON CONFLICT (commodity_code) DO NOTHING
    """))

    # ── Gap 3: DUBAI_CRUDE ────────────────────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO commodities
            (commodity_id, category_id, commodity_name, commodity_code,
             is_system_managed, tenant_id)
        VALUES (
            gen_random_uuid(),
            (SELECT category_id FROM commodity_categories
             WHERE category_code = 'CRUDE_OIL'),
            'Dubai Crude (Fateh)',
            'DUBAI_CRUDE',
            true,
            NULL
        )
        ON CONFLICT (commodity_code) DO NOTHING
    """))

    # ── Gap 4: OMAN_CRUDE ─────────────────────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO commodities
            (commodity_id, category_id, commodity_name, commodity_code,
             is_system_managed, tenant_id)
        VALUES (
            gen_random_uuid(),
            (SELECT category_id FROM commodity_categories
             WHERE category_code = 'CRUDE_OIL'),
            'Oman Crude',
            'OMAN_CRUDE',
            true,
            NULL
        )
        ON CONFLICT (commodity_code) DO NOTHING
    """))

    # ── Gap 5: MURBAN ─────────────────────────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO commodities
            (commodity_id, category_id, commodity_name, commodity_code,
             is_system_managed, tenant_id)
        VALUES (
            gen_random_uuid(),
            (SELECT category_id FROM commodity_categories
             WHERE category_code = 'CRUDE_OIL'),
            'Murban (ADNOC)',
            'MURBAN',
            true,
            NULL
        )
        ON CONFLICT (commodity_code) DO NOTHING
    """))

    # ── Gap 6: UPPER_ZAKUM ────────────────────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO commodities
            (commodity_id, category_id, commodity_name, commodity_code,
             is_system_managed, tenant_id)
        VALUES (
            gen_random_uuid(),
            (SELECT category_id FROM commodity_categories
             WHERE category_code = 'CRUDE_OIL'),
            'Upper Zakum (ADNOC)',
            'UPPER_ZAKUM',
            true,
            NULL
        )
        ON CONFLICT (commodity_code) DO NOTHING
    """))


def downgrade() -> None:
    op.execute(sa.text("""
        DELETE FROM commodities
        WHERE commodity_code IN (
            'HVO', 'BONNY_LIGHT', 'DUBAI_CRUDE',
            'OMAN_CRUDE', 'MURBAN', 'UPPER_ZAKUM'
        )
          AND is_system_managed = true
          AND NOT EXISTS (
              SELECT 1 FROM product_commodity_coverages pcc
              WHERE pcc.commodity_id = commodities.commodity_id
          )
    """))
