"""Loader for SUBSCRIPTION_DEPENDENCIES template — creates SubscriptionDependency records."""

from datetime import date, datetime, timezone
from uuid import UUID

from sqlalchemy import bindparam, select, text
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.contracts.models import Subscription, SubscriptionDependency
from app.domains.ingestion.models import DataIngestionBatch
from app.domains.ingestion.row_models.subscription_dependencies import ValidatedSubscriptionDependencyRow
from app.shared.audit import model_to_dict, write_audit_log
from app.shared.enums import IngestionMode


async def _load_subscription_dependencies(
    session: AsyncSession,
    rows: list[ValidatedSubscriptionDependencyRow],
    batch: DataIngestionBatch,
    user_id: UUID,
) -> dict:
    """Create or update SubscriptionDependency records from validated rows.

    For each row:
      - Re-verifies the subscription is still active at load time (covers the
        async time-gap between validate and load).
      - APPEND: skip if (subscription_id, dependency_type, dependent_process)
        already exists (increment dependencies_skipped).
      - INCREMENTAL_UPDATE: find by (subscription_id, dependency_type,
        dependent_process) and update mutable fields; create if not found.
      - FULL_REPLACE: soft-delete all existing dependencies for the subscription
        (once per subscription), then insert fresh records.

    Returns summary dict with dependencies_created, dependencies_updated,
    dependencies_skipped, and warnings_count (total warnings across all rows).
    """
    tenant_id = batch.tenant_id
    mode = batch.ingestion_mode

    dependencies_created = 0
    dependencies_updated = 0
    dependencies_skipped = 0

    # Total warnings across all rows — reflects optional-lookup advisory messages
    warnings_count = sum(len(row.warnings) for row in rows)

    # FULL_REPLACE: track which subscriptions have already been cleared
    cleared_subscriptions: set[UUID] = set()
    # Track subscriptions touched by any write so we can cascade vendor risk recompute
    affected_sub_ids: set[UUID] = set()

    for row in rows:
        sub_id = row.subscription_id

        # Step 1 — Re-verify the subscription is still active at load time
        subscription = await session.get(Subscription, sub_id)
        if not subscription or subscription.deleted_at is not None:
            dependencies_skipped += 1
            continue

        # Step 2 — FULL_REPLACE: soft-delete all existing dependencies for this
        # subscription once before inserting fresh records
        if mode == IngestionMode.FULL_REPLACE and sub_id not in cleared_subscriptions:
            now = datetime.now(timezone.utc)
            existing_result = await session.execute(
                select(SubscriptionDependency).where(
                    SubscriptionDependency.subscription_id == sub_id,
                    SubscriptionDependency.deleted_at.is_(None),
                )
            )
            for existing_dep in existing_result.scalars().all():
                old = model_to_dict(existing_dep)
                existing_dep.deleted_at = now
                existing_dep.updated_by = user_id
                await write_audit_log(
                    session,
                    tenant_id=tenant_id,
                    user_id=user_id,
                    action="subscription_dependency.delete",
                    entity_type="SUBSCRIPTION_DEPENDENCY",
                    entity_id=existing_dep.dependency_id,
                    old_values=old,
                )
            await session.flush()
            cleared_subscriptions.add(sub_id)
            affected_sub_ids.add(sub_id)

        # Step 3 — Check for existing dependency by composite natural key
        existing_result = await session.execute(
            select(SubscriptionDependency).where(
                SubscriptionDependency.subscription_id == sub_id,
                SubscriptionDependency.dependency_type == row.dependency_type,
                SubscriptionDependency.dependent_process == row.dependent_process,
                SubscriptionDependency.deleted_at.is_(None),
            )
        )
        existing = existing_result.scalars().first()

        if existing is not None:
            if mode == IngestionMode.APPEND:
                # APPEND: skip existing records
                dependencies_skipped += 1
                continue

            elif mode == IngestionMode.INCREMENTAL_UPDATE:
                # INCREMENTAL_UPDATE: update mutable fields on existing record
                old = model_to_dict(existing)
                existing.criticality = row.criticality
                if row.switchover_time_days is not None:
                    existing.switchover_time_days = row.switchover_time_days
                if row.switchover_cost_estimate is not None:
                    existing.switchover_cost_estimate = row.switchover_cost_estimate
                existing.alternative_subscription_id = row.alternative_subscription_id
                if row.notes is not None:
                    existing.notes = row.notes
                existing.last_assessed_date = date.fromisoformat(row.last_assessed_date)
                existing.assessed_by = row.assessed_by_id
                existing.updated_by = user_id
                await session.flush()

                await write_audit_log(
                    session,
                    tenant_id=tenant_id,
                    user_id=user_id,
                    action="subscription_dependency.update",
                    entity_type="SUBSCRIPTION_DEPENDENCY",
                    entity_id=existing.dependency_id,
                    old_values=old,
                    new_values=model_to_dict(existing),
                )
                affected_sub_ids.add(sub_id)
                dependencies_updated += 1
                continue

            # FULL_REPLACE: after clearing, existing will not be found here
            # (already soft-deleted above) — fall through to create.

        # Step 4 — Create new SubscriptionDependency
        dependency = SubscriptionDependency(
            tenant_id=tenant_id,
            subscription_id=sub_id,
            dependency_type=row.dependency_type,
            criticality=row.criticality,
            dependent_process=row.dependent_process,
            dependent_business_unit_id=row.dependent_business_unit_id,
            switchover_time_days=row.switchover_time_days,
            # NOTE: switchover_cost_estimate has no currency field —
            # tenant default currency assumed (future phase to add currency_code)
            switchover_cost_estimate=row.switchover_cost_estimate,
            alternative_subscription_id=row.alternative_subscription_id,
            last_assessed_date=date.fromisoformat(row.last_assessed_date),
            assessed_by=row.assessed_by_id,
            regulatory_reference=row.regulatory_reference,
            notes=row.notes,
            created_by=user_id,
        )
        session.add(dependency)
        await session.flush()

        await write_audit_log(
            session,
            tenant_id=tenant_id,
            user_id=user_id,
            action="subscription_dependency.create",
            entity_type="SUBSCRIPTION_DEPENDENCY",
            entity_id=dependency.dependency_id,
            new_values=model_to_dict(dependency),
        )
        affected_sub_ids.add(sub_id)
        dependencies_created += 1

    if affected_sub_ids:
        await _enqueue_recompute_for_affected_subscriptions(session, tenant_id, affected_sub_ids)

    return {
        "dependencies_created": dependencies_created,
        "dependencies_updated": dependencies_updated,
        "dependencies_skipped": dependencies_skipped,
        "warnings_count": warnings_count,
    }


