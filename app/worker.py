"""arq worker configuration — async Redis-backed task queue.

Run with: arq app.worker.WorkerSettings

Scheduled jobs:
  - daily_renewal_check (06:00): Scan milestones, create notifications
  - daily_usage_decline_check (06:30): Detect usage declines
  - daily_contract_status_update (05:00): ACTIVE -> EXPIRING when within 90 days

On-demand jobs:
  - generate_report_task: CSV/PDF report generation
  - recompute_overlaps_task: Triggered by subscription changes
"""

from datetime import date, datetime, timedelta, timezone
from uuid import UUID

from arq import cron
from arq.connections import RedisSettings
from sqlalchemy import text

from app.core.config import settings
from app.core.database import async_session_factory, get_tenant_session
from app.core.logging_config import get_logger, set_log_context, setup_logging

logger = get_logger(__name__)


# ─── Helper: tenant-scoped session for worker tasks ──────────────────────────


async def _get_worker_session(tenant_id: UUID):
    """Create a tenant-scoped session for use in worker tasks."""
    session = async_session_factory()
    await get_tenant_session(tenant_id, session)
    return session


# ─── Daily: Renewal milestone check ─────────────────────────────────────────


async def daily_renewal_check(ctx: dict) -> dict:
    """Scan all tenants and process renewal milestone notifications."""
    from sqlalchemy import select
    from app.domains.tenants.models import Tenant

    async with async_session_factory() as session:
        result = await session.execute(
            select(Tenant.tenant_id).where(
                Tenant.deleted_at.is_(None),
                Tenant.onboarding_status.in_(["ACTIVE"]),
            )
        )
        tenant_ids = [row[0] for row in result.all()]

    total_created = 0
    total_escalated = 0

    for tenant_id in tenant_ids:
        try:
            set_log_context(tenant_id=str(tenant_id))
            session = await _get_worker_session(tenant_id)
            try:
                from app.domains.tenants.service import get_configuration
                from app.domains.notifications.service import (
                    _process_renewal_milestones,
                    run_escalation,
                )
                from app.domains.notifications import repository as notif_repo

                config = await get_configuration(session, tenant_id)

                await notif_repo.reactivate_expired_snoozed(session)
                created = await _process_renewal_milestones(session, tenant_id, config)
                escalated = await run_escalation(
                    session, tenant_id, config.escalation_days
                )

                total_created += created
                total_escalated += escalated
                await session.commit()
            finally:
                await session.close()
        except Exception as e:
            logger.error("Renewal check failed: %s", str(e))

    return {
        "tenants_processed": len(tenant_ids),
        "notifications_created": total_created,
        "escalations_triggered": total_escalated,
    }


# ─── Daily: Usage decline detection ─────────────────────────────────────────


async def daily_usage_decline_check(ctx: dict) -> dict:
    """Scan all tenants for dormant subscriptions and usage declines."""
    from sqlalchemy import select
    from app.domains.tenants.models import Tenant

    async with async_session_factory() as session:
        result = await session.execute(
            select(Tenant.tenant_id).where(
                Tenant.deleted_at.is_(None),
                Tenant.onboarding_status.in_(["ACTIVE"]),
            )
        )
        tenant_ids = [row[0] for row in result.all()]

    total_dormant = 0
    total_decline = 0

    for tenant_id in tenant_ids:
        try:
            set_log_context(tenant_id=str(tenant_id))
            session = await _get_worker_session(tenant_id)
            try:
                from app.domains.tenants.service import get_configuration
                from app.domains.notifications.service import (
                    _process_dormant_subscriptions,
                    _process_usage_decline,
                )

                config = await get_configuration(session, tenant_id)
                total_dormant += await _process_dormant_subscriptions(
                    session, tenant_id, config
                )
                # BUG-7 fix: also run MoM usage decline detection (R-USG-02)
                total_decline += await _process_usage_decline(
                    session, tenant_id, config
                )

                await session.commit()
            finally:
                await session.close()
        except Exception as e:
            logger.error("Usage decline check failed: %s", str(e))

    return {
        "tenants_processed": len(tenant_ids),
        "dormant_notifications": total_dormant,
        "decline_notifications": total_decline,
        "notifications_created": total_dormant + total_decline,
    }


