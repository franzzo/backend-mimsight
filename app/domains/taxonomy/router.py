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
    TaxonomyCriticalityCreate,
    TaxonomyCriticalityRead,
    TaxonomyCriticalityUpdate,
    TaxonomyDeliveryMethodCreate,
    TaxonomyDeliveryMethodRead,
    TaxonomyDeliveryMethodUpdate,
    TaxonomyEmbeddednessCreate,
    TaxonomyEmbeddednessRead,
    TaxonomyEmbeddednessUpdate,
    TaxonomyPricingModelCreate,
    TaxonomyPricingModelRead,
    TaxonomyPricingModelUpdate,
    TaxonomyProductCategoryCreate,
    TaxonomyProductCategoryRead,
    TaxonomyProductCategoryUpdate,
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


# ─── Vendor Types ─────────────────────────────────────────────────────────────

vendor_type_router = APIRouter(prefix="/taxonomy/vendor-types", tags=["taxonomy"])


@vendor_type_router.get("", response_model=list[TaxonomyCategoryRead])
async def list_vendor_types(
    include_inactive: bool = Query(False),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    return await service.list_vendor_types(session, include_inactive=include_inactive)


@vendor_type_router.post("", response_model=TaxonomyCategoryRead, status_code=201)
async def create_vendor_type(
    body: TaxonomyCategoryCreate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    obj = await service.create_vendor_type(session, body, current_user)
    await session.commit()
    return obj


@vendor_type_router.get("/{id}", response_model=TaxonomyCategoryRead)
async def get_vendor_type(
    id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    return await service.get_vendor_type(session, id)


@vendor_type_router.patch("/{id}", response_model=TaxonomyCategoryRead)
async def update_vendor_type(
    id: UUID,
    body: TaxonomyCategoryUpdate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    obj = await service.update_vendor_type(session, id, body, current_user)
    await session.commit()
    return obj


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
