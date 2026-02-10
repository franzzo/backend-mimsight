"""Routers for dashboards, executive summary, and report export."""

from uuid import UUID

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import cache
from app.core.dependencies import get_current_tenant_session
from app.core.permissions import require_role
from app.core.security import CurrentUser, get_current_user
from app.domains.reporting import service
from app.domains.reporting.schemas import (
    DashboardCostsRead,
    DashboardOptimisationRead,
    DashboardOverviewRead,
    DashboardRenewalsRead,
    DashboardUsageRead,
    ExecutiveSummaryRead,
    ReportExportRead,
    ReportExportRequest,
)

dashboard_router = APIRouter(prefix="/dashboard", tags=["dashboard"])
report_router = APIRouter(prefix="/reports", tags=["reports"])
admin_router = APIRouter(prefix="/admin", tags=["admin"])


# ─── Dashboard Endpoints (read-only, cached) ─────────────────────────────────


@dashboard_router.get("/overview", response_model=DashboardOverviewRead)
async def get_dashboard_overview(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """FR-02: Aggregated subscription overview — total spend, vendor distribution,
    subscription counts, commodity category breakdown."""
    cached = await cache.get_cached(current_user.tenant_id, "overview")
    if cached:
        return DashboardOverviewRead(**cached)
    result = await service.get_dashboard_overview(session, current_user)
    await cache.set_cached(
        current_user.tenant_id, "overview", result.model_dump(mode="json")
    )
    return result


@dashboard_router.get("/renewals", response_model=DashboardRenewalsRead)
async def get_dashboard_renewals(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Renewal timeline view — contracts expiring by month, risk categories,
    notice deadlines, auto-renewing contracts requiring action."""
    cached = await cache.get_cached(current_user.tenant_id, "renewals")
    if cached:
        return DashboardRenewalsRead(**cached)
    result = await service.get_dashboard_renewals(session, current_user)
    await cache.set_cached(
        current_user.tenant_id, "renewals", result.model_dump(mode="json")
    )
    return result


@dashboard_router.get("/usage", response_model=DashboardUsageRead)
async def get_dashboard_usage(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """FR-10: Utilisation summary — overall rate, under-utilised and dormant
    subscriptions, utilisation by vendor and business unit."""
    cached = await cache.get_cached(current_user.tenant_id, "usage")
    if cached:
        return DashboardUsageRead(**cached)
    result = await service.get_dashboard_usage(session, current_user)
    await cache.set_cached(
        current_user.tenant_id, "usage", result.model_dump(mode="json")
    )
    return result


@dashboard_router.get("/costs", response_model=DashboardCostsRead)
async def get_dashboard_costs(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """FR-11: Cost analysis — spend trends, vendor spend over time,
    average cost per seat, FX impact."""
    cached = await cache.get_cached(current_user.tenant_id, "costs")
    if cached:
        return DashboardCostsRead(**cached)
    result = await service.get_dashboard_costs(session, current_user)
    await cache.set_cached(
        current_user.tenant_id, "costs", result.model_dump(mode="json")
    )
    return result


@dashboard_router.get("/optimisation", response_model=DashboardOptimisationRead)
async def get_dashboard_optimisation(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Optimisation opportunity summary — identified savings, savings by type,
    active scenarios, optimisation opportunity percentage."""
    cached = await cache.get_cached(current_user.tenant_id, "optimisation")
    if cached:
        return DashboardOptimisationRead(**cached)
    result = await service.get_dashboard_optimisation(session, current_user)
    await cache.set_cached(
        current_user.tenant_id, "optimisation", result.model_dump(mode="json")
    )
    return result


# ─── Executive Summary ───────────────────────────────────────────────────────


@report_router.get("/executive-summary", response_model=ExecutiveSummaryRead)
async def get_executive_summary(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """R-ACC-03: Aggregated costs only — no per-subscription detail.
    Designed for EXECUTIVE_VIEWER role, but accessible to all authenticated users."""
    return await service.get_executive_summary(session, current_user)


# ─── Report Export ────────────────────────────────────────────────────────────


@report_router.post("/export", response_model=ReportExportRead, status_code=201)
async def request_report_export(
    body: ReportExportRequest,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_ANALYST")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Create an async report export job. Returns export record with PENDING status.

    The report is generated asynchronously. Poll GET /reports/export/{id} for status.
    """
    export = await service.request_report_export(session, body, current_user)

    # Generate synchronously for V1 (arq worker handles this in production)
    await service.generate_report(session, export.export_id, current_user.tenant_id)

    await session.commit()
    return export


@report_router.get("/export/{export_id}", response_model=ReportExportRead)
async def get_report_export_status(
    export_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Check status of a report export. Returns download_url when complete."""
    return await service.get_report_export(session, export_id)


@report_router.get("/download/{export_id}/{filename}")
async def download_report(
    export_id: UUID,
    filename: str,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Download a generated report file."""
    export = await service.get_report_export(session, export_id)
    if not export.file_path:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Report file not ready")
    return FileResponse(
        path=export.file_path,
        filename=filename,
        media_type="application/octet-stream",
    )


# ─── Admin: Job Status ───────────────────────────────────────────────────────


@admin_router.get(
    "/jobs/status",
    dependencies=[Depends(require_role("PLATFORM_ADMIN"))],
)
async def get_job_status():
    """Return background job status summary.

    In production, queries arq Redis queue for job status.
    """
    try:
        from arq.connections import ArqRedis, create_pool
        from arq import ArqRedis as ArqRedisType
        from app.core.config import settings

        pool: ArqRedisType = await create_pool(
            settings_=None,
            redis_url=settings.redis_url,
        )
        jobs = await pool.all_job_results()
        await pool.aclose()

        return {
            "status": "operational",
            "completed_jobs": len(jobs),
            "jobs": [
                {
                    "function": j.function,
                    "success": j.success,
                    "result": str(j.result)[:200] if j.result else None,
                    "enqueue_time": j.enqueue_time.isoformat() if j.enqueue_time else None,
                    "finish_time": j.finish_time.isoformat() if j.finish_time else None,
                }
                for j in (jobs or [])[:50]
            ],
        }
    except Exception as e:
        return {
            "status": "unavailable",
            "error": str(e),
            "completed_jobs": 0,
            "jobs": [],
        }
