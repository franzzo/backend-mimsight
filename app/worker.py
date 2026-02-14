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

from datetime import date, timedelta
from uuid import UUID

from arq import cron
from arq.connections import RedisSettings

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

    functions = [generate_report_task, recompute_overlaps_task]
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