# ─── Daily: Contract status update ──────────────────────────────────────────


async def daily_contract_status_update(ctx: dict) -> dict:
    """Transition ACTIVE contracts to EXPIRING when within 90 days of end_date."""
    from sqlalchemy import select, update
    from app.domains.contracts.models import Contract
    from app.domains.tenants.models import Tenant

    today = date.today()
    horizon = today + timedelta(days=90)

    # Fetch all active tenants
    async with async_session_factory() as session:
        result = await session.execute(
            select(Tenant.tenant_id).where(
                Tenant.deleted_at.is_(None),
                Tenant.onboarding_status.in_(["ACTIVE"]),
            )
        )
        tenant_ids = [row[0] for row in result.all()]

    total_updated = 0
    for tenant_id in tenant_ids:
        try:
            set_log_context(tenant_id=str(tenant_id))
            session = await _get_worker_session(tenant_id)
            try:
                result = await session.execute(
                    update(Contract)
                    .where(
                        Contract.deleted_at.is_(None),
                        Contract.contract_status == "ACTIVE",
                        Contract.contract_end_date <= horizon,
                        Contract.contract_end_date >= today,
                    )
                    .values(contract_status="EXPIRING")
                    .returning(Contract.contract_id)
                )
                updated_ids = [row[0] for row in result.all()]
                total_updated += len(updated_ids)
                await session.commit()
            finally:
                await session.close()
        except Exception as e:
            logger.error("Contract status update failed: %s", str(e))

    return {
        "tenants_processed": len(tenant_ids),
        "contracts_updated_to_expiring": total_updated,
    }


# ─── On-demand: Report generation ───────────────────────────────────────────


async def generate_report_task(ctx: dict, export_id: str, tenant_id: str) -> dict:
    """Generate a report file (CSV or PDF). Enqueued by report export endpoint."""
    set_log_context(tenant_id=tenant_id, export_id=export_id)
    session = await _get_worker_session(UUID(tenant_id))
    try:
        from app.domains.reporting.service import generate_report
        await generate_report(session, UUID(export_id), UUID(tenant_id))
        await session.commit()
        logger.info("Report generated successfully")
        return {"export_id": export_id, "status": "completed"}
    except Exception as e:
        logger.error("Report generation failed: %s", str(e))
        await session.rollback()
        return {"export_id": export_id, "status": "failed"}
    finally:
        await session.close()


# ─── On-demand: Overlap recomputation ────────────────────────────────────────


async def recompute_overlaps_task(ctx: dict, tenant_id: str) -> dict:
    """Trigger full overlap recomputation for a tenant."""
    set_log_context(tenant_id=tenant_id)
    session = await _get_worker_session(UUID(tenant_id))
    try:
        from app.domains.overlaps.service import compute_overlaps

        # Build a minimal CurrentUser for the service call
        from app.core.security import CurrentUser
        user = CurrentUser(
            user_id=UUID("00000000-0000-0000-0000-000000000000"),
            tenant_id=UUID(tenant_id),
            role_name="PLATFORM_ADMIN",
            email="system@worker",
        )

        result = await compute_overlaps(session, user)
        await session.commit()
        logger.info("Overlaps recomputed: %d found", result)
        return {"tenant_id": tenant_id, "overlaps_computed": result}
    except Exception as e:
        logger.error("Overlap recomputation failed: %s", str(e))
        await session.rollback()
        return {"tenant_id": tenant_id, "status": "failed"}
    finally:
        await session.close()


# ─── On-demand: Ingestion — async validation ────────────────────────────────


async def _get_batch_tenant_id(session, batch_id: UUID) -> UUID:
    """Retrieve tenant_id for a batch without going through RLS.

    IMPORTANT: The worker database role must have BYPASSRLS privilege for this
    query to succeed when no app.current_tenant_id session variable is set.
    This is the standard configuration for background worker processes.
    """
    result = await session.execute(
        text(
            "SELECT tenant_id FROM data_ingestion_batches WHERE batch_id = :bid"
        ),
        {"bid": str(batch_id)},
    )
    row = result.fetchone()
    if not row:
        raise ValueError(f"Batch {batch_id} not found (cannot resolve tenant_id)")
    return UUID(str(row[0]))


