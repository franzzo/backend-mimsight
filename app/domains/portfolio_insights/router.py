"""Portfolio Insights — router (Components 1, 2, 3, 4, 5, 7).

Session 2a endpoints:
  GET /portfolio-insights/concentration
  GET /portfolio-insights/risk-distribution
  GET /portfolio-insights/risk-distribution/detail
  GET /portfolio-insights/dependency-matrix

Session 2b endpoints (Component 3):
  GET    /portfolio-insights/embeddedness/profiles
  POST   /portfolio-insights/embeddedness/profiles
  PUT    /portfolio-insights/embeddedness/profiles/{profile_id}
  DELETE /portfolio-insights/embeddedness/profiles/{profile_id}
  GET    /portfolio-insights/embeddedness/subscription/{subscription_id}
  POST   /portfolio-insights/embeddedness/subscription
  PUT    /portfolio-insights/embeddedness/subscription/{embeddedness_id}
  GET    /portfolio-insights/embeddedness/vendor/{vendor_id}

Session 2c endpoints (Components 5, 7):
  GET  /portfolio-insights/clusters
  GET  /portfolio-insights/insights
  POST /portfolio-insights/insights/{insight_id}/acknowledge
  POST /portfolio-insights/insights/{insight_id}/dismiss

Platform profile endpoints use get_async_session (no RLS — shared catalog).
Tenant subscription endpoints use get_current_tenant_session (RLS active).
"""

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_async_session
from app.core.dependencies import get_current_tenant_session
from app.core.permissions import require_role
from app.core.security import CurrentUser, get_current_user
from app.domains.portfolio_insights import service
from app.domains.portfolio_insights.schemas import (
    ActionableInsightRead,
    ClusterAnalysisResponse,
    ConcentrationResponse,
    DependencyMatrixResponse,
    InsightDismissRequest,
    PortfolioEmbednessSummaryResponse,
    PortfolioOverviewItem,
    ProductEmbeddednessProfileCreate,
    ProductEmbeddednessProfileRead,
    ProductEmbeddednessProfileUpdate,
    RiskDistributionDetailResponse,
    RiskDistributionResponse,
    RiskPanelResponse,
    ScoringPresetRead,
    SubscriptionEmbeddednessCreate,
    SubscriptionEmbeddednessRead,
    SubscriptionEmbeddednessUpdate,
    TenantScoringConfigRead,
    TenantScoringConfigUpdate,
    VendorEmbeddednessRollup,
)
from app.shared.schemas import MessageResponse

router = APIRouter(prefix="/portfolio-insights", tags=["portfolio-insights"])


@router.get("/concentration", response_model=ConcentrationResponse)
async def concentration(
    limit: int = Query(10, ge=1, le=50),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
) -> ConcentrationResponse:
    """Top-N vendor concentration with Blue/Yellow/Grey spend segmentation."""
    return await service.get_top_concentration(session, current_user, limit=limit)


@router.get("/risk-distribution", response_model=RiskDistributionResponse)
async def risk_distribution(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
) -> RiskDistributionResponse:
    """Vendor risk level distribution (HIGH / MODERATE / LOW band counts)."""
    return await service.get_risk_distribution(session, current_user)


@router.get("/risk-distribution/detail", response_model=RiskDistributionDetailResponse)
async def risk_distribution_detail(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
) -> RiskDistributionDetailResponse:
    """Per-vendor 6-factor risk breakdown with current weights and thresholds."""
    return await service.get_risk_distribution_detail(session, current_user)


@router.get("/dependency-matrix", response_model=DependencyMatrixResponse)
async def dependency_matrix(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
) -> DependencyMatrixResponse:
    """Dependency matrix bubbles (x=switching difficulty, y=business criticality)."""
    return await service.get_dependency_matrix(session, current_user)


# ─── Component 3: Platform profile CRUD (PLATFORM_ADMIN only) ────────────────

@router.get("/embeddedness/profiles", response_model=list[ProductEmbeddednessProfileRead])
async def list_product_profiles(
    product_id: UUID | None = Query(default=None),
    current_user: CurrentUser = Depends(require_role("PLATFORM_ADMIN")),
    session: AsyncSession = Depends(get_async_session),
) -> list[ProductEmbeddednessProfileRead]:
    """List platform embeddedness profiles, optionally filtered by product_id."""
    return await service.list_product_profiles(session, product_id=product_id)


