"""Loader for USAGE_DATA template — creates UsageRecords."""

from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import delete as sa_delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.ingestion.loaders.base import _find_existing_subscription
from app.domains.ingestion.models import DataIngestionBatch
from app.domains.ingestion.row_models.usage_data import ValidatedUsageDataRow
from app.domains.usage.models import UsageRecord
from app.shared.audit import write_audit_log
from app.shared.enums import ConfidenceLevel, DataSource, IngestionMode, UsageType


async def _load_usage_data(
    session: AsyncSession,
    rows: list[ValidatedUsageDataRow],
    batch: DataIngestionBatch,
    user_id: UUID,
) -> dict:
    """Load validated usage data rows into UsageRecord table.

    Requires matching vendor+product+BU to an existing active subscription.

    Fix 3: Dedup guard — behaviour depends on ingestion_mode:
      APPEND:             skip duplicate rows (same sub+period+type)
      INCREMENTAL_UPDATE: update existing record in place
      FULL_REPLACE:       hard-delete all records for the subscription first
    """
    tenant_id = batch.tenant_id
    records_created = 0
    records_updated = 0
    skipped_rows = 0

    # Track subscriptions already cleared for FULL_REPLACE (avoid repeated deletes)
    full_replace_cleared: set = set()

    for row in rows:
        product_id = row.product_id
        bu_id = row.business_unit_id
        vendor_id = row.vendor_id

        # Find the subscription that this usage record belongs to
        sub = await _find_existing_subscription(session, vendor_id, product_id, bu_id)
        if not sub:
            continue  # Skip rows with no matching subscription

        period_start = date.fromisoformat(row.period_start)
        period_end = date.fromisoformat(row.period_end)
        usage_type = UsageType(row.usage_type)

        usage_value = row.usage_value
        licensed_cap = row.licensed_capacity
        utilisation = None
        if licensed_cap and licensed_cap > 0:
            utilisation = (usage_value / licensed_cap * 100).quantize(Decimal("0.01"))

        # Fix 3: FULL_REPLACE — hard-delete all existing records for this subscription once
        if batch.ingestion_mode == IngestionMode.FULL_REPLACE:
            if sub.subscription_id not in full_replace_cleared:
                await session.execute(
                    sa_delete(UsageRecord).where(
                        UsageRecord.subscription_id == sub.subscription_id,
                    )
                )
                full_replace_cleared.add(sub.subscription_id)
            # Fall through to insert fresh record below

        else:
            # Fix 3: Check for existing record with same dedup key
            existing_result = await session.execute(
                select(UsageRecord).where(
                    UsageRecord.subscription_id == sub.subscription_id,
                    UsageRecord.period_start == period_start,
                    UsageRecord.period_end == period_end,
                    UsageRecord.usage_type == usage_type,
                )
            )
            existing = existing_result.scalars().first()

            if existing:
                if batch.ingestion_mode == IngestionMode.APPEND:
                    # Skip duplicate in APPEND mode
                    skipped_rows += 1
                    continue
                else:
                    # INCREMENTAL_UPDATE: update existing record in place
                    existing.usage_value = usage_value
                    existing.licensed_capacity = licensed_cap
                    existing.confidence_level = ConfidenceLevel(row.confidence_level)
                    existing.confidence_reason = row.confidence_reason
                    existing.utilisation_pct = utilisation
                    existing.updated_by = user_id
                    await write_audit_log(
                        session,
                        tenant_id=tenant_id,
                        user_id=user_id,
                        action="usage_record.update",
                        entity_type="USAGE_RECORD",
                        entity_id=existing.usage_record_id,
                        new_values={
                            "subscription_id": str(sub.subscription_id),
                            "usage_type": row.usage_type,
                            "usage_value": str(usage_value),
                        },
                    )
                    records_updated += 1
                    continue

        # Insert fresh record
        record = UsageRecord(
            tenant_id=tenant_id,
            subscription_id=sub.subscription_id,
            period_start=period_start,
            period_end=period_end,
            usage_type=usage_type,
            usage_value=usage_value,
            licensed_capacity=licensed_cap,
            utilisation_pct=utilisation,
            data_source=DataSource(row.data_source),
            confidence_level=ConfidenceLevel(row.confidence_level),
            confidence_reason=row.confidence_reason,
            notes=row.notes,
            created_by=user_id,
        )
        session.add(record)
        records_created += 1

        await write_audit_log(
            session,
            tenant_id=tenant_id,
            user_id=user_id,
            action="usage_record.create",
            entity_type="USAGE_RECORD",
            entity_id=record.usage_record_id,
            new_values={
                "subscription_id": str(sub.subscription_id),
                "usage_type": row.usage_type,
                "usage_value": str(usage_value),
            },
        )

    await session.flush()
    return {
        "records_created": records_created,
        "records_updated": records_updated,
        "skipped_rows": skipped_rows,
    }
