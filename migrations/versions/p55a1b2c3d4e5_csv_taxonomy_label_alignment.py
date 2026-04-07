"""CSV taxonomy label alignment — sync all DB taxonomy labels/values to CSV master source.

Changes (CSV is the master source of truth for all taxonomy dimensions):

Gap 1 — taxonomy_data_types: 4 missing rows + 3 label corrections
  1a. INSERT FORWARD_CURVES          "Forward Curves"
  1b. INSERT SATELLITE_DERIVED_METRICS "Satellite-Derived Metrics"
  1c. INSERT COST_CURVES             "Cost Curves"
  1d. INSERT TRANSACTION_DATA        "Transaction Data"
  1e. UPDATE PRICE_MARKET_FORECASTS  label → "Forecast Models"      (CSV: "Forecast Models")
  1f. UPDATE ANALYTICS_TOOLS         label → "AI Analytics"         (CSV: "AI Analytics")
  1g. UPDATE HISTORICAL_DATA         label → "Historical Archives"  (CSV: "Historical Archives")

Gap 2 — taxonomy_market_sectors: 1 label correction
  2a. UPDATE CRUDE_PRODUCTS          label → "Oil"                  (CSV: "Oil")

Gap 3 — taxonomy_subsegments: 1 parent reclassification
  3a. UPDATE REFINERY_MONITORING     segment_code → FLOWS_PHYSICAL_INTELLIGENCE
      (CSV places Refinery Monitoring under Physical Flows, not Power Gas)

Gap 4 — taxonomy_segments: 5 label corrections
  4a. UPDATE BENCHMARK_PRICE_REPORTING  label → "Price Reporting"        (CSV: "Price Reporting")
  4b. UPDATE FINANCIAL_MULTI_ASSET      label → "Cross-Asset Terminal"   (CSV: "Cross-Asset Terminal")
  4c. UPDATE CHEMICALS_DOWNSTREAM       label → "Chemicals & Downstream" (CSV: "Chemicals & Downstream")
  4d. UPDATE POWER_GAS                  label → "Power & Gas"            (CSV: "Power & Gas")
  4e. UPDATE SHIPPING_FREIGHT           label → "Shipping & Freight"     (CSV: "Shipping & Freight")

Gap 5 — taxonomy_delivery_methods: 4 label corrections
  5a. UPDATE WEB_PLATFORM   label → "UI Platform"  (CSV: "UI Platform")
  5b. UPDATE PDF_REPORT     label → "PDF Research" (CSV: "PDF Research")
  5c. UPDATE EXCEL_ADDIN    label → "Excel Plug-in" (CSV: "Excel Plug-in")
  5d. UPDATE EMAIL_REPORT   label → "Email"        (CSV: "Email")

Gap 6 — taxonomy_pricing_models: 2 label corrections
  6a. UPDATE PER_SEAT             label → "Seat-Based"       (CSV: "Seat-Based")
  6b. UPDATE DATA_FEED_LICENSING  label → "Data Feed License" (CSV: "Data Feed License")

All INSERTs use ON CONFLICT (code) DO NOTHING for idempotency.
All UPDATEs are WHERE-code-targeted and safe to re-run (idempotent by value).

Revision ID:  p55a1b2c3d4e5
Revises:      p54a1b2c3d4e5
Create Date:  2026-04-07
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p55a1b2c3d4e5"
down_revision: str | tuple | None = "p54a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    # ── Gap 1: taxonomy_data_types — insert 4 missing rows ───────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_data_types
            (data_type_id, code, label, description, display_order, is_active, created_at, updated_at)
        VALUES
            (
                gen_random_uuid(),
                'FORWARD_CURVES',
                'Forward Curves',
                'Forward price curves across commodity and financial markets, covering near-term '
                'and long-dated contract months used for hedging, valuation, and planning.',
                0, true, now(), now()
            ),
            (
                gen_random_uuid(),
                'SATELLITE_DERIVED_METRICS',
                'Satellite-Derived Metrics',
                'Alternative data metrics derived from satellite imagery — including oil storage '
                'levels, vessel positions, refinery heat signatures, and agricultural crop signals.',
                0, true, now(), now()
            ),
            (
                gen_random_uuid(),
                'COST_CURVES',
                'Cost Curves',
                'Production cost curves and breakeven analysis across commodity supply stacks '
                '(e.g. oil, metals, LNG), used for supply-side competitive benchmarking.',
                0, true, now(), now()
            ),
            (
                gen_random_uuid(),
                'TRANSACTION_DATA',
                'Transaction Data',
                'Actual trade and transaction records including deal prices, volumes, counterparties, '
                'and settlement data across commodity and financial markets.',
                0, true, now(), now()
            )
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Gap 1 cont.: taxonomy_data_types — correct 3 label mismatches ────────
    op.execute(sa.text("""
        UPDATE taxonomy_data_types
        SET label = 'Forecast Models', updated_at = now()
        WHERE code = 'PRICE_MARKET_FORECASTS'
    """))
    op.execute(sa.text("""
        UPDATE taxonomy_data_types
        SET label = 'AI Analytics', updated_at = now()
        WHERE code = 'ANALYTICS_TOOLS'
    """))
    op.execute(sa.text("""
        UPDATE taxonomy_data_types
        SET label = 'Historical Archives', updated_at = now()
        WHERE code = 'HISTORICAL_DATA'
    """))

    # ── Gap 2: taxonomy_market_sectors — "Crude / Products" → "Oil" ──────────
    op.execute(sa.text("""
        UPDATE taxonomy_market_sectors
        SET label = 'Oil', updated_at = now()
        WHERE code = 'CRUDE_PRODUCTS'
    """))

    # ── Gap 3: taxonomy_subsegments — reclassify REFINERY_MONITORING parent ──
    # CSV places Refinery Monitoring under Physical Flows; DB had it under Power Gas.
    op.execute(sa.text("""
        UPDATE taxonomy_subsegments
        SET segment_code = 'FLOWS_PHYSICAL_INTELLIGENCE', updated_at = now()
        WHERE code = 'REFINERY_MONITORING'
    """))

    # ── Gap 4: taxonomy_segments — 5 label corrections ───────────────────────
    op.execute(sa.text("""
        UPDATE taxonomy_segments
        SET label = 'Price Reporting', updated_at = now()
        WHERE code = 'BENCHMARK_PRICE_REPORTING'
    """))
    op.execute(sa.text("""
        UPDATE taxonomy_segments
        SET label = 'Cross-Asset Terminal', updated_at = now()
        WHERE code = 'FINANCIAL_MULTI_ASSET'
    """))
    op.execute(sa.text("""
        UPDATE taxonomy_segments
        SET label = 'Chemicals & Downstream', updated_at = now()
        WHERE code = 'CHEMICALS_DOWNSTREAM'
    """))
    op.execute(sa.text("""
        UPDATE taxonomy_segments
        SET label = 'Power & Gas', updated_at = now()
        WHERE code = 'POWER_GAS'
    """))
    op.execute(sa.text("""
        UPDATE taxonomy_segments
        SET label = 'Shipping & Freight', updated_at = now()
        WHERE code = 'SHIPPING_FREIGHT'
    """))

    # ── Gap 5: taxonomy_delivery_methods — 4 label corrections ───────────────
    op.execute(sa.text("""
        UPDATE taxonomy_delivery_methods
        SET label = 'UI Platform', updated_at = now()
        WHERE code = 'WEB_PLATFORM'
    """))
    op.execute(sa.text("""
        UPDATE taxonomy_delivery_methods
        SET label = 'PDF Research', updated_at = now()
        WHERE code = 'PDF_REPORT'
    """))
    op.execute(sa.text("""
        UPDATE taxonomy_delivery_methods
        SET label = 'Excel Plug-in', updated_at = now()
        WHERE code = 'EXCEL_ADDIN'
    """))
    op.execute(sa.text("""
        UPDATE taxonomy_delivery_methods
        SET label = 'Email', updated_at = now()
        WHERE code = 'EMAIL_REPORT'
    """))

    # ── Gap 6: taxonomy_pricing_models — 2 label corrections ─────────────────
    op.execute(sa.text("""
        UPDATE taxonomy_pricing_models
        SET label = 'Seat-Based', updated_at = now()
        WHERE code = 'PER_SEAT'
    """))
    op.execute(sa.text("""
        UPDATE taxonomy_pricing_models
        SET label = 'Data Feed License', updated_at = now()
        WHERE code = 'DATA_FEED_LICENSING'
    """))


def downgrade() -> None:
    # ── Reverse Gap 6: pricing model labels ───────────────────────────────────
    op.execute(sa.text("""
        UPDATE taxonomy_pricing_models
        SET label = 'Data Feed Licensing', updated_at = now()
        WHERE code = 'DATA_FEED_LICENSING'
    """))
    op.execute(sa.text("""
        UPDATE taxonomy_pricing_models
        SET label = 'Per Seat', updated_at = now()
        WHERE code = 'PER_SEAT'
    """))

    # ── Reverse Gap 5: delivery method labels ─────────────────────────────────
    op.execute(sa.text("""
        UPDATE taxonomy_delivery_methods
        SET label = 'Email Report', updated_at = now()
        WHERE code = 'EMAIL_REPORT'
    """))
    op.execute(sa.text("""
        UPDATE taxonomy_delivery_methods
        SET label = 'Excel Add-In', updated_at = now()
        WHERE code = 'EXCEL_ADDIN'
    """))
    op.execute(sa.text("""
        UPDATE taxonomy_delivery_methods
        SET label = 'PDF Report', updated_at = now()
        WHERE code = 'PDF_REPORT'
    """))
    op.execute(sa.text("""
        UPDATE taxonomy_delivery_methods
        SET label = 'Web Platform', updated_at = now()
        WHERE code = 'WEB_PLATFORM'
    """))

    # ── Reverse Gap 4: segment labels ─────────────────────────────────────────
    op.execute(sa.text("""
        UPDATE taxonomy_segments
        SET label = 'Shipping Freight', updated_at = now()
        WHERE code = 'SHIPPING_FREIGHT'
    """))
    op.execute(sa.text("""
        UPDATE taxonomy_segments
        SET label = 'Power Gas', updated_at = now()
        WHERE code = 'POWER_GAS'
    """))
    op.execute(sa.text("""
        UPDATE taxonomy_segments
        SET label = 'Chemicals Downstream', updated_at = now()
        WHERE code = 'CHEMICALS_DOWNSTREAM'
    """))
    op.execute(sa.text("""
        UPDATE taxonomy_segments
        SET label = 'Cross-Asset Data/Terminal', updated_at = now()
        WHERE code = 'FINANCIAL_MULTI_ASSET'
    """))
    op.execute(sa.text("""
        UPDATE taxonomy_segments
        SET label = 'Price Reporting Agency (PRA)', updated_at = now()
        WHERE code = 'BENCHMARK_PRICE_REPORTING'
    """))

    # ── Reverse Gap 3: restore REFINERY_MONITORING to POWER_GAS ──────────────
    op.execute(sa.text("""
        UPDATE taxonomy_subsegments
        SET segment_code = 'POWER_GAS', updated_at = now()
        WHERE code = 'REFINERY_MONITORING'
    """))

    # ── Reverse Gap 2: restore "Crude / Products" ─────────────────────────────
    op.execute(sa.text("""
        UPDATE taxonomy_market_sectors
        SET label = 'Crude / Products', updated_at = now()
        WHERE code = 'CRUDE_PRODUCTS'
    """))

    # ── Reverse Gap 1 cont.: restore data type labels ─────────────────────────
    op.execute(sa.text("""
        UPDATE taxonomy_data_types
        SET label = 'Historical Data', updated_at = now()
        WHERE code = 'HISTORICAL_DATA'
    """))
    op.execute(sa.text("""
        UPDATE taxonomy_data_types
        SET label = 'Analytics & Tools', updated_at = now()
        WHERE code = 'ANALYTICS_TOOLS'
    """))
    op.execute(sa.text("""
        UPDATE taxonomy_data_types
        SET label = 'Price & Market Forecasts', updated_at = now()
        WHERE code = 'PRICE_MARKET_FORECASTS'
    """))

    # ── Reverse Gap 1: remove inserted data type rows ─────────────────────────
    op.execute(sa.text("""
        DELETE FROM taxonomy_data_types
        WHERE code IN (
            'FORWARD_CURVES',
            'SATELLITE_DERIVED_METRICS',
            'COST_CURVES',
            'TRANSACTION_DATA'
        )
    """))