async def run_ingestion_validation(ctx: dict, batch_id: str) -> None:
    """Background job: validate raw rows stored in a large uploaded batch.

    Triggered when total_rows > INGESTION_ASYNC_THRESHOLD.
    Status transitions: UPLOADED → VALIDATING → VALIDATED/FAILED
    """
    from app.domains.ingestion.models import DataIngestionBatch
    from app.domains.ingestion.validators import (
        validate_cost_update_rows,
        validate_subscription_rows,
        validate_usage_data_rows,
        validate_vendor_notes_rows,
    )
    from app.shared.enums import IngestionBatchStatus, TemplateType

    batch_uuid = UUID(batch_id)
    tenant_id: UUID | None = None

    async with async_session_factory() as session:
        await session.begin()
        try:
            # 1. Get tenant_id before RLS (requires BYPASSRLS on worker role)
            tenant_id = await _get_batch_tenant_id(session, batch_uuid)

            # 2. Set RLS context for this transaction
            validated_tid = str(UUID(str(tenant_id)))
            await session.execute(
                text(f"SET LOCAL app.current_tenant_id = '{validated_tid}'")
            )

            # 3. Load batch
            batch = await session.get(DataIngestionBatch, batch_uuid)
            if not batch:
                return

            # 4. Transition → VALIDATING
            batch.status = IngestionBatchStatus.VALIDATING
            batch.started_at = datetime.now(timezone.utc)
            await session.flush()

            # 5. Deserialise raw rows stored during upload (pre-validation dicts)
            raw_rows: list[dict] = batch.validated_data or []

            # 6. Run appropriate validator for batch.template_type
            template_type = batch.template_type
            if template_type == TemplateType.SUBSCRIPTIONS:
                validated_rows, errors = await validate_subscription_rows(session, raw_rows)
            elif template_type == TemplateType.USAGE_DATA:
                validated_rows, errors = await validate_usage_data_rows(session, raw_rows)
            elif template_type == TemplateType.VENDOR_NOTES:
                validated_rows, errors = await validate_vendor_notes_rows(session, raw_rows)
            elif template_type == TemplateType.COST_UPDATE:
                validated_rows, errors = await validate_cost_update_rows(session, raw_rows)
            else:
                raise ValueError(f"Unsupported template type: {template_type.value}")

            # 7. Update batch with validation results
            successful = len(validated_rows)
            failed = len({e["row_number"] for e in errors})

            batch.successful_rows = successful
            batch.failed_rows = failed
            batch.validated_data = (
                [r.model_dump(mode="json") for r in validated_rows] if validated_rows else None
            )
            batch.error_details = errors if errors else None

            # R-ING-01: reject entire batch if >50% fail
            total = len(raw_rows)
            if total > 0 and failed / total > 0.50:
                batch.status = IngestionBatchStatus.FAILED
                batch.completed_at = datetime.now(timezone.utc)
            else:
                batch.status = IngestionBatchStatus.VALIDATED
                batch.completed_at = datetime.now(timezone.utc)

            await session.commit()
            logger.info(
                "run_ingestion_validation completed",
                extra={"batch_id": batch_id, "status": batch.status.value},
            )

        except Exception as e:
            await session.rollback()
            # Re-open session to write sanitised failure status
            async with async_session_factory() as err_session:
                await err_session.begin()
                if tenant_id:
                    validated_tid = str(UUID(str(tenant_id)))
                    await err_session.execute(
                        text(f"SET LOCAL app.current_tenant_id = '{validated_tid}'")
                    )
                b = await err_session.get(DataIngestionBatch, batch_uuid)
                if b:
                    b.status = IngestionBatchStatus.FAILED
                    b.completed_at = datetime.now(timezone.utc)
                    # Store sanitised message only — never expose raw stack traces
                    b.job_error = f"Validation failed: {type(e).__name__}"
                await err_session.commit()
            logger.exception(
                "run_ingestion_validation failed",
                extra={"batch_id": batch_id, "error": type(e).__name__},
            )


# ─── On-demand: Ingestion — async load ──────────────────────────────────────


