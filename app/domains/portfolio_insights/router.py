"""Portfolio Insights — router (Components 1, 2, 4).

Session 2a endpoints:
  GET /portfolio-insights/concentration
  GET /portfolio-insights/risk-distribution
  GET /portfolio-insights/risk-distribution/detail
  GET /portfolio-insights/dependency-matrix

All endpoints require a tenant-scoped session (RLS active) and an authenticated user.
"""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_current_tenant_session
from app.core.security import CurrentUser, get_current_user
from app.domains.portfolio_insights import service
from app.domains.portfolio_insights.schemas import (
    ConcentrationResponse,
    DependencyMatrixResponse,
    RiskDistributionDetailResponse,
    RiskDistributionResponse,
)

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
