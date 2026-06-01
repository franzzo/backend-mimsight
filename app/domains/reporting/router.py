"""Routers for dashboards, executive summary, and report export.

BUG-1 fix: Dashboard cache keys now include a hash of the user's BU scope
(via ``cache.compute_bu_scope_hash``) to prevent cross-user data leakage
within a tenant when users have different business-unit restrictions (R-ACC-02).
"""

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import cache
from app.core.database import get_async_session
from app.core.dependencies import get_current_tenant_session
from app.core.permissions import require_role
from app.core.security import CurrentUser, get_current_user
from app.domains.reporting import service
from app.domains.reporting.schemas import (
    DashboardCostsRead,
    DashboardFilters,
    DashboardOptimisationRead,
    DashboardOverviewRead,
    DashboardRenewalsRead,
    DashboardUsageRead,
    ExecutiveSummaryRead,
    JobHealthResponse,
    ReportExportRead,
    ReportExportRequest,
    ReportTypeOption,
)

dashboard_router = APIRouter(prefix="/dashboard", tags=["dashboard"])


def _filter_cache_scope(bu_scope_hash: str, filters: DashboardFilters) -> str:
    """Combine the BU scope hash with a short hash of any active filters.

    Unfiltered requests keep the legacy ``<bu_scope_hash>:nofilter`` suffix so
    their cache entries are unchanged.  Filtered requests get a distinct bucket
    per unique filter combination, preventing stale cross-filter cache hits.
    """
    filter_hash = cache.compute_filter_hash(
        filters.model_dump(exclude_none=True)
    )
    return f"{bu_scope_hash}:{filter_hash}"
report_router = APIRouter(prefix="/reports", tags=["reports"])
admin_router = APIRouter(prefix="/admin", tags=["admin"])


async def _resolve_bu_scope_hash(
    session: AsyncSession, current_user: CurrentUser,
) -> str:
    """Resolve the user's BU scope and return a cache-safe hash string."""
    bu_ids = await service._resolve_bu_ids(session, current_user)
    return cache.compute_bu_scope_hash(bu_ids)


# ─── Dashboard Endpoints (read-only, cached) ─────────────────────────────────