async def run_ingestion_load(
    ctx: dict, batch_id: str, user_id: str, tenant_id: str
) -> None:
    """Background job: load validated rows into the database in 50-row chunks.

    Chunk commit pattern ensures idempotency on retry:
    - job_progress_row is updated after each chunk commit
    - On retry, rows before job_progress_row are skipped

    RLS context is re-applied after every chunk (SET LOCAL is transaction-scoped).
    """
    from app.domains.ingestion.loaders import (
        load_cost_updates,
        load_subscriptions,
        load_usage_data,
        load_vendor_notes,
    )
    from app.domains.ingestion.models import DataIngestionBatch
    from app.domains.ingestion.row_models import (
        ValidatedCostUpdateRow,
        ValidatedSubscriptionRow,
        ValidatedUsageDataRow,
        ValidatedVendorNoteRow,
    )
    from app.domains.ingestion.service import get_current_alembic_revision
    from app.shared.enums import IngestionBatchStatus, IngestionMode, TemplateType

    batch_uuid = UUID(batch_id)
    user_uuid = UUID(user_id)
    tenant_uuid = UUID(tenant_id)
    validated_tid = str(UUID(str(tenant_uuid)))

    CHUNK_SIZE = 50

    async with async_session_factory() as session:
        await session.begin()
        try:
            # 1. Set RLS context
            await session.execute(
                text(f"SET LOCAL app.current_tenant_id = '{validated_tid}'")
            )

            # 2. Load batch and run pre-checks
            batch = await session.get(DataIngestionBatch, batch_uuid)
            if not batch:
                return

            if batch.status != IngestionBatchStatus.VALIDATED:
                logger.warning(
                    "run_ingestion_load: batch not VALIDATED",
                    extra={"batch_id": batch_id, "status": batch.status.value},
                )
                return

            # Mark load start time
            batch.started_at = datetime.now(timezone.utc)
            await session.flush()

            if not batch.validated_data:
                logger.warning(
                    "run_ingestion_load: no validated_data on batch",
                    extra={"batch_id": batch_id},
                )
                return

            # 3. Schema version drift check — log warning but continue
            current_rev = await get_current_alembic_revision(session)
            if batch.schema_version and batch.schema_version != current_rev:
                logger.warning(
                    "run_ingestion_load: schema version mismatch",
                    extra={
                        "batch_id": batch_id,
                        "batch_schema": batch.schema_version,
                        "current_schema": current_rev,
                    },
                )

            # 4. Build skip/merge maps from duplicate_data
            skip_rows: set[int] = set()
            merge_rows: dict[int, str] = {}
            if batch.duplicate_data:
                for dup in batch.duplicate_data:
                    resolution = dup.get("resolution")
                    if resolution == "skip":
                        skip_rows.add(dup["row_number"])
                    elif resolution == "merge":
                        merge_rows[dup["row_number"]] = dup["existing_subscription_id"]

            # 5. Deserialise validated rows, excluding skipped rows
            raw_rows_to_load = [
                r for r in batch.validated_data if r["row_number"] not in skip_rows
            ]

            template_type = batch.template_type
            if template_type == TemplateType.SUBSCRIPTIONS:
                all_typed_rows = [ValidatedSubscriptionRow(**r) for r in raw_rows_to_load]
            elif template_type == TemplateType.USAGE_DATA:
                all_typed_rows = [ValidatedUsageDataRow(**r) for r in raw_rows_to_load]
            elif template_type == TemplateType.VENDOR_NOTES:
                all_typed_rows = [ValidatedVendorNoteRow(**r) for r in raw_rows_to_load]
            elif template_type == TemplateType.COST_UPDATE:
                all_typed_rows = [ValidatedCostUpdateRow(**r) for r in raw_rows_to_load]
            else:
                raise ValueError(f"Unsupported template type: {template_type.value}")

            # 6. Chunk commit pattern — process in 50-row chunks for idempotency
            start_index = batch.job_progress_row or 0
            total_rows = len(all_typed_rows)

            # Accumulators for result counts across chunks
            total_contracts_created = 0
            total_subscriptions_created = 0
            total_subscriptions_updated = 0
            total_records_created = 0
            total_notes_created = 0
            total_cost_records_created = 0
            total_skipped_rows = 0

            chunk_start = start_index
            while chunk_start < total_rows:
                chunk_end = min(chunk_start + CHUNK_SIZE, total_rows)
                chunk = all_typed_rows[chunk_start:chunk_end]

                # Load this chunk using the existing loaders
                if template_type == TemplateType.SUBSCRIPTIONS:
                    chunk_result = await load_subscriptions(
                        session, chunk, batch, user_uuid, merge_rows  # type: ignore[arg-type]
                    )
                    total_contracts_created += chunk_result.get("contracts_created", 0)
                    total_subscriptions_created += chunk_result.get("subscriptions_created", 0)
                    total_subscriptions_updated += chunk_result.get("subscriptions_updated", 0)
                    total_skipped_rows += chunk_result.get("skipped_rows", 0)
                elif template_type == TemplateType.USAGE_DATA:
                    chunk_result = await load_usage_data(session, chunk, batch, user_uuid)  # type: ignore[arg-type]
                    total_records_created += chunk_result.get("records_created", 0)
                    total_skipped_rows += chunk_result.get("skipped_rows", 0)
                elif template_type == TemplateType.VENDOR_NOTES:
                    chunk_result = await load_vendor_notes(session, chunk, batch, user_uuid)  # type: ignore[arg-type]
                    total_notes_created += chunk_result.get("notes_created", 0)
                    total_skipped_rows += chunk_result.get("skipped_rows", 0)
                elif template_type == TemplateType.COST_UPDATE:
                    chunk_result = await load_cost_updates(session, chunk, batch, user_uuid)  # type: ignore[arg-type]
                    total_cost_records_created += chunk_result.get("cost_records_created", 0)
                    total_skipped_rows += chunk_result.get("skipped_rows", 0)

                # Update progress and commit this chunk's transaction
                batch.job_progress_row = chunk_end
                await session.commit()

                # Begin new transaction for next chunk and re-apply RLS
                await session.begin()
                await session.execute(
                    text(f"SET LOCAL app.current_tenant_id = '{validated_tid}'")
                )

                chunk_start = chunk_end

            # 7. Final status update in its own committed transaction
            batch.skipped_rows = total_skipped_rows
            batch.status = (
                IngestionBatchStatus.PARTIALLY_LOADED
                if batch.failed_rows > 0
                else IngestionBatchStatus.FULLY_LOADED
            )
            batch.completed_at = datetime.now(timezone.utc)

            # Invalidate dashboard cache
            from app.core.cache import invalidate_dashboard
            await invalidate_dashboard(tenant_uuid)

            await session.commit()
            logger.info(
                "run_ingestion_load completed",
                extra={"batch_id": batch_id, "status": batch.status.value},
            )

        except Exception as e:
            await session.rollback()
            # Re-open session to write sanitised failure status
            async with async_session_factory() as err_session:
                await err_session.begin()
                await err_session.execute(
                    text(f"SET LOCAL app.current_tenant_id = '{validated_tid}'")
                )
                b = await err_session.get(DataIngestionBatch, batch_uuid)
                if b:
                    b.status = IngestionBatchStatus.FAILED
                    b.completed_at = datetime.now(timezone.utc)
                    # Sanitised message only — never expose raw stack traces to frontend
                    b.job_error = f"Load failed: {type(e).__name__}"
                await err_session.commit()
            logger.exception(
                "run_ingestion_load failed",
                extra={"batch_id": batch_id, "error": type(e).__name__},
            )


# ─── Startup / Shutdown ─────────────────────────────────────────────────────


async def startup(ctx: dict) -> None:
    """Worker startup — log initialization."""
    setup_logging()
    logger.info("Worker started")


async def shutdown(ctx: dict) -> None:
    """Worker shutdown — cleanup."""
    logger.info("Worker shutting down")


# ─── Worker Settings ─────────────────────────────────────────────────────────


class WorkerSettings:
    """arq worker configuration."""

    functions = [
        generate_report_task,
        recompute_overlaps_task,
        run_ingestion_validation,
        run_ingestion_load,
    ]
    cron_jobs = [
        cron(daily_contract_status_update, hour=5, minute=0),
        cron(daily_renewal_check, hour=6, minute=0),
        cron(daily_usage_decline_check, hour=6, minute=30),
    ]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
    max_jobs = 10
    job_timeout = 600  # 10 minutes
