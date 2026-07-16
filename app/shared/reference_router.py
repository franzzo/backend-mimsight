"""CRUD endpoints for system-managed reference data (commodities, data types).

Read endpoints are open to all authenticated users.
Create/Update endpoints require PLATFORM_ADMIN role.

Pricing markets (formerly /reference/geographies) are now managed via
/taxonomy/pricing-markets — see app/domains/taxonomy/router.py.
"""

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_async_session
from app.core.exceptions import BusinessRuleViolation, EntityNotFound
from app.core.security import CurrentUser, get_current_user
from app.shared.reference_checks import check_reference_data_references
from app.shared.reference_data import (
    Commodity,
    CommodityCategory,
    DataType,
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


async def _guard_reference_deactivation(
    session: AsyncSession,
    entity_type: str,
    entity_id: UUID,
    updates: dict,
    was_active: bool,
) -> None:
    """Block deactivation of a reference-data row still referenced by live data."""
    if updates.get("is_active") is not False or not was_active:
        return
    refs = await check_reference_data_references(session, entity_type, entity_id)
    if refs:
        ref_summary = "; ".join(f"{r['table']}.{r['column']} ({r['count']} rows)" for r in refs)
        raise BusinessRuleViolation(
            "REFERENCE_DATA_IN_USE",
            f"Cannot deactivate {entity_type} — referenced by: {ref_summary}",
            references=refs,
        )


# ─── Read schemas ────────────────────────────────────────────────────────────


class CommodityCategoryRead(ApiResponseModel):
    category_id: UUID
    category_code: str
    category_name: str
    is_active: bool


class CommodityRead(ApiResponseModel):
    commodity_id: UUID
    commodity_name: str
    commodity_code: str
    category_code: str
    category_name: str
    is_active: bool


class DataTypeRead(ApiResponseModel):
    data_type_id: UUID
    code: str
    label: str
    description: str | None


class CurrencyRead(ApiResponseModel):
    currency_code: str
    currency_name: str


# ─── Create / Update schemas ────────────────────────────────────────────────


class CommodityCategoryCreate(BaseModel):
    category_code: str = Field(..., min_length=1, max_length=50)
    category_name: str = Field(..., min_length=1, max_length=255)


class CommodityCategoryUpdate(BaseModel):
    category_name: str | None = Field(None, max_length=255)
    is_active: bool | None = None


class CommodityCreate(BaseModel):
    commodity_code: str = Field(..., min_length=1, max_length=50)
    commodity_name: str = Field(..., min_length=1, max_length=255)
    category_code: str = Field(..., min_length=1, max_length=50, description="Existing category_code")


class CommodityUpdate(BaseModel):
    commodity_name: str | None = Field(None, max_length=255)
    category_code: str | None = Field(None, max_length=50, description="Existing category_code")
    is_active: bool | None = None


class DataTypeCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=50)
    label: str = Field(..., min_length=1, max_length=255)
    description: str | None = None


class DataTypeUpdate(BaseModel):
    label: str | None = Field(None, max_length=255)
    description: str | None = None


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
    include_inactive: bool = Query(False),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    q = select(CommodityCategory)
    if not include_inactive:
        q = q.where(CommodityCategory.is_active.is_(True))
    result = await session.execute(q.order_by(CommodityCategory.category_name))
    return [
        CommodityCategoryRead(
            category_id=c.category_id,
            category_code=c.category_code,
            category_name=c.category_name,
            is_active=c.is_active,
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
        is_active=created.is_active,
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
            category_id=obj.category_id, category_code=obj.category_code,
            category_name=obj.category_name, is_active=obj.is_active,
        )
    await _guard_reference_deactivation(session, "commodity_category", obj.category_id, updates, obj.is_active)
    for key, value in updates.items():
        setattr(obj, key, value)
    await session.flush()
    await session.refresh(obj)
    await session.commit()
    return CommodityCategoryRead(
        category_id=obj.category_id, category_code=obj.category_code,
        category_name=obj.category_name, is_active=obj.is_active,
    )


# ══════════════════════════════════════════════════════════════════════════════
#  COMMODITIES
# ══════════════════════════════════════════════════════════════════════════════


@router.get("/commodities", response_model=list[CommodityRead])
async def list_commodities(
    include_inactive: bool = Query(False),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    q = select(Commodity).join(CommodityCategory, Commodity.category_id == CommodityCategory.category_id)
    if not include_inactive:
        q = q.where(Commodity.is_active.is_(True))
    result = await session.execute(
        q.order_by(CommodityCategory.category_name, Commodity.commodity_name)
    )
    return [
        CommodityRead(
            commodity_id=c.commodity_id,
            commodity_name=c.commodity_name,
            commodity_code=c.commodity_code,
            category_code=c.category.category_code,
            category_name=c.category.category_name,
            is_active=c.is_active,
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
        category_code=created.category.category_code,
        category_name=created.category.category_name,
        is_active=created.is_active,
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
            commodity_code=obj.commodity_code, category_code=obj.category.category_code,
            category_name=obj.category.category_name, is_active=obj.is_active,
        )
    await _guard_reference_deactivation(session, "commodity", obj.commodity_id, updates, obj.is_active)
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
        commodity_code=obj.commodity_code, category_code=obj.category.category_code,
        category_name=obj.category.category_name, is_active=obj.is_active,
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
        select(DataType).order_by(DataType.label)
    )
    return [
        DataTypeRead(
            data_type_id=d.data_type_id, code=d.code,
            label=d.label, description=d.description,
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
        select(DataType).where(DataType.code == body.code)
    )
    if existing.scalar_one_or_none():
        raise BusinessRuleViolation(
            "DUPLICATE_CODE", f"Data type with code '{body.code}' already exists"
        )
    obj = DataType(
        code=body.code, label=body.label,
        description=body.description,
    )
    session.add(obj)
    await session.flush()
    result = await session.execute(
        select(DataType).where(DataType.data_type_id == obj.data_type_id)
    )
    created = result.scalar_one()
    await session.commit()
    return DataTypeRead(
        data_type_id=created.data_type_id, code=created.code,
        label=created.label, description=created.description,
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
            data_type_id=obj.data_type_id, code=obj.code,
            label=obj.label, description=obj.description,
        )
    for key, value in updates.items():
        setattr(obj, key, value)
    await session.flush()
    await session.refresh(obj)
    await session.commit()
    return DataTypeRead(
        data_type_id=obj.data_type_id, code=obj.code,
        label=obj.label, description=obj.description,
    )


# ══════════════════════════════════════════════════════════════════════════════
#  CURRENCIES (static — read-only)
# ══════════════════════════════════════════════════════════════════════════════


@router.get("/currencies", response_model=list[CurrencyRead])
async def list_currencies(
    current_user: CurrentUser = Depends(get_current_user),
):
    return [CurrencyRead(**c) for c in _CURRENCIES]
