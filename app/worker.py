"""arq worker — SaaS-grade configuration applying all 6 patterns from
"Design Patterns for arq at 1000+ Tenants".

Pattern 1 — DB-driven dispatcher   : dispatch_tenant_jobs reads scheduled_jobs
                                      every 15 min and enqueues per-tenant work.
Pattern 2 — Priority queue tiers   : CriticalWorkerSettings / DefaultWorkerSettings
                                      / LowWorkerSettings — enterprise never starves.
Pattern 3 — Shared async context   : one AsyncEngine created in startup(), injected
                                      into every job via ctx["db_engine"].
Pattern 4 — Aggressive result expiry: keep_result=60, job_timeout=300, max_jobs=10/5/3 per tier.
Pattern 5 — Idempotent jobs        : every task calls start_job_run() before work
                                      and finish_job_run() after — skip if SUCCESS.
Pattern 6 — Observability (fixed)  : job_runs Postgres table; admin endpoint in
                                      reporting/router.py queries it (not Redis keys).

Gap fixes:
  Backoff   : compute_retry_delay() used on re-enqueue after failure.
  Dead-letter: job_runs rows with status='ERROR' are the permanent failure record.

Run with:
  arq app.worker.DefaultWorkerSettings    (10 workers, default queue)
  arq app.worker.CriticalWorkerSettings   (5 workers,  critical queue)
  arq app.worker.LowWorkerSettings        (3 workers,  low queue)
"""

from datetime import date, datetime, timedelta, timezone
from uuid import UUID

from arq import cron
from arq.connections import RedisSettings
from sqlalchemy import bindparam, select, text, update
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import settings
from app.core.job_utils import (
    compute_next_run,
    compute_retry_delay,
    finish_job_run,
    get_all_active_tenant_ids,
    get_tenant_queue,
    job_key_contract_status,
    job_key_fx_ingestion,
    job_key_insight_regen,
    job_key_ingest_load,
    job_key_ingest_validate,
    job_key_overlap_recompute,
    job_key_recompute,
    job_key_renewal_check,
    job_key_renewal_check_tenant,
    job_key_report,
    job_key_usage_decline,
    job_key_usage_decline_tenant,
    queue_for_tier,
    start_job_run,
)
from app.core.logging_config import get_logger, set_log_context, setup_logging

logger = get_logger(__name__)


# ─── Pattern 3: Shared async context ──────────────────────────────────────────

async def startup(ctx: dict) -> None:
    """Worker startup: create shared AsyncEngine + configure mappers."""
    setup_logging()

    # Shared engine — pool_size=20, max_overflow=40 → up to 60 concurrent DB connections per worker
    ctx["db_engine"] = create_async_engine(
        settings.async_database_url,
        pool_size=20,
        max_overflow=40,
        pool_pre_ping=True,      # drop stale connections silently
        pool_recycle=1800,       # recycle connections every 30 min
    )
    # Session factory — expire_on_commit=False matches the main app's async_session_factory
    # (database.py). Without this, every session.commit() expires all ORM objects, and any
    # subsequent attribute access triggers await_only() outside a greenlet_spawn context →
    # MissingGreenlet. All worker jobs must use ctx["db_session"]() instead of bare
    # AsyncSession(ctx["db_engine"]).
    ctx["db_session"] = async_sessionmaker(ctx["db_engine"], expire_on_commit=False)

    # Eagerly import all domain models so SQLAlchemy configures mappers before
    # any task runs — prevents "failed to locate a name" mapper errors.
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
    import app.domains.portfolio_insights.models  # noqa: F401
    import app.domains.renewals.models  # noqa: F401
    import app.domains.reporting.models  # noqa: F401
    import app.domains.scenarios.models  # noqa: F401
    import app.domains.taxonomy.models  # noqa: F401
    import app.domains.tenants.models  # noqa: F401
    import app.domains.usage.models  # noqa: F401
    import app.domains.vendors.models  # noqa: F401

    from sqlalchemy.orm import configure_mappers
    configure_mappers()
    logger.info("Worker started — shared engine ready")


