"""Loader for PRODUCT_CATALOG template — upserts VendorProduct records in the shared catalog.

Critical differences from tenant-scoped loaders:
  - Writes to the shared `vendor_products` table (no tenant_id, no RLS).
  - Requires PLATFORM_ADMIN role — checked before any DB writes.
  - FULL_REPLACE is intentionally blocked: the shared product catalog is
    referenced by FK from every tenant's subscriptions and overlap analyses;
    a full replace would cascade-delete live tenant data.
"""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import IngestionError
from app.domains.ingestion.models import DataIngestionBatch
from app.domains.ingestion.row_models.product_catalog import ValidatedProductCatalogRow
from app.domains.vendors.models import VendorProduct
from app.shared.enums import IngestionMode


async def load_product_catalog(
    session: AsyncSession,
    rows: list[ValidatedProductCatalogRow],
    batch: DataIngestionBatch,
    user_id: UUID,
) -> dict:
    """Upsert VendorProduct records from validated PRODUCT_CATALOG rows.

    APPEND mode:
      - Rows with existing_product_id IS None → INSERT new VendorProduct.
        delivery_method is guaranteed non-None by the validator for new rows.
      - Rows with existing_product_id IS NOT None → SKIP (increment products_skipped).

    INCREMENTAL_UPDATE mode:
      - Rows with existing_product_id IS None → INSERT new VendorProduct.
      - Rows with existing_product_id IS NOT None → UPDATE non-None fields only.
        delivery_method, embeddedness_indicators, and is_active are omitted when
        None to preserve existing DB values (supports partial update CSVs).

    Returns:
        {"products_created": int, "products_updated": int, "products_skipped": int}
    """
    # ── PERMISSION CHECK — must be the very first check, before any DB writes ──
    from app.domains.tenants.models import UserAccount
    user = await session.get(UserAccount, user_id)
    if not user or user.role.role_name != "PLATFORM_ADMIN":
        raise IngestionError("PRODUCT_CATALOG ingestion requires PLATFORM_ADMIN role")

    # ── FULL_REPLACE GUARD ────────────────────────────────────────────────────
    # FULL_REPLACE is intentionally not supported for the shared product catalog.
    # Deleting all vendor_products would cascade-break FK references from tenant
    # subscriptions and overlap analyses across every tenant in the system.
    if batch.ingestion_mode == IngestionMode.FULL_REPLACE:
        raise IngestionError(
            "FULL_REPLACE is not supported for PRODUCT_CATALOG. "
            "Use INCREMENTAL_UPDATE to update existing products or APPEND to add new ones."
        )

    products_created = 0
    products_updated = 0
    products_skipped = 0

    for row in rows:
        if row.existing_product_id is None:
            # ── INSERT new VendorProduct ──────────────────────────────────────
            # delivery_method is guaranteed non-None by validator for new rows.
            # Guard defensively so a validator bug fails loudly rather than
            # silently inserting a product with an empty delivery_method array.
            if row.delivery_method is None:
                raise IngestionError(
                    f"Row {row.row_number}: delivery_method is None for new product — validator bug"
                )
            delivery_stored = list(row.delivery_method)
            embeddedness_stored = row.embeddedness_indicators or None

            product = VendorProduct(
                vendor_id=row.vendor_id,
                product_name=row.product_name,
                product_code=row.product_code,
                product_category=row.product_category,
                delivery_method=delivery_stored,
                update_frequency=row.update_frequency or None,
                pricing_model=row.pricing_model,
                indicative_price_range=row.indicative_price_range,
                product_url=row.product_url,
                product_description=row.product_description,
                target_user_group=row.target_user_group,
                product_criticality=row.product_criticality,
                embeddedness_indicators=embeddedness_stored,
                product_subsegment=row.product_subsegment,
                is_active=row.is_active if row.is_active is not None else True,
            )
            session.add(product)
            await session.flush()
            products_created += 1

        elif batch.ingestion_mode == IngestionMode.APPEND:
            # APPEND: skip existing products
            products_skipped += 1

        else:
            # INCREMENTAL_UPDATE: update non-None fields only
            existing = await session.get(VendorProduct, row.existing_product_id)
            if existing is None:
                # Race condition — product deleted between validation and load; skip.
                products_skipped += 1
                continue

            update: dict = {}

            # Always update required fields when present
            update["product_category"] = row.product_category

            # Array/list fields — only include when not None (preserve DB value)
            if row.delivery_method is not None:
                update["delivery_method"] = [v for v in row.delivery_method]
            if row.embeddedness_indicators is not None:
                update["embeddedness_indicators"] = row.embeddedness_indicators

            # Scalar optional fields — only include when not None
            if row.product_code is not None:
                update["product_code"] = row.product_code
            if row.product_description is not None:
                update["product_description"] = row.product_description
            if row.update_frequency is not None:
                update["update_frequency"] = row.update_frequency
            if row.target_user_group is not None:
                update["target_user_group"] = row.target_user_group
            if row.pricing_model is not None:
                update["pricing_model"] = row.pricing_model
            if row.indicative_price_range is not None:
                update["indicative_price_range"] = row.indicative_price_range
            if row.product_url is not None:
                update["product_url"] = row.product_url
            if row.product_criticality is not None:
                update["product_criticality"] = row.product_criticality
            if row.product_subsegment is not None:
                update["product_subsegment"] = row.product_subsegment
            if row.is_active is not None:
                update["is_active"] = row.is_active

            for attr, value in update.items():
                setattr(existing, attr, value)

            await session.flush()
            products_updated += 1

    return {
        "products_created": products_created,
        "products_updated": products_updated,
        "products_skipped": products_skipped,
    }
