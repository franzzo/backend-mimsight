"""FastAPI routers for all 9 taxonomy dimensions.

GET endpoints: open to any authenticated user.
POST / PATCH endpoints: PLATFORM_ADMIN only (enforced in service layer).
"""

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_async_session
from app.core.security import CurrentUser, get_current_user
from app.domains.taxonomy import service
from app.domains.taxonomy.schemas import (
    TaxonomyBenchmarkAccreditationCreate,
    TaxonomyBenchmarkAccreditationRead,
    TaxonomyBenchmarkAccreditationUpdate,
    TaxonomyMarketHubCreate,
    TaxonomyMarketHubRead,
    TaxonomyMarketHubUpdate,
    TaxonomyCapabilityCreate,
    TaxonomyCapabilityRead,
    TaxonomyCapabilityUpdate,
    TaxonomyCriticalityCreate,
    TaxonomyCriticalityRead,
    TaxonomyCriticalityUpdate,
    TaxonomyDataTypeCreate,
    TaxonomyDataTypeRead,
    TaxonomyDataTypeUpdate,
    TaxonomyDependencyTypeCreate,
    TaxonomyDependencyTypeRead,
    TaxonomyDependencyTypeUpdate,
    TaxonomyDeliveryMethodCreate,
    TaxonomyDeliveryMethodRead,
    TaxonomyDeliveryMethodUpdate,
    TaxonomyEmbeddednessCreate,
    TaxonomyEmbeddednessRead,
    TaxonomyEmbeddednessUpdate,
    TaxonomyLicenseStructureCreate,
    TaxonomyLicenseStructureRead,
    TaxonomyLicenseStructureUpdate,
    TaxonomyMarketSectorCreate,
    TaxonomyMarketSectorRead,
    TaxonomyMarketSectorUpdate,
    TaxonomyPricingModelCreate,
    TaxonomyPricingModelRead,
    TaxonomyPricingModelUpdate,
    TaxonomyProductCategoryCreate,
    TaxonomyProductCategoryRead,
    TaxonomyProductCategoryUpdate,
    TaxonomyRatingLevelCreate,
    TaxonomyRatingLevelRead,
    TaxonomyRatingLevelUpdate,
    TaxonomyRegionCreate,
    TaxonomyRegionRead,
    TaxonomyRegionUpdate,
    TaxonomyRegulatoryRelevanceCreate,
    TaxonomyRegulatoryRelevanceRead,
    TaxonomyRegulatoryRelevanceUpdate,
    TaxonomySegmentCreate,
    TaxonomySegmentRead,
    TaxonomySegmentUpdate,
    TaxonomySubsegmentCreate,
    TaxonomySubsegmentRead,
    TaxonomySubsegmentUpdate,
    TaxonomyUsageContextCreate,
    TaxonomyUsageContextRead,
    TaxonomyUsageContextUpdate,
    TaxonomyCategoryCreate,
    TaxonomyCategoryRead,
    TaxonomyCategoryUpdate,
    TaxonomyUpdateFrequencyCreate,
    TaxonomyUpdateFrequencyRead,
    TaxonomyUpdateFrequencyUpdate,
)

# ─── Segments ────────────────────────────────────────────────────────────────

segment_router = APIRouter(prefix="/taxonomy/segments", tags=["taxonomy"])