async def shutdown(ctx: dict) -> None:
    """Worker shutdown: dispose shared engine."""
    engine = ctx.get("db_engine")
    if engine:
        await engine.dispose()
    logger.info("Worker shut down")


# ─── Helper: tenant-scoped session using shared engine ────────────────────────

async def _tenant_session(ctx: dict, tenant_id: UUID) -> AsyncSession:
    """Open a tenant-scoped session from the shared engine."""
    from app.core.database import get_tenant_session
    session = ctx["db_session"]()
    await get_tenant_session(tenant_id, session)
    return session


# ─── Pattern 1: DB-driven dispatcher (runs every 15 min) ─────────────────────

async def dispatch_tenant_jobs(ctx: dict) -> dict:
    """Read scheduled_jobs rows that are due and enqueue one arq job per row.

    Updates next_run_at after enqueue so the row won't fire again until
    the next scheduled window.  Dispatcher is the only cron job — all other
    per-tenant work is data-driven from this table.
    """
    engine = ctx["db_engine"]
    now = datetime.now(timezone.utc)

    async with ctx["db_session"]() as session:
        result = await session.execute(
            text("""
                SELECT job_id, task_name, tenant_id, priority_queue, cron_expression
                FROM scheduled_jobs
                WHERE is_active = true AND next_run_at <= :now
                ORDER BY next_run_at
                LIMIT 500
            """).bindparams(now=now)
        )
        rows = result.mappings().all()

        enqueued = 0
        for row in rows:
            try:
                await ctx["redis"].enqueue_job(
                    row["task_name"],
                    str(row["tenant_id"]),
                    _queue_name=row["priority_queue"],
                )
                # Advance next_run_at to the next occurrence
                next_run = compute_next_run(row["cron_expression"], after=now)
                await session.execute(
                    text("""
                        UPDATE scheduled_jobs
                        SET next_run_at = :next_run, last_run_at = :now,
                            updated_at = :now
                        WHERE job_id = CAST(:jid AS uuid)
                    """).bindparams(
                        next_run=next_run, now=now, jid=str(row["job_id"])
                    )
                )
                enqueued += 1
            except Exception as e:
                logger.error(
                    "dispatch_tenant_jobs: failed to enqueue job",
                    extra={"task": row["task_name"], "error": str(e)},
                )
        await session.commit()

    return {"enqueued": enqueued, "evaluated_at": now.isoformat()}


# ─── Daily: Contract status update ───────────────────────────────────────────

async def daily_contract_status_update(ctx: dict) -> dict:
    """Transition ACTIVE contracts to EXPIRING within 90 days. Cross-tenant."""
    key = job_key_contract_status()
    if not await start_job_run(ctx["db_engine"], key, "daily_contract_status_update"):
        return {"status": "skipped"}

    try:
        from app.domains.contracts.models import Contract
        from app.domains.tenants.models import Tenant

        today = date.today()
        horizon = today + timedelta(days=90)
        engine = ctx["db_engine"]
        tenant_ids = await get_all_active_tenant_ids(engine)
        total_updated = 0

        for tenant_id in tenant_ids:
            set_log_context(tenant_id=str(tenant_id))
            try:
                session = await _tenant_session(ctx, tenant_id)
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
                    total_updated += len(result.all())
                    await session.commit()
                finally:
                    await session.close()
            except Exception as e:
                logger.error("contract_status_update failed for tenant: %s", str(e))

        outcome = {"contracts_updated": total_updated, "tenants": len(tenant_ids)}
        await finish_job_run(ctx["db_engine"], key, success=True, result=outcome)
        return {"status": "completed", **outcome}

    except Exception as e:
        await finish_job_run(ctx["db_engine"], key, success=False, error_msg=str(e))
        raise


# ─── Daily: Renewal milestone check ──────────────────────────────────────────

