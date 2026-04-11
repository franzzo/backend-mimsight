"""Loader for USER_ASSIGNMENTS template — creates SubscriptionUserAssignment records."""

from datetime import date, datetime, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.contracts.models import Subscription, SubscriptionUserAssignment
from app.domains.ingestion.models import DataIngestionBatch
from app.domains.ingestion.row_models.user_assignments import ValidatedUserAssignmentRow
from app.shared.audit import model_to_dict, write_audit_log
from app.shared.enums import AccessFrequency, IngestionMode


async def _load_user_assignments(
    session: AsyncSession,
    rows: list[ValidatedUserAssignmentRow],
    batch: DataIngestionBatch,
    user_id: UUID,
) -> dict:
    """Create or update SubscriptionUserAssignment records from validated rows.

    For each row:
      - Re-verifies the subscription is still active (load-time check covers
        async mode's time-gap between validate and load).
      - APPEND: skip if (subscription_id, user_identifier) already exists.
      - INCREMENTAL_UPDATE: update mutable fields if exists, create if not.
      - FULL_REPLACE: delete all existing assignments for each subscription
        (once per subscription), then insert fresh.

    Returns summary dict with assignments_created, assignments_updated,
    assignments_skipped.
    """
    tenant_id = batch.tenant_id
    mode = batch.ingestion_mode

    assignments_created = 0
    assignments_updated = 0
    assignments_skipped = 0

    # FULL_REPLACE: track which subscriptions have already been cleared
    cleared_subscriptions: set[UUID] = set()

    for row in rows:
        sub_id = row.subscription_id

        # Step 1 — Re-verify the subscription is still active at load time
        subscription = await session.get(Subscription, sub_id)
        if not subscription or subscription.deleted_at is not None:
            # Log as failed; the batch's failed_rows count is not updated here
            # because we only increment skipped_rows for intentional skips.
            # Treat this as a skipped row with a note (the batch already recorded
            # successful_rows at validate time; we simply do not create the record).
            assignments_skipped += 1
            continue

        # Step 2 — FULL_REPLACE: soft-delete all existing assignments for this
        # subscription once before inserting fresh records
        if mode == IngestionMode.FULL_REPLACE and sub_id not in cleared_subscriptions:
            now = datetime.now(timezone.utc)
            existing_result = await session.execute(
                select(SubscriptionUserAssignment).where(
                    SubscriptionUserAssignment.subscription_id == sub_id,
                    SubscriptionUserAssignment.deleted_at.is_(None),
                )
            )
            for existing_assign in existing_result.scalars().all():
                old = model_to_dict(existing_assign)
                existing_assign.deleted_at = now
                existing_assign.updated_by = user_id
                await write_audit_log(
                    session,
                    tenant_id=tenant_id,
                    user_id=user_id,
                    action="subscription_user_assignment.delete",
                    entity_type="SUBSCRIPTION_USER_ASSIGNMENT",
                    entity_id=existing_assign.assignment_id,
                    old_values=old,
                )
            await session.flush()
            cleared_subscriptions.add(sub_id)

        # Step 2 (continued) — Check for existing assignment by (subscription_id, user_identifier)
        existing_result = await session.execute(
            select(SubscriptionUserAssignment).where(
                SubscriptionUserAssignment.subscription_id == sub_id,
                SubscriptionUserAssignment.user_identifier == row.user_identifier,
                SubscriptionUserAssignment.deleted_at.is_(None),
            )
        )
        existing = existing_result.scalars().first()

        if existing is not None:
            if mode == IngestionMode.APPEND:
                # APPEND: skip existing records
                assignments_skipped += 1
                continue

            elif mode == IngestionMode.INCREMENTAL_UPDATE:
                # INCREMENTAL_UPDATE: update mutable fields
                old = model_to_dict(existing)
                if row.last_access_date is not None:
                    existing.last_access_date = date.fromisoformat(row.last_access_date)
                if row.access_frequency is not None:
                    existing.access_frequency = AccessFrequency(row.access_frequency)
                existing.is_primary_user = row.is_primary_user
                if row.removed_date is not None:
                    existing.removed_date = date.fromisoformat(row.removed_date)
                if row.notes is not None:
                    existing.notes = row.notes
                existing.updated_by = user_id
                await session.flush()

                await write_audit_log(
                    session,
                    tenant_id=tenant_id,
                    user_id=user_id,
                    action="subscription_user_assignment.update",
                    entity_type="SUBSCRIPTION_USER_ASSIGNMENT",
                    entity_id=existing.assignment_id,
                    old_values=old,
                    new_values=model_to_dict(existing),
                )
                assignments_updated += 1
                continue

            # FULL_REPLACE: after clearing, existing record won't be found here
            # (it was soft-deleted above), so this branch is unreachable in
            # FULL_REPLACE mode. Fall through to create.

        # Step 3 — Create new SubscriptionUserAssignment
        assigned_date = date.fromisoformat(row.assigned_date)
        assignment = SubscriptionUserAssignment(
            tenant_id=tenant_id,
            subscription_id=sub_id,
            user_identifier=row.user_identifier,
            user_name=row.user_name,
            user_email=row.user_email,
            user_department=row.user_department,
            user_office_location=row.user_office_location,
            business_unit_id=row.user_business_unit_id,
            assigned_date=assigned_date,
            removed_date=date.fromisoformat(row.removed_date) if row.removed_date else None,
            last_access_date=date.fromisoformat(row.last_access_date) if row.last_access_date else None,
            access_frequency=AccessFrequency(row.access_frequency) if row.access_frequency else AccessFrequency.NEVER,
            is_primary_user=row.is_primary_user,
            notes=row.notes,
            created_by=user_id,
        )
        session.add(assignment)
        await session.flush()

        # Step 5 — Audit log
        await write_audit_log(
            session,
            tenant_id=tenant_id,
            user_id=user_id,
            action="subscription_user_assignment.create",
            entity_type="SUBSCRIPTION_USER_ASSIGNMENT",
            entity_id=assignment.assignment_id,
            new_values=model_to_dict(assignment),
        )
        assignments_created += 1

    return {
        "assignments_created": assignments_created,
        "assignments_updated": assignments_updated,
        "assignments_skipped": assignments_skipped,
    }
