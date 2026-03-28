"""CRUD endpoints for system-managed reference data (commodities, geographies, data types).

Read endpoints are open to all authenticated users.
Create/Update endpoints require PLATFORM_ADMIN role.
"""

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_async_session
from app.core.exceptions import BusinessRuleViolation, EntityNotFound
from app.core.security import CurrentUser, get_current_user
from app.shared.reference_data import (
    Commodity,
    CommodityCategory,
    DataType,
    Geography,
    GeographyRegion,
)
from app.shared.schemas import ApiResponseModel

router = APIRouter(prefix="/reference", tags=["reference-data"])


# ─── Permission helper ───────────────────────────────────────────────────────


def _require_platform_admin(current_user: CurrentUser, action: str) -> None:
    if current_user.role_name != "PLATFORM_ADMIN":
        raise BusinessRuleViolation(
            "PERMISSION_DENIED",
            f"{action} requires PLATFORM_ADMIN role",
        )


# ─── Read schemas ────────────────────────────────────────────────────────────


class CommodityCategoryRead(ApiResponseModel):
    category_id: UUID
    category_code: str
    category_name: str


class CommodityRead(ApiResponseModel):
    commodity_id: UUID
    commodity_name: str
    commodity_code: str
    category_name: str


class GeographyRegionRead(ApiResponseModel):
    region_id: UUID
    region_code: str
    region_name: str


class GeographyRead(ApiResponseModel):
    geography_id: UUID
    geography_name: str
    geography_code: str
    region_name: str


class DataTypeRead(ApiResponseModel):
    data_type_id: UUID
    type_code: str
    type_name: str
    type_description: str | None


class CurrencyRead(ApiResponseModel):
    currency_code: str
    currency_name: str


# ─── Create / Update schemas ────────────────────────────────────────────────


class CommodityCategoryCreate(BaseModel):
    category_code: str = Field(..., min_length=1, max_length=50)
    category_name: str = Field(..., min_length=1, max_length=255)


class CommodityCategoryUpdate(BaseModel):
    category_name: str | None = Field(None, max_length=255)


class CommodityCreate(BaseModel):
    commodity_code: str = Field(..., min_length=1, max_length=50)
    commodity_name: str = Field(..., min_length=1, max_length=255)
    category_code: str = Field(..., min_length=1, max_length=50, description="Existing category_code")


class CommodityUpdate(BaseModel):
    commodity_name: str | None = Field(None, max_length=255)
    category_code: str | None = Field(None, max_length=50, description="Existing category_code")


class GeographyRegionCreate(BaseModel):
    region_code: str = Field(..., min_length=1, max_length=50)
    region_name: str = Field(..., min_length=1, max_length=255)


class GeographyRegionUpdate(BaseModel):
    region_name: str | None = Field(None, max_length=255)


class GeographyCreate(BaseModel):
    geography_code: str = Field(..., min_length=1, max_length=50)
    geography_name: str = Field(..., min_length=1, max_length=255)
    region_code: str = Field(..., min_length=1, max_length=50, description="Existing region_code")


class GeographyUpdate(BaseModel):
    geography_name: str | None = Field(None, max_length=255)
    region_code: str | None = Field(None, max_length=50, description="Existing region_code")


class DataTypeCreate(BaseModel):
    type_code: str = Field(..., min_length=1, max_length=50)
    type_name: str = Field(..., min_length=1, max_length=255)
    type_description: str | None = None


class DataTypeUpdate(BaseModel):
    type_name: str | None = Field(None, max_length=255)
    type_description: str | None = None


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


# ══════════════════════════════════════════════════════════════════════════════
#  COMMODITY CATEGORIES
# ══════════════════════════════════════════════════════════════════════════════


