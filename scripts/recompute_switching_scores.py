"""One-time recompute script: populate 3-level switching difficulty scores.

Triggered after migration p108a1b2c3d4e5 which created:
  - subscription_switching_scores  (empty after migration)
  - product_switching_scores       (empty after migration)
  - vendor_risk_scores.switching_difficulty_max  (0 after migration)

Safe to run on any environment — reads existing tenant + vendor data,
calls recompute_vendor_risk for each active vendor. NO data is wiped.

Usage:
  Local:   uv run python scripts/recompute_switching_scores.py
  Railway: railway run python scripts/recompute_switching_scores.py
"""

import asyncio
import os
import sys
from pathlib import Path

# Ensure backend package is importable when run from repo root or scripts/
backend_root = str(Path(__file__).resolve().parent.parent)
if backend_root not in sys.path:
    sys.path.insert(0, backend_root)

DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL is not set.")


async def main() -> None:
    from sqlalchemy import text
    from app.core.database import async_session_factory
    from app.domains.portfolio_insights.service import recompute_vendor_risk

    async with async_session_factory() as session:
        # Bypass RLS by reading tenants directly (no RLS on tenants table),
        # then join to vendors via active subscriptions — no current_tenant_id needed.
        rows = await session.execute(
            text("""
                SELECT DISTINCT
                    c.tenant_id,
                    c.vendor_id,
                    v.vendor_name
                FROM contracts c
                JOIN vendors v ON v.vendor_id = c.vendor_id
                WHERE c.deleted_at IS NULL
                  AND c.contract_status NOT IN ('EXPIRED', 'TERMINATED')
                  AND v.deleted_at IS NULL
                ORDER BY c.tenant_id, v.vendor_name
            """)
        )
        pairs = rows.mappings().all()

    if not pairs:
        print("No active contracts found — nothing to recompute.")
        return

    print(f"Found {len(pairs)} (tenant, vendor) pairs to recompute.")

    ok = 0
    failed = 0
    for row in pairs:
        tenant_id = row["tenant_id"]
        vendor_id = row["vendor_id"]
        vendor_name = row["vendor_name"]
        try:
            async with async_session_factory() as session:
                await recompute_vendor_risk(session, tenant_id, vendor_id)
                await session.commit()
            ok += 1
            print(f"  ✓ {vendor_name}")
        except Exception as exc:
            failed += 1
            print(f"  ✗ {vendor_name}: {exc}")

    print(f"\nDone — {ok} recomputed, {failed} failed.")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
