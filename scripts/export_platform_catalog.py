"""Export platform-scope Vendor and Product data as ingestion-ready CSV backup files.

Produces two files:
  vendor_catalog_backup_<timestamp>.csv   — re-ingestable via VENDOR_CATALOG template
  product_catalog_backup_<timestamp>.csv  — re-ingestable via PRODUCT_CATALOG template

Column order matches the template exactly so the files can be uploaded directly
through the frontend /ingestion UI without any editing.

Usage:
    uv run python scripts/export_platform_catalog.py
    uv run python scripts/export_platform_catalog.py --output-dir /tmp/backup
"""

import argparse
import csv
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import psycopg
from psycopg.rows import dict_row


# ── Connection ────────────────────────────────────────────────────────────────

def _connect():
    return psycopg.connect(
        host=os.getenv("PGHOST", "localhost"),
        port=int(os.getenv("PGPORT", "5434")),
        dbname=os.getenv("PGDATABASE", "market_intelligence"),
        user=os.getenv("PGUSER", "mktintel"),
        password=os.getenv("PGPASSWORD", "mktintel_dev"),
        row_factory=dict_row,
    )


# ── VENDOR_CATALOG columns — must match templates/vendor_catalog.py exactly ──

VENDOR_CATALOG_COLUMNS = [
    "vendor_name",
    "vendor_type",
    "primary_segment",
    "secondary_segments",
    "market_sector",
    "primary_region",
    "is_active",
    "headquarters_country",
    "website_url",
    "logo_url",
    "year_founded",
    "parent_company",
    "vendor_aliases",
    "vendor_description",
    "market_positioning",
    "key_strengths",
    "key_limitations",
    "pricing_by_market_data",
    "pricing_by_terminal",
    "pricing_by_region",
    "pricing_by_enterprise",
    "license_structure",
    "typical_discount_range_low",
    "typical_discount_range_high",
    "typical_annual_uplift_low",
    "typical_annual_uplift_high",
    "procurement_negotiation_leverage_notes",
    "typical_annual_uplift_notes",
    "parent_vendor_name",
]

# ── PRODUCT_CATALOG columns — must match templates/product_catalog.py exactly ─

PRODUCT_CATALOG_COLUMNS = [
    "vendor_name",
    "product_name",
    "product_code",
    "product_url",
    "product_category",
    "update_frequency",
    "pricing_model",
    "indicative_price_range",
    "product_description",
    "target_user_group",
    "product_criticality",
    "product_subsegment",
    "license_structure",
    "benchmark_accreditation",
    "is_active",
]


# ── Queries ───────────────────────────────────────────────────────────────────

VENDOR_QUERY = """
SELECT
    v.vendor_name,
    v.vendor_type,
    v.primary_segment,
    COALESCE(
        string_agg(vss.segment_code, ',' ORDER BY vss.segment_code),
        ''
    )                                                       AS secondary_segments,
    COALESCE(v.market_sector, '')                           AS market_sector,
    COALESCE(v.primary_region, '')                          AS primary_region,
    CASE WHEN v.is_active THEN 'TRUE' ELSE 'FALSE' END      AS is_active,
    COALESCE(v.headquarters_country, '')                    AS headquarters_country,
    COALESCE(v.website_url, '')                             AS website_url,
    COALESCE(v.logo_url, '')                                AS logo_url,
    COALESCE(v.year_founded::text, '')                      AS year_founded,
    COALESCE(v.parent_company, '')                          AS parent_company,
    COALESCE(array_to_string(v.vendor_aliases, ','), '')    AS vendor_aliases,
    COALESCE(v.vendor_description, '')                      AS vendor_description,
    COALESCE(v.market_positioning, '')                      AS market_positioning,
    COALESCE(v.key_strengths, '')                           AS key_strengths,
    COALESCE(v.key_limitations, '')                         AS key_limitations,
    COALESCE(v.pricing_by_market_data, '')                  AS pricing_by_market_data,
    COALESCE(v.pricing_by_terminal, '')                     AS pricing_by_terminal,
    COALESCE(v.pricing_by_region, '')                       AS pricing_by_region,
    COALESCE(v.pricing_by_enterprise, '')                   AS pricing_by_enterprise,
    COALESCE(v.license_structure, '')                       AS license_structure,
    COALESCE(v.typical_discount_range_low::text, '')        AS typical_discount_range_low,
    COALESCE(v.typical_discount_range_high::text, '')       AS typical_discount_range_high,
    COALESCE(v.typical_annual_uplift_low::text, '')         AS typical_annual_uplift_low,
    COALESCE(v.typical_annual_uplift_high::text, '')        AS typical_annual_uplift_high,
    COALESCE(v.procurement_negotiation_leverage_notes, '')  AS procurement_negotiation_leverage_notes,
    COALESCE(v.typical_annual_uplift_notes, '')             AS typical_annual_uplift_notes,
    COALESCE(pv.vendor_name, '')                            AS parent_vendor_name
FROM vendors v
LEFT JOIN vendor_secondary_segments vss
    ON vss.vendor_id = v.vendor_id
LEFT JOIN vendors pv
    ON pv.vendor_id = v.parent_vendor_id
    AND pv.deleted_at IS NULL
WHERE v.deleted_at IS NULL
GROUP BY
    v.vendor_id,
    v.vendor_name, v.vendor_type, v.primary_segment,
    v.market_sector, v.primary_region, v.is_active,
    v.headquarters_country, v.website_url, v.logo_url,
    v.year_founded, v.parent_company, v.vendor_aliases,
    v.vendor_description, v.market_positioning,
    v.key_strengths, v.key_limitations,
    v.pricing_by_market_data, v.pricing_by_terminal,
    v.pricing_by_region, v.pricing_by_enterprise,
    v.license_structure,
    v.typical_discount_range_low, v.typical_discount_range_high,
    v.typical_annual_uplift_low, v.typical_annual_uplift_high,
    v.procurement_negotiation_leverage_notes,
    v.typical_annual_uplift_notes,
    pv.vendor_name
ORDER BY v.vendor_name;
"""

