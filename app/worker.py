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
                    _process_pre_dormancy_warnings,
                    _process_usage_decline,
                )

                config = await get_configuration(session, tenant_id)
                total_dormant += await _process_dormant_subscriptions(
                    session, tenant_id, config
                )
                # Gap 3B: fire pre-dormancy warnings before subscriptions go dormant
                total_dormant += await _process_pre_dormancy_warnings(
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
    Handles all 16 template types via the shared dispatch_validate function.
    """
    from app.domains.ingestion.dispatch import dispatch_validate
    from app.domains.ingestion.models import DataIngestionBatch
    from app.shared.enums import IngestionBatchStatus

    batch_uuid = UUID(batch_id)
    tenant_id: UUID | None = None

    async with async_session_factory() as session:
        await session.begin()
        try:
            # 1. Get tenant_id before RLS (postgres superuser has BYPASSRLS)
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

            # 6. Dispatch to the correct validator for all 16 template types
            validated_rows, errors = await dispatch_validate(
                batch.template_type, session, raw_rows
            )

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
            # Guaranteed FAILED write — direct SQL bypasses RLS so this always
            # succeeds even if tenant_id resolution failed above.
            async with async_session_factory() as err_session:
                await err_session.begin()
                await err_session.execute(
                    text("""
                        UPDATE data_ingestion_batches
                        SET status = 'FAILED',
                            completed_at = now(),
                            job_error    = :error_msg
                        WHERE batch_id = :batch_id
                    """),
                    {
                        "error_msg": f"Validation failed: {type(e).__name__}",
                        "batch_id": str(batch_uuid),
                    },
                )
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
    Handles all 16 template types via the shared dispatch_load function.
    """
    from app.domains.ingestion.dispatch import dispatch_load
    from app.domains.ingestion.models import DataIngestionBatch
    from app.domains.ingestion.service import get_current_alembic_revision
    from app.shared.enums import IngestionBatchStatus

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

            # 5. Filter skipped rows — keep as raw dicts; dispatch_load deserialises
            raw_rows_to_load = [
                r for r in batch.validated_data if r["row_number"] not in skip_rows
            ]

            template_type = batch.template_type

            # 6. Chunk commit pattern — process in 50-row chunks for idempotency
            start_index = batch.job_progress_row or 0
            total_rows = len(raw_rows_to_load)
            total_skipped_rows = 0

            chunk_start = start_index
            while chunk_start < total_rows:
                chunk_end = min(chunk_start + CHUNK_SIZE, total_rows)
                chunk_dicts = raw_rows_to_load[chunk_start:chunk_end]

                # Dispatch to the correct loader for all 16 template types
                chunk_result = await dispatch_load(
                    template_type, session, chunk_dicts, batch, user_uuid,
                    merge_rows if merge_rows else None,
                )
                # Accumulate skipped rows using the generic pattern from service.py
                total_skipped_rows += sum(
                    v for k, v in chunk_result.items()
                    if k.endswith("_skipped") and isinstance(v, int)
                )

                # Update progress and commit this chunk's transaction
                batch.job_progress_row = chunk_end
                await session.commit()

                # Begin new transaction for next chunk and re-apply RLS
                await session.begin()
                await session.execute(
                    text(f"SET LOCAL app.current_tenant_id = '{validated_tid}'")
                )

                chunk_start = chunk_end

            # 7. Final status update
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
            # Guaranteed FAILED write — direct SQL bypasses RLS so this always
            # succeeds even if the session is in a broken state.
            async with async_session_factory() as err_session:
                await err_session.begin()
                await err_session.execute(
                    text("""
                        UPDATE data_ingestion_batches
                        SET status = 'FAILED',
                            completed_at = now(),
                            job_error    = :error_msg
                        WHERE batch_id = :batch_id
                    """),
                    {
                        "error_msg": f"Load failed: {type(e).__name__}",
                        "batch_id": str(batch_uuid),
                    },
                )
                await err_session.commit()
            logger.exception(
                "run_ingestion_load failed",
                extra={"batch_id": batch_id, "error": type(e).__name__},
            )


# ─── Startup / Shutdown ─────────────────────────────────────────────────────


async def startup(ctx: dict) -> None:
    """Worker startup — log initialization."""
    setup_logging()

    # Eagerly import all domain models so SQLAlchemy can configure all mappers
    # before any task runs. Without this, lazy imports inside task functions
    # cause "failed to locate a name" errors when a model references another
    # model that hasn't been imported yet (e.g. Contract → RenewalMilestone).
    import app.domains.approvals.models  # noqa: F401
    import app.domains.attestations.models  # noqa: F401
    import app.domains.benchmarks.models  # noqa: F401
    import app.domains.budget.models  # noqa: F401
    import app.domains.contracts.models  # noqa: F401
    import app.domains.costs.models  # noqa: F401
    import app.domains.ingestion.models  # noqa: F401
    import app.domains.negotiation.models  # noqa: F401
    import app.domains.notifications.models  # noqa: F401
    import app.domains.overlaps.models  # noqa: F401
    import app.domains.renewals.models  # noqa: F401
    import app.domains.reporting.models  # noqa: F401
    import app.domains.scenarios.models  # noqa: F401
    import app.domains.taxonomy.models  # noqa: F401
    import app.domains.tenants.models  # noqa: F401
    import app.domains.usage.models  # noqa: F401
    import app.domains.vendors.models  # noqa: F401

    from sqlalchemy.orm import configure_mappers
    configure_mappers()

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