async def daily_renewal_check_dispatcher(ctx: dict) -> dict:
    """Fan-out: enqueue per_tenant_renewal_check for every active tenant."""
    key = job_key_renewal_check()
    if not await start_job_run(ctx["db_engine"], key, "daily_renewal_check_dispatcher"):
        return {"status": "skipped"}

    try:
        tenant_ids = await get_all_active_tenant_ids(ctx["db_engine"])
        for tid in tenant_ids:
            q = await get_tenant_queue(ctx["db_engine"], tid)
            await ctx["redis"].enqueue_job(
                "per_tenant_renewal_check", str(tid), _queue_name=q
            )
        outcome = {"tenants_enqueued": len(tenant_ids)}
        await finish_job_run(ctx["db_engine"], key, success=True, result=outcome)
        return {"status": "completed", **outcome}
    except Exception as e:
        await finish_job_run(ctx["db_engine"], key, success=False, error_msg=str(e))
        raise


async def per_tenant_renewal_check(
    ctx: dict, tenant_id: str, attempt: int = 1,
) -> dict:
    """Process renewal milestones for one tenant.

    Bug 3 fix: idempotency via start_job_run/finish_job_run prevents duplicate
    notifications on arq retry.
    Bug 5 fix: exponential backoff via _defer_by on transient failure.
    """
    set_log_context(tenant_id=tenant_id)
    tid = UUID(tenant_id)
    key = job_key_renewal_check_tenant(tid)

    if not await start_job_run(
        ctx["db_engine"], key, "per_tenant_renewal_check",
        tenant_id=tid, attempt=attempt,
    ):
        return {"status": "skipped", "tenant_id": tenant_id}

    session = await _tenant_session(ctx, tid)
    try:
        from app.domains.tenants.service import get_configuration
        from app.domains.notifications.service import (
            _process_renewal_milestones,
            run_escalation,
        )
        from app.domains.notifications import repository as notif_repo

        config = await get_configuration(session, tid)
        await notif_repo.reactivate_expired_snoozed(session)
        created = await _process_renewal_milestones(session, tid, config)
        escalated = await run_escalation(session, tid, config.escalation_days)
        await session.commit()
        outcome = {"tenant_id": tenant_id, "created": created, "escalated": escalated}
        await finish_job_run(ctx["db_engine"], key, success=True, result=outcome)
        return {"status": "completed", **outcome}
    except Exception as e:
        logger.error("per_tenant_renewal_check failed (attempt %d): %s", attempt, str(e))
        await session.rollback()
        await finish_job_run(ctx["db_engine"], key, success=False, error_msg=str(e))
        if attempt <= 3:
            delay = compute_retry_delay(attempt)
            q = await get_tenant_queue(ctx["db_engine"], tid)
            await ctx["redis"].enqueue_job(
                "per_tenant_renewal_check", tenant_id, attempt + 1,
                _defer_by=delay, _queue_name=q,
            )
            return {"tenant_id": tenant_id, "status": "retrying", "retry_in_s": delay}
        return {"tenant_id": tenant_id, "status": "failed", "attempt": attempt}
    finally:
        await session.close()


# ─── Daily: Usage decline detection ──────────────────────────────────────────

async def daily_usage_decline_dispatcher(ctx: dict) -> dict:
    """Fan-out: enqueue per_tenant_usage_decline for every active tenant."""
    key = job_key_usage_decline()
    if not await start_job_run(ctx["db_engine"], key, "daily_usage_decline_dispatcher"):
        return {"status": "skipped"}

    try:
        tenant_ids = await get_all_active_tenant_ids(ctx["db_engine"])
        for tid in tenant_ids:
            q = await get_tenant_queue(ctx["db_engine"], tid)
            await ctx["redis"].enqueue_job(
                "per_tenant_usage_decline", str(tid), _queue_name=q
            )
        outcome = {"tenants_enqueued": len(tenant_ids)}
        await finish_job_run(ctx["db_engine"], key, success=True, result=outcome)
        return {"status": "completed", **outcome}
    except Exception as e:
        await finish_job_run(ctx["db_engine"], key, success=False, error_msg=str(e))
        raise