async def _enqueue_recompute_for_affected_subscriptions(
    session: AsyncSession,
    tenant_id: UUID,
    sub_ids: set[UUID],
) -> None:
    """Fire-and-forget: enqueue recompute_vendor_risk_task for vendors linked to affected subscriptions.

    Called after any subscription_dependency create/update/delete because those writes
    feed directly into compute_switching_difficulty_score (switchover_time_days,
    switchover_cost_estimate, alternative IS NULL count, regulatory_reference).
    Errors are swallowed — the nightly 02:00 UTC job covers the change anyway.
    """
    rows = await session.execute(
        text(
            "SELECT DISTINCT c.vendor_id "
            "FROM contracts c "
            "JOIN subscriptions s ON s.contract_id = c.contract_id "
            "WHERE s.subscription_id IN :sub_ids "
            "  AND c.deleted_at IS NULL "
            "  AND s.deleted_at IS NULL"
        ).bindparams(bindparam("sub_ids", expanding=True, type_=PGUUID(as_uuid=True))),
        {"sub_ids": list(sub_ids)},
    )
    vendor_ids = [str(r["vendor_id"]) for r in rows.mappings()]
    if not vendor_ids:
        return
    try:
        from app.core.config import settings
        from arq.connections import RedisSettings, create_pool
        pool = await create_pool(RedisSettings.from_dsn(settings.redis_url))
        try:
            for vid in vendor_ids:
                await pool.enqueue_job(
                    "recompute_vendor_risk_task", str(tenant_id), vid,
                    _queue_name="default",
                )
        finally:
            await pool.aclose()
    except Exception as exc:
        import logging
        logging.getLogger(__name__).warning(
            "Could not enqueue recompute after subscription_dependency write (tenant=%s): %s",
            tenant_id, exc,
        )