@segment_router.get("", response_model=list[TaxonomySegmentRead])
async def list_segments(
    include_inactive: bool = Query(False),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    return await service.list_segments(session, include_inactive=include_inactive)


@segment_router.post("", response_model=TaxonomySegmentRead, status_code=201)
async def create_segment(
    body: TaxonomySegmentCreate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    obj = await service.create_segment(session, body, current_user)
    await session.commit()
    return obj


@segment_router.get("/{id}", response_model=TaxonomySegmentRead)
async def get_segment(
    id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    return await service.get_segment(session, id)


@segment_router.patch("/{id}", response_model=TaxonomySegmentRead)
async def update_segment(
    id: UUID,
    body: TaxonomySegmentUpdate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    obj = await service.update_segment(session, id, body, current_user)
    await session.commit()
    return obj


@segment_router.delete("/{id}", status_code=204)
async def delete_segment(
    id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    await service.delete_segment(session, id, current_user)
    await session.commit()


# ─── Subsegments ─────────────────────────────────────────────────────────────

subsegment_router = APIRouter(prefix="/taxonomy/subsegments", tags=["taxonomy"])


@subsegment_router.get("", response_model=list[TaxonomySubsegmentRead])
async def list_subsegments(
    include_inactive: bool = Query(False),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    return await service.list_subsegments(session, include_inactive=include_inactive)


@subsegment_router.post("", response_model=TaxonomySubsegmentRead, status_code=201)
async def create_subsegment(
    body: TaxonomySubsegmentCreate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    obj = await service.create_subsegment(session, body, current_user)
    await session.commit()
    return obj


@subsegment_router.get("/{id}", response_model=TaxonomySubsegmentRead)
async def get_subsegment(
    id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    return await service.get_subsegment(session, id)


@subsegment_router.patch("/{id}", response_model=TaxonomySubsegmentRead)
async def update_subsegment(
    id: UUID,
    body: TaxonomySubsegmentUpdate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    obj = await service.update_subsegment(session, id, body, current_user)
    await session.commit()
    return obj


@subsegment_router.delete("/{id}", status_code=204)
async def delete_subsegment(
    id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    await service.delete_subsegment(session, id, current_user)
    await session.commit()


# ─── Vendor Categories ────────────────────────────────────────────────────────

vendor_category_router = APIRouter(prefix="/taxonomy/vendor-categories", tags=["taxonomy"])


@vendor_category_router.get("", response_model=list[TaxonomyCategoryRead])
async def list_vendor_categories(
    include_inactive: bool = Query(False),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    return await service.list_vendor_categories(session, include_inactive=include_inactive)


@vendor_category_router.post("", response_model=TaxonomyCategoryRead, status_code=201)
async def create_vendor_category(
    body: TaxonomyCategoryCreate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    obj = await service.create_vendor_category(session, body, current_user)
    await session.commit()
    return obj


@vendor_category_router.get("/{id}", response_model=TaxonomyCategoryRead)
async def get_vendor_category(
    id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    return await service.get_vendor_category(session, id)


@vendor_category_router.patch("/{id}", response_model=TaxonomyCategoryRead)
async def update_vendor_category(
    id: UUID,
    body: TaxonomyCategoryUpdate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    obj = await service.update_vendor_category(session, id, body, current_user)
    await session.commit()
    return obj


@vendor_category_router.delete("/{id}", status_code=204)
async def delete_vendor_category(
    id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    await service.delete_vendor_category(session, id, current_user)
    await session.commit()


# ─── Product Categories ───────────────────────────────────────────────────────

product_category_router = APIRouter(prefix="/taxonomy/product-categories", tags=["taxonomy"])


@product_category_router.get("", response_model=list[TaxonomyProductCategoryRead])
async def list_product_categories(
    include_inactive: bool = Query(False),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    return await service.list_product_categories(session, include_inactive=include_inactive)


@product_category_router.post("", response_model=TaxonomyProductCategoryRead, status_code=201)
async def create_product_category(
    body: TaxonomyProductCategoryCreate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    obj = await service.create_product_category(session, body, current_user)
    await session.commit()
    return obj


@product_category_router.get("/{id}", response_model=TaxonomyProductCategoryRead)
async def get_product_category(
    id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    return await service.get_product_category(session, id)


@product_category_router.patch("/{id}", response_model=TaxonomyProductCategoryRead)
async def update_product_category(
    id: UUID,
    body: TaxonomyProductCategoryUpdate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    obj = await service.update_product_category(session, id, body, current_user)
    await session.commit()
    return obj


@product_category_router.delete("/{id}", status_code=204)
async def delete_product_category(
    id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    await service.delete_product_category(session, id, current_user)
    await session.commit()


# ─── Delivery Methods ─────────────────────────────────────────────────────────

delivery_method_router = APIRouter(prefix="/taxonomy/delivery-methods", tags=["taxonomy"])


@delivery_method_router.get("", response_model=list[TaxonomyDeliveryMethodRead])
async def list_delivery_methods(
    include_inactive: bool = Query(False),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    return await service.list_delivery_methods(session, include_inactive=include_inactive)


@delivery_method_router.post("", response_model=TaxonomyDeliveryMethodRead, status_code=201)
async def create_delivery_method(
    body: TaxonomyDeliveryMethodCreate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    obj = await service.create_delivery_method(session, body, current_user)
    await session.commit()
    return obj


@delivery_method_router.get("/{id}", response_model=TaxonomyDeliveryMethodRead)
async def get_delivery_method(
    id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    return await service.get_delivery_method(session, id)


@delivery_method_router.patch("/{id}", response_model=TaxonomyDeliveryMethodRead)
async def update_delivery_method(
    id: UUID,
    body: TaxonomyDeliveryMethodUpdate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    obj = await service.update_delivery_method(session, id, body, current_user)
    await session.commit()
    return obj


@delivery_method_router.delete("/{id}", status_code=204)
async def delete_delivery_method(
    id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    await service.delete_delivery_method(session, id, current_user)
    await session.commit()


# ─── Pricing Models ───────────────────────────────────────────────────────────

pricing_model_router = APIRouter(prefix="/taxonomy/pricing-models", tags=["taxonomy"])


@pricing_model_router.get("", response_model=list[TaxonomyPricingModelRead])
async def list_pricing_models(
    include_inactive: bool = Query(False),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    return await service.list_pricing_models(session, include_inactive=include_inactive)


@pricing_model_router.post("", response_model=TaxonomyPricingModelRead, status_code=201)
async def create_pricing_model(
    body: TaxonomyPricingModelCreate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    obj = await service.create_pricing_model(session, body, current_user)
    await session.commit()
    return obj


@pricing_model_router.get("/{id}", response_model=TaxonomyPricingModelRead)
async def get_pricing_model(
    id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    return await service.get_pricing_model(session, id)


@pricing_model_router.patch("/{id}", response_model=TaxonomyPricingModelRead)
async def update_pricing_model(
    id: UUID,
    body: TaxonomyPricingModelUpdate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    obj = await service.update_pricing_model(session, id, body, current_user)
    await session.commit()
    return obj


@pricing_model_router.delete("/{id}", status_code=204)
async def delete_pricing_model(
    id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    await service.delete_pricing_model(session, id, current_user)
    await session.commit()


# ─── Criticalities ────────────────────────────────────────────────────────────

criticality_router = APIRouter(prefix="/taxonomy/criticalities", tags=["taxonomy"])


@criticality_router.get("", response_model=list[TaxonomyCriticalityRead])
async def list_criticalities(
    include_inactive: bool = Query(False),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    return await service.list_criticalities(session, include_inactive=include_inactive)


@criticality_router.post("", response_model=TaxonomyCriticalityRead, status_code=201)
async def create_criticality(
    body: TaxonomyCriticalityCreate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    obj = await service.create_criticality(session, body, current_user)
    await session.commit()
    return obj


@criticality_router.get("/{id}", response_model=TaxonomyCriticalityRead)
async def get_criticality(
    id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    return await service.get_criticality(session, id)


@criticality_router.patch("/{id}", response_model=TaxonomyCriticalityRead)
async def update_criticality(
    id: UUID,
    body: TaxonomyCriticalityUpdate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    obj = await service.update_criticality(session, id, body, current_user)
    await session.commit()
    return obj


@criticality_router.delete("/{id}", status_code=204)
async def delete_criticality(
    id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    await service.delete_criticality(session, id, current_user)
    await session.commit()


# ─── Embeddedness Indicators ──────────────────────────────────────────────────

embeddedness_router = APIRouter(prefix="/taxonomy/embeddedness-indicators", tags=["taxonomy"])


@embeddedness_router.get("", response_model=list[TaxonomyEmbeddednessRead])
async def list_embeddedness_indicators(
    include_inactive: bool = Query(False),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    return await service.list_embeddedness_indicators(session, include_inactive=include_inactive)


@embeddedness_router.post("", response_model=TaxonomyEmbeddednessRead, status_code=201)
async def create_embeddedness(
    body: TaxonomyEmbeddednessCreate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    obj = await service.create_embeddedness(session, body, current_user)
    await session.commit()
    return obj


@embeddedness_router.get("/{id}", response_model=TaxonomyEmbeddednessRead)
async def get_embeddedness(
    id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    return await service.get_embeddedness(session, id)


@embeddedness_router.patch("/{id}", response_model=TaxonomyEmbeddednessRead)
async def update_embeddedness(
    id: UUID,
    body: TaxonomyEmbeddednessUpdate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    obj = await service.update_embeddedness(session, id, body, current_user)
    await session.commit()
    return obj


@embeddedness_router.delete("/{id}", status_code=204)
async def delete_embeddedness(
    id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    await service.delete_embeddedness(session, id, current_user)
    await session.commit()


# ─── Usage Contexts ───────────────────────────────────────────────────────────

usage_context_router = APIRouter(prefix="/taxonomy/usage-contexts", tags=["taxonomy"])


@usage_context_router.get("", response_model=list[TaxonomyUsageContextRead])
async def list_usage_contexts(
    include_inactive: bool = Query(False),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    return await service.list_usage_contexts(session, include_inactive=include_inactive)


@usage_context_router.post("", response_model=TaxonomyUsageContextRead, status_code=201)
async def create_usage_context(
    body: TaxonomyUsageContextCreate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    obj = await service.create_usage_context(session, body, current_user)
    await session.commit()
    return obj


@usage_context_router.get("/{id}", response_model=TaxonomyUsageContextRead)
async def get_usage_context(
    id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    return await service.get_usage_context(session, id)


@usage_context_router.patch("/{id}", response_model=TaxonomyUsageContextRead)
async def update_usage_context(
    id: UUID,
    body: TaxonomyUsageContextUpdate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    obj = await service.update_usage_context(session, id, body, current_user)
    await session.commit()
    return obj


@usage_context_router.delete("/{id}", status_code=204)
async def delete_usage_context(
    id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    await service.delete_usage_context(session, id, current_user)
    await session.commit()


# ─── Update Frequencies ───────────────────────────────────────────────────────

update_frequency_router = APIRouter(prefix="/taxonomy/update-frequencies", tags=["taxonomy"])


@update_frequency_router.get("", response_model=list[TaxonomyUpdateFrequencyRead])
async def list_update_frequencies(
    include_inactive: bool = Query(False),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    return await service.list_update_frequencies(session, include_inactive=include_inactive)


@update_frequency_router.post("", response_model=TaxonomyUpdateFrequencyRead, status_code=201)
async def create_update_frequency(
    body: TaxonomyUpdateFrequencyCreate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    obj = await service.create_update_frequency(session, body, current_user)
    await session.commit()
    return obj


@update_frequency_router.get("/{id}", response_model=TaxonomyUpdateFrequencyRead)
async def get_update_frequency(
    id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    return await service.get_update_frequency(session, id)


@update_frequency_router.patch("/{id}", response_model=TaxonomyUpdateFrequencyRead)
async def update_update_frequency(
    id: UUID,
    body: TaxonomyUpdateFrequencyUpdate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    obj = await service.update_update_frequency(session, id, body, current_user)
    await session.commit()
    return obj


@update_frequency_router.delete("/{id}", status_code=204)
async def delete_update_frequency(
    id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    await service.delete_update_frequency(session, id, current_user)
    await session.commit()


# ─── Capabilities ─────────────────────────────────────────────────────────────

capability_router = APIRouter(prefix="/taxonomy/capabilities", tags=["taxonomy"])


@capability_router.get("", response_model=list[TaxonomyCapabilityRead])
async def list_capabilities(
    include_inactive: bool = Query(False),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    return await service.list_capabilities(session, include_inactive=include_inactive)


@capability_router.post("", response_model=TaxonomyCapabilityRead, status_code=201)
async def create_capability(
    body: TaxonomyCapabilityCreate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    obj = await service.create_capability(session, body, current_user)
    await session.commit()
    return obj


@capability_router.get("/{id}", response_model=TaxonomyCapabilityRead)
async def get_capability(
    id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    return await service.get_capability(session, id)


@capability_router.patch("/{id}", response_model=TaxonomyCapabilityRead)
async def update_capability(
    id: UUID,
    body: TaxonomyCapabilityUpdate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    obj = await service.update_capability(session, id, body, current_user)
    await session.commit()
    return obj


@capability_router.delete("/{id}", status_code=204)
async def delete_capability(
    id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    await service.delete_capability(session, id, current_user)
    await session.commit()


# ─── Data Types ───────────────────────────────────────────────────────────────

data_type_router = APIRouter(prefix="/taxonomy/data-types", tags=["taxonomy"])


@data_type_router.get("", response_model=list[TaxonomyDataTypeRead])
async def list_data_types(
    include_inactive: bool = Query(False),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    return await service.list_data_types(session, include_inactive=include_inactive)


@data_type_router.post("", response_model=TaxonomyDataTypeRead, status_code=201)
async def create_data_type(
    body: TaxonomyDataTypeCreate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    obj = await service.create_data_type(session, body, current_user)
    await session.commit()
    return obj


@data_type_router.get("/{id}", response_model=TaxonomyDataTypeRead)
async def get_data_type(
    id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    return await service.get_data_type(session, id)


@data_type_router.patch("/{id}", response_model=TaxonomyDataTypeRead)
async def update_data_type(
    id: UUID,
    body: TaxonomyDataTypeUpdate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    obj = await service.update_data_type(session, id, body, current_user)
    await session.commit()
    return obj


@data_type_router.delete("/{id}", status_code=204)
async def delete_data_type(
    id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    await service.delete_data_type(session, id, current_user)
    await session.commit()


# ─── Market Sectors ───────────────────────────────────────────────────────────

market_sector_router = APIRouter(prefix="/taxonomy/market-sectors", tags=["taxonomy"])


@market_sector_router.get("", response_model=list[TaxonomyMarketSectorRead])
async def list_market_sectors(
    include_inactive: bool = Query(False),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    return await service.list_market_sectors(session, include_inactive=include_inactive)


@market_sector_router.post("", response_model=TaxonomyMarketSectorRead, status_code=201)
async def create_market_sector(
    body: TaxonomyMarketSectorCreate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    obj = await service.create_market_sector(session, body, current_user)
    await session.commit()
    return obj


@market_sector_router.get("/{id}", response_model=TaxonomyMarketSectorRead)
async def get_market_sector(
    id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    return await service.get_market_sector(session, id)


@market_sector_router.patch("/{id}", response_model=TaxonomyMarketSectorRead)
async def update_market_sector(
    id: UUID,
    body: TaxonomyMarketSectorUpdate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    obj = await service.update_market_sector(session, id, body, current_user)
    await session.commit()
    return obj


@market_sector_router.delete("/{id}", status_code=204)
async def delete_market_sector(
    id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    await service.delete_market_sector(session, id, current_user)
    await session.commit()


# ─── Regions ──────────────────────────────────────────────────────────────────

region_router = APIRouter(prefix="/taxonomy/regions", tags=["taxonomy"])


@region_router.get("", response_model=list[TaxonomyRegionRead])
async def list_regions(
    include_inactive: bool = Query(False),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    return await service.list_regions(session, include_inactive=include_inactive)


@region_router.post("", response_model=TaxonomyRegionRead, status_code=201)
async def create_region(
    body: TaxonomyRegionCreate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    obj = await service.create_region(session, body, current_user)
    await session.commit()
    return obj


@region_router.get("/{id}", response_model=TaxonomyRegionRead)
async def get_region(
    id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    return await service.get_region(session, id)


@region_router.patch("/{id}", response_model=TaxonomyRegionRead)
async def update_region(
    id: UUID,
    body: TaxonomyRegionUpdate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    obj = await service.update_region(session, id, body, current_user)
    await session.commit()
    return obj


@region_router.delete("/{id}", status_code=204)
async def delete_region(
    id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    await service.delete_region(session, id, current_user)
    await session.commit()


# ─── Rating Levels ────────────────────────────────────────────────────────────

rating_levels_router = APIRouter(prefix="/taxonomy/rating-levels", tags=["taxonomy"])


@rating_levels_router.get("", response_model=list[TaxonomyRatingLevelRead])
async def list_rating_levels(
    include_inactive: bool = Query(False),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    return await service.list_rating_levels(session, include_inactive=include_inactive)


@rating_levels_router.post("", response_model=TaxonomyRatingLevelRead, status_code=201)
async def create_rating_level(
    body: TaxonomyRatingLevelCreate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    obj = await service.create_rating_level(session, body, current_user)
    await session.commit()
    return obj


@rating_levels_router.get("/{id}", response_model=TaxonomyRatingLevelRead)
async def get_rating_level(
    id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    return await service.get_rating_level(session, id)


@rating_levels_router.patch("/{id}", response_model=TaxonomyRatingLevelRead)
async def update_rating_level(
    id: UUID,
    body: TaxonomyRatingLevelUpdate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    obj = await service.update_rating_level(session, id, body, current_user)
    await session.commit()
    return obj


@rating_levels_router.delete("/{id}", status_code=204)
async def delete_rating_level(
    id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    await service.delete_rating_level(session, id, current_user)
    await session.commit()


# ─── Dependency Types ─────────────────────────────────────────────────────────

dependency_types_router = APIRouter(prefix="/taxonomy/dependency-types", tags=["taxonomy"])


@dependency_types_router.get("", response_model=list[TaxonomyDependencyTypeRead])
async def list_dependency_types(
    include_inactive: bool = Query(False),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    return await service.list_dependency_types(session, include_inactive=include_inactive)


@dependency_types_router.post("", response_model=TaxonomyDependencyTypeRead, status_code=201)
async def create_dependency_type(
    body: TaxonomyDependencyTypeCreate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    obj = await service.create_dependency_type(session, body, current_user)
    await session.commit()
    return obj


@dependency_types_router.get("/{id}", response_model=TaxonomyDependencyTypeRead)
async def get_dependency_type(
    id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    return await service.get_dependency_type(session, id)


@dependency_types_router.patch("/{id}", response_model=TaxonomyDependencyTypeRead)
async def update_dependency_type(
    id: UUID,
    body: TaxonomyDependencyTypeUpdate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    obj = await service.update_dependency_type(session, id, body, current_user)
    await session.commit()
    return obj


@dependency_types_router.delete("/{id}", status_code=204)
async def delete_dependency_type(
    id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    await service.delete_dependency_type(session, id, current_user)
    await session.commit()


# ─── License Structures ───────────────────────────────────────────────────────

license_structure_router = APIRouter(prefix="/taxonomy/license-structures", tags=["taxonomy"])


@license_structure_router.get("", response_model=list[TaxonomyLicenseStructureRead])
async def list_license_structures(
    include_inactive: bool = Query(False),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    return await service.list_license_structures(session, include_inactive=include_inactive)


@license_structure_router.post("", response_model=TaxonomyLicenseStructureRead, status_code=201)
async def create_license_structure(
    body: TaxonomyLicenseStructureCreate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    obj = await service.create_license_structure(session, body, current_user)
    await session.commit()
    return obj


@license_structure_router.get("/{id}", response_model=TaxonomyLicenseStructureRead)
async def get_license_structure(
    id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    return await service.get_license_structure(session, id)


@license_structure_router.patch("/{id}", response_model=TaxonomyLicenseStructureRead)
async def update_license_structure(
    id: UUID,
    body: TaxonomyLicenseStructureUpdate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    obj = await service.update_license_structure(session, id, body, current_user)
    await session.commit()
    return obj


@license_structure_router.delete("/{id}", status_code=204)
async def delete_license_structure(
    id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    await service.delete_license_structure(session, id, current_user)
    await session.commit()


# ─── Regulatory Relevance ─────────────────────────────────────────────────────

regulatory_relevance_router = APIRouter(prefix="/taxonomy/regulatory-relevance", tags=["taxonomy"])


@regulatory_relevance_router.get("", response_model=list[TaxonomyRegulatoryRelevanceRead])
async def list_regulatory_relevance(
    include_inactive: bool = Query(False),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    return await service.list_regulatory_relevance(session, include_inactive=include_inactive)


@regulatory_relevance_router.post("", response_model=TaxonomyRegulatoryRelevanceRead, status_code=201)
async def create_regulatory_relevance(
    body: TaxonomyRegulatoryRelevanceCreate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    obj = await service.create_regulatory_relevance(session, body, current_user)
    await session.commit()
    return obj


@regulatory_relevance_router.get("/{id}", response_model=TaxonomyRegulatoryRelevanceRead)
async def get_regulatory_relevance(
    id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    return await service.get_regulatory_relevance(session, id)


@regulatory_relevance_router.patch("/{id}", response_model=TaxonomyRegulatoryRelevanceRead)
async def update_regulatory_relevance(
    id: UUID,
    body: TaxonomyRegulatoryRelevanceUpdate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    obj = await service.update_regulatory_relevance(session, id, body, current_user)
    await session.commit()
    return obj


@regulatory_relevance_router.delete("/{id}", status_code=204)
async def delete_regulatory_relevance(
    id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    await service.delete_regulatory_relevance(session, id, current_user)
    await session.commit()


# ─── Benchmark Accreditations ─────────────────────────────────────────────────

benchmark_accreditation_router = APIRouter(prefix="/taxonomy/benchmark-accreditations", tags=["taxonomy"])


@benchmark_accreditation_router.get("", response_model=list[TaxonomyBenchmarkAccreditationRead])
async def list_benchmark_accreditations(
    include_inactive: bool = Query(False),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    return await service.list_benchmark_accreditations(session, include_inactive=include_inactive)


@benchmark_accreditation_router.post("", response_model=TaxonomyBenchmarkAccreditationRead, status_code=201)
async def create_benchmark_accreditation(
    body: TaxonomyBenchmarkAccreditationCreate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    obj = await service.create_benchmark_accreditation(session, body, current_user)
    await session.commit()
    return obj


@benchmark_accreditation_router.get("/{id}", response_model=TaxonomyBenchmarkAccreditationRead)
async def get_benchmark_accreditation(
    id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    return await service.get_benchmark_accreditation(session, id)


@benchmark_accreditation_router.patch("/{id}", response_model=TaxonomyBenchmarkAccreditationRead)
async def update_benchmark_accreditation(
    id: UUID,
    body: TaxonomyBenchmarkAccreditationUpdate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    obj = await service.update_benchmark_accreditation(session, id, body, current_user)
    await session.commit()
    return obj


@benchmark_accreditation_router.delete("/{id}", status_code=204)
async def delete_benchmark_accreditation(
    id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    await service.delete_benchmark_accreditation(session, id, current_user)
    await session.commit()


# ─── Market Hubs ─────────────────────────────────────────────────────────────

market_hub_router = APIRouter(prefix="/taxonomy/market-hubs", tags=["taxonomy"])


@market_hub_router.get("", response_model=list[TaxonomyMarketHubRead])
async def list_market_hubs(
    include_inactive: bool = Query(False),
    domain: str | None = Query(None),
    sector: str | None = Query(None),
    hub_type: str | None = Query(None),
    region_code: str | None = Query(None),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    return await service.list_market_hubs(
        session,
        include_inactive=include_inactive,
        domain=domain,
        sector=sector,
        hub_type=hub_type,
        region_code=region_code,
    )


@market_hub_router.post("", response_model=TaxonomyMarketHubRead, status_code=201)
async def create_market_hub(
    body: TaxonomyMarketHubCreate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    obj = await service.create_market_hub(session, body, current_user)
    await session.commit()
    return obj


@market_hub_router.get("/{id}", response_model=TaxonomyMarketHubRead)
async def get_market_hub(
    id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    return await service.get_market_hub(session, id)


@market_hub_router.patch("/{id}", response_model=TaxonomyMarketHubRead)
async def update_market_hub(
    id: UUID,
    body: TaxonomyMarketHubUpdate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    obj = await service.update_market_hub(session, id, body, current_user)
    await session.commit()
    return obj


@market_hub_router.delete("/{id}", status_code=204)
async def delete_market_hub(
    id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    await service.delete_market_hub(session, id, current_user)
    await session.commit()