@router.post("/embeddedness/profiles", response_model=ProductEmbeddednessProfileRead, status_code=201)
async def create_product_profile(
    body: ProductEmbeddednessProfileCreate,
    current_user: CurrentUser = Depends(require_role("PLATFORM_ADMIN")),
    session: AsyncSession = Depends(get_async_session),
) -> ProductEmbeddednessProfileRead:
    """Create or update a platform embeddedness profile (upsert on product_id+usage_context)."""
    result = await service.upsert_product_profile(session, body, current_user)
    await session.commit()
    return result


@router.put("/embeddedness/profiles/{profile_id}", response_model=ProductEmbeddednessProfileRead)
async def update_product_profile(
    profile_id: UUID,
    body: ProductEmbeddednessProfileUpdate,
    current_user: CurrentUser = Depends(require_role("PLATFORM_ADMIN")),
    session: AsyncSession = Depends(get_async_session),
) -> ProductEmbeddednessProfileRead:
    """Update dimension fields on an existing platform profile by profile_id."""
    # Build a create-style payload for upsert, resolving the profile_id → product+context
    from app.domains.portfolio_insights import repository as _repo
    existing = await _repo.get_product_profile_by_id(session, profile_id)
    if existing is None:
        from app.core.exceptions import EntityNotFound
        raise EntityNotFound("ProductEmbeddednessProfile", profile_id)

    merged = ProductEmbeddednessProfileCreate(
        product_id=existing.product_id,
        usage_context=existing.usage_context,
        api_integrated=body.api_integrated if body.api_integrated is not None else existing.api_integrated,
        used_in_model=body.used_in_model if body.used_in_model is not None else existing.used_in_model,
        benchmark_dependency=body.benchmark_dependency if body.benchmark_dependency is not None else existing.benchmark_dependency,
        reporting_dependency=body.reporting_dependency if body.reporting_dependency is not None else existing.reporting_dependency,
        last_reviewed_at=body.last_reviewed_at if body.last_reviewed_at is not None else existing.last_reviewed_at,
        notes=body.notes if "notes" in body.model_fields_set else existing.notes,
    )
    result = await service.upsert_product_profile(session, merged, current_user)
    await session.commit()
    return result


@router.delete("/embeddedness/profiles/{profile_id}", response_model=MessageResponse)
async def delete_product_profile(
    profile_id: UUID,
    current_user: CurrentUser = Depends(require_role("PLATFORM_ADMIN")),
    session: AsyncSession = Depends(get_async_session),
) -> MessageResponse:
    """Soft-delete a platform embeddedness profile."""
    await service.delete_product_profile(session, profile_id, current_user)
    await session.commit()
    return MessageResponse(detail=f"Profile {profile_id} deleted")


# ─── Component 3: Tenant subscription embeddedness CRUD ──────────────────────

@router.get(
    "/embeddedness/subscription/{subscription_id}",
    response_model=SubscriptionEmbeddednessRead,
)
async def get_subscription_embeddedness(
    subscription_id: UUID,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
) -> SubscriptionEmbeddednessRead | None:
    """Get the embeddedness rating for a subscription (or 404 if not rated)."""
    from fastapi import HTTPException, status
    result = await service.get_subscription_embeddedness(session, subscription_id, current_user)
    if result is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Embeddedness rating not found")
    return result


@router.post(
    "/embeddedness/subscription",
    response_model=SubscriptionEmbeddednessRead,
    status_code=201,
)
async def create_subscription_embeddedness(
    body: SubscriptionEmbeddednessCreate,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
) -> SubscriptionEmbeddednessRead:
    """Create an embeddedness rating for a subscription with resolution logic."""
    result = await service.create_subscription_embeddedness(session, body, current_user)
    await session.commit()
    return result


@router.put(
    "/embeddedness/subscription/{embeddedness_id}",
    response_model=SubscriptionEmbeddednessRead,
)
async def update_subscription_embeddedness(
    embeddedness_id: UUID,
    body: SubscriptionEmbeddednessUpdate,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
) -> SubscriptionEmbeddednessRead:
    """Update an embeddedness rating, re-resolving dimensions and recomputing score."""
    result = await service.update_subscription_embeddedness(session, embeddedness_id, body, current_user)
    await session.commit()
    return result


