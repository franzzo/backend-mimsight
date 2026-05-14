"""Portfolio Insights — router (Components 1, 2, 3, 4, 5, 7).

Session 2a endpoints:
  GET /portfolio-insights/concentration
  GET /portfolio-insights/risk-distribution
  GET /portfolio-insights/risk-distribution/detail
  GET /portfolio-insights/dependency-matrix

Session 2b endpoints (Component 3):
  GET    /portfolio-insights/embeddedness/subscription/{subscription_id}
  POST   /portfolio-insights/embeddedness/subscription
  PUT    /portfolio-insights/embeddedness/subscription/{embeddedness_id}
  GET    /portfolio-insights/embeddedness/vendor/{vendor_id}

Session 2c endpoints (Components 5, 7):
  GET  /portfolio-insights/clusters
  GET  /portfolio-insights/insights
  POST /portfolio-insights/insights/{insight_id}/acknowledge
  POST /portfolio-insights/insights/{insight_id}/dismiss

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
    ProductEmbeddednessRatingCreate,
    ProductEmbeddednessRatingRead,
    RiskDistributionDetailResponse,
    RiskDistributionResponse,
    RiskPanelResponse,
    ScoringPresetRead,
    SubscriptionEmbeddednessCreate,
    SubscriptionEmbeddednessOverrideCreate,
    SubscriptionEmbeddednessOverrideRead,
    SubscriptionEmbeddednessRead,
    SubscriptionEmbeddednessUpdate,
    TenantCriticalityWeightOverrideCreate,
    TenantCriticalityWeightOverrideRead,
    TenantCriticalityWeightOverrideUpdate,
    TenantEmbeddednessWeightOverrideCreate,
    TenantEmbeddednessWeightOverrideRead,
    TenantEmbeddednessWeightOverrideUpdate,
    TenantScoringConfigRead,
    TenantScoringConfigUpdate,
    VendorEmbeddednessRollup,
    VendorSwitchingBreakdownResponse,
)
from app.shared.schemas import MessageResponse

router = APIRouter(prefix="/portfolio-insights", tags=["portfolio-insights"])


@router.get("/concentration", response_model=ConcentrationResponse)
async def concentration(
    office_location: str | None = Query(default=None),
    business_unit_id: UUID | None = Query(default=None),
    vendor_id: UUID | None = Query(default=None),
    renewal_window_days: int | None = Query(default=None),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
) -> ConcentrationResponse:
    """All Strategic Lock-In vendors with Blue/Yellow/Grey spend segmentation, sorted by spend descending."""
    return await service.get_top_concentration(
        session, current_user,
        office_location=office_location,
        business_unit_id=business_unit_id,
        vendor_id=vendor_id,
        renewal_window_days=renewal_window_days,
    )


@router.get("/risk-distribution", response_model=RiskDistributionResponse)
async def risk_distribution(
    office_location: str | None = Query(default=None),
    business_unit_id: UUID | None = Query(default=None),
    vendor_id: UUID | None = Query(default=None),
    renewal_window_days: int | None = Query(default=None),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
) -> RiskDistributionResponse:
    """Vendor risk level distribution (HIGH / MODERATE / LOW band counts)."""
    return await service.get_risk_distribution(
        session, current_user,
        office_location=office_location,
        business_unit_id=business_unit_id,
        vendor_id=vendor_id,
        renewal_window_days=renewal_window_days,
    )


@router.get("/risk-distribution/detail", response_model=RiskDistributionDetailResponse)
async def risk_distribution_detail(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
) -> RiskDistributionDetailResponse:
    """Per-vendor 6-factor risk breakdown with current weights and thresholds."""
    return await service.get_risk_distribution_detail(session, current_user)


@router.get("/dependency-matrix", response_model=DependencyMatrixResponse)
async def dependency_matrix(
    office_location: str | None = Query(default=None),
    business_unit_id: UUID | None = Query(default=None),
    vendor_id: UUID | None = Query(default=None),
    renewal_window_days: int | None = Query(default=None),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
) -> DependencyMatrixResponse:
    """Dependency matrix bubbles (x=switching difficulty, y=business criticality)."""
    return await service.get_dependency_matrix(
        session, current_user,
        office_location=office_location,
        business_unit_id=business_unit_id,
        vendor_id=vendor_id,
        renewal_window_days=renewal_window_days,
    )


@router.get(
    "/vendors/{vendor_id}/switching-breakdown",
    response_model=VendorSwitchingBreakdownResponse,
)
async def vendor_switching_breakdown(
    vendor_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
) -> VendorSwitchingBreakdownResponse:
    """3-level switching difficulty breakdown: vendor → products → subscription contracts."""
    return await service.get_vendor_switching_breakdown(
        session, current_user.tenant_id, vendor_id,
    )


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


# ─── Subscription Embeddedness Overrides (PROCUREMENT_MANAGER) ───────────────

@router.get(
    "/embeddedness/subscription/{subscription_id}/overrides",
    response_model=list[SubscriptionEmbeddednessOverrideRead],
)
async def list_subscription_embeddedness_overrides(
    subscription_id: UUID,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
) -> list[SubscriptionEmbeddednessOverrideRead]:
    """List all active per-indicator embeddedness overrides for a subscription."""
    return await service.list_subscription_embeddedness_overrides(
        session, subscription_id, current_user
    )


@router.put(
    "/embeddedness/subscription/{subscription_id}/overrides",
    response_model=SubscriptionEmbeddednessOverrideRead,
    status_code=200,
)
async def set_subscription_embeddedness_override(
    subscription_id: UUID,
    body: SubscriptionEmbeddednessOverrideCreate,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
) -> SubscriptionEmbeddednessOverrideRead:
    """Upsert one per-indicator embeddedness override for a subscription (PROCUREMENT_MANAGER+)."""
    result = await service.set_subscription_embeddedness_override(
        session, subscription_id, body, current_user
    )
    await session.commit()
    return result


@router.delete(
    "/embeddedness/subscription/{subscription_id}/overrides/{override_id}",
    status_code=204,
)
async def delete_subscription_embeddedness_override(
    subscription_id: UUID,
    override_id: UUID,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
) -> None:
    """Soft-delete a subscription embeddedness override, reverting to product baseline."""
    await service.delete_subscription_embeddedness_override(
        session, override_id, current_user
    )
    await session.commit()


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
    office_location: str | None = Query(default=None),
    business_unit_id: UUID | None = Query(default=None),
    vendor_id: UUID | None = Query(default=None),
    renewal_window_days: int | None = Query(default=None),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
) -> list[PortfolioOverviewItem]:
    """Full vendor portfolio table: spend, share, contract count and category metadata."""
    return await service.get_portfolio_overview(
        session, current_user,
        office_location=office_location,
        business_unit_id=business_unit_id,
        vendor_id=vendor_id,
        renewal_window_days=renewal_window_days,
    )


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


@router.post(
    "/insights/{insight_id}/reopen",
    response_model=ActionableInsightRead,
)
async def reopen_insight(
    insight_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
) -> ActionableInsightRead:
    """Reopen a dismissed or acknowledged insight, returning it to the active list."""
    result = await service.reopen_insight(session, insight_id, current_user)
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


# ─── Embeddedness Weight Overrides ────────────────────────────────────────────

@router.get(
    "/embeddedness-weights",
    response_model=list[TenantEmbeddednessWeightOverrideRead],
)
async def list_embeddedness_weight_overrides(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
) -> list[TenantEmbeddednessWeightOverrideRead]:
    return await service.list_embeddedness_weight_overrides(session, current_user)


@router.put(
    "/embeddedness-weights",
    response_model=TenantEmbeddednessWeightOverrideRead,
    status_code=200,
)
async def set_embeddedness_weight_override(
    body: TenantEmbeddednessWeightOverrideCreate,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
) -> TenantEmbeddednessWeightOverrideRead:
    result = await service.set_embeddedness_weight_override(session, body, current_user)
    await session.commit()
    return result


@router.patch(
    "/embeddedness-weights/{override_id}",
    response_model=TenantEmbeddednessWeightOverrideRead,
)
async def update_embeddedness_weight_override(
    override_id: UUID,
    body: TenantEmbeddednessWeightOverrideUpdate,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
) -> TenantEmbeddednessWeightOverrideRead:
    result = await service.update_embeddedness_weight_override(
        session, override_id, body, current_user
    )
    await session.commit()
    return result


@router.delete("/embeddedness-weights/{override_id}", status_code=204)
async def delete_embeddedness_weight_override(
    override_id: UUID,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
) -> None:
    await service.delete_embeddedness_weight_override(session, override_id, current_user)
    await session.commit()


# ─── Product Embeddedness Ratings ────────────────────────────────────────────

@router.get(
    "/embeddedness/products/{product_id}/ratings",
    response_model=list[ProductEmbeddednessRatingRead],
)
async def list_product_embeddedness_ratings(
    product_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
) -> list[ProductEmbeddednessRatingRead]:
    """List all active embeddedness ratings for a product (platform-scope)."""
    return await service.list_product_embeddedness_ratings(session, product_id, current_user)


@router.put(
    "/embeddedness/products/{product_id}/ratings",
    response_model=ProductEmbeddednessRatingRead,
    status_code=200,
)
async def set_product_embeddedness_rating(
    product_id: UUID,
    body: ProductEmbeddednessRatingCreate,
    current_user: CurrentUser = Depends(require_role("PLATFORM_ADMIN")),
    session: AsyncSession = Depends(get_async_session),
) -> ProductEmbeddednessRatingRead:
    """Upsert a product embeddedness rating for one indicator (PLATFORM_ADMIN)."""
    result = await service.set_product_embeddedness_rating(session, body, current_user)
    await session.commit()
    return result


@router.delete(
    "/embeddedness/products/{product_id}/ratings/{rating_id}",
    status_code=204,
)
async def delete_product_embeddedness_rating(
    product_id: UUID,
    rating_id: UUID,
    current_user: CurrentUser = Depends(require_role("PLATFORM_ADMIN")),
    session: AsyncSession = Depends(get_async_session),
) -> None:
    """Soft-delete a product embeddedness rating (PLATFORM_ADMIN)."""
    await service.delete_product_embeddedness_rating(session, rating_id, current_user)
    await session.commit()


# ─── Criticality Weight Overrides ─────────────────────────────────────────────

@router.get(
    "/criticality-weights",
    response_model=list[TenantCriticalityWeightOverrideRead],
)
async def list_criticality_weight_overrides(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
) -> list[TenantCriticalityWeightOverrideRead]:
    return await service.list_criticality_weight_overrides(session, current_user)


@router.put(
    "/criticality-weights",
    response_model=TenantCriticalityWeightOverrideRead,
    status_code=200,
)
async def set_criticality_weight_override(
    body: TenantCriticalityWeightOverrideCreate,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
) -> TenantCriticalityWeightOverrideRead:
    result = await service.set_criticality_weight_override(session, body, current_user)
    await session.commit()
    return result


@router.patch(
    "/criticality-weights/{override_id}",
    response_model=TenantCriticalityWeightOverrideRead,
)
async def update_criticality_weight_override(
    override_id: UUID,
    body: TenantCriticalityWeightOverrideUpdate,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
) -> TenantCriticalityWeightOverrideRead:
    result = await service.update_criticality_weight_override(
        session, override_id, body, current_user
    )
    await session.commit()
    return result


@router.delete("/criticality-weights/{override_id}", status_code=204)
async def delete_criticality_weight_override(
    override_id: UUID,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
) -> None:
    await service.delete_criticality_weight_override(session, override_id, current_user)
    await session.commit()