@router.get("/commodity-categories", response_model=list[CommodityCategoryRead])
async def list_commodity_categories(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    result = await session.execute(
        select(CommodityCategory).order_by(CommodityCategory.category_name)
    )
    return [
        CommodityCategoryRead(
            category_id=c.category_id,
            category_code=c.category_code,
            category_name=c.category_name,
        )
        for c in result.scalars().all()
    ]


@router.post("/commodity-categories", response_model=CommodityCategoryRead, status_code=201)
async def create_commodity_category(
    body: CommodityCategoryCreate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    _require_platform_admin(current_user, "Creating commodity categories")
    existing = await session.execute(
        select(CommodityCategory).where(CommodityCategory.category_code == body.category_code)
    )
    if existing.scalar_one_or_none():
        raise BusinessRuleViolation(
            "DUPLICATE_CODE", f"Commodity category with code '{body.category_code}' already exists"
        )
    obj = CommodityCategory(category_code=body.category_code, category_name=body.category_name)
    session.add(obj)
    await session.flush()
    result = await session.execute(
        select(CommodityCategory).where(CommodityCategory.category_id == obj.category_id)
    )
    created = result.scalar_one()
    await session.commit()
    return CommodityCategoryRead(
        category_id=created.category_id,
        category_code=created.category_code,
        category_name=created.category_name,
    )


@router.patch("/commodity-categories/{category_id}", response_model=CommodityCategoryRead)
async def update_commodity_category(
    category_id: UUID,
    body: CommodityCategoryUpdate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    _require_platform_admin(current_user, "Updating commodity categories")
    obj = await session.get(CommodityCategory, category_id)
    if not obj:
        raise EntityNotFound("CommodityCategory", category_id)
    updates = body.model_dump(exclude_unset=True)
    if not updates:
        return CommodityCategoryRead(
            category_id=obj.category_id, category_code=obj.category_code, category_name=obj.category_name
        )
    for key, value in updates.items():
        setattr(obj, key, value)
    await session.flush()
    await session.refresh(obj)
    await session.commit()
    return CommodityCategoryRead(
        category_id=obj.category_id, category_code=obj.category_code, category_name=obj.category_name
    )


# ══════════════════════════════════════════════════════════════════════════════
#  COMMODITIES
# ══════════════════════════════════════════════════════════════════════════════


@router.get("/commodities", response_model=list[CommodityRead])
async def list_commodities(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    result = await session.execute(
        select(Commodity)
        .join(CommodityCategory, Commodity.category_id == CommodityCategory.category_id)
        .order_by(CommodityCategory.category_name, Commodity.commodity_name)
    )
    return [
        CommodityRead(
            commodity_id=c.commodity_id,
            commodity_name=c.commodity_name,
            commodity_code=c.commodity_code,
            category_name=c.category.category_name,
        )
        for c in result.scalars().all()
    ]


@router.post("/commodities", response_model=CommodityRead, status_code=201)
async def create_commodity(
    body: CommodityCreate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    _require_platform_admin(current_user, "Creating commodities")
    existing = await session.execute(
        select(Commodity).where(Commodity.commodity_code == body.commodity_code)
    )
    if existing.scalar_one_or_none():
        raise BusinessRuleViolation(
            "DUPLICATE_CODE", f"Commodity with code '{body.commodity_code}' already exists"
        )
    cat = await session.execute(
        select(CommodityCategory).where(CommodityCategory.category_code == body.category_code)
    )
    category = cat.scalar_one_or_none()
    if not category:
        raise EntityNotFound("CommodityCategory", body.category_code)
    obj = Commodity(
        commodity_code=body.commodity_code,
        commodity_name=body.commodity_name,
        category_id=category.category_id,
        is_system_managed=True,
    )
    session.add(obj)
    await session.flush()
    result = await session.execute(
        select(Commodity).where(Commodity.commodity_id == obj.commodity_id)
    )
    created = result.scalar_one()
    await session.commit()
    return CommodityRead(
        commodity_id=created.commodity_id,
        commodity_name=created.commodity_name,
        commodity_code=created.commodity_code,
        category_name=created.category.category_name,
    )


@router.patch("/commodities/{commodity_id}", response_model=CommodityRead)
async def update_commodity(
    commodity_id: UUID,
    body: CommodityUpdate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    _require_platform_admin(current_user, "Updating commodities")
    obj = await session.get(Commodity, commodity_id)
    if not obj:
        raise EntityNotFound("Commodity", commodity_id)
    updates = body.model_dump(exclude_unset=True)
    if not updates:
        return CommodityRead(
            commodity_id=obj.commodity_id, commodity_name=obj.commodity_name,
            commodity_code=obj.commodity_code, category_name=obj.category.category_name,
        )
    if "category_code" in updates:
        cat = await session.execute(
            select(CommodityCategory).where(CommodityCategory.category_code == updates.pop("category_code"))
        )
        category = cat.scalar_one_or_none()
        if not category:
            raise EntityNotFound("CommodityCategory", body.category_code)
        obj.category_id = category.category_id
    for key, value in updates.items():
        setattr(obj, key, value)
    await session.flush()
    await session.refresh(obj)
    await session.commit()
    return CommodityRead(
        commodity_id=obj.commodity_id, commodity_name=obj.commodity_name,
        commodity_code=obj.commodity_code, category_name=obj.category.category_name,
    )


# ══════════════════════════════════════════════════════════════════════════════
#  GEOGRAPHY REGIONS
# ══════════════════════════════════════════════════════════════════════════════


@router.get("/geography-regions", response_model=list[GeographyRegionRead])
async def list_geography_regions(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    result = await session.execute(
        select(GeographyRegion).order_by(GeographyRegion.region_name)
    )
    return [
        GeographyRegionRead(
            region_id=r.region_id, region_code=r.region_code, region_name=r.region_name
        )
        for r in result.scalars().all()
    ]


@router.post("/geography-regions", response_model=GeographyRegionRead, status_code=201)
async def create_geography_region(
    body: GeographyRegionCreate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    _require_platform_admin(current_user, "Creating geography regions")
    existing = await session.execute(
        select(GeographyRegion).where(GeographyRegion.region_code == body.region_code)
    )
    if existing.scalar_one_or_none():
        raise BusinessRuleViolation(
            "DUPLICATE_CODE", f"Geography region with code '{body.region_code}' already exists"
        )
    obj = GeographyRegion(region_code=body.region_code, region_name=body.region_name)
    session.add(obj)
    await session.flush()
    result = await session.execute(
        select(GeographyRegion).where(GeographyRegion.region_id == obj.region_id)
    )
    created = result.scalar_one()
    await session.commit()
    return GeographyRegionRead(
        region_id=created.region_id, region_code=created.region_code, region_name=created.region_name
    )


@router.patch("/geography-regions/{region_id}", response_model=GeographyRegionRead)
async def update_geography_region(
    region_id: UUID,
    body: GeographyRegionUpdate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    _require_platform_admin(current_user, "Updating geography regions")
    obj = await session.get(GeographyRegion, region_id)
    if not obj:
        raise EntityNotFound("GeographyRegion", region_id)
    updates = body.model_dump(exclude_unset=True)
    if not updates:
        return GeographyRegionRead(
            region_id=obj.region_id, region_code=obj.region_code, region_name=obj.region_name
        )
    for key, value in updates.items():
        setattr(obj, key, value)
    await session.flush()
    await session.refresh(obj)
    await session.commit()
    return GeographyRegionRead(
        region_id=obj.region_id, region_code=obj.region_code, region_name=obj.region_name
    )


# ══════════════════════════════════════════════════════════════════════════════
#  GEOGRAPHIES
# ══════════════════════════════════════════════════════════════════════════════


@router.get("/geographies", response_model=list[GeographyRead])
async def list_geographies(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    result = await session.execute(
        select(Geography)
        .join(GeographyRegion, Geography.region_id == GeographyRegion.region_id)
        .order_by(GeographyRegion.region_name, Geography.geography_name)
    )
    return [
        GeographyRead(
            geography_id=g.geography_id, geography_name=g.geography_name,
            geography_code=g.geography_code, region_name=g.region.region_name,
        )
        for g in result.scalars().all()
    ]


@router.post("/geographies", response_model=GeographyRead, status_code=201)
async def create_geography(
    body: GeographyCreate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    _require_platform_admin(current_user, "Creating geographies")
    existing = await session.execute(
        select(Geography).where(Geography.geography_code == body.geography_code)
    )
    if existing.scalar_one_or_none():
        raise BusinessRuleViolation(
            "DUPLICATE_CODE", f"Geography with code '{body.geography_code}' already exists"
        )
    reg = await session.execute(
        select(GeographyRegion).where(GeographyRegion.region_code == body.region_code)
    )
    region = reg.scalar_one_or_none()
    if not region:
        raise EntityNotFound("GeographyRegion", body.region_code)
    obj = Geography(
        geography_code=body.geography_code,
        geography_name=body.geography_name,
        region_id=region.region_id,
    )
    session.add(obj)
    await session.flush()
    result = await session.execute(
        select(Geography).where(Geography.geography_id == obj.geography_id)
    )
    created = result.scalar_one()
    await session.commit()
    return GeographyRead(
        geography_id=created.geography_id, geography_name=created.geography_name,
        geography_code=created.geography_code, region_name=created.region.region_name,
    )


@router.patch("/geographies/{geography_id}", response_model=GeographyRead)
async def update_geography(
    geography_id: UUID,
    body: GeographyUpdate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    _require_platform_admin(current_user, "Updating geographies")
    obj = await session.get(Geography, geography_id)
    if not obj:
        raise EntityNotFound("Geography", geography_id)
    updates = body.model_dump(exclude_unset=True)
    if not updates:
        return GeographyRead(
            geography_id=obj.geography_id, geography_name=obj.geography_name,
            geography_code=obj.geography_code, region_name=obj.region.region_name,
        )
    if "region_code" in updates:
        reg = await session.execute(
            select(GeographyRegion).where(GeographyRegion.region_code == updates.pop("region_code"))
        )
        region = reg.scalar_one_or_none()
        if not region:
            raise EntityNotFound("GeographyRegion", body.region_code)
        obj.region_id = region.region_id
    for key, value in updates.items():
        setattr(obj, key, value)
    await session.flush()
    await session.refresh(obj)
    await session.commit()
    return GeographyRead(
        geography_id=obj.geography_id, geography_name=obj.geography_name,
        geography_code=obj.geography_code, region_name=obj.region.region_name,
    )


# ══════════════════════════════════════════════════════════════════════════════
#  DATA TYPES
# ══════════════════════════════════════════════════════════════════════════════


@router.get("/data-types", response_model=list[DataTypeRead])
async def list_data_types(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    result = await session.execute(
        select(DataType).order_by(DataType.type_name)
    )
    return [
        DataTypeRead(
            data_type_id=d.data_type_id, type_code=d.type_code,
            type_name=d.type_name, type_description=d.type_description,
        )
        for d in result.scalars().all()
    ]


@router.post("/data-types", response_model=DataTypeRead, status_code=201)
async def create_data_type(
    body: DataTypeCreate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    _require_platform_admin(current_user, "Creating data types")
    existing = await session.execute(
        select(DataType).where(DataType.type_code == body.type_code)
    )
    if existing.scalar_one_or_none():
        raise BusinessRuleViolation(
            "DUPLICATE_CODE", f"Data type with code '{body.type_code}' already exists"
        )
    obj = DataType(
        type_code=body.type_code, type_name=body.type_name,
        type_description=body.type_description,
    )
    session.add(obj)
    await session.flush()
    result = await session.execute(
        select(DataType).where(DataType.data_type_id == obj.data_type_id)
    )
    created = result.scalar_one()
    await session.commit()
    return DataTypeRead(
        data_type_id=created.data_type_id, type_code=created.type_code,
        type_name=created.type_name, type_description=created.type_description,
    )


@router.patch("/data-types/{data_type_id}", response_model=DataTypeRead)
async def update_data_type(
    data_type_id: UUID,
    body: DataTypeUpdate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    _require_platform_admin(current_user, "Updating data types")
    obj = await session.get(DataType, data_type_id)
    if not obj:
        raise EntityNotFound("DataType", data_type_id)
    updates = body.model_dump(exclude_unset=True)
    if not updates:
        return DataTypeRead(
            data_type_id=obj.data_type_id, type_code=obj.type_code,
            type_name=obj.type_name, type_description=obj.type_description,
        )
    for key, value in updates.items():
        setattr(obj, key, value)
    await session.flush()
    await session.refresh(obj)
    await session.commit()
    return DataTypeRead(
        data_type_id=obj.data_type_id, type_code=obj.type_code,
        type_name=obj.type_name, type_description=obj.type_description,
    )


# ══════════════════════════════════════════════════════════════════════════════
#  CURRENCIES (static — read-only)
# ══════════════════════════════════════════════════════════════════════════════


@router.get("/currencies", response_model=list[CurrencyRead])
async def list_currencies(
    current_user: CurrentUser = Depends(get_current_user),
):
    return [CurrencyRead(**c) for c in _CURRENCIES]