async def per_tenant_usage_decline(
    ctx: dict, tenant_id: str, attempt: int = 1,
) -> dict:
    """Detect dormant subscriptions and usage declines for one tenant.

    Bug 4 fix: idempotency via start_job_run/finish_job_run prevents duplicate
    dormancy notifications on arq retry.
    Bug 5 fix: exponential backoff via _defer_by on transient failure.
    """
    set_log_context(tenant_id=tenant_id)
    tid = UUID(tenant_id)
    key = job_key_usage_decline_tenant(tid)

    if not await start_job_run(
        ctx["db_engine"], key, "per_tenant_usage_decline",
        tenant_id=tid, attempt=attempt,
    ):
        return {"status": "skipped", "tenant_id": tenant_id}

    session = await _tenant_session(ctx, tid)
    try:
        from app.domains.tenants.service import get_configuration
        from app.domains.notifications.service import (
            _process_dormant_subscriptions,
            _process_pre_dormancy_warnings,
            _process_usage_decline,
        )

        config = await get_configuration(session, tid)
        dormant = await _process_dormant_subscriptions(session, tid, config)
        dormant += await _process_pre_dormancy_warnings(session, tid, config)
        decline = await _process_usage_decline(session, tid, config)
        await session.commit()
        outcome = {"tenant_id": tenant_id, "dormant": dormant, "decline": decline}
        await finish_job_run(ctx["db_engine"], key, success=True, result=outcome)
        return {"status": "completed", **outcome}
    except Exception as e:
        logger.error("per_tenant_usage_decline failed (attempt %d): %s", attempt, str(e))
        await session.rollback()
        await finish_job_run(ctx["db_engine"], key, success=False, error_msg=str(e))
        if attempt <= 3:
            delay = compute_retry_delay(attempt)
            q = await get_tenant_queue(ctx["db_engine"], tid)
            await ctx["redis"].enqueue_job(
                "per_tenant_usage_decline", tenant_id, attempt + 1,
                _defer_by=delay, _queue_name=q,
            )
            return {"tenant_id": tenant_id, "status": "retrying", "retry_in_s": delay}
        return {"tenant_id": tenant_id, "status": "failed", "attempt": attempt}
    finally:
        await session.close()


# ─── On-demand: Report generation ────────────────────────────────────────────

async def generate_report_task(ctx: dict, export_id: str, tenant_id: str) -> dict:
    set_log_context(tenant_id=tenant_id, export_id=export_id)
    key = job_key_report(export_id)
    if not await start_job_run(
        ctx["db_engine"], key, "generate_report_task",
        tenant_id=UUID(tenant_id),
    ):
        return {"status": "skipped", "export_id": export_id}

    session = await _tenant_session(ctx, UUID(tenant_id))
    try:
        from app.domains.reporting.service import generate_report
        await generate_report(session, UUID(export_id), UUID(tenant_id))
        await session.commit()
        outcome = {"export_id": export_id}
        await finish_job_run(ctx["db_engine"], key, success=True, result=outcome)
        return {"status": "completed", **outcome}
    except Exception as e:
        logger.error("generate_report_task failed: %s", str(e))
        await session.rollback()
        await finish_job_run(ctx["db_engine"], key, success=False, error_msg=str(e))
        return {"export_id": export_id, "status": "failed"}
    finally:
        await session.close()


# ─── On-demand: Overlap recomputation ────────────────────────────────────────