PRODUCT_QUERY = """
SELECT
    v.vendor_name                                           AS vendor_name,
    p.product_name,
    COALESCE(p.product_code, '')                            AS product_code,
    COALESCE(p.product_url, '')                             AS product_url,
    p.product_category,
    COALESCE(p.update_frequency, '')                        AS update_frequency,
    COALESCE(p.pricing_model, '')                           AS pricing_model,
    COALESCE(p.indicative_price_range, '')                  AS indicative_price_range,
    COALESCE(p.product_description, '')                     AS product_description,
    COALESCE(p.target_user_group, '')                       AS target_user_group,
    COALESCE(p.product_criticality, '')                     AS product_criticality,
    COALESCE(p.product_subsegment, '')                      AS product_subsegment,
    COALESCE(p.license_structure, '')                       AS license_structure,
    COALESCE(p.benchmark_accreditation, '')                 AS benchmark_accreditation,
    CASE WHEN p.is_active THEN 'TRUE' ELSE 'FALSE' END      AS is_active
FROM vendor_products p
JOIN vendors v
    ON v.vendor_id = p.vendor_id
    AND v.deleted_at IS NULL
WHERE p.deleted_at IS NULL
ORDER BY v.vendor_name, p.product_name;
"""


# ── Export helpers ────────────────────────────────────────────────────────────

def _write_csv(path: Path, columns: list[str], rows) -> int:
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        count = 0
        for row in rows:
            writer.writerow(dict(row))
            count += 1
    return count


def export(output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

    vendor_path = output_dir / f"vendor_catalog_backup_{timestamp}.csv"
    product_path = output_dir / f"product_catalog_backup_{timestamp}.csv"

    print("Connecting to database…")
    conn = _connect()
    try:
        with conn.cursor() as cur:
            print("Exporting vendors…")
            cur.execute(VENDOR_QUERY)
            vendor_rows = cur.fetchall()
            vendor_count = _write_csv(vendor_path, VENDOR_CATALOG_COLUMNS, vendor_rows)
            print(f"  {vendor_count} vendors → {vendor_path}")

            print("Exporting products…")
            cur.execute(PRODUCT_QUERY)
            product_rows = cur.fetchall()
            product_count = _write_csv(product_path, PRODUCT_CATALOG_COLUMNS, product_rows)
            print(f"  {product_count} products → {product_path}")
    finally:
        conn.close()

    print("\nDone. Re-ingest via /ingestion UI:")
    print(f"  1. Upload {vendor_path.name} with template VENDOR_CATALOG")
    print(f"  2. Upload {product_path.name} with template PRODUCT_CATALOG")
    print("  Use INCREMENTAL_UPDATE mode to preserve existing records.")


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Export platform catalog as ingestion-ready CSVs")
    parser.add_argument(
        "--output-dir",
        default="scripts/backups",
        help="Directory to write CSV files into (default: scripts/backups)",
    )
    args = parser.parse_args()
    export(Path(args.output_dir))
