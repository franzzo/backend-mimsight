"""Routers for Overlap Analysis."""

from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_current_tenant_session
from app.core.permissions import require_role
from app.core.security import CurrentUser, get_current_user
from app.domains.overlaps import service
from app.domains.overlaps import repository as repo
from app.domains.overlaps import coverage_impact_service
from app.domains.overlaps.schemas import (
    AlternativeProductsRead,
    CancellationImpactRead,
    OverlapCapabilityComparisonRead,
    OverlapClusterRead,
    OverlapComputeResult,
    OverlapCoverageDetailRead,
    OverlapDetailRead,
    OverlapDiffRead,
    OverlapExcludeRequest,
    OverlapExpandedContextRead,
    OverlapRead,
    OverlapSummaryRead,
    OverlapTopAlertRead,
    OverlapTrendRead,
)
from app.shared.enums import OverlapDimension
from app.shared.schemas import PaginatedResponse

overlap_router = APIRouter(prefix="/overlaps", tags=["overlaps"])


# ─── Compute and List Operations ──────────────────────────────────────────


@overlap_router.post("/compute", response_model=OverlapComputeResult)
async def compute_overlaps(
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Trigger full overlap recomputation for the current tenant.

    Phase 4b: Now keeps historical records for trending analysis.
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
    subscription_id: UUID | None = Query(None),
    contract_id: UUID | None = Query(None),
    geographic_market_code: str | None = Query(None, description="Filter to overlaps where both products cover this geographic market code e.g. UK, SINGAPORE"),
    include_excluded: bool = False,
    sort_by: str | None = None,
    sort_dir: str = Query("desc", pattern="^(asc|desc)$"),
):
    """List overlap analyses for the current tenant."""
    items, total = await service.list_overlaps_read(
        session,
        limit=limit,
        offset=offset,
        severity=severity,
        min_score=min_score,
        vendor_id=vendor_id,
        subscription_id=subscription_id,
        contract_id=contract_id,
        geographic_market_code=geographic_market_code,
        include_excluded=include_excluded,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )
    return PaginatedResponse(items=items, total=total, limit=limit, offset=offset)


@overlap_router.get("/summary", response_model=OverlapSummaryRead)
async def get_overlap_summary(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
    geographic_market_code: str | None = Query(None, description="Scope summary to pairs where both products cover this geographic market code e.g. UK, SINGAPORE"),
):
    """Get aggregate overlap statistics for the tenant dashboard."""
    return await service.get_summary(session, current_user, geographic_market_code=geographic_market_code)


# ─── Phase 4b: Clusters (must come before /{overlap_id}) ──────────────────