async def recompute_overlaps_task(ctx: dict, tenant_id: str) -> dict:
    set_log_context(tenant_id=tenant_id)
    key = job_key_overlap_recompute(UUID(tenant_id))
    if not await start_job_run(
        ctx["db_engine"], key, "recompute_overlaps_task",
        tenant_id=UUID(tenant_id),
    ):
        return {"status": "skipped"}

    session = await _tenant_session(ctx, UUID(tenant_id))
    try:
        from app.domains.overlaps.service import compute_overlaps
        from app.core.security import CurrentUser

        user = CurrentUser(
            user_id=UUID("00000000-0000-0000-0000-000000000000"),
            tenant_id=UUID(tenant_id),
            role_name="PLATFORM_ADMIN",
            email="system@worker",
        )
        result = await compute_overlaps(session, user)
        await session.commit()
        outcome = {"overlaps_computed": result}
        await finish_job_run(ctx["db_engine"], key, success=True, result=outcome)
        return {"status": "completed", **outcome}
    except Exception as e:
        logger.error("recompute_overlaps_task failed: %s", str(e))
        await session.rollback()
        await finish_job_run(ctx["db_engine"], key, success=False, error_msg=str(e))
        return {"tenant_id": tenant_id, "status": "failed"}
    finally:
        await session.close()


# ─── On-demand: Ingestion validation ─────────────────────────────────────────

async def run_ingestion_validation(ctx: dict, batch_id: str) -> None:
    key = job_key_ingest_validate(batch_id)
    if not await start_job_run(ctx["db_engine"], key, "run_ingestion_validation"):
        return

    try:
        from app.domains.ingestion.dispatch import dispatch_validate
        from app.domains.ingestion.models import DataIngestionBatch
        from app.shared.enums import IngestionBatchStatus

        batch_uuid = UUID(batch_id)

        # Resolve tenant_id without RLS (worker has BYPASSRLS privilege)
        async with ctx["db_session"]() as session:
            row = await session.execute(
                text("SELECT tenant_id FROM data_ingestion_batches WHERE batch_id = :bid")
                .bindparams(bindparam("bid", value=batch_uuid, type_=PGUUID(as_uuid=True)))
            )
            r = row.fetchone()
            if not r:
                await finish_job_run(
                    ctx["db_engine"], key, success=False, error_msg="Batch not found"
                )
                return
            tenant_id = UUID(str(r[0]))

        validated_tid = str(UUID(str(tenant_id)))
        async with ctx["db_session"]() as session:
            await session.begin()
            await session.execute(
                text(f"SET LOCAL app.current_tenant_id = '{validated_tid}'")
            )
            batch = await session.get(DataIngestionBatch, batch_uuid)
            if not batch:
                # Bug 1 fix: finish RUNNING row so it never becomes a zombie
                await finish_job_run(
                    ctx["db_engine"], key, success=False,
                    error_msg="Batch disappeared between tenant lookup and load",
                )
                return

            batch.status = IngestionBatchStatus.VALIDATING
            batch.started_at = datetime.now(timezone.utc)
            await session.flush()

            raw_rows: list[dict] = batch.validated_data or []
            validated_rows, errors = await dispatch_validate(
                batch.template_type, session, raw_rows
            )

            successful = len(validated_rows)
            failed = len({e["row_number"] for e in errors})
            batch.successful_rows = successful
            batch.failed_rows = failed
            batch.validated_data = (
                [r.model_dump(mode="json") for r in validated_rows] if validated_rows else None
            )
            batch.error_details = errors if errors else None

            total = len(raw_rows)
            if total > 0 and failed / total > 0.50:
                batch.status = IngestionBatchStatus.FAILED
            else:
                batch.status = IngestionBatchStatus.VALIDATED
            batch.completed_at = datetime.now(timezone.utc)
            await session.commit()

        outcome = {"batch_id": batch_id, "successful": successful, "failed": failed}
        await finish_job_run(ctx["db_engine"], key, success=True, result=outcome)

    except Exception as e:
        await finish_job_run(
            ctx["db_engine"], key, success=False,
            error_msg=f"Validation failed: {type(e).__name__}",
        )
        # Guaranteed FAILED write on the batch
        async with ctx["db_session"]() as err_session:
            await err_session.begin()
            await err_session.execute(
                text("""
                    UPDATE data_ingestion_batches
                    SET status = 'FAILED', completed_at = now(),
                        job_error = :msg
                    WHERE batch_id = :bid
                """).bindparams(
                    bindparam("bid", value=UUID(batch_id), type_=PGUUID(as_uuid=True)),
                    bindparam("msg", value=f"Validation failed: {type(e).__name__}"),
                ),
            )
            await err_session.commit()
        logger.exception("run_ingestion_validation failed", extra={"batch_id": batch_id})


