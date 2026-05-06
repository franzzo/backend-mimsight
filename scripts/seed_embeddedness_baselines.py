"""
One-time backfill: seed platform-baseline embeddedness profiles for vendor products
that were ingested before the PRODUCT_CATALOG post-hook was implemented.

As of the post-hook addition to loaders/product_catalog.py, every newly ingested
product automatically receives a baseline ProductEmbeddednessProfile row.
This script is only needed to backfill products that were already in the catalogue
before that change — it is safe to run at any time and is fully idempotent.

Architecture tier: platform catalogue data (Tier 2 adjacent).
  - Does NOT touch Alembic bootstrap rows (roles, tenants, users).
  - Does NOT touch taxonomy.
  - Does NOT touch tenant-scoped data (no tenant_id).
  - Pre-requisite: `alembic upgrade heads` AND PRODUCT_CATALOG ingestion have both run.

Behaviour:
  - Inserts one default profile (usage_context = NULL) per vendor product that
    does not already have one, using product_name / product_category heuristics.
  - Fully idempotent: WHERE NOT EXISTS guard means re-running is safe.
  - Additive only: never deletes or overwrites existing profiles.
  - No APP_ENV guard — this is real platform data, safe to run in production.

Usage:
  Local:   uv run python scripts/seed_embeddedness_baselines.py
  Railway: railway run python scripts/seed_embeddedness_baselines.py
"""

import os
import re
import sys

from sqlalchemy import create_engine, text

DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL is not set.")

_SEED_NOTE = "Platform baseline — seeded automatically"

_SQL = text("""
    INSERT INTO product_embeddedness_profiles (
        profile_id,
        product_id,
        usage_context,
        api_integrated,
        used_in_model,
        benchmark_dependency,
        reporting_dependency,
        last_reviewed_at,
        last_reviewed_by,
        notes,
        created_at,
        updated_at
    )
    SELECT
        gen_random_uuid(),
        vp.product_id,
        NULL,

        CASE
            WHEN vp.product_name ILIKE '%API%'
              OR vp.product_name ILIKE '%Feed%'
              OR vp.product_name ILIKE '%Data License%'
              OR vp.product_name ILIKE '%EMSX%'
              OR vp.product_name ILIKE '%Connect%'
              OR vp.product_name ILIKE '%Stream%'
                THEN 'HIGH'
            WHEN vp.product_category IN ('TRAINING', 'SUPPORT', 'PROFESSIONAL_SERVICES')
                THEN 'LOW'
            ELSE 'MEDIUM'
        END,

        CASE
            WHEN vp.product_name ILIKE '%Terminal%'
              OR vp.product_name ILIKE '%Analytics%'
              OR vp.product_name ILIKE '%Model%'
              OR vp.product_name ILIKE '%Pricing%'
              OR vp.product_name ILIKE '%Benchmark%'
              OR vp.product_name ILIKE '%Assessment%'
                THEN 'HIGH'
            WHEN vp.product_category IN ('TRAINING', 'SUPPORT', 'PROFESSIONAL_SERVICES', 'NEWS')
                THEN 'LOW'
            ELSE 'MEDIUM'
        END,

        CASE
            WHEN vp.product_category IN ('PRICE_REPORTING', 'BENCHMARK', 'REFERENCE_DATA')
              OR vp.product_name ILIKE '%Benchmark%'
              OR vp.product_name ILIKE '%Assessment%'
              OR vp.product_name ILIKE '%Price%'
              OR vp.product_name ILIKE '%Index%'
                THEN 'HIGH'
            WHEN vp.product_category IN ('TRAINING', 'SUPPORT', 'NEWS', 'TERMINAL')
                THEN 'LOW'
            ELSE 'MEDIUM'
        END,

        CASE
            WHEN vp.product_category IN ('COMPLIANCE', 'REGULATORY', 'RISK_REPORTING')
              OR vp.product_name ILIKE '%Report%'
              OR vp.product_name ILIKE '%Compliance%'
              OR vp.product_name ILIKE '%Regulatory%'
              OR vp.product_name ILIKE '%Risk%'
                THEN 'HIGH'
            WHEN vp.product_category IN ('TRAINING', 'SUPPORT')
                THEN 'LOW'
            ELSE 'MEDIUM'
        END,

        '2026-04-25',
        NULL,
        :note,
        now(),
        now()

    FROM vendor_products vp
    WHERE vp.deleted_at IS NULL
      AND NOT EXISTS (
          SELECT 1
          FROM product_embeddedness_profiles pep
          WHERE pep.product_id = vp.product_id
            AND pep.usage_context IS NULL
            AND pep.deleted_at IS NULL
      );
""")


def run() -> None:
    sync_url = re.sub(r"^postgres(ql)?(\+\w+)?://", "postgresql+psycopg://", DATABASE_URL)
    engine = create_engine(sync_url)

    with engine.begin() as conn:
        # Fail fast if ingestion has not run yet.
        (product_count,) = conn.execute(
            text("SELECT COUNT(*) FROM vendor_products WHERE deleted_at IS NULL")
        ).one()
        if product_count == 0:
            print("No vendor products found — run the PRODUCT_CATALOG ingestion pipeline first.")
            sys.exit(1)

        result = conn.execute(_SQL, {"note": _SEED_NOTE})
        inserted = result.rowcount

        (total,) = conn.execute(
            text("""
                SELECT COUNT(*) FROM product_embeddedness_profiles
                WHERE usage_context IS NULL AND deleted_at IS NULL
            """)
        ).one()

    print(f"Done — inserted {inserted} baseline profiles ({total} total default profiles).")


if __name__ == "__main__":
    run()
