"""Loader for PRODUCT_DELIVERY_METHODS template — upserts delivery method rows.

Writes to the shared `product_delivery_methods` junction table (no tenant_id,
no RLS). Requires PLATFORM_ADMIN role.

FULL_REPLACE semantics (per-product-in-batch):
  Soft-deletes all existing delivery methods for each distinct product that
  appears in the upload, then inserts the new rows from the batch. This lets a
  platform admin atomically replace a product's full delivery method profile
  while leaving unrelated products untouched.
"""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import IngestionError
from app.domains.ingestion.models import DataIngestionBatch
from app.domains.ingestion.row_models.product_delivery_methods import ValidatedProductDeliveryMethodRow
from app.domains.vendors.models import ProductDeliveryMethod
from app.shared.enums import IngestionMode
from app.shared.models import utcnow


async def load_product_delivery_methods(
    session: AsyncSession,
    rows: list[ValidatedProductDeliveryMethodRow],
    batch: DataIngestionBatch,
    user_id: UUID,
) -> dict:
    """Upsert product delivery method rows from validated PRODUCT_DELIVERY_METHODS rows.

    APPEND mode:
      - Rows with existing_id IS None → INSERT new mapping.
      - Rows with existing_id IS NOT None → SKIP (already exists).

    INCREMENTAL_UPDATE mode:
      - Rows with existing_id IS None → INSERT new mapping.
      - Rows with existing_id IS NOT None → UPDATE is_included and add_on_cost.

    FULL_REPLACE mode (per product in batch):
      - Collect the distinct set of product_ids from the batch.
      - Soft-delete ALL existing delivery methods for those products.
      - INSERT all rows from the batch as new records.

    Returns:
        {
          "delivery_methods_created": int,
          "delivery_methods_updated": int,
          "delivery_methods_skipped": int,
        }
    """
    # ── PERMISSION CHECK ──────────────────────────────────────────────────────
    from app.domains.tenants.models import UserAccount
    user = await session.get(UserAccount, user_id)
    if not user or user.role.role_name != "PLATFORM_ADMIN":
        raise IngestionError("PRODUCT_DELIVERY_METHODS ingestion requires PLATFORM_ADMIN role")

    delivery_methods_created = 0
    delivery_methods_updated = 0
    delivery_methods_skipped = 0

    # ── FULL_REPLACE: soft-delete all existing mappings for products in batch ─
    if batch.ingestion_mode == IngestionMode.FULL_REPLACE:
        product_ids = {row.product_id for row in rows}
        now = utcnow()

        result = await session.execute(
            select(ProductDeliveryMethod).where(
                ProductDeliveryMethod.product_id.in_(product_ids),
                ProductDeliveryMethod.deleted_at.is_(None),
            )
        )
        for dm in result.scalars().all():
            dm.deleted_at = now

        await session.flush()

        seen_in_batch: set[tuple] = set()
        for row in rows:
            batch_key = (row.product_id, row.delivery_method_code)
            if batch_key in seen_in_batch:
                delivery_methods_skipped += 1
                continue
            seen_in_batch.add(batch_key)
            _insert_delivery_method(session, row, user_id)
            delivery_methods_created += 1

        return {
            "delivery_methods_created": delivery_methods_created,
            "delivery_methods_updated": delivery_methods_updated,
            "delivery_methods_skipped": delivery_methods_skipped,
        }

    # ── APPEND / INCREMENTAL_UPDATE ───────────────────────────────────────────
    for row in rows:
        if row.existing_id is None:
            _insert_delivery_method(session, row, user_id)
            delivery_methods_created += 1

        elif batch.ingestion_mode == IngestionMode.APPEND:
            delivery_methods_skipped += 1

        else:
            # INCREMENTAL_UPDATE — update is_included and add_on_cost
            existing = await session.get(ProductDeliveryMethod, row.existing_id)
            if existing is None:
                # Race condition — row deleted between validation and load; skip.
                delivery_methods_skipped += 1
                continue
            existing.is_included = row.is_included
            existing.add_on_cost = row.add_on_cost
            existing.updated_by = user_id
            await session.flush()
            delivery_methods_updated += 1

    return {
        "delivery_methods_created": delivery_methods_created,
        "delivery_methods_updated": delivery_methods_updated,
        "delivery_methods_skipped": delivery_methods_skipped,
    }


def _insert_delivery_method(
    session,
    row: ValidatedProductDeliveryMethodRow,
    user_id: UUID,
) -> None:
    """Insert a new ProductDeliveryMethod row."""
    dm = ProductDeliveryMethod(
        product_id=row.product_id,
        delivery_method_code=row.delivery_method_code,
        is_included=row.is_included,
        add_on_cost=row.add_on_cost,
        created_by=user_id,
        updated_by=user_id,
    )
    session.add(dm)