# ─── On-demand: Ingestion load ────────────────────────────────────────────────

async def run_ingestion_load(
    ctx: dict, batch_id: str, user_id: str, tenant_id: str
) -> None:
    key = job_key_ingest_load(batch_id)
    if not await start_job_run(
        ctx["db_engine"], key, "run_ingestion_load",
        tenant_id=UUID(tenant_id),
    ):
        return

    try:
        from app.domains.ingestion.dispatch import dispatch_load
        from app.domains.ingestion.models import DataIngestionBatch
        from app.domains.ingestion.service import get_current_alembic_revision
        from app.shared.enums import IngestionBatchStatus

        batch_uuid = UUID(batch_id)
        user_uuid = UUID(user_id)
        tenant_uuid = UUID(tenant_id)
        validated_tid = str(UUID(str(tenant_uuid)))
        CHUNK_SIZE = 50

        async with ctx["db_session"]() as session:
            await session.begin()
            await session.execute(
                text(f"SET LOCAL app.current_tenant_id = '{validated_tid}'")
            )
            batch = await session.get(DataIngestionBatch, batch_uuid)
            if not batch or batch.status != IngestionBatchStatus.VALIDATED:
                # Bug 2 fix: finish RUNNING row so it never becomes a zombie
                await finish_job_run(
                    ctx["db_engine"], key, success=False,
                    error_msg=(
                        "Batch not found" if not batch
                        else f"Batch status not VALIDATED (was {batch.status})"
                    ),
                )
                return

            batch.started_at = datetime.now(timezone.utc)
            await session.flush()

            if not batch.validated_data:
                # Zombie fix: no validated_data means nothing to load — finish cleanly
                await finish_job_run(
                    ctx["db_engine"], key, success=False,
                    error_msg="Batch has no validated_data to load",
                )
                return

            current_rev = await get_current_alembic_revision(session)
            if batch.schema_version and batch.schema_version != current_rev:
                logger.warning("Schema version mismatch", extra={"batch_id": batch_id})

            skip_rows: set[int] = set()
            merge_rows: dict[int, str] = {}
            if batch.duplicate_data:
                for dup in batch.duplicate_data:
                    resolution = dup.get("resolution")
                    if resolution == "skip":
                        skip_rows.add(dup["row_number"])
                    elif resolution == "merge":
                        merge_rows[dup["row_number"]] = dup["existing_subscription_id"]

            raw_rows_to_load = [
                r for r in batch.validated_data if r["row_number"] not in skip_rows
            ]
            template_type = batch.template_type
            start_index = batch.job_progress_row or 0
            total_rows = len(raw_rows_to_load)
            total_skipped = 0

            chunk_start = start_index
            while chunk_start < total_rows:
                chunk_end = min(chunk_start + CHUNK_SIZE, total_rows)
                chunk_result = await dispatch_load(
                    template_type, session,
                    raw_rows_to_load[chunk_start:chunk_end],
                    batch, user_uuid,
                    merge_rows if merge_rows else None,
                )
                total_skipped += sum(
                    v for k, v in chunk_result.items()
                    if k.endswith("_skipped") and isinstance(v, int)
                )
                batch.job_progress_row = chunk_end
                await session.commit()

                await session.begin()
                await session.execute(
                    text(f"SET LOCAL app.current_tenant_id = '{validated_tid}'")
                )
                chunk_start = chunk_end

            batch.skipped_rows = total_skipped
            batch.status = (
                IngestionBatchStatus.PARTIALLY_LOADED
                if batch.failed_rows > 0
                else IngestionBatchStatus.FULLY_LOADED
            )
            batch.completed_at = datetime.now(timezone.utc)

            from app.core.cache import invalidate_dashboard
            await invalidate_dashboard(tenant_uuid)
            await session.commit()

        outcome = {"batch_id": batch_id, "status": "completed"}
        await finish_job_run(ctx["db_engine"], key, success=True, result=outcome)

    except Exception as e:
        await finish_job_run(
            ctx["db_engine"], key, success=False,
            error_msg=f"Load failed: {type(e).__name__}",
        )
        async with ctx["db_session"]() as err_session:
            await err_session.begin()
            await err_session.execute(
                text("""
                    UPDATE data_ingestion_batches
                    SET status = 'FAILED', completed_at = now(), job_error = :msg
                    WHERE batch_id = :bid
                """).bindparams(
                    bindparam("bid", value=UUID(batch_id), type_=PGUUID(as_uuid=True)),
                    bindparam("msg", value=f"Load failed: {type(e).__name__}"),
                ),
            )
            await err_session.commit()
        logger.exception("run_ingestion_load failed", extra={"batch_id": batch_id})