@router.get(
    "/embeddedness/vendor/{vendor_id}",
    response_model=VendorEmbeddednessRollup,
)
async def vendor_embeddedness_rollup(
    vendor_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
) -> VendorEmbeddednessRollup:
    """Vendor-level embeddedness rollup (weighted average across subscriptions)."""
    return await service.get_vendor_embeddedness_rollup(session, vendor_id, current_user)


# ─── Component 5: Cluster Analysis ───────────────────────────────────────────

@router.get("/clusters", response_model=ClusterAnalysisResponse)
async def cluster_analysis(
    grouping: str = Query("segment", pattern="^(segment|market_sector)$"),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
) -> ClusterAnalysisResponse:
    """Vendor clusters grouped by segment or market_sector with overlap and spend."""
    return await service.get_cluster_analysis(session, current_user, grouping=grouping)


# ─── Component 6: Portfolio Overview ─────────────────────────────────────────

@router.get("/portfolio-overview", response_model=list[PortfolioOverviewItem])
async def portfolio_overview(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
) -> list[PortfolioOverviewItem]:
    """Full vendor portfolio table: spend, share, contract count and category metadata."""
    return await service.get_portfolio_overview(session, current_user)


# ─── B2: Portfolio Embeddedness Summary ──────────────────────────────────────

@router.get(
    "/embeddedness/portfolio-summary",
    response_model=PortfolioEmbednessSummaryResponse,
)
async def portfolio_embeddedness_summary(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
) -> PortfolioEmbednessSummaryResponse:
    """Portfolio-level embeddedness breakdown by dimension (API, Trading Model, Benchmark, Reporting)."""
    return await service.get_portfolio_embeddedness_summary(session, current_user)


# ─── B3+B6: Procurement Risk Panel ───────────────────────────────────────────

@router.get("/risk-panel", response_model=RiskPanelResponse)
async def risk_panel(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
) -> RiskPanelResponse:
    """Procurement Risk Panel: count stats + auto-generated key narrative."""
    return await service.get_risk_panel(session, current_user)


# ─── Component 7: Actionable Insights ────────────────────────────────────────

@router.get("/insights", response_model=list[ActionableInsightRead])
async def list_insights(
    insight_type: str | None = Query(default=None),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
) -> list[ActionableInsightRead]:
    """Active (non-dismissed) insights for the current tenant."""
    return await service.list_active_insights(session, current_user, insight_type=insight_type)


@router.post(
    "/insights/{insight_id}/acknowledge",
    response_model=ActionableInsightRead,
)
async def acknowledge_insight(
    insight_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
) -> ActionableInsightRead:
    """Mark an insight as acknowledged."""
    result = await service.acknowledge_insight(session, insight_id, current_user)
    await session.commit()
    return result


@router.post(
    "/insights/{insight_id}/dismiss",
    response_model=ActionableInsightRead,
)
async def dismiss_insight(
    insight_id: UUID,
    body: InsightDismissRequest,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
) -> ActionableInsightRead:
    """Dismiss an insight (excluded from future list responses)."""
    result = await service.dismiss_insight(session, insight_id, body, current_user)
    await session.commit()
    return result


# ─── Tenant Scoring Configuration (PROCUREMENT_MANAGER) ──────────────────────
# Order: /scoring-config/presets before /scoring-config so FastAPI routes correctly.

@router.get("/scoring-config/presets", response_model=list[ScoringPresetRead])
async def list_scoring_presets(
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
) -> list[ScoringPresetRead]:
    """List all active industry-vertical scoring presets available for selection."""
    return await service.list_scoring_presets(session)


@router.get("/scoring-config", response_model=TenantScoringConfigRead)
async def get_scoring_config(
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
) -> TenantScoringConfigRead:
    """Return the tenant's current scoring weights and thresholds."""
    return await service.get_tenant_scoring_config(session, current_user)


@router.put("/scoring-config", response_model=TenantScoringConfigRead)
async def update_scoring_config(
    body: TenantScoringConfigUpdate,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
) -> TenantScoringConfigRead:
    """Update scoring weights/thresholds.

    Supply preset_code to switch to a preset baseline, then add individual
    weight overrides as needed.  All changes are audit-trailed in
    tenant_scoring_config_history.  A full vendor risk recompute is
    enqueued automatically after the update commits.
    """
    result = await service.update_tenant_scoring_config(session, body, current_user)
    await session.commit()
    return result
