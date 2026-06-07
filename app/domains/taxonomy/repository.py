"""Repository layer for all taxonomy dimensions. All SQL lives here."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.taxonomy.models import (
    TaxonomyBenchmarkAccreditation,
    TaxonomyCapability,
    TaxonomyCategory,
    TaxonomyCriticality,
    TaxonomyDataType,
    TaxonomyDependencyType,
    TaxonomyDeliveryMethod,
    TaxonomyEmbeddedness,
    TaxonomyLicenseStructure,
    TaxonomyMarketHub,
    TaxonomyMarketSector,
    TaxonomyGeographicMarket,
    TaxonomyPricingModel,
    TaxonomyProductCategory,
    TaxonomyRatingLevel,
    TaxonomyRegion,
    TaxonomyRegulatoryRelevance,
    TaxonomySegment,
    TaxonomySubsegment,
    TaxonomyUpdateFrequency,
    TaxonomyUsageContext,
)


# ─── Generic helpers ─────────────────────────────────────────────────────────

async def validate_codes_exist(
    session: AsyncSession,
    model_class,
    codes: list[str],
) -> list[str]:
    """Return which codes do NOT exist as active rows in model_class.

    Used by vendor/product service layer for input validation.
    """
    if not codes:
        return []
    result = await session.execute(
        select(model_class.code).where(
            model_class.code.in_(codes),
            model_class.is_active.is_(True),
            model_class.deleted_at.is_(None),
        )
    )
    found = set(result.scalars().all())
    return [c for c in codes if c not in found]


# ─── TaxonomySegment ─────────────────────────────────────────────────────────

async def list_segments(
    session: AsyncSession, *, include_inactive: bool = False
) -> list[TaxonomySegment]:
    q = select(TaxonomySegment).where(TaxonomySegment.deleted_at.is_(None))
    if not include_inactive:
        q = q.where(TaxonomySegment.is_active.is_(True))
    q = q.order_by(TaxonomySegment.display_order, TaxonomySegment.code)
    return list((await session.execute(q)).scalars().all())


async def get_segment_by_code(
    session: AsyncSession, code: str
) -> TaxonomySegment | None:
    result = await session.execute(
        select(TaxonomySegment).where(
            TaxonomySegment.code == code,
            TaxonomySegment.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def get_segment_by_id(
    session: AsyncSession, id: UUID
) -> TaxonomySegment | None:
    result = await session.execute(
        select(TaxonomySegment).where(
            TaxonomySegment.id == id,
            TaxonomySegment.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def create_segment(
    session: AsyncSession, obj: TaxonomySegment
) -> TaxonomySegment:
    session.add(obj)
    await session.flush()
    result = await session.execute(select(TaxonomySegment).where(TaxonomySegment.id == obj.id))
    return result.scalar_one()


async def update_segment(
    session: AsyncSession, obj: TaxonomySegment, data: dict
) -> TaxonomySegment:
    for key, value in data.items():
        setattr(obj, key, value)
    await session.flush()
    await session.refresh(obj)
    return obj


# ─── TaxonomySubsegment ──────────────────────────────────────────────────────

async def list_subsegments(
    session: AsyncSession, *, include_inactive: bool = False
) -> list[TaxonomySubsegment]:
    q = select(TaxonomySubsegment).where(TaxonomySubsegment.deleted_at.is_(None))
    if not include_inactive:
        q = q.where(TaxonomySubsegment.is_active.is_(True))
    q = q.order_by(TaxonomySubsegment.display_order, TaxonomySubsegment.code)
    return list((await session.execute(q)).scalars().all())


async def get_subsegment_by_code(
    session: AsyncSession, code: str
) -> TaxonomySubsegment | None:
    result = await session.execute(
        select(TaxonomySubsegment).where(
            TaxonomySubsegment.code == code,
            TaxonomySubsegment.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def get_subsegment_by_id(
    session: AsyncSession, id: UUID
) -> TaxonomySubsegment | None:
    result = await session.execute(
        select(TaxonomySubsegment).where(
            TaxonomySubsegment.id == id,
            TaxonomySubsegment.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def create_subsegment(
    session: AsyncSession, obj: TaxonomySubsegment
) -> TaxonomySubsegment:
    session.add(obj)
    await session.flush()
    result = await session.execute(select(TaxonomySubsegment).where(TaxonomySubsegment.id == obj.id))
    return result.scalar_one()


async def update_subsegment(
    session: AsyncSession, obj: TaxonomySubsegment, data: dict
) -> TaxonomySubsegment:
    for key, value in data.items():
        setattr(obj, key, value)
    await session.flush()
    await session.refresh(obj)
    return obj


# ─── TaxonomyCategory (Vendor Categories) ───────────────────────────────────

async def list_vendor_categories(
    session: AsyncSession, *, include_inactive: bool = False
) -> list[TaxonomyCategory]:
    q = select(TaxonomyCategory).where(TaxonomyCategory.deleted_at.is_(None))
    if not include_inactive:
        q = q.where(TaxonomyCategory.is_active.is_(True))
    q = q.order_by(TaxonomyCategory.display_order, TaxonomyCategory.code)
    return list((await session.execute(q)).scalars().all())


async def get_vendor_category_by_code(
    session: AsyncSession, code: str
) -> TaxonomyCategory | None:
    result = await session.execute(
        select(TaxonomyCategory).where(
            TaxonomyCategory.code == code,
            TaxonomyCategory.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def get_vendor_category_by_id(
    session: AsyncSession, id: UUID
) -> TaxonomyCategory | None:
    result = await session.execute(
        select(TaxonomyCategory).where(
            TaxonomyCategory.id == id,
            TaxonomyCategory.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def create_vendor_category(
    session: AsyncSession, obj: TaxonomyCategory
) -> TaxonomyCategory:
    session.add(obj)
    await session.flush()
    result = await session.execute(select(TaxonomyCategory).where(TaxonomyCategory.id == obj.id))
    return result.scalar_one()


async def update_vendor_category(
    session: AsyncSession, obj: TaxonomyCategory, data: dict
) -> TaxonomyCategory:
    for key, value in data.items():
        setattr(obj, key, value)
    await session.flush()
    await session.refresh(obj)
    return obj


# ─── TaxonomyProductCategory ─────────────────────────────────────────────────

async def list_product_categories(
    session: AsyncSession, *, include_inactive: bool = False
) -> list[TaxonomyProductCategory]:
    q = select(TaxonomyProductCategory).where(TaxonomyProductCategory.deleted_at.is_(None))
    if not include_inactive:
        q = q.where(TaxonomyProductCategory.is_active.is_(True))
    q = q.order_by(TaxonomyProductCategory.display_order, TaxonomyProductCategory.code)
    return list((await session.execute(q)).scalars().all())


async def get_product_category_by_code(
    session: AsyncSession, code: str
) -> TaxonomyProductCategory | None:
    result = await session.execute(
        select(TaxonomyProductCategory).where(
            TaxonomyProductCategory.code == code,
            TaxonomyProductCategory.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def get_product_category_by_id(
    session: AsyncSession, id: UUID
) -> TaxonomyProductCategory | None:
    result = await session.execute(
        select(TaxonomyProductCategory).where(
            TaxonomyProductCategory.id == id,
            TaxonomyProductCategory.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def create_product_category(
    session: AsyncSession, obj: TaxonomyProductCategory
) -> TaxonomyProductCategory:
    session.add(obj)
    await session.flush()
    result = await session.execute(select(TaxonomyProductCategory).where(TaxonomyProductCategory.id == obj.id))
    return result.scalar_one()


async def update_product_category(
    session: AsyncSession, obj: TaxonomyProductCategory, data: dict
) -> TaxonomyProductCategory:
    for key, value in data.items():
        setattr(obj, key, value)
    await session.flush()
    await session.refresh(obj)
    return obj


# ─── TaxonomyDeliveryMethod ───────────────────────────────────────────────────

async def list_delivery_methods(
    session: AsyncSession, *, include_inactive: bool = False
) -> list[TaxonomyDeliveryMethod]:
    q = select(TaxonomyDeliveryMethod).where(TaxonomyDeliveryMethod.deleted_at.is_(None))
    if not include_inactive:
        q = q.where(TaxonomyDeliveryMethod.is_active.is_(True))
    q = q.order_by(TaxonomyDeliveryMethod.display_order, TaxonomyDeliveryMethod.code)
    return list((await session.execute(q)).scalars().all())


async def get_delivery_method_by_code(
    session: AsyncSession, code: str
) -> TaxonomyDeliveryMethod | None:
    result = await session.execute(
        select(TaxonomyDeliveryMethod).where(
            TaxonomyDeliveryMethod.code == code,
            TaxonomyDeliveryMethod.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def get_delivery_method_by_id(
    session: AsyncSession, id: UUID
) -> TaxonomyDeliveryMethod | None:
    result = await session.execute(
        select(TaxonomyDeliveryMethod).where(
            TaxonomyDeliveryMethod.id == id,
            TaxonomyDeliveryMethod.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def create_delivery_method(
    session: AsyncSession, obj: TaxonomyDeliveryMethod
) -> TaxonomyDeliveryMethod:
    session.add(obj)
    await session.flush()
    result = await session.execute(select(TaxonomyDeliveryMethod).where(TaxonomyDeliveryMethod.id == obj.id))
    return result.scalar_one()


async def update_delivery_method(
    session: AsyncSession, obj: TaxonomyDeliveryMethod, data: dict
) -> TaxonomyDeliveryMethod:
    for key, value in data.items():
        setattr(obj, key, value)
    await session.flush()
    await session.refresh(obj)
    return obj


# ─── TaxonomyPricingModel ─────────────────────────────────────────────────────

async def list_pricing_models(
    session: AsyncSession, *, include_inactive: bool = False
) -> list[TaxonomyPricingModel]:
    q = select(TaxonomyPricingModel).where(TaxonomyPricingModel.deleted_at.is_(None))
    if not include_inactive:
        q = q.where(TaxonomyPricingModel.is_active.is_(True))
    q = q.order_by(TaxonomyPricingModel.display_order, TaxonomyPricingModel.code)
    return list((await session.execute(q)).scalars().all())


async def get_pricing_model_by_code(
    session: AsyncSession, code: str
) -> TaxonomyPricingModel | None:
    result = await session.execute(
        select(TaxonomyPricingModel).where(
            TaxonomyPricingModel.code == code,
            TaxonomyPricingModel.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def get_pricing_model_by_id(
    session: AsyncSession, id: UUID
) -> TaxonomyPricingModel | None:
    result = await session.execute(
        select(TaxonomyPricingModel).where(
            TaxonomyPricingModel.id == id,
            TaxonomyPricingModel.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def create_pricing_model(
    session: AsyncSession, obj: TaxonomyPricingModel
) -> TaxonomyPricingModel:
    session.add(obj)
    await session.flush()
    result = await session.execute(select(TaxonomyPricingModel).where(TaxonomyPricingModel.id == obj.id))
    return result.scalar_one()


async def update_pricing_model(
    session: AsyncSession, obj: TaxonomyPricingModel, data: dict
) -> TaxonomyPricingModel:
    for key, value in data.items():
        setattr(obj, key, value)
    await session.flush()
    await session.refresh(obj)
    return obj


# ─── TaxonomyCriticality ──────────────────────────────────────────────────────

async def list_criticalities(
    session: AsyncSession, *, include_inactive: bool = False
) -> list[TaxonomyCriticality]:
    q = select(TaxonomyCriticality).where(TaxonomyCriticality.deleted_at.is_(None))
    if not include_inactive:
        q = q.where(TaxonomyCriticality.is_active.is_(True))
    q = q.order_by(TaxonomyCriticality.display_order, TaxonomyCriticality.code)
    return list((await session.execute(q)).scalars().all())


async def get_criticality_by_code(
    session: AsyncSession, code: str
) -> TaxonomyCriticality | None:
    result = await session.execute(
        select(TaxonomyCriticality).where(
            TaxonomyCriticality.code == code,
            TaxonomyCriticality.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def get_criticality_by_id(
    session: AsyncSession, id: UUID
) -> TaxonomyCriticality | None:
    result = await session.execute(
        select(TaxonomyCriticality).where(
            TaxonomyCriticality.id == id,
            TaxonomyCriticality.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def create_criticality(
    session: AsyncSession, obj: TaxonomyCriticality
) -> TaxonomyCriticality:
    session.add(obj)
    await session.flush()
    result = await session.execute(select(TaxonomyCriticality).where(TaxonomyCriticality.id == obj.id))
    return result.scalar_one()


async def update_criticality(
    session: AsyncSession, obj: TaxonomyCriticality, data: dict
) -> TaxonomyCriticality:
    for key, value in data.items():
        setattr(obj, key, value)
    await session.flush()
    await session.refresh(obj)
    return obj


# ─── TaxonomyEmbeddedness ─────────────────────────────────────────────────────

async def list_embeddedness_indicators(
    session: AsyncSession, *, include_inactive: bool = False
) -> list[TaxonomyEmbeddedness]:
    q = select(TaxonomyEmbeddedness).where(TaxonomyEmbeddedness.deleted_at.is_(None))
    if not include_inactive:
        q = q.where(TaxonomyEmbeddedness.is_active.is_(True))
    q = q.order_by(TaxonomyEmbeddedness.display_order, TaxonomyEmbeddedness.code)
    return list((await session.execute(q)).scalars().all())


async def get_embeddedness_by_code(
    session: AsyncSession, code: str
) -> TaxonomyEmbeddedness | None:
    result = await session.execute(
        select(TaxonomyEmbeddedness).where(
            TaxonomyEmbeddedness.code == code,
            TaxonomyEmbeddedness.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def get_embeddedness_by_id(
    session: AsyncSession, id: UUID
) -> TaxonomyEmbeddedness | None:
    result = await session.execute(
        select(TaxonomyEmbeddedness).where(
            TaxonomyEmbeddedness.id == id,
            TaxonomyEmbeddedness.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def create_embeddedness(
    session: AsyncSession, obj: TaxonomyEmbeddedness
) -> TaxonomyEmbeddedness:
    session.add(obj)
    await session.flush()
    result = await session.execute(select(TaxonomyEmbeddedness).where(TaxonomyEmbeddedness.id == obj.id))
    return result.scalar_one()


async def update_embeddedness(
    session: AsyncSession, obj: TaxonomyEmbeddedness, data: dict
) -> TaxonomyEmbeddedness:
    for key, value in data.items():
        setattr(obj, key, value)
    await session.flush()
    await session.refresh(obj)
    return obj


# ─── TaxonomyUsageContext ─────────────────────────────────────────────────────

async def list_usage_contexts(
    session: AsyncSession, *, include_inactive: bool = False
) -> list[TaxonomyUsageContext]:
    q = select(TaxonomyUsageContext).where(TaxonomyUsageContext.deleted_at.is_(None))
    if not include_inactive:
        q = q.where(TaxonomyUsageContext.is_active.is_(True))
    q = q.order_by(TaxonomyUsageContext.display_order, TaxonomyUsageContext.code)
    return list((await session.execute(q)).scalars().all())


async def get_usage_context_by_code(
    session: AsyncSession, code: str
) -> TaxonomyUsageContext | None:
    result = await session.execute(
        select(TaxonomyUsageContext).where(
            TaxonomyUsageContext.code == code,
            TaxonomyUsageContext.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def get_usage_context_by_id(
    session: AsyncSession, id: UUID
) -> TaxonomyUsageContext | None:
    result = await session.execute(
        select(TaxonomyUsageContext).where(
            TaxonomyUsageContext.id == id,
            TaxonomyUsageContext.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def create_usage_context(
    session: AsyncSession, obj: TaxonomyUsageContext
) -> TaxonomyUsageContext:
    session.add(obj)
    await session.flush()
    result = await session.execute(select(TaxonomyUsageContext).where(TaxonomyUsageContext.id == obj.id))
    return result.scalar_one()


async def update_usage_context(
    session: AsyncSession, obj: TaxonomyUsageContext, data: dict
) -> TaxonomyUsageContext:
    for key, value in data.items():
        setattr(obj, key, value)
    await session.flush()
    await session.refresh(obj)
    return obj


# ─── TaxonomyMarketSector ─────────────────────────────────────────────────────

async def list_market_sectors(
    session: AsyncSession, *, include_inactive: bool = False
) -> list[TaxonomyMarketSector]:
    q = select(TaxonomyMarketSector).where(TaxonomyMarketSector.deleted_at.is_(None))
    if not include_inactive:
        q = q.where(TaxonomyMarketSector.is_active.is_(True))
    q = q.order_by(TaxonomyMarketSector.display_order, TaxonomyMarketSector.code)
    return list((await session.execute(q)).scalars().all())


async def get_market_sector_by_code(
    session: AsyncSession, code: str
) -> TaxonomyMarketSector | None:
    result = await session.execute(
        select(TaxonomyMarketSector).where(
            TaxonomyMarketSector.code == code,
            TaxonomyMarketSector.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def get_market_sector_by_id(
    session: AsyncSession, id: UUID
) -> TaxonomyMarketSector | None:
    result = await session.execute(
        select(TaxonomyMarketSector).where(
            TaxonomyMarketSector.id == id,
            TaxonomyMarketSector.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def create_market_sector(
    session: AsyncSession, obj: TaxonomyMarketSector
) -> TaxonomyMarketSector:
    session.add(obj)
    await session.flush()
    result = await session.execute(
        select(TaxonomyMarketSector).where(TaxonomyMarketSector.id == obj.id)
    )
    return result.scalar_one()


async def update_market_sector(
    session: AsyncSession, obj: TaxonomyMarketSector, updates: dict
) -> TaxonomyMarketSector:
    for key, value in updates.items():
        setattr(obj, key, value)
    await session.flush()
    result = await session.execute(
        select(TaxonomyMarketSector).where(TaxonomyMarketSector.id == obj.id)
    )
    return result.scalar_one()


# ─── TaxonomyRegion ───────────────────────────────────────────────────────────

async def list_regions(
    session: AsyncSession, *, include_inactive: bool = False
) -> list[TaxonomyRegion]:
    q = select(TaxonomyRegion).where(TaxonomyRegion.deleted_at.is_(None))
    if not include_inactive:
        q = q.where(TaxonomyRegion.is_active.is_(True))
    q = q.order_by(TaxonomyRegion.display_order, TaxonomyRegion.code)
    return list((await session.execute(q)).scalars().all())


async def get_region_by_code(
    session: AsyncSession, code: str
) -> TaxonomyRegion | None:
    result = await session.execute(
        select(TaxonomyRegion).where(
            TaxonomyRegion.code == code,
            TaxonomyRegion.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def get_region_by_id(
    session: AsyncSession, id: UUID
) -> TaxonomyRegion | None:
    result = await session.execute(
        select(TaxonomyRegion).where(
            TaxonomyRegion.id == id,
            TaxonomyRegion.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def create_region(
    session: AsyncSession, obj: TaxonomyRegion
) -> TaxonomyRegion:
    session.add(obj)
    await session.flush()
    result = await session.execute(
        select(TaxonomyRegion).where(TaxonomyRegion.id == obj.id)
    )
    return result.scalar_one()


async def update_region(
    session: AsyncSession, obj: TaxonomyRegion, updates: dict
) -> TaxonomyRegion:
    for key, value in updates.items():
        setattr(obj, key, value)
    await session.flush()
    result = await session.execute(
        select(TaxonomyRegion).where(TaxonomyRegion.id == obj.id)
    )
    return result.scalar_one()


# ─── TaxonomyUpdateFrequency ──────────────────────────────────────────────────

async def list_update_frequencies(
    session: AsyncSession, *, include_inactive: bool = False
) -> list[TaxonomyUpdateFrequency]:
    q = select(TaxonomyUpdateFrequency).where(TaxonomyUpdateFrequency.deleted_at.is_(None))
    if not include_inactive:
        q = q.where(TaxonomyUpdateFrequency.is_active.is_(True))
    q = q.order_by(TaxonomyUpdateFrequency.display_order, TaxonomyUpdateFrequency.code)
    return list((await session.execute(q)).scalars().all())


async def get_update_frequency_by_code(
    session: AsyncSession, code: str
) -> TaxonomyUpdateFrequency | None:
    result = await session.execute(
        select(TaxonomyUpdateFrequency).where(
            TaxonomyUpdateFrequency.code == code,
            TaxonomyUpdateFrequency.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def get_update_frequency_by_id(
    session: AsyncSession, id: UUID
) -> TaxonomyUpdateFrequency | None:
    result = await session.execute(
        select(TaxonomyUpdateFrequency).where(
            TaxonomyUpdateFrequency.id == id,
            TaxonomyUpdateFrequency.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def create_update_frequency(
    session: AsyncSession, obj: TaxonomyUpdateFrequency
) -> TaxonomyUpdateFrequency:
    session.add(obj)
    await session.flush()
    result = await session.execute(
        select(TaxonomyUpdateFrequency).where(TaxonomyUpdateFrequency.id == obj.id)
    )
    return result.scalar_one()


async def update_update_frequency(
    session: AsyncSession,
    obj: TaxonomyUpdateFrequency,
    updates: dict,
) -> TaxonomyUpdateFrequency:
    for key, value in updates.items():
        setattr(obj, key, value)
    await session.flush()
    result = await session.execute(
        select(TaxonomyUpdateFrequency).where(TaxonomyUpdateFrequency.id == obj.id)
    )
    return result.scalar_one()


# ─── TaxonomyDataType ────────────────────────────────────────────────────────

async def list_data_types(
    session: AsyncSession, *, include_inactive: bool = False
) -> list[TaxonomyDataType]:
    q = select(TaxonomyDataType).where(TaxonomyDataType.deleted_at.is_(None))
    if not include_inactive:
        q = q.where(TaxonomyDataType.is_active.is_(True))
    q = q.order_by(TaxonomyDataType.display_order, TaxonomyDataType.code)
    return list((await session.execute(q)).scalars().all())


async def get_data_type_by_code(
    session: AsyncSession, code: str
) -> TaxonomyDataType | None:
    result = await session.execute(
        select(TaxonomyDataType).where(
            TaxonomyDataType.code == code,
            TaxonomyDataType.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def get_data_type_by_id(
    session: AsyncSession, id: UUID
) -> TaxonomyDataType | None:
    result = await session.execute(
        select(TaxonomyDataType).where(
            TaxonomyDataType.data_type_id == id,
            TaxonomyDataType.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def create_data_type(
    session: AsyncSession, obj: TaxonomyDataType
) -> TaxonomyDataType:
    session.add(obj)
    await session.flush()
    result = await session.execute(
        select(TaxonomyDataType).where(TaxonomyDataType.data_type_id == obj.data_type_id)
    )
    return result.scalar_one()


async def update_data_type(
    session: AsyncSession, obj: TaxonomyDataType, updates: dict
) -> TaxonomyDataType:
    for key, value in updates.items():
        setattr(obj, key, value)
    await session.flush()
    result = await session.execute(
        select(TaxonomyDataType).where(TaxonomyDataType.data_type_id == obj.data_type_id)
    )
    return result.scalar_one()


# ─── TaxonomyDependencyType ───────────────────────────────────────────────────

async def list_dependency_types(
    session: AsyncSession, *, include_inactive: bool = False
) -> list[TaxonomyDependencyType]:
    q = select(TaxonomyDependencyType).where(TaxonomyDependencyType.deleted_at.is_(None))
    if not include_inactive:
        q = q.where(TaxonomyDependencyType.is_active.is_(True))
    q = q.order_by(TaxonomyDependencyType.display_order, TaxonomyDependencyType.code)
    return list((await session.execute(q)).scalars().all())


async def get_dependency_type_by_code(
    session: AsyncSession, code: str
) -> TaxonomyDependencyType | None:
    result = await session.execute(
        select(TaxonomyDependencyType).where(
            TaxonomyDependencyType.code == code,
            TaxonomyDependencyType.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def get_dependency_type_by_id(
    session: AsyncSession, id: UUID
) -> TaxonomyDependencyType | None:
    result = await session.execute(
        select(TaxonomyDependencyType).where(
            TaxonomyDependencyType.id == id,
            TaxonomyDependencyType.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def create_dependency_type(
    session: AsyncSession, obj: TaxonomyDependencyType
) -> TaxonomyDependencyType:
    session.add(obj)
    await session.flush()
    result = await session.execute(
        select(TaxonomyDependencyType).where(TaxonomyDependencyType.id == obj.id)
    )
    return result.scalar_one()


async def update_dependency_type(
    session: AsyncSession, obj: TaxonomyDependencyType, data: dict
) -> TaxonomyDependencyType:
    for key, value in data.items():
        setattr(obj, key, value)
    await session.flush()
    result = await session.execute(
        select(TaxonomyDependencyType).where(TaxonomyDependencyType.id == obj.id)
    )
    return result.scalar_one()


# ─── TaxonomyCapability ───────────────────────────────────────────────────────

async def list_capabilities(
    session: AsyncSession, *, include_inactive: bool = False
) -> list[TaxonomyCapability]:
    q = select(TaxonomyCapability).where(TaxonomyCapability.deleted_at.is_(None))
    if not include_inactive:
        q = q.where(TaxonomyCapability.is_active.is_(True))
    q = q.order_by(TaxonomyCapability.display_order, TaxonomyCapability.code)
    return list((await session.execute(q)).scalars().all())


async def get_capability_by_code(
    session: AsyncSession, code: str
) -> TaxonomyCapability | None:
    result = await session.execute(
        select(TaxonomyCapability).where(
            TaxonomyCapability.code == code,
            TaxonomyCapability.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def get_capability_by_id(
    session: AsyncSession, id: UUID
) -> TaxonomyCapability | None:
    result = await session.execute(
        select(TaxonomyCapability).where(
            TaxonomyCapability.id == id,
            TaxonomyCapability.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def create_capability(
    session: AsyncSession, obj: TaxonomyCapability
) -> TaxonomyCapability:
    session.add(obj)
    await session.flush()
    result = await session.execute(
        select(TaxonomyCapability).where(TaxonomyCapability.id == obj.id)
    )
    return result.scalar_one()


async def update_capability(
    session: AsyncSession, obj: TaxonomyCapability, updates: dict
) -> TaxonomyCapability:
    for key, value in updates.items():
        setattr(obj, key, value)
    await session.flush()
    result = await session.execute(
        select(TaxonomyCapability).where(TaxonomyCapability.id == obj.id)
    )
    return result.scalar_one()


# ─── TaxonomyRatingLevel ───────────────────────────────────────────────────────

async def list_rating_levels(
    session: AsyncSession, *, include_inactive: bool = False
) -> list[TaxonomyRatingLevel]:
    q = select(TaxonomyRatingLevel).where(TaxonomyRatingLevel.deleted_at.is_(None))
    if not include_inactive:
        q = q.where(TaxonomyRatingLevel.is_active.is_(True))
    q = q.order_by(TaxonomyRatingLevel.display_order, TaxonomyRatingLevel.code)
    return list((await session.execute(q)).scalars().all())


async def get_rating_level_by_code(
    session: AsyncSession, code: str
) -> TaxonomyRatingLevel | None:
    result = await session.execute(
        select(TaxonomyRatingLevel).where(
            TaxonomyRatingLevel.code == code,
            TaxonomyRatingLevel.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def get_rating_level_by_id(
    session: AsyncSession, id: UUID
) -> TaxonomyRatingLevel | None:
    result = await session.execute(
        select(TaxonomyRatingLevel).where(
            TaxonomyRatingLevel.id == id,
            TaxonomyRatingLevel.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def create_rating_level(
    session: AsyncSession, obj: TaxonomyRatingLevel
) -> TaxonomyRatingLevel:
    session.add(obj)
    await session.flush()
    result = await session.execute(
        select(TaxonomyRatingLevel).where(TaxonomyRatingLevel.id == obj.id)
    )
    return result.scalar_one()


async def update_rating_level(
    session: AsyncSession, obj: TaxonomyRatingLevel, updates: dict
) -> TaxonomyRatingLevel:
    for key, value in updates.items():
        setattr(obj, key, value)
    await session.flush()
    result = await session.execute(
        select(TaxonomyRatingLevel).where(TaxonomyRatingLevel.id == obj.id)
    )
    return result.scalar_one()


# ─── TaxonomyGeographicMarket ────────────────────────────────────────────────


async def list_geographic_markets(
    session: AsyncSession,
    *,
    include_inactive: bool = False,
    region_code: str | None = None,
) -> list[TaxonomyGeographicMarket]:
    q = select(TaxonomyGeographicMarket).where(TaxonomyGeographicMarket.deleted_at.is_(None))
    if not include_inactive:
        q = q.where(TaxonomyGeographicMarket.is_active.is_(True))
    if region_code:
        q = q.where(TaxonomyGeographicMarket.region_code == region_code)
    q = q.order_by(TaxonomyGeographicMarket.display_order, TaxonomyGeographicMarket.code)
    return list((await session.execute(q)).scalars().all())


async def get_geographic_market_by_code(
    session: AsyncSession, code: str
) -> TaxonomyGeographicMarket | None:
    result = await session.execute(
        select(TaxonomyGeographicMarket).where(
            TaxonomyGeographicMarket.code == code,
            TaxonomyGeographicMarket.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def get_geographic_market_by_id(
    session: AsyncSession, id: UUID
) -> TaxonomyGeographicMarket | None:
    result = await session.execute(
        select(TaxonomyGeographicMarket).where(
            TaxonomyGeographicMarket.id == id,
            TaxonomyGeographicMarket.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def create_geographic_market(
    session: AsyncSession, obj: TaxonomyGeographicMarket
) -> TaxonomyGeographicMarket:
    session.add(obj)
    await session.flush()
    result = await session.execute(
        select(TaxonomyGeographicMarket).where(
            TaxonomyGeographicMarket.id == obj.id
        )
    )
    return result.scalar_one()


async def update_geographic_market(
    session: AsyncSession, obj: TaxonomyGeographicMarket, updates: dict
) -> TaxonomyGeographicMarket:
    for key, value in updates.items():
        setattr(obj, key, value)
    await session.flush()
    result = await session.execute(
        select(TaxonomyGeographicMarket).where(
            TaxonomyGeographicMarket.id == obj.id
        )
    )
    return result.scalar_one()


# ─── TaxonomyLicenseStructure ─────────────────────────────────────────────────

async def list_license_structures(
    session: AsyncSession, *, include_inactive: bool = False
) -> list[TaxonomyLicenseStructure]:
    q = select(TaxonomyLicenseStructure).where(TaxonomyLicenseStructure.deleted_at.is_(None))
    if not include_inactive:
        q = q.where(TaxonomyLicenseStructure.is_active.is_(True))
    q = q.order_by(TaxonomyLicenseStructure.display_order, TaxonomyLicenseStructure.code)
    return list((await session.execute(q)).scalars().all())


async def get_license_structure_by_code(
    session: AsyncSession, code: str
) -> TaxonomyLicenseStructure | None:
    result = await session.execute(
        select(TaxonomyLicenseStructure).where(
            TaxonomyLicenseStructure.code == code,
            TaxonomyLicenseStructure.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def get_license_structure_by_id(
    session: AsyncSession, id: UUID
) -> TaxonomyLicenseStructure | None:
    result = await session.execute(
        select(TaxonomyLicenseStructure).where(
            TaxonomyLicenseStructure.id == id,
            TaxonomyLicenseStructure.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def create_license_structure(
    session: AsyncSession, obj: TaxonomyLicenseStructure
) -> TaxonomyLicenseStructure:
    session.add(obj)
    await session.flush()
    result = await session.execute(
        select(TaxonomyLicenseStructure).where(TaxonomyLicenseStructure.id == obj.id)
    )
    return result.scalar_one()


async def update_license_structure(
    session: AsyncSession, obj: TaxonomyLicenseStructure, updates: dict
) -> TaxonomyLicenseStructure:
    for key, value in updates.items():
        setattr(obj, key, value)
    await session.flush()
    result = await session.execute(
        select(TaxonomyLicenseStructure).where(TaxonomyLicenseStructure.id == obj.id)
    )
    return result.scalar_one()


# ─── TaxonomyRegulatoryRelevance ──────────────────────────────────────────────

async def list_regulatory_relevance(
    session: AsyncSession, *, include_inactive: bool = False
) -> list[TaxonomyRegulatoryRelevance]:
    q = select(TaxonomyRegulatoryRelevance).where(TaxonomyRegulatoryRelevance.deleted_at.is_(None))
    if not include_inactive:
        q = q.where(TaxonomyRegulatoryRelevance.is_active.is_(True))
    q = q.order_by(TaxonomyRegulatoryRelevance.display_order, TaxonomyRegulatoryRelevance.code)
    return list((await session.execute(q)).scalars().all())


async def get_regulatory_relevance_by_code(
    session: AsyncSession, code: str
) -> TaxonomyRegulatoryRelevance | None:
    result = await session.execute(
        select(TaxonomyRegulatoryRelevance).where(
            TaxonomyRegulatoryRelevance.code == code,
            TaxonomyRegulatoryRelevance.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def get_regulatory_relevance_by_id(
    session: AsyncSession, id: UUID
) -> TaxonomyRegulatoryRelevance | None:
    result = await session.execute(
        select(TaxonomyRegulatoryRelevance).where(
            TaxonomyRegulatoryRelevance.id == id,
            TaxonomyRegulatoryRelevance.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def create_regulatory_relevance(
    session: AsyncSession, obj: TaxonomyRegulatoryRelevance
) -> TaxonomyRegulatoryRelevance:
    session.add(obj)
    await session.flush()
    result = await session.execute(
        select(TaxonomyRegulatoryRelevance).where(TaxonomyRegulatoryRelevance.id == obj.id)
    )
    return result.scalar_one()


async def update_regulatory_relevance(
    session: AsyncSession, obj: TaxonomyRegulatoryRelevance, updates: dict
) -> TaxonomyRegulatoryRelevance:
    for key, value in updates.items():
        setattr(obj, key, value)
    await session.flush()
    result = await session.execute(
        select(TaxonomyRegulatoryRelevance).where(TaxonomyRegulatoryRelevance.id == obj.id)
    )
    return result.scalar_one()


# ─── TaxonomyBenchmarkAccreditation ──────────────────────────────────────────

async def list_benchmark_accreditations(
    session: AsyncSession, *, include_inactive: bool = False
) -> list[TaxonomyBenchmarkAccreditation]:
    q = select(TaxonomyBenchmarkAccreditation).where(TaxonomyBenchmarkAccreditation.deleted_at.is_(None))
    if not include_inactive:
        q = q.where(TaxonomyBenchmarkAccreditation.is_active.is_(True))
    q = q.order_by(TaxonomyBenchmarkAccreditation.display_order, TaxonomyBenchmarkAccreditation.code)
    return list((await session.execute(q)).scalars().all())


async def get_benchmark_accreditation_by_code(
    session: AsyncSession, code: str
) -> TaxonomyBenchmarkAccreditation | None:
    result = await session.execute(
        select(TaxonomyBenchmarkAccreditation).where(
            TaxonomyBenchmarkAccreditation.code == code,
            TaxonomyBenchmarkAccreditation.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def get_benchmark_accreditation_by_id(
    session: AsyncSession, id: UUID
) -> TaxonomyBenchmarkAccreditation | None:
    result = await session.execute(
        select(TaxonomyBenchmarkAccreditation).where(
            TaxonomyBenchmarkAccreditation.id == id,
            TaxonomyBenchmarkAccreditation.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def create_benchmark_accreditation(
    session: AsyncSession, obj: TaxonomyBenchmarkAccreditation
) -> TaxonomyBenchmarkAccreditation:
    session.add(obj)
    await session.flush()
    result = await session.execute(
        select(TaxonomyBenchmarkAccreditation).where(TaxonomyBenchmarkAccreditation.id == obj.id)
    )
    return result.scalar_one()


async def update_benchmark_accreditation(
    session: AsyncSession, obj: TaxonomyBenchmarkAccreditation, updates: dict
) -> TaxonomyBenchmarkAccreditation:
    for key, value in updates.items():
        setattr(obj, key, value)
    await session.flush()
    result = await session.execute(
        select(TaxonomyBenchmarkAccreditation).where(TaxonomyBenchmarkAccreditation.id == obj.id)
    )
    return result.scalar_one()


# ─── TaxonomyMarketHub ────────────────────────────────────────────────────────

async def list_market_hubs(
    session: AsyncSession,
    *,
    include_inactive: bool = False,
    domain: str | None = None,
    sector: str | None = None,
    hub_type: str | None = None,
    region_code: str | None = None,
) -> list[TaxonomyMarketHub]:
    q = select(TaxonomyMarketHub).where(TaxonomyMarketHub.deleted_at.is_(None))
    if not include_inactive:
        q = q.where(TaxonomyMarketHub.is_active.is_(True))
    if domain:
        q = q.where(TaxonomyMarketHub.domain == domain)
    if sector:
        q = q.where(TaxonomyMarketHub.sector == sector)
    if hub_type:
        q = q.where(TaxonomyMarketHub.hub_type == hub_type)
    if region_code:
        q = q.where(TaxonomyMarketHub.region_code == region_code)
    q = q.order_by(TaxonomyMarketHub.display_order, TaxonomyMarketHub.code)
    return list((await session.execute(q)).scalars().all())


async def get_market_hub_by_code(
    session: AsyncSession, code: str
) -> TaxonomyMarketHub | None:
    result = await session.execute(
        select(TaxonomyMarketHub).where(
            TaxonomyMarketHub.code == code,
            TaxonomyMarketHub.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def get_market_hub_by_id(
    session: AsyncSession, id: UUID
) -> TaxonomyMarketHub | None:
    result = await session.execute(
        select(TaxonomyMarketHub).where(
            TaxonomyMarketHub.id == id,
            TaxonomyMarketHub.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def create_market_hub(
    session: AsyncSession, obj: TaxonomyMarketHub
) -> TaxonomyMarketHub:
    session.add(obj)
    await session.flush()
    result = await session.execute(
        select(TaxonomyMarketHub).where(TaxonomyMarketHub.id == obj.id)
    )
    return result.scalar_one()


async def update_market_hub(
    session: AsyncSession, obj: TaxonomyMarketHub, updates: dict
) -> TaxonomyMarketHub:
    for key, value in updates.items():
        setattr(obj, key, value)
    await session.flush()
    result = await session.execute(
        select(TaxonomyMarketHub).where(TaxonomyMarketHub.id == obj.id)
    )
    return result.scalar_one()