# ─── Daily: ECB FX rate ingestion (cross-tenant) ─────────────────────────────

async def daily_fx_rate_ingestion(ctx: dict) -> dict:
    """Fetch today's ECB reference rates and fan out to every active tenant.

    One HTTP request to ECB.  One INSERT batch + one purge per tenant.
    Only ECB-sourced rows are managed; BUDGET/MANUAL rates are never touched.
    Idempotent: skips pairs already present for today's date.
    """
    from app.shared.fx_ingestion import (
        FX_RETENTION_DAYS,
        compute_cross_rates,
        fetch_ecb_eur_rates,
        insert_daily_fx_rows,
        purge_old_fx_rows,
    )
    from app.domains.tenants.models import Tenant
    from sqlalchemy import select as sa_select

    key = job_key_fx_ingestion()
    if not await start_job_run(ctx["db_engine"], key, "daily_fx_rate_ingestion"):
        return {"status": "skipped"}

    try:
        today = date.today()

        # Fetch ECB rates once — global, not per-tenant
        eur_rates = await fetch_ecb_eur_rates()
        if not eur_rates:
            await finish_job_run(
                ctx["db_engine"], key, success=False,
                error_msg="ECB returned no rates",
            )
            return {"status": "failed", "reason": "ECB returned no rates"}

        tenant_ids = await get_all_active_tenant_ids(ctx["db_engine"])
        total_inserted = 0
        total_purged = 0

        for tenant_id in tenant_ids:
            set_log_context(tenant_id=str(tenant_id))
            try:
                # Resolve the tenant's reporting_currency without RLS
                async with ctx["db_session"]() as session:
                    row = await session.execute(
                        text(
                            "SELECT reporting_currency FROM tenants "
                            "WHERE tenant_id = CAST(:tid AS uuid) AND deleted_at IS NULL"
                        ).bindparams(tid=str(tenant_id))
                    )
                    r = row.fetchone()
                    if not r:
                        continue
                    reporting_currency: str = r[0]

                # Derive cross-rates for this tenant's reporting currency
                cross_rates = compute_cross_rates(eur_rates, reporting_currency)
                if not cross_rates:
                    logger.warning(
                        "No cross-rates for reporting_currency=%s, skipping tenant=%s",
                        reporting_currency, tenant_id,
                    )
                    continue

                # Set RLS context and write
                validated_tid = str(tenant_id)
                async with ctx["db_session"]() as session:
                    await session.execute(
                        text(f"SET LOCAL app.current_tenant_id = '{validated_tid}'")
                    )
                    n_inserted = await insert_daily_fx_rows(
                        session, tenant_id, cross_rates, reporting_currency, today,
                    )
                    n_purged = await purge_old_fx_rows(
                        session, tenant_id, FX_RETENTION_DAYS,
                    )
                    await session.commit()

                total_inserted += n_inserted
                total_purged += n_purged

            except Exception as exc:
                logger.error(
                    "daily_fx_rate_ingestion failed for tenant %s: %s",
                    tenant_id, exc,
                )

        outcome = {
            "tenants": len(tenant_ids),
            "rows_inserted": total_inserted,
            "rows_purged": total_purged,
            "effective_date": today.isoformat(),
        }
        await finish_job_run(ctx["db_engine"], key, success=True, result=outcome)
        return {"status": "completed", **outcome}

    except Exception as exc:
        await finish_job_run(ctx["db_engine"], key, success=False, error_msg=str(exc))
        raise


