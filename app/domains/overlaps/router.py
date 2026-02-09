"""Routers for Overlap Analysis."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_current_tenant_session
from app.core.permissions import require_role
from app.core.security import CurrentUser, get_current_user
from app.domains.overlaps import service
from app.domains.overlaps.schemas import (
    OverlapComputeResult,
    OverlapDetailRead,
    OverlapExcludeRequest,
    OverlapRead,
    OverlapSummaryRead,
)
from app.shared.schemas import PaginatedResponse

overlap_router = APIRouter(prefix="/overlaps", tags=["overlaps"])


@overlap_router.post("/compute", response_model=OverlapComputeResult)
async def compute_overlaps(
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Trigger full overlap recomputation for the current tenant.

    Deletes all non-excluded overlaps and recomputes from active subscriptions.
    """
    result = await service.compute_overlaps(session, current_user)
    await session.commit()
    return result


@overlap_router.get("", response_model=PaginatedResponse[OverlapRead])
async def list_overlaps(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    severity: str | None = None,
    min_score: float | None = Query(None, ge=0, le=100),
    vendor_id: UUID | None = None,
    include_excluded: bool = False,
    sort_by: str | None = None,
    sort_dir: str = Query("desc", pattern="^(asc|desc)$"),
):
    """List overlap analyses for the current tenant."""
    items, total = await service.list_overlaps(
        session,
        limit=limit,
        offset=offset,
        severity=severity,
        min_score=min_score,
        vendor_id=vendor_id,
        include_excluded=include_excluded,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )
    return PaginatedResponse(items=items, total=total, limit=limit, offset=offset)


@overlap_router.get("/summary", response_model=OverlapSummaryRead)
async def get_overlap_summary(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Get aggregate overlap statistics for the tenant dashboard."""
    return await service.get_summary(session)


@overlap_router.get("/{overlap_id}", response_model=OverlapDetailRead)
async def get_overlap(
    overlap_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Get a single overlap analysis by ID with coverage breakdown."""
    return await service.get_overlap_detail(session, overlap_id)


@overlap_router.patch("/{overlap_id}/exclude", response_model=OverlapRead)
async def exclude_overlap(
    overlap_id: UUID,
    body: OverlapExcludeRequest,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Mark an overlap pair as intentionally excluded. R-OVL-04."""
    overlap = await service.exclude_overlap(session, overlap_id, body, current_user)
    await session.commit()
    return overlap
