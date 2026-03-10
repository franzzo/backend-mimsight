"""Service layer for all taxonomy dimensions."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BusinessRuleViolation, EntityNotFound
from app.core.security import CurrentUser
from app.domains.taxonomy import repository as repo
from app.domains.taxonomy.models import (
    TaxonomyCriticality,
    TaxonomyDeliveryMethod,
    TaxonomyEmbeddedness,
    TaxonomyPricingModel,
    TaxonomyProductCategory,
    TaxonomySegment,
    TaxonomySubsegment,
    TaxonomyUsageContext,
    TaxonomyVendorType,
)
from app.domains.taxonomy.schemas import (
    TaxonomyCriticalityCreate,
    TaxonomyCriticalityUpdate,
    TaxonomyDeliveryMethodCreate,
    TaxonomyDeliveryMethodUpdate,
    TaxonomyEmbeddednessCreate,
    TaxonomyEmbeddednessUpdate,
    TaxonomyPricingModelCreate,
    TaxonomyPricingModelUpdate,
    TaxonomyProductCategoryCreate,
    TaxonomyProductCategoryUpdate,
    TaxonomySegmentCreate,
    TaxonomySegmentUpdate,
    TaxonomySubsegmentCreate,
    TaxonomySubsegmentUpdate,
    TaxonomyUsageContextCreate,
    TaxonomyUsageContextUpdate,
    TaxonomyVendorTypeCreate,
    TaxonomyVendorTypeUpdate,
)
from app.shared.audit import write_audit_log, model_to_dict


# ─── Shared taxonomy validation helpers ──────────────────────────────────────

async def validate_taxonomy_code(
    session: AsyncSession,
    table_model,
    code: str,
    field_name: str,
) -> None:
    """Verify a single taxonomy code is active and present in the given table.

    Raises BusinessRuleViolation if not found.
    """
    invalid = await repo.validate_codes_exist(session, table_model, [code])
    if invalid:
        raise BusinessRuleViolation(
            "INVALID_TAXONOMY_CODE",
            f"{field_name} '{code}' is not a valid active taxonomy value",
        )


async def validate_taxonomy_codes(
    session: AsyncSession,
    table_model,
    codes: list[str],
    field_name: str,
) -> None:
    """Verify a list of taxonomy codes are all active and present in the given table.

    Raises BusinessRuleViolation listing all invalid codes if any are not found.
    """
    invalid = await repo.validate_codes_exist(session, table_model, codes)
    if invalid:
        raise BusinessRuleViolation(
            "INVALID_TAXONOMY_CODE",
            f"{field_name} contains invalid taxonomy values: {invalid}",
        )


def _require_platform_admin(current_user: CurrentUser, action: str) -> None:
    if current_user.role_name != "PLATFORM_ADMIN":
        raise BusinessRuleViolation(
            "PERMISSION_DENIED",
            f"{action} requires PLATFORM_ADMIN role",
        )


# ─── TaxonomySegment ─────────────────────────────────────────────────────────

async def list_segments(
    session: AsyncSession, *, include_inactive: bool = False
) -> list[TaxonomySegment]:
    return await repo.list_segments(session, include_inactive=include_inactive)


async def get_segment(session: AsyncSession, id: UUID) -> TaxonomySegment:
    obj = await repo.get_segment_by_id(session, id)
    if not obj:
        raise EntityNotFound("TaxonomySegment", id)
    return obj


async def create_segment(
    session: AsyncSession,
    data: TaxonomySegmentCreate,
    current_user: CurrentUser,
) -> TaxonomySegment:
    _require_platform_admin(current_user, "Creating taxonomy segments")
    existing = await repo.get_segment_by_code(session, data.code)
    if existing:
        raise BusinessRuleViolation(
            "DUPLICATE_TAXONOMY_CODE",
            f"A taxonomy segment with code '{data.code}' already exists",
        )
    obj = TaxonomySegment(**data.model_dump())
    obj = await repo.create_segment(session, obj)
    await write_audit_log(
        session,
        tenant_id=None,
        user_id=current_user.user_id,
        action="taxonomy_segment.create",
        entity_type="TAXONOMY_SEGMENT",
        entity_id=obj.id,
        new_values=model_to_dict(obj),
    )
    return obj


async def update_segment(
    session: AsyncSession,
    id: UUID,
    data: TaxonomySegmentUpdate,
    current_user: CurrentUser,
) -> TaxonomySegment:
    _require_platform_admin(current_user, "Updating taxonomy segments")
    obj = await get_segment(session, id)
    old = model_to_dict(obj)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return obj
    obj = await repo.update_segment(session, obj, updates)
    await write_audit_log(
        session,
        tenant_id=None,
        user_id=current_user.user_id,
        action="taxonomy_segment.update",
        entity_type="TAXONOMY_SEGMENT",
        entity_id=obj.id,
        old_values=old,
        new_values=model_to_dict(obj),
    )
    return obj


# ─── TaxonomySubsegment ──────────────────────────────────────────────────────

async def list_subsegments(
    session: AsyncSession, *, include_inactive: bool = False
) -> list[TaxonomySubsegment]:
    return await repo.list_subsegments(session, include_inactive=include_inactive)


async def get_subsegment(session: AsyncSession, id: UUID) -> TaxonomySubsegment:
    obj = await repo.get_subsegment_by_id(session, id)
    if not obj:
        raise EntityNotFound("TaxonomySubsegment", id)
    return obj


async def create_subsegment(
    session: AsyncSession,
    data: TaxonomySubsegmentCreate,
    current_user: CurrentUser,
) -> TaxonomySubsegment:
    _require_platform_admin(current_user, "Creating taxonomy subsegments")
    existing = await repo.get_subsegment_by_code(session, data.code)
    if existing:
        raise BusinessRuleViolation(
            "DUPLICATE_TAXONOMY_CODE",
            f"A taxonomy subsegment with code '{data.code}' already exists",
        )
    obj = TaxonomySubsegment(**data.model_dump())
    obj = await repo.create_subsegment(session, obj)
    await write_audit_log(
        session,
        tenant_id=None,
        user_id=current_user.user_id,
        action="taxonomy_subsegment.create",
        entity_type="TAXONOMY_SUBSEGMENT",
        entity_id=obj.id,
        new_values=model_to_dict(obj),
    )
    return obj


async def update_subsegment(
    session: AsyncSession,
    id: UUID,
    data: TaxonomySubsegmentUpdate,
    current_user: CurrentUser,
) -> TaxonomySubsegment:
    _require_platform_admin(current_user, "Updating taxonomy subsegments")
    obj = await get_subsegment(session, id)
    old = model_to_dict(obj)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return obj
    if "segment_code" in updates and updates["segment_code"] is not None:
        await validate_taxonomy_code(
            session, TaxonomySegment, updates["segment_code"], "segment_code"
        )
    obj = await repo.update_subsegment(session, obj, updates)
    await write_audit_log(
        session,
        tenant_id=None,
        user_id=current_user.user_id,
        action="taxonomy_subsegment.update",
        entity_type="TAXONOMY_SUBSEGMENT",
        entity_id=obj.id,
        old_values=old,
        new_values=model_to_dict(obj),
    )
    return obj


# ─── TaxonomyVendorType ──────────────────────────────────────────────────────

async def list_vendor_types(
    session: AsyncSession, *, include_inactive: bool = False
) -> list[TaxonomyVendorType]:
    return await repo.list_vendor_types(session, include_inactive=include_inactive)


async def get_vendor_type(session: AsyncSession, id: UUID) -> TaxonomyVendorType:
    obj = await repo.get_vendor_type_by_id(session, id)
    if not obj:
        raise EntityNotFound("TaxonomyVendorType", id)
    return obj


async def create_vendor_type(
    session: AsyncSession,
    data: TaxonomyVendorTypeCreate,
    current_user: CurrentUser,
) -> TaxonomyVendorType:
    _require_platform_admin(current_user, "Creating taxonomy vendor types")
    existing = await repo.get_vendor_type_by_code(session, data.code)
    if existing:
        raise BusinessRuleViolation(
            "DUPLICATE_TAXONOMY_CODE",
            f"A taxonomy vendor type with code '{data.code}' already exists",
        )
    obj = TaxonomyVendorType(**data.model_dump())
    obj = await repo.create_vendor_type(session, obj)
    await write_audit_log(
        session,
        tenant_id=None,
        user_id=current_user.user_id,
        action="taxonomy_vendor_type.create",
        entity_type="TAXONOMY_VENDOR_TYPE",
        entity_id=obj.id,
        new_values=model_to_dict(obj),
    )
    return obj


async def update_vendor_type(
    session: AsyncSession,
    id: UUID,
    data: TaxonomyVendorTypeUpdate,
    current_user: CurrentUser,
) -> TaxonomyVendorType:
    _require_platform_admin(current_user, "Updating taxonomy vendor types")
    obj = await get_vendor_type(session, id)
    old = model_to_dict(obj)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return obj
    obj = await repo.update_vendor_type(session, obj, updates)
    await write_audit_log(
        session,
        tenant_id=None,
        user_id=current_user.user_id,
        action="taxonomy_vendor_type.update",
        entity_type="TAXONOMY_VENDOR_TYPE",
        entity_id=obj.id,
        old_values=old,
        new_values=model_to_dict(obj),
    )
    return obj


# ─── TaxonomyProductCategory ─────────────────────────────────────────────────

async def list_product_categories(
    session: AsyncSession, *, include_inactive: bool = False
) -> list[TaxonomyProductCategory]:
    return await repo.list_product_categories(session, include_inactive=include_inactive)


async def get_product_category(session: AsyncSession, id: UUID) -> TaxonomyProductCategory:
    obj = await repo.get_product_category_by_id(session, id)
    if not obj:
        raise EntityNotFound("TaxonomyProductCategory", id)
    return obj


async def create_product_category(
    session: AsyncSession,
    data: TaxonomyProductCategoryCreate,
    current_user: CurrentUser,
) -> TaxonomyProductCategory:
    _require_platform_admin(current_user, "Creating taxonomy product categories")
    existing = await repo.get_product_category_by_code(session, data.code)
    if existing:
        raise BusinessRuleViolation(
            "DUPLICATE_TAXONOMY_CODE",
            f"A taxonomy product category with code '{data.code}' already exists",
        )
    obj = TaxonomyProductCategory(**data.model_dump())
    obj = await repo.create_product_category(session, obj)
    await write_audit_log(
        session,
        tenant_id=None,
        user_id=current_user.user_id,
        action="taxonomy_product_category.create",
        entity_type="TAXONOMY_PRODUCT_CATEGORY",
        entity_id=obj.id,
        new_values=model_to_dict(obj),
    )
    return obj


async def update_product_category(
    session: AsyncSession,
    id: UUID,
    data: TaxonomyProductCategoryUpdate,
    current_user: CurrentUser,
) -> TaxonomyProductCategory:
    _require_platform_admin(current_user, "Updating taxonomy product categories")
    obj = await get_product_category(session, id)
    old = model_to_dict(obj)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return obj
    obj = await repo.update_product_category(session, obj, updates)
    await write_audit_log(
        session,
        tenant_id=None,
        user_id=current_user.user_id,
        action="taxonomy_product_category.update",
        entity_type="TAXONOMY_PRODUCT_CATEGORY",
        entity_id=obj.id,
        old_values=old,
        new_values=model_to_dict(obj),
    )
    return obj


# ─── TaxonomyDeliveryMethod ───────────────────────────────────────────────────

async def list_delivery_methods(
    session: AsyncSession, *, include_inactive: bool = False
) -> list[TaxonomyDeliveryMethod]:
    return await repo.list_delivery_methods(session, include_inactive=include_inactive)


async def get_delivery_method(session: AsyncSession, id: UUID) -> TaxonomyDeliveryMethod:
    obj = await repo.get_delivery_method_by_id(session, id)
    if not obj:
        raise EntityNotFound("TaxonomyDeliveryMethod", id)
    return obj


async def create_delivery_method(
    session: AsyncSession,
    data: TaxonomyDeliveryMethodCreate,
    current_user: CurrentUser,
) -> TaxonomyDeliveryMethod:
    _require_platform_admin(current_user, "Creating taxonomy delivery methods")
    existing = await repo.get_delivery_method_by_code(session, data.code)
    if existing:
        raise BusinessRuleViolation(
            "DUPLICATE_TAXONOMY_CODE",
            f"A taxonomy delivery method with code '{data.code}' already exists",
        )
    obj = TaxonomyDeliveryMethod(**data.model_dump())
    obj = await repo.create_delivery_method(session, obj)
    await write_audit_log(
        session,
        tenant_id=None,
        user_id=current_user.user_id,
        action="taxonomy_delivery_method.create",
        entity_type="TAXONOMY_DELIVERY_METHOD",
        entity_id=obj.id,
        new_values=model_to_dict(obj),
    )
    return obj


async def update_delivery_method(
    session: AsyncSession,
    id: UUID,
    data: TaxonomyDeliveryMethodUpdate,
    current_user: CurrentUser,
) -> TaxonomyDeliveryMethod:
    _require_platform_admin(current_user, "Updating taxonomy delivery methods")
    obj = await get_delivery_method(session, id)
    old = model_to_dict(obj)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return obj
    obj = await repo.update_delivery_method(session, obj, updates)
    await write_audit_log(
        session,
        tenant_id=None,
        user_id=current_user.user_id,
        action="taxonomy_delivery_method.update",
        entity_type="TAXONOMY_DELIVERY_METHOD",
        entity_id=obj.id,
        old_values=old,
        new_values=model_to_dict(obj),
    )
    return obj


# ─── TaxonomyPricingModel ─────────────────────────────────────────────────────

async def list_pricing_models(
    session: AsyncSession, *, include_inactive: bool = False
) -> list[TaxonomyPricingModel]:
    return await repo.list_pricing_models(session, include_inactive=include_inactive)


async def get_pricing_model(session: AsyncSession, id: UUID) -> TaxonomyPricingModel:
    obj = await repo.get_pricing_model_by_id(session, id)
    if not obj:
        raise EntityNotFound("TaxonomyPricingModel", id)
    return obj


async def create_pricing_model(
    session: AsyncSession,
    data: TaxonomyPricingModelCreate,
    current_user: CurrentUser,
) -> TaxonomyPricingModel:
    _require_platform_admin(current_user, "Creating taxonomy pricing models")
    existing = await repo.get_pricing_model_by_code(session, data.code)
    if existing:
        raise BusinessRuleViolation(
            "DUPLICATE_TAXONOMY_CODE",
            f"A taxonomy pricing model with code '{data.code}' already exists",
        )
    obj = TaxonomyPricingModel(**data.model_dump())
    obj = await repo.create_pricing_model(session, obj)
    await write_audit_log(
        session,
        tenant_id=None,
        user_id=current_user.user_id,
        action="taxonomy_pricing_model.create",
        entity_type="TAXONOMY_PRICING_MODEL",
        entity_id=obj.id,
        new_values=model_to_dict(obj),
    )
    return obj


async def update_pricing_model(
    session: AsyncSession,
    id: UUID,
    data: TaxonomyPricingModelUpdate,
    current_user: CurrentUser,
) -> TaxonomyPricingModel:
    _require_platform_admin(current_user, "Updating taxonomy pricing models")
    obj = await get_pricing_model(session, id)
    old = model_to_dict(obj)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return obj
    obj = await repo.update_pricing_model(session, obj, updates)
    await write_audit_log(
        session,
        tenant_id=None,
        user_id=current_user.user_id,
        action="taxonomy_pricing_model.update",
        entity_type="TAXONOMY_PRICING_MODEL",
        entity_id=obj.id,
        old_values=old,
        new_values=model_to_dict(obj),
    )
    return obj


# ─── TaxonomyCriticality ──────────────────────────────────────────────────────

async def list_criticalities(
    session: AsyncSession, *, include_inactive: bool = False
) -> list[TaxonomyCriticality]:
    return await repo.list_criticalities(session, include_inactive=include_inactive)


async def get_criticality(session: AsyncSession, id: UUID) -> TaxonomyCriticality:
    obj = await repo.get_criticality_by_id(session, id)
    if not obj:
        raise EntityNotFound("TaxonomyCriticality", id)
    return obj


async def create_criticality(
    session: AsyncSession,
    data: TaxonomyCriticalityCreate,
    current_user: CurrentUser,
) -> TaxonomyCriticality:
    _require_platform_admin(current_user, "Creating taxonomy criticalities")
    existing = await repo.get_criticality_by_code(session, data.code)
    if existing:
        raise BusinessRuleViolation(
            "DUPLICATE_TAXONOMY_CODE",
            f"A taxonomy criticality with code '{data.code}' already exists",
        )
    obj = TaxonomyCriticality(**data.model_dump())
    obj = await repo.create_criticality(session, obj)
    await write_audit_log(
        session,
        tenant_id=None,
        user_id=current_user.user_id,
        action="taxonomy_criticality.create",
        entity_type="TAXONOMY_CRITICALITY",
        entity_id=obj.id,
        new_values=model_to_dict(obj),
    )
    return obj


async def update_criticality(
    session: AsyncSession,
    id: UUID,
    data: TaxonomyCriticalityUpdate,
    current_user: CurrentUser,
) -> TaxonomyCriticality:
    _require_platform_admin(current_user, "Updating taxonomy criticalities")
    obj = await get_criticality(session, id)
    old = model_to_dict(obj)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return obj
    obj = await repo.update_criticality(session, obj, updates)
    await write_audit_log(
        session,
        tenant_id=None,
        user_id=current_user.user_id,
        action="taxonomy_criticality.update",
        entity_type="TAXONOMY_CRITICALITY",
        entity_id=obj.id,
        old_values=old,
        new_values=model_to_dict(obj),
    )
    return obj


# ─── TaxonomyEmbeddedness ─────────────────────────────────────────────────────

async def list_embeddedness_indicators(
    session: AsyncSession, *, include_inactive: bool = False
) -> list[TaxonomyEmbeddedness]:
    return await repo.list_embeddedness_indicators(session, include_inactive=include_inactive)


async def get_embeddedness(session: AsyncSession, id: UUID) -> TaxonomyEmbeddedness:
    obj = await repo.get_embeddedness_by_id(session, id)
    if not obj:
        raise EntityNotFound("TaxonomyEmbeddedness", id)
    return obj


async def create_embeddedness(
    session: AsyncSession,
    data: TaxonomyEmbeddednessCreate,
    current_user: CurrentUser,
) -> TaxonomyEmbeddedness:
    _require_platform_admin(current_user, "Creating taxonomy embeddedness indicators")
    existing = await repo.get_embeddedness_by_code(session, data.code)
    if existing:
        raise BusinessRuleViolation(
            "DUPLICATE_TAXONOMY_CODE",
            f"A taxonomy embeddedness indicator with code '{data.code}' already exists",
        )
    obj = TaxonomyEmbeddedness(**data.model_dump())
    obj = await repo.create_embeddedness(session, obj)
    await write_audit_log(
        session,
        tenant_id=None,
        user_id=current_user.user_id,
        action="taxonomy_embeddedness.create",
        entity_type="TAXONOMY_EMBEDDEDNESS",
        entity_id=obj.id,
        new_values=model_to_dict(obj),
    )
    return obj


async def update_embeddedness(
    session: AsyncSession,
    id: UUID,
    data: TaxonomyEmbeddednessUpdate,
    current_user: CurrentUser,
) -> TaxonomyEmbeddedness:
    _require_platform_admin(current_user, "Updating taxonomy embeddedness indicators")
    obj = await get_embeddedness(session, id)
    old = model_to_dict(obj)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return obj
    obj = await repo.update_embeddedness(session, obj, updates)
    await write_audit_log(
        session,
        tenant_id=None,
        user_id=current_user.user_id,
        action="taxonomy_embeddedness.update",
        entity_type="TAXONOMY_EMBEDDEDNESS",
        entity_id=obj.id,
        old_values=old,
        new_values=model_to_dict(obj),
    )
    return obj


# ─── TaxonomyUsageContext ─────────────────────────────────────────────────────

async def list_usage_contexts(
    session: AsyncSession, *, include_inactive: bool = False
) -> list[TaxonomyUsageContext]:
    return await repo.list_usage_contexts(session, include_inactive=include_inactive)


async def get_usage_context(session: AsyncSession, id: UUID) -> TaxonomyUsageContext:
    obj = await repo.get_usage_context_by_id(session, id)
    if not obj:
        raise EntityNotFound("TaxonomyUsageContext", id)
    return obj


async def create_usage_context(
    session: AsyncSession,
    data: TaxonomyUsageContextCreate,
    current_user: CurrentUser,
) -> TaxonomyUsageContext:
    _require_platform_admin(current_user, "Creating taxonomy usage contexts")
    existing = await repo.get_usage_context_by_code(session, data.code)
    if existing:
        raise BusinessRuleViolation(
            "DUPLICATE_TAXONOMY_CODE",
            f"A taxonomy usage context with code '{data.code}' already exists",
        )
    obj = TaxonomyUsageContext(**data.model_dump())
    obj = await repo.create_usage_context(session, obj)
    await write_audit_log(
        session,
        tenant_id=None,
        user_id=current_user.user_id,
        action="taxonomy_usage_context.create",
        entity_type="TAXONOMY_USAGE_CONTEXT",
        entity_id=obj.id,
        new_values=model_to_dict(obj),
    )
    return obj


async def update_usage_context(
    session: AsyncSession,
    id: UUID,
    data: TaxonomyUsageContextUpdate,
    current_user: CurrentUser,
) -> TaxonomyUsageContext:
    _require_platform_admin(current_user, "Updating taxonomy usage contexts")
    obj = await get_usage_context(session, id)
    old = model_to_dict(obj)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return obj
    obj = await repo.update_usage_context(session, obj, updates)
    await write_audit_log(
        session,
        tenant_id=None,
        user_id=current_user.user_id,
        action="taxonomy_usage_context.update",
        entity_type="TAXONOMY_USAGE_CONTEXT",
        entity_id=obj.id,
        old_values=old,
        new_values=model_to_dict(obj),
    )
    return obj
