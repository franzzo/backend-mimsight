"""Loader for PRODUCT_CAPABILITIES template — upserts ProductCapability records.

Writes to the shared `product_capabilities` table (no tenant_id, no RLS).
Requires PLATFORM_ADMIN role — checked before any DB writes.

FULL_REPLACE semantics (per-product-in-batch):
  Soft-deletes all existing capabilities for each distinct product that appears
  in the upload, then inserts the new capabilities from the batch.  This lets a
  platform admin atomically replace a product's full capability profile while
  leaving other products untouched.
"""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import IngestionError
from app.domains.ingestion.models import DataIngestionBatch
from app.domains.ingestion.row_models.product_capabilities import ValidatedProductCapabilityRow
from app.domains.vendors.models import ProductCapability
from app.shared.enums import IngestionMode
from app.shared.models import utcnow


async def load_product_capabilities(
    session: AsyncSession,
    rows: list[ValidatedProductCapabilityRow],
    batch: DataIngestionBatch,
    user_id: UUID,
) -> dict:
    """Upsert ProductCapability records from validated PRODUCT_CAPABILITIES rows.

    APPEND mode:
      - Rows with existing_capability_id IS None → INSERT new capability.
      - Rows with existing_capability_id IS NOT None → SKIP.

    INCREMENTAL_UPDATE mode:
      - Rows with existing_capability_id IS None → INSERT new capability.
      - Rows with existing_capability_id IS NOT None → UPDATE non-None fields
        (capability_detail, is_included, add_on_cost).

    FULL_REPLACE mode (per product in batch):
      - Soft-delete ALL existing capabilities for each product_id in the batch.
      - INSERT all rows from the batch as new records.

    Returns:
        {
          "capabilities_created": int,
          "capabilities_updated": int,
          "capabilities_skipped": int,
        }
    """
    # ── PERMISSION CHECK ───────────────────────────────────────────────────────
    from app.domains.tenants.models import UserAccount
    user = await session.get(UserAccount, user_id)
    if not user or user.role.role_name != "PLATFORM_ADMIN":
        raise IngestionError("PRODUCT_CAPABILITIES ingestion requires PLATFORM_ADMIN role")

    capabilities_created = 0
    capabilities_updated = 0
    capabilities_skipped = 0

    # ── FULL_REPLACE: soft-delete all capabilities for products in batch ───────
    if batch.ingestion_mode == IngestionMode.FULL_REPLACE:
        product_ids = {row.product_id for row in rows}
        now = utcnow()

        result = await session.execute(
            select(ProductCapability).where(
                ProductCapability.product_id.in_(product_ids),
                ProductCapability.deleted_at.is_(None),
            )
        )
        for cap in result.scalars().all():
            cap.deleted_at = now

        await session.flush()

        seen_in_batch: set[tuple] = set()
        for row in rows:
            batch_key = (row.product_id, row.capability_code)
            if batch_key in seen_in_batch:
                capabilities_skipped += 1
                continue
            seen_in_batch.add(batch_key)
            session.add(_build_capability(row, user_id))
            capabilities_created += 1

        return {
            "capabilities_created": capabilities_created,
            "capabilities_updated": capabilities_updated,
            "capabilities_skipped": capabilities_skipped,
        }

    # ── APPEND / INCREMENTAL_UPDATE ────────────────────────────────────────────
    for row in rows:
        if row.existing_capability_id is None:
            session.add(_build_capability(row, user_id))
            await session.flush()
            capabilities_created += 1

        elif batch.ingestion_mode == IngestionMode.APPEND:
            capabilities_skipped += 1

        else:
            # INCREMENTAL_UPDATE: update non-immutable fields only
            existing = await session.get(ProductCapability, row.existing_capability_id)
            if existing is None:
                # Race condition — deleted between validation and load; skip.
                capabilities_skipped += 1
                continue

            existing.is_included = row.is_included
            if row.capability_detail is not None:
                existing.capability_detail = row.capability_detail
            if row.add_on_cost is not None:
                existing.add_on_cost = row.add_on_cost
            existing.updated_by = user_id

            await session.flush()
            capabilities_updated += 1

    return {
        "capabilities_created": capabilities_created,
        "capabilities_updated": capabilities_updated,
        "capabilities_skipped": capabilities_skipped,
    }


def _build_capability(
    row: ValidatedProductCapabilityRow,
    user_id: UUID,
) -> ProductCapability:
    """Construct a new ProductCapability ORM object from a validated row."""
    return ProductCapability(
        product_id=row.product_id,
        capability_code=row.capability_code,
        capability_detail=row.capability_detail,
        is_included=row.is_included,
        add_on_cost=row.add_on_cost,
        created_by=user_id,
        updated_by=user_id,
    )
