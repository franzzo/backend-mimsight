"""Loader for PRODUCT_COVERAGE template — upserts coverage records for vendor products.

Writes to three shared catalog tables (no tenant_id, no RLS):
  - product_commodity_coverages  (coverage_type == COMMODITY)
  - product_geography_coverages  (coverage_type == GEOGRAPHY)
  - product_datatype_coverages   (coverage_type == DATATYPE)

Requires PLATFORM_ADMIN role — checked before any DB writes.

FULL_REPLACE semantics (per-product-in-batch):
  Soft-deletes all existing coverages for each distinct product that appears in
  the upload, then inserts the new coverages from the batch.  This lets a
  platform admin atomically replace a product's full coverage profile while
  leaving unrelated products untouched.
"""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import IngestionError
from app.domains.ingestion.models import DataIngestionBatch
from app.domains.ingestion.row_models.product_coverage import ValidatedProductCoverageRow
from app.domains.vendors.models import (
    ProductCommodityCoverage,
    ProductDatatypeCoverage,
    ProductGeographyCoverage,
)
from app.shared.enums import (
    CommodityCoverageDepth,
    DatatypeCoverageDepth,
    GeographyCoverageDepth,
    IngestionMode,
)
from app.shared.models import utcnow


async def load_product_coverage(
    session: AsyncSession,
    rows: list[ValidatedProductCoverageRow],
    batch: DataIngestionBatch,
    user_id: UUID,
) -> dict:
    """Upsert product coverage records from validated PRODUCT_COVERAGE rows.

    APPEND mode:
      - Rows with existing_coverage_id IS None  → INSERT new coverage record.
      - Rows with existing_coverage_id IS NOT None → SKIP (already exists).

    INCREMENTAL_UPDATE mode:
      - Rows with existing_coverage_id IS None  → INSERT new coverage record.
      - Rows with existing_coverage_id IS NOT None → UPDATE coverage_depth (and
        notes for COMMODITY coverages). Other fields are immutable keys.

    FULL_REPLACE mode (per product in batch):
      - Collect the distinct set of product_ids from the batch.
      - Soft-delete ALL existing coverages for those products across all three
        coverage tables.
      - INSERT all rows from the batch as new records.

    Returns:
        {
          "coverages_created": int,
          "coverages_updated": int,
          "coverages_skipped": int,
        }
    """
    # ── PERMISSION CHECK ───────────────────────────────────────────────────────
    from app.domains.tenants.models import UserAccount
    user = await session.get(UserAccount, user_id)
    if not user or user.role.role_name != "PLATFORM_ADMIN":
        raise IngestionError("PRODUCT_COVERAGE ingestion requires PLATFORM_ADMIN role")

    coverages_created = 0
    coverages_updated = 0
    coverages_skipped = 0

    # ── FULL_REPLACE: soft-delete all existing coverages for products in batch ─
    if batch.ingestion_mode == IngestionMode.FULL_REPLACE:
        product_ids = {row.product_id for row in rows}
        now = utcnow()

        # Commodity coverages
        result = await session.execute(
            select(ProductCommodityCoverage).where(
                ProductCommodityCoverage.product_id.in_(product_ids),
                ProductCommodityCoverage.deleted_at.is_(None),
            )
        )
        for cov in result.scalars().all():
            cov.deleted_at = now

        # Geography coverages
        result = await session.execute(
            select(ProductGeographyCoverage).where(
                ProductGeographyCoverage.product_id.in_(product_ids),
                ProductGeographyCoverage.deleted_at.is_(None),
            )
        )
        for cov in result.scalars().all():
            cov.deleted_at = now

        # Datatype coverages
        result = await session.execute(
            select(ProductDatatypeCoverage).where(
                ProductDatatypeCoverage.product_id.in_(product_ids),
                ProductDatatypeCoverage.deleted_at.is_(None),
            )
        )
        for cov in result.scalars().all():
            cov.deleted_at = now

        await session.flush()

        # After soft-deleting, treat all rows as inserts
        for row in rows:
            _insert_coverage(session, row, user_id)
            coverages_created += 1

        return {
            "coverages_created": coverages_created,
            "coverages_updated": coverages_updated,
            "coverages_skipped": coverages_skipped,
        }

    # ── APPEND / INCREMENTAL_UPDATE ────────────────────────────────────────────
    for row in rows:
        if row.existing_coverage_id is None:
            _insert_coverage(session, row, user_id)
            coverages_created += 1

        elif batch.ingestion_mode == IngestionMode.APPEND:
            coverages_skipped += 1

        else:
            # INCREMENTAL_UPDATE — update depth (and notes for commodity type)
            if row.coverage_type == "COMMODITY":
                existing = await session.get(ProductCommodityCoverage, row.existing_coverage_id)
                if existing is None:
                    coverages_skipped += 1
                    continue
                existing.coverage_depth = CommodityCoverageDepth(row.coverage_depth)
                if row.notes is not None:
                    existing.notes = row.notes
                existing.updated_by = user_id

            elif row.coverage_type == "GEOGRAPHY":
                existing = await session.get(ProductGeographyCoverage, row.existing_coverage_id)
                if existing is None:
                    coverages_skipped += 1
                    continue
                existing.coverage_depth = GeographyCoverageDepth(row.coverage_depth)
                existing.updated_by = user_id

            else:  # DATATYPE
                existing = await session.get(ProductDatatypeCoverage, row.existing_coverage_id)
                if existing is None:
                    coverages_skipped += 1
                    continue
                existing.coverage_depth = DatatypeCoverageDepth(row.coverage_depth)
                existing.updated_by = user_id

            await session.flush()
            coverages_updated += 1

    return {
        "coverages_created": coverages_created,
        "coverages_updated": coverages_updated,
        "coverages_skipped": coverages_skipped,
    }


def _insert_coverage(
    session,
    row: ValidatedProductCoverageRow,
    user_id: UUID,
) -> None:
    """Insert a new coverage record for the appropriate coverage type."""
    if row.coverage_type == "COMMODITY":
        cov = ProductCommodityCoverage(
            product_id=row.product_id,
            commodity_id=row.item_id,
            coverage_depth=CommodityCoverageDepth(row.coverage_depth),
            notes=row.notes,
            created_by=user_id,
            updated_by=user_id,
        )
    elif row.coverage_type == "GEOGRAPHY":
        cov = ProductGeographyCoverage(
            product_id=row.product_id,
            geography_id=row.item_id,
            coverage_depth=GeographyCoverageDepth(row.coverage_depth),
            created_by=user_id,
            updated_by=user_id,
        )
    else:  # DATATYPE
        cov = ProductDatatypeCoverage(
            product_id=row.product_id,
            data_type_id=row.item_id,
            coverage_depth=DatatypeCoverageDepth(row.coverage_depth),
            created_by=user_id,
            updated_by=user_id,
        )
    session.add(cov)