@dashboard_router.get("/overview", response_model=DashboardOverviewRead)
async def get_dashboard_overview(
    business_unit_id: UUID | None = Query(default=None),
    vendor_id: UUID | None = Query(default=None),
    market_sector: str | None = Query(default=None),
    office_location: str | None = Query(default=None),
    search: str | None = Query(default=None),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """FR-02: Aggregated subscription overview — total spend, vendor distribution,
    subscription counts, commodity category breakdown."""
    filters = DashboardFilters(
        business_unit_id=business_unit_id, vendor_id=vendor_id,
        market_sector=market_sector, office_location=office_location, search=search,
    )
    scope_hash = await _resolve_bu_scope_hash(session, current_user)
    cache_scope = _filter_cache_scope(scope_hash, filters)
    cached_data = await cache.get_cached(current_user.tenant_id, "overview", cache_scope)
    if cached_data:
        return DashboardOverviewRead(**cached_data)
    result = await service.get_dashboard_overview(session, current_user, filters)
    await cache.set_cached(
        current_user.tenant_id, "overview", result.model_dump(mode="json"), cache_scope,
    )
    return result


@dashboard_router.get("/renewals", response_model=DashboardRenewalsRead)
async def get_dashboard_renewals(
    business_unit_id: UUID | None = Query(default=None),
    vendor_id: UUID | None = Query(default=None),
    market_sector: str | None = Query(default=None),
    office_location: str | None = Query(default=None),
    search: str | None = Query(default=None),
    renewal_year: int | None = Query(default=None, ge=2000, le=2100),
    quarter: str | None = Query(default=None, pattern="^Q[1-4]$"),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Renewal timeline view — contracts expiring by month, risk categories,
    notice deadlines, auto-renewing contracts requiring action."""
    filters = DashboardFilters(
        business_unit_id=business_unit_id, vendor_id=vendor_id,
        market_sector=market_sector, office_location=office_location,
        search=search, renewal_year=renewal_year, quarter=quarter,
    )
    scope_hash = await _resolve_bu_scope_hash(session, current_user)
    cache_scope = _filter_cache_scope(scope_hash, filters)
    cached_data = await cache.get_cached(current_user.tenant_id, "renewals", cache_scope)
    if cached_data:
        return DashboardRenewalsRead(**cached_data)
    result = await service.get_dashboard_renewals(session, current_user, filters)
    await cache.set_cached(
        current_user.tenant_id, "renewals", result.model_dump(mode="json"), cache_scope,
    )
    return result


@dashboard_router.get("/usage", response_model=DashboardUsageRead)
async def get_dashboard_usage(
    business_unit_id: UUID | None = Query(default=None),
    vendor_id: UUID | None = Query(default=None),
    market_sector: str | None = Query(default=None),
    office_location: str | None = Query(default=None),
    search: str | None = Query(default=None),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """FR-10: Utilisation summary — overall rate, under-utilised and dormant
    subscriptions, utilisation by vendor and business unit."""
    filters = DashboardFilters(
        business_unit_id=business_unit_id, vendor_id=vendor_id,
        market_sector=market_sector, office_location=office_location, search=search,
    )
    scope_hash = await _resolve_bu_scope_hash(session, current_user)
    cache_scope = _filter_cache_scope(scope_hash, filters)
    cached_data = await cache.get_cached(current_user.tenant_id, "usage", cache_scope)
    if cached_data:
        return DashboardUsageRead(**cached_data)
    result = await service.get_dashboard_usage(session, current_user, filters)
    await cache.set_cached(
        current_user.tenant_id, "usage", result.model_dump(mode="json"), cache_scope,
    )
    return result


@dashboard_router.get("/costs", response_model=DashboardCostsRead)
async def get_dashboard_costs(
    business_unit_id: UUID | None = Query(default=None),
    vendor_id: UUID | None = Query(default=None),
    office_location: str | None = Query(default=None),
    search: str | None = Query(default=None),
    renewal_year: int | None = Query(default=None, ge=2000, le=2100),
    quarter: str | None = Query(default=None, pattern="^Q[1-4]$"),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """FR-11: Cost analysis — spend trends, vendor spend over time,
    average cost per seat, FX impact."""
    filters = DashboardFilters(
        business_unit_id=business_unit_id, vendor_id=vendor_id,
        office_location=office_location, search=search,
        renewal_year=renewal_year, quarter=quarter,
    )
    scope_hash = await _resolve_bu_scope_hash(session, current_user)
    cache_scope = _filter_cache_scope(scope_hash, filters)
    cached_data = await cache.get_cached(current_user.tenant_id, "costs", cache_scope)
    if cached_data:
        return DashboardCostsRead(**cached_data)
    result = await service.get_dashboard_costs(session, current_user, filters)
    await cache.set_cached(
        current_user.tenant_id, "costs", result.model_dump(mode="json"), cache_scope,
    )
    return result


@dashboard_router.get("/optimisation", response_model=DashboardOptimisationRead)
async def get_dashboard_optimisation(
    business_unit_id: UUID | None = Query(default=None),
    vendor_id: UUID | None = Query(default=None),
    office_location: str | None = Query(default=None),
    search: str | None = Query(default=None),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Optimisation opportunity summary — identified savings, savings by type,
    active scenarios, optimisation opportunity percentage."""
    filters = DashboardFilters(
        business_unit_id=business_unit_id, vendor_id=vendor_id,
        office_location=office_location, search=search,
    )
    scope_hash = await _resolve_bu_scope_hash(session, current_user)
    cache_scope = _filter_cache_scope(scope_hash, filters)
    cached_data = await cache.get_cached(current_user.tenant_id, "optimisation", cache_scope)
    if cached_data:
        return DashboardOptimisationRead(**cached_data)
    result = await service.get_dashboard_optimisation(session, current_user, filters)
    await cache.set_cached(
        current_user.tenant_id, "optimisation", result.model_dump(mode="json"), cache_scope,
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


# ─── Report Types ────────────────────────────────────────────────────────────


@report_router.get("/types", response_model=list[ReportTypeOption])
async def list_report_types(
    _: CurrentUser = Depends(get_current_user),
):
    """Return all available report types with display labels."""
    return service.get_report_types()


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
    # BUG-3 fix: pass current_user for BU scoping in report data
    await service.generate_report(
        session, export.export_id, current_user.tenant_id, current_user=current_user,
    )

    await session.commit()
    return export


@report_router.get("/export/{export_id}", response_model=ReportExportRead)
async def get_report_export_status(
    export_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Check status of a report export. Returns download_url when complete.

    NEW-10 fix: scopes retrieval to current tenant.
    """
    return await service.get_report_export(
        session, export_id, tenant_id=current_user.tenant_id,
    )


@report_router.get("/download/{export_id}/{filename}")
async def download_report(
    export_id: UUID,
    filename: str,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Download a generated report file.

    NEW-10 fix: scopes retrieval to current tenant.
    """
    from fastapi import HTTPException
    from app.shared.enums import ReportStatus

    export = await service.get_report_export(
        session, export_id, tenant_id=current_user.tenant_id,
    )
    if export.status != ReportStatus.COMPLETED:
        raise HTTPException(
            status_code=404,
            detail=f"Report not available (status: {export.status.value})",
        )
    if not export.file_path:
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
async def get_job_status(
    tenant_id_filter: str | None = None,
    limit: int = 50,
    session: AsyncSession = Depends(get_async_session),
):
    """Return background job status from the job_runs Postgres table.

    Pattern 6 (fixed): queries job_runs directly via the shared app session pool
    — no Redis key scanning, no 60-second expiry race, no new engine per request.
    Optional ?tenant_id_filter=<uuid> scopes results to one tenant.
    """
    from sqlalchemy import text

    try:
        if tenant_id_filter:
            result = await session.execute(
                text("""
                    SELECT run_id, job_key, task_name, tenant_id, status,
                           attempt, started_at, finished_at, error_msg, result_summary
                    FROM job_runs
                    WHERE tenant_id = CAST(:tid AS uuid)
                    ORDER BY started_at DESC
                    LIMIT :limit
                """).bindparams(tid=tenant_id_filter, limit=limit)
            )
        else:
            result = await session.execute(
                text("""
                    SELECT run_id, job_key, task_name, tenant_id, status,
                           attempt, started_at, finished_at, error_msg, result_summary
                    FROM job_runs
                    ORDER BY started_at DESC
                    LIMIT :limit
                """).bindparams(limit=limit)
            )
        rows = [dict(r._mapping) for r in result.all()]

        return {
            "status": "operational",
            "total_returned": len(rows),
            "jobs": [
                {
                    "run_id": str(r["run_id"]),
                    "job_key": r["job_key"],
                    "task_name": r["task_name"],
                    "tenant_id": str(r["tenant_id"]) if r["tenant_id"] else None,
                    "status": r["status"],
                    "attempt": r["attempt"],
                    "started_at": r["started_at"].isoformat() if r["started_at"] else None,
                    "finished_at": r["finished_at"].isoformat() if r["finished_at"] else None,
                    "error_msg": r["error_msg"],
                    "result_summary": r["result_summary"],
                }
                for r in rows
            ],
        }
    except Exception as e:
        return {"status": "unavailable", "error": str(e), "jobs": []}


@admin_router.get(
    "/job-health",
    response_model=JobHealthResponse,
    dependencies=[Depends(require_role("PLATFORM_ADMIN"))],
)
async def get_job_health(
    session: AsyncSession = Depends(get_async_session),
) -> JobHealthResponse:
    """Per-task summaries and recent 50 job runs for the system health dashboard."""
    return await service.get_job_health(session)
