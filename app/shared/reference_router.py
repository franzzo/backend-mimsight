"""Read-only endpoints for system-managed reference data (commodities, geographies, currencies)."""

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


class CurrencyRead(ApiResponseModel):
    currency_code: str
    currency_name: str


# ─── Static currency data (ISO 4217) ─────────────────────────────────────────

_CURRENCIES: list[dict[str, str]] = [
    {"currency_code": "AED", "currency_name": "UAE Dirham"},
    {"currency_code": "AUD", "currency_name": "Australian Dollar"},
    {"currency_code": "BRL", "currency_name": "Brazilian Real"},
    {"currency_code": "CAD", "currency_name": "Canadian Dollar"},
    {"currency_code": "CHF", "currency_name": "Swiss Franc"},
    {"currency_code": "CLP", "currency_name": "Chilean Peso"},
    {"currency_code": "CNY", "currency_name": "Chinese Yuan"},
    {"currency_code": "COP", "currency_name": "Colombian Peso"},
    {"currency_code": "CZK", "currency_name": "Czech Koruna"},
    {"currency_code": "DKK", "currency_name": "Danish Krone"},
    {"currency_code": "EUR", "currency_name": "Euro"},
    {"currency_code": "GBP", "currency_name": "British Pound"},
    {"currency_code": "HKD", "currency_name": "Hong Kong Dollar"},
    {"currency_code": "HUF", "currency_name": "Hungarian Forint"},
    {"currency_code": "IDR", "currency_name": "Indonesian Rupiah"},
    {"currency_code": "ILS", "currency_name": "Israeli Shekel"},
    {"currency_code": "INR", "currency_name": "Indian Rupee"},
    {"currency_code": "JPY", "currency_name": "Japanese Yen"},
    {"currency_code": "KRW", "currency_name": "South Korean Won"},
    {"currency_code": "MXN", "currency_name": "Mexican Peso"},
    {"currency_code": "MYR", "currency_name": "Malaysian Ringgit"},
    {"currency_code": "NOK", "currency_name": "Norwegian Krone"},
    {"currency_code": "NZD", "currency_name": "New Zealand Dollar"},
    {"currency_code": "PEN", "currency_name": "Peruvian Sol"},
    {"currency_code": "PHP", "currency_name": "Philippine Peso"},
    {"currency_code": "PLN", "currency_name": "Polish Zloty"},
    {"currency_code": "RUB", "currency_name": "Russian Ruble"},
    {"currency_code": "SAR", "currency_name": "Saudi Riyal"},
    {"currency_code": "SEK", "currency_name": "Swedish Krona"},
    {"currency_code": "SGD", "currency_name": "Singapore Dollar"},
    {"currency_code": "THB", "currency_name": "Thai Baht"},
    {"currency_code": "TRY", "currency_name": "Turkish Lira"},
    {"currency_code": "TWD", "currency_name": "Taiwan Dollar"},
    {"currency_code": "USD", "currency_name": "US Dollar"},
    {"currency_code": "ZAR", "currency_name": "South African Rand"},
]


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


@router.get("/currencies", response_model=list[CurrencyRead])
async def list_currencies(
    current_user: CurrentUser = Depends(get_current_user),
):
    """List supported ISO 4217 currencies, ordered alphabetically by code."""
    return [CurrencyRead(**c) for c in _CURRENCIES]
