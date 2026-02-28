"""Read-only endpoints for system-managed reference data (commodities, geographies)."""

from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_async_session
from app.core.security import CurrentUser, get_current_user
from app.shared.reference_data import Commodity, CommodityCategory, Geography, GeographyRegion
from app.shared.schemas import ApiResponseModel

router = APIRouter(prefix="/reference", tags=["reference-data"])


# ─── Schemas ──────────────────────────────────────────────────────────────────


class CommodityCategoryRead(ApiResponseModel):
    category_code: str
    category_name: str


class CommodityRead(ApiResponseModel):
    commodity_id: UUID
    commodity_name: str
    commodity_code: str
    category_name: str


class GeographyRead(ApiResponseModel):
    geography_id: UUID
    geography_name: str
    geography_code: str
    region_name: str


# ─── Endpoints ────────────────────────────────────────────────────────────────


@router.get("/commodity-categories", response_model=list[CommodityCategoryRead])
async def list_commodity_categories(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    """List all commodity categories (code + display name), ordered alphabetically."""
    result = await session.execute(
        select(CommodityCategory).order_by(CommodityCategory.category_name)
    )
    rows = result.scalars().all()
    return [
        CommodityCategoryRead(
            category_code=c.category_code,
            category_name=c.category_name,
        )
        for c in rows
    ]


@router.get("/commodities", response_model=list[CommodityRead])
async def list_commodities(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    """List all commodities with their category names."""
    result = await session.execute(
        select(Commodity)
        .join(CommodityCategory, Commodity.category_id == CommodityCategory.category_id)
        .order_by(CommodityCategory.category_name, Commodity.commodity_name)
    )
    rows = result.scalars().all()
    return [
        CommodityRead(
            commodity_id=c.commodity_id,
            commodity_name=c.commodity_name,
            commodity_code=c.commodity_code,
            category_name=c.category.category_name,
        )
        for c in rows
    ]


@router.get("/geographies", response_model=list[GeographyRead])
async def list_geographies(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    """List all geographies with their region names."""
    result = await session.execute(
        select(Geography)
        .join(GeographyRegion, Geography.region_id == GeographyRegion.region_id)
        .order_by(GeographyRegion.region_name, Geography.geography_name)
    )
    rows = result.scalars().all()
    return [
        GeographyRead(
            geography_id=g.geography_id,
            geography_name=g.geography_name,
            geography_code=g.geography_code,
            region_name=g.region.region_name,
        )
        for g in rows
    ]