# ─── Pattern 2: Worker Settings per queue tier ────────────────────────────────

from app.domains.portfolio_insights.worker_tasks import (
    recompute_all_tenant_task,
    recompute_vendor_risk_task,
    regenerate_insights_task,
)

_FUNCTIONS = [
    # Pattern 1 dispatcher
    dispatch_tenant_jobs,
    # Daily cross-tenant dispatchers
    daily_contract_status_update,
    daily_fx_rate_ingestion,
    daily_renewal_check_dispatcher,
    daily_usage_decline_dispatcher,
    # Per-tenant workers (consumed from priority queues)
    per_tenant_renewal_check,
    per_tenant_usage_decline,
    # portfolio_insights — on-demand + nightly per-tenant
    recompute_vendor_risk_task,
    recompute_all_tenant_task,
    regenerate_insights_task,
    # On-demand tasks
    generate_report_task,
    recompute_overlaps_task,
    run_ingestion_validation,
    run_ingestion_load,
]

_CRON_JOBS = [
    # Pattern 1: DB-driven dispatcher every 15 min
    cron(dispatch_tenant_jobs, minute={0, 15, 30, 45}),
    # Daily cross-tenant work (dispatchers only — per-tenant jobs enqueued by them)
    cron(daily_contract_status_update, hour=5, minute=0),
    cron(daily_fx_rate_ingestion, hour=7, minute=30),  # after ECB publishes ~16:00 CET prev day
    cron(daily_renewal_check_dispatcher, hour=6, minute=0),
    cron(daily_usage_decline_dispatcher, hour=6, minute=30),
]

_REDIS = RedisSettings.from_dsn(settings.redis_url)


class DefaultWorkerSettings:
    """Default queue — runs 10 workers for STANDARD + PROFESSIONAL tenants."""
    functions = _FUNCTIONS
    cron_jobs = _CRON_JOBS          # only default worker runs cron
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = _REDIS
    queue_name = "default"
    max_jobs = 10
    job_timeout = 300               # Pattern 4: kill hung jobs after 5 min
    keep_result = 60                # Pattern 4: drop Redis result after 60 s
    retry_jobs = True
    max_tries = 3                   # cap arq retries for tasks that raise (dispatchers)
                                    # per-tenant tasks use manual backoff + don't raise


class CriticalWorkerSettings:
    """Critical queue — runs 5 workers exclusively for ENTERPRISE tenants."""
    functions = _FUNCTIONS
    cron_jobs = []                  # no cron on priority workers — avoids duplicate fires
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = _REDIS
    queue_name = "critical"
    max_jobs = 5
    job_timeout = 300
    keep_result = 60
    retry_jobs = True
    max_tries = 3


class LowWorkerSettings:
    """Low queue — runs 3 workers for PILOT tenants."""
    functions = _FUNCTIONS
    cron_jobs = []
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = _REDIS
    queue_name = "low"
    max_jobs = 3
    job_timeout = 600               # pilot jobs get more time — fewer workers
    keep_result = 60
    retry_jobs = True
    max_tries = 3


# Backwards-compatible alias — `arq app.worker.WorkerSettings` still works
WorkerSettings = DefaultWorkerSettings
