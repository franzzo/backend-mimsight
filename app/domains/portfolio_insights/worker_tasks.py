"""Portfolio insights arq task functions — SaaS patterns applied.

All tasks follow the three-pattern contract:
  1. Use ctx["db_engine"] (Pattern 3 — shared AsyncEngine, no pool exhaustion)
  2. Call start_job_run() / finish_job_run() (Pattern 5 — idempotency + dead-letter)
  3. Enqueue with _queue_name from get_tenant_queue() (Pattern 2 — priority queues)

Nightly dispatchers (registered in worker.WorkerSettings via scheduled_jobs table):
  - "portfolio_insights.recompute_all_tenant" at 02:00 UTC per tenant
  - "portfolio_insights.regenerate_insights"  at 03:00 UTC per tenant

On-demand tasks (enqueued by router write-path triggers):
  - "portfolio_insights.recompute_vendor_risk" — single vendor after write
  - "portfolio_insights.recompute_all_tenant"  — after scoring config change
  - "portfolio_insights.regenerate_insights"   — after scoring config change

Fan-out fix (Pattern 1):
  The nightly dispatchers no longer loop sequentially over tenants.
  Instead, the scheduled_jobs table has one row per tenant per task.
  dispatch_tenant_jobs() (in worker.py) fans out one job per row every 15 min.
  Each individual tenant task is picked up by a priority-queue worker.
"""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession  # noqa: F401 — type hint on _tenant_session return

from app.core.job_utils import (
    compute_retry_delay,
    finish_job_run,
    get_tenant_queue,
    job_key_insight_regen,
    job_key_recompute,
    job_key_recompute_vendor,
    start_job_run,
)
from app.core.logging_config import get_logger, set_log_context

logger = get_logger(__name__)


async def _tenant_session(ctx: dict, tenant_id: UUID) -> AsyncSession:
    from app.core.database import get_tenant_session
    session = ctx["db_session"]()
    await get_tenant_session(tenant_id, session)
    return session


# ─── On-demand: single vendor recompute ──────────────────────────────────────

async def recompute_vendor_risk_task(
    ctx: dict, tenant_id: str, vendor_id: str, attempt: int = 1,
) -> dict:
    """Recompute risk score for one vendor. Fire-and-forget from write-path triggers."""
    set_log_context(tenant_id=tenant_id)
    tid = UUID(tenant_id)
    vid = UUID(vendor_id)
    key = job_key_recompute_vendor(tid, vid)

    if not await start_job_run(
        ctx["db_engine"], key, "portfolio_insights.recompute_vendor_risk",
        tenant_id=tid, attempt=attempt,
    ):
        return {"status": "skipped", "tenant_id": tenant_id, "vendor_id": vendor_id}

    session = await _tenant_session(ctx, tid)
    try:
        from app.domains.portfolio_insights.service import recompute_vendor_risk
        await recompute_vendor_risk(session, tid, vid)
        await session.commit()
        await finish_job_run(
            ctx["db_engine"], key, success=True,
            result={"tenant_id": tenant_id, "vendor_id": vendor_id},
        )
        return {"tenant_id": tenant_id, "vendor_id": vendor_id, "status": "completed"}
    except Exception as e:
        logger.error("recompute_vendor_risk_task failed: %s", str(e))
        await session.rollback()
        await finish_job_run(
            ctx["db_engine"], key, success=False, error_msg=str(e),
        )
        return {"tenant_id": tenant_id, "vendor_id": vendor_id, "status": "failed"}
    finally:
        await session.close()


# ─── Nightly (per-tenant): full vendor recompute ─────────────────────────────

async def recompute_all_tenant_task(
    ctx: dict, tenant_id: str, attempt: int = 1,
) -> dict:
    """Recompute all vendor risk scores for one tenant.

    Registered in scheduled_jobs at 02:00 UTC.
    Picked up by the priority-queue worker for this tenant's tier.
    Pattern 5: skips silently if today's run already succeeded.
    Bug 5 fix: exponential backoff via _defer_by on transient failure.
    """
    set_log_context(tenant_id=tenant_id)
    tid = UUID(tenant_id)
    key = job_key_recompute(tid)

    if not await start_job_run(
        ctx["db_engine"], key, "portfolio_insights.recompute_all_tenant",
        tenant_id=tid, attempt=attempt,
    ):
        return {"status": "skipped", "tenant_id": tenant_id}

    session = await _tenant_session(ctx, tid)
    try:
        from app.domains.portfolio_insights.service import (
            recompute_all_vendor_risks_for_tenant,
        )
        count = await recompute_all_vendor_risks_for_tenant(session, tid)
        outcome = {"tenant_id": tenant_id, "vendors_recomputed": count}
        await finish_job_run(ctx["db_engine"], key, success=True, result=outcome)
        return {"status": "completed", **outcome}
    except Exception as e:
        logger.error("recompute_all_tenant_task failed (attempt %d): %s", attempt, str(e))
        await session.rollback()
        await finish_job_run(ctx["db_engine"], key, success=False, error_msg=str(e))
        if attempt <= 3:
            delay = compute_retry_delay(attempt)
            q = await get_tenant_queue(ctx["db_engine"], tid)
            await ctx["redis"].enqueue_job(
                "recompute_all_tenant_task", tenant_id, attempt + 1,
                _defer_by=delay, _queue_name=q,
            )
            return {"tenant_id": tenant_id, "status": "retrying", "retry_in_s": delay}
        return {"tenant_id": tenant_id, "status": "failed", "attempt": attempt}
    finally:
        await session.close()


# ─── Nightly (per-tenant): insight regeneration ───────────────────────────────

async def regenerate_insights_task(
    ctx: dict, tenant_id: str, attempt: int = 1,
) -> dict:
    """Run all 25 insight rules and write new rows for one tenant.

    Registered in scheduled_jobs at 03:00 UTC (after recompute at 02:00).
    Pattern 5: skips silently if today's regen already succeeded.
    Bug 5 fix: exponential backoff via _defer_by on transient failure.
    """
    set_log_context(tenant_id=tenant_id)
    tid = UUID(tenant_id)
    key = job_key_insight_regen(tid)

    if not await start_job_run(
        ctx["db_engine"], key, "portfolio_insights.regenerate_insights",
        tenant_id=tid, attempt=attempt,
    ):
        return {"status": "skipped", "tenant_id": tenant_id}

    session = await _tenant_session(ctx, tid)
    try:
        from app.domains.portfolio_insights.service import regenerate_insights_for_tenant
        count = await regenerate_insights_for_tenant(session, tid)
        await session.commit()
        outcome = {"tenant_id": tenant_id, "insights_created": count}
        await finish_job_run(ctx["db_engine"], key, success=True, result=outcome)
        return {"status": "completed", **outcome}
    except Exception as e:
        logger.error("regenerate_insights_task failed (attempt %d): %s", attempt, str(e))
        await session.rollback()
        await finish_job_run(ctx["db_engine"], key, success=False, error_msg=str(e))
        if attempt <= 3:
            delay = compute_retry_delay(attempt)
            q = await get_tenant_queue(ctx["db_engine"], tid)
            await ctx["redis"].enqueue_job(
                "regenerate_insights_task", tenant_id, attempt + 1,
                _defer_by=delay, _queue_name=q,
            )
            return {"tenant_id": tenant_id, "status": "retrying", "retry_in_s": delay}
        return {"tenant_id": tenant_id, "status": "failed", "attempt": attempt}
    finally:
        await session.close()