@overlap_router.get("/clusters", response_model=list[OverlapClusterRead])
async def list_overlap_clusters(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """List all overlap clusters (Phase 4b).

    Returns clusters of 3+ subscriptions sharing commodity coverage,
    with redundancy metrics and cost optimization analysis.
    """
    clusters = await repo.get_overlap_clusters(
        session, current_user.tenant_id, skip, limit
    )
    return [await service._cluster_to_read(session, c) for c in clusters]


@overlap_router.post("/clusters/compute", response_model=dict)
async def compute_clusters(
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Trigger overlap cluster recomputation (Phase 4b).

    Analyzes all active subscriptions to identify clusters of 3+
    subscriptions with shared commodity coverage.
    """
    clusters = await service.compute_overlap_clusters(
        session, current_user.tenant_id
    )
    await session.commit()
    return {
        "clusters_computed": len(clusters),
        "message": f"Computed {len(clusters)} overlap clusters",
    }


@overlap_router.get("/clusters/{cluster_id}", response_model=OverlapClusterRead)
async def get_overlap_cluster(
    cluster_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Get specific cluster with unique coverage breakdown (Phase 4b)."""
    cluster = await repo.get_overlap_cluster(
        session, cluster_id, current_user.tenant_id
    )
    if not cluster:
        from app.core.exceptions import EntityNotFound
        raise EntityNotFound("OverlapCluster", cluster_id)
    return await service._cluster_to_read(session, cluster)


# ─── Phase 4b: Trending (must come before /{overlap_id}) ──────────────────


@overlap_router.get("/trend", response_model=OverlapTrendRead)
async def get_trend(
    product_a_id: UUID = Query(..., description="Product A ID"),
    product_b_id: UUID = Query(..., description="Product B ID"),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Get historical overlap trend for a product pair (Phase 4b).

    Returns all historical overlap computations showing how
    overlap scores have changed over time.
    """
    trend = await service.get_overlap_trend(
        session, product_a_id, product_b_id, current_user.tenant_id
    )
    return trend


# ─── Phase 4c: Coverage Impact & Alternative Products ─────────────────────


@overlap_router.get("/subscriptions/{subscription_id}/cancellation-impact", response_model=CancellationImpactRead)
async def get_cancellation_impact(
    subscription_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Analyze impact of cancelling a subscription (Phase 4c).

    Returns dimensional coverage loss analysis showing:
    - Coverage items that would be LOST (no alternative)
    - Coverage items that would be DEGRADED (lower depth alternative)
    - Coverage items that would be MAINTAINED (full alternative)
    - Mission-critical dependencies affected
    - Overall coverage loss percentage
    """
    return await coverage_impact_service.compute_cancellation_impact(
        session, subscription_id, current_user.tenant_id
    )


@overlap_router.get("/products/alternatives", response_model=AlternativeProductsRead)
async def get_alternative_products(
    subscription_id: UUID = Query(..., description="Subscription to replace"),
    min_coverage: Decimal = Query(Decimal("85"), ge=Decimal("0"), le=Decimal("100")),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Get ranked alternative products that could replace a subscription (Phase 4c).

    Returns products ranked by coverage match percentage, filtered by
    minimum coverage threshold, with capability comparison and cost estimates.
    """
    return await coverage_impact_service.find_alternative_products(
        session, subscription_id, current_user.tenant_id, min_coverage
    )


# ─── Expanded Row Context (must come before /{overlap_id}) ────────────────


@overlap_router.get("/top-alert", response_model=OverlapTopAlertRead | None)
async def get_top_alert(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Return the single highest-priority overlap for the alert banner.

    Priority is composite_overlap_score × urgency_multiplier where urgency
    increases as the notice deadline approaches. Returns null when no
    CRITICAL or HIGH overlaps exist.
    """
    return await service.get_top_alert(session, current_user)


# ─── Overlap CRUD (parametrized routes come last) ─────────────────────────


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


# ─── Phase 4b: Detail and Diff Endpoints ───────────────────────────────────


@overlap_router.get("/{overlap_id}/details", response_model=list[OverlapCoverageDetailRead])
async def get_overlap_details(
    overlap_id: UUID,
    dimension: OverlapDimension | None = Query(None, description="Filter by dimension"),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Get granular overlap details by dimension (Phase 4b).

    Returns detailed coverage items that are shared between products,
    including depth comparison for datatypes.
    """
    details = await repo.get_overlap_coverage_details(session, overlap_id, dimension)
    return details


@overlap_router.get("/{overlap_id}/expanded-context", response_model=OverlapExpandedContextRead)
async def get_overlap_expanded_context(
    overlap_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Return all data needed for the expanded row — single round-trip.

    Aggregates contract details (end date, notice period), delivery format
    overlap, usage comparison (seats, utilisation, last access), and the
    preferred-vendor recommendation into one response.
    """
    return await service.get_overlap_expanded_context(session, overlap_id)


@overlap_router.get("/{overlap_id}/capabilities", response_model=OverlapCapabilityComparisonRead)
async def get_overlap_capabilities(
    overlap_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Return capability comparison for the Venn diagram in the expanded row.

    Returns three sets: product_a_only, shared, product_b_only capability codes.
    All sets are empty when no ProductCapability rows exist for either product.
    """
    return await service.get_overlap_capabilities(session, overlap_id)


@overlap_router.get("/{overlap_id}/diff", response_model=OverlapDiffRead)
async def get_diff(
    overlap_id: UUID,
    previous_overlap_id: UUID = Query(..., description="Previous overlap ID to compare against"),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Get differential analysis between two overlap computations (Phase 4b).

    Compares coverage details to identify items added or removed
    between two overlap analyses.
    """
    diff = await service.get_overlap_diff(
        session, overlap_id, previous_overlap_id, current_user.tenant_id
    )
    return diff
