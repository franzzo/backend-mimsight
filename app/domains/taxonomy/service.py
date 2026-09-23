"""Service layer for all taxonomy dimensions."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BusinessRuleViolation, DomainException, EntityNotFound
from app.core.security import CurrentUser
from app.domains.taxonomy import repository as repo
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
    TaxonomyMarketSector,
    TaxonomyMarketHub,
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
from app.domains.taxonomy.schemas import (
    TaxonomyBenchmarkAccreditationCreate,
    TaxonomyBenchmarkAccreditationUpdate,
    TaxonomyCapabilityCreate,
    TaxonomyCapabilityUpdate,
    TaxonomyCriticalityCreate,
    TaxonomyCriticalityUpdate,
    TaxonomyDataTypeCreate,
    TaxonomyDataTypeUpdate,
    TaxonomyDependencyTypeCreate,
    TaxonomyDependencyTypeUpdate,
    TaxonomyDeliveryMethodCreate,
    TaxonomyDeliveryMethodUpdate,
    TaxonomyEmbeddednessCreate,
    TaxonomyEmbeddednessUpdate,
    TaxonomyLicenseStructureCreate,
    TaxonomyLicenseStructureUpdate,
    TaxonomyMarketSectorCreate,
    TaxonomyMarketSectorUpdate,
    TaxonomyPricingModelCreate,
    TaxonomyPricingModelUpdate,
    TaxonomyProductCategoryCreate,
    TaxonomyProductCategoryUpdate,
    TaxonomyRatingLevelCreate,
    TaxonomyRatingLevelUpdate,
    TaxonomyRegionCreate,
    TaxonomyRegionUpdate,
    TaxonomyRegulatoryRelevanceCreate,
    TaxonomyRegulatoryRelevanceUpdate,
    TaxonomySegmentCreate,
    TaxonomySegmentUpdate,
    TaxonomySubsegmentCreate,
    TaxonomySubsegmentUpdate,
    TaxonomyUpdateFrequencyCreate,
    TaxonomyUpdateFrequencyUpdate,
    TaxonomyUsageContextCreate,
    TaxonomyUsageContextUpdate,
    TaxonomyCategoryCreate,
    TaxonomyCategoryUpdate,
    TaxonomyMarketHubCreate,
    TaxonomyMarketHubUpdate,
)

# NOTE: write_audit_log is intentionally omitted here.
# Taxonomy is platform-scoped (no tenant_id). The tenant-scoped audit_logs
# table cannot record platform admin actions. A dedicated platform_audit_logs
# table is deferred — tracked in Technical-debt.md.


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


async def _guard_deactivation(
    session: AsyncSession,
    dimension: str,
    obj: object,
    updates: dict,
) -> None:
    """Block deactivation of a taxonomy code that is referenced by catalogue data."""
    if updates.get("is_active") is not False:
        return
    if not getattr(obj, "is_active", True):
        return  # already inactive
    from app.shared.reference_checks import check_taxonomy_code_references
    refs = await check_taxonomy_code_references(session, dimension, obj.code)
    if refs:
        ref_summary = "; ".join(
            f"{r['table']}.{r['column']} ({r['count']} rows)" for r in refs
        )
        raise BusinessRuleViolation(
            "TAXONOMY_CODE_IN_USE",
            f"Cannot deactivate {dimension} code '{obj.code}' — referenced by: {ref_summary}",
            references=refs,
        )


async def _guard_deletion(
    session: AsyncSession,
    dimension: str,
    obj: object,
) -> None:
    """Block hard deletion of a taxonomy code that is referenced by catalogue data.

    Unlike _guard_deactivation, this always checks — deletion removes the row
    entirely regardless of its current is_active state, so an already-inactive
    code (e.g. HYBRID_DATA_VENDOR, still referenced by 5 vendors in prod) must
    still be blocked from deletion.
    """
    from app.shared.reference_checks import check_taxonomy_code_references
    refs = await check_taxonomy_code_references(session, dimension, obj.code)
    if refs:
        ref_summary = "; ".join(
            f"{r['table']}.{r['column']} ({r['count']} rows)" for r in refs
        )
        raise BusinessRuleViolation(
            "TAXONOMY_CODE_IN_USE",
            f"Cannot delete {dimension} code '{obj.code}' — referenced by: {ref_summary}",
            references=refs,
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
    return await repo.create_segment(session, obj)


async def update_segment(
    session: AsyncSession,
    id: UUID,
    data: TaxonomySegmentUpdate,
    current_user: CurrentUser,
) -> TaxonomySegment:
    _require_platform_admin(current_user, "Updating taxonomy segments")
    obj = await get_segment(session, id)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return obj
    await _guard_deactivation(session, "segments", obj, updates)
    return await repo.update_segment(session, obj, updates)


async def delete_segment(session: AsyncSession, id: UUID, current_user: CurrentUser) -> None:
    _require_platform_admin(current_user, "Deleting taxonomy segments")
    obj = await get_segment(session, id)
    await _guard_deletion(session, "segments", obj)
    await repo.hard_delete(session, obj)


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
    return await repo.create_subsegment(session, obj)


async def update_subsegment(
    session: AsyncSession,
    id: UUID,
    data: TaxonomySubsegmentUpdate,
    current_user: CurrentUser,
) -> TaxonomySubsegment:
    _require_platform_admin(current_user, "Updating taxonomy subsegments")
    obj = await get_subsegment(session, id)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return obj
    await _guard_deactivation(session, "subsegments", obj, updates)
    if "segment_code" in updates and updates["segment_code"] is not None:
        await validate_taxonomy_code(
            session, TaxonomySegment, updates["segment_code"], "segment_code"
        )
    return await repo.update_subsegment(session, obj, updates)


async def delete_subsegment(session: AsyncSession, id: UUID, current_user: CurrentUser) -> None:
    _require_platform_admin(current_user, "Deleting taxonomy subsegments")
    obj = await get_subsegment(session, id)
    await _guard_deletion(session, "subsegments", obj)
    await repo.hard_delete(session, obj)


# ─── TaxonomyCategory ──────────────────────────────────────────────────────

async def list_vendor_categories(
    session: AsyncSession, *, include_inactive: bool = False
) -> list[TaxonomyCategory]:
    return await repo.list_vendor_categories(session, include_inactive=include_inactive)


async def get_vendor_category(session: AsyncSession, id: UUID) -> TaxonomyCategory:
    obj = await repo.get_vendor_category_by_id(session, id)
    if not obj:
        raise EntityNotFound("TaxonomyCategory", id)
    return obj


async def create_vendor_category(
    session: AsyncSession,
    data: TaxonomyCategoryCreate,
    current_user: CurrentUser,
) -> TaxonomyCategory:
    _require_platform_admin(current_user, "Creating taxonomy vendor types")
    existing = await repo.get_vendor_category_by_code(session, data.code)
    if existing:
        raise BusinessRuleViolation(
            "DUPLICATE_TAXONOMY_CODE",
            f"A taxonomy vendor type with code '{data.code}' already exists",
        )
    obj = TaxonomyCategory(**data.model_dump())
    return await repo.create_vendor_category(session, obj)


async def update_vendor_category(
    session: AsyncSession,
    id: UUID,
    data: TaxonomyCategoryUpdate,
    current_user: CurrentUser,
) -> TaxonomyCategory:
    _require_platform_admin(current_user, "Updating taxonomy vendor types")
    obj = await get_vendor_category(session, id)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return obj
    await _guard_deactivation(session, "vendor_categories", obj, updates)
    return await repo.update_vendor_category(session, obj, updates)


async def delete_vendor_category(session: AsyncSession, id: UUID, current_user: CurrentUser) -> None:
    _require_platform_admin(current_user, "Deleting taxonomy vendor types")
    obj = await get_vendor_category(session, id)
    await _guard_deletion(session, "vendor_categories", obj)
    await repo.hard_delete(session, obj)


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
    return await repo.create_product_category(session, obj)


async def update_product_category(
    session: AsyncSession,
    id: UUID,
    data: TaxonomyProductCategoryUpdate,
    current_user: CurrentUser,
) -> TaxonomyProductCategory:
    _require_platform_admin(current_user, "Updating taxonomy product categories")
    obj = await get_product_category(session, id)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return obj
    await _guard_deactivation(session, "product_categories", obj, updates)
    return await repo.update_product_category(session, obj, updates)


async def delete_product_category(session: AsyncSession, id: UUID, current_user: CurrentUser) -> None:
    _require_platform_admin(current_user, "Deleting taxonomy product categories")
    obj = await get_product_category(session, id)
    await _guard_deletion(session, "product_categories", obj)
    await repo.hard_delete(session, obj)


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
    return await repo.create_delivery_method(session, obj)


async def update_delivery_method(
    session: AsyncSession,
    id: UUID,
    data: TaxonomyDeliveryMethodUpdate,
    current_user: CurrentUser,
) -> TaxonomyDeliveryMethod:
    _require_platform_admin(current_user, "Updating taxonomy delivery methods")
    obj = await get_delivery_method(session, id)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return obj
    await _guard_deactivation(session, "delivery_methods", obj, updates)
    return await repo.update_delivery_method(session, obj, updates)


async def delete_delivery_method(session: AsyncSession, id: UUID, current_user: CurrentUser) -> None:
    _require_platform_admin(current_user, "Deleting taxonomy delivery methods")
    obj = await get_delivery_method(session, id)
    await _guard_deletion(session, "delivery_methods", obj)
    await repo.hard_delete(session, obj)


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
    return await repo.create_pricing_model(session, obj)


async def update_pricing_model(
    session: AsyncSession,
    id: UUID,
    data: TaxonomyPricingModelUpdate,
    current_user: CurrentUser,
) -> TaxonomyPricingModel:
    _require_platform_admin(current_user, "Updating taxonomy pricing models")
    obj = await get_pricing_model(session, id)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return obj
    await _guard_deactivation(session, "pricing_models", obj, updates)
    return await repo.update_pricing_model(session, obj, updates)


async def delete_pricing_model(session: AsyncSession, id: UUID, current_user: CurrentUser) -> None:
    _require_platform_admin(current_user, "Deleting taxonomy pricing models")
    obj = await get_pricing_model(session, id)
    await _guard_deletion(session, "pricing_models", obj)
    await repo.hard_delete(session, obj)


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
    return await repo.create_criticality(session, obj)


async def update_criticality(
    session: AsyncSession,
    id: UUID,
    data: TaxonomyCriticalityUpdate,
    current_user: CurrentUser,
) -> TaxonomyCriticality:
    _require_platform_admin(current_user, "Updating taxonomy criticalities")
    obj = await get_criticality(session, id)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return obj
    await _guard_deactivation(session, "criticalities", obj, updates)
    result = await repo.update_criticality(session, obj, updates)
    # Scoring weight change invalidates all tenants' risk scores
    if "numeric_value" in updates:
        await _enqueue_recompute_all_tenants(session)
    return result


async def delete_criticality(session: AsyncSession, id: UUID, current_user: CurrentUser) -> None:
    _require_platform_admin(current_user, "Deleting taxonomy criticalities")
    obj = await get_criticality(session, id)
    await _guard_deletion(session, "criticalities", obj)
    await repo.hard_delete(session, obj)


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
    return await repo.create_embeddedness(session, obj)


async def update_embeddedness(
    session: AsyncSession,
    id: UUID,
    data: TaxonomyEmbeddednessUpdate,
    current_user: CurrentUser,
) -> TaxonomyEmbeddedness:
    _require_platform_admin(current_user, "Updating taxonomy embeddedness indicators")
    obj = await get_embeddedness(session, id)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return obj
    await _guard_deactivation(session, "embeddedness_indicators", obj, updates)
    result = await repo.update_embeddedness(session, obj, updates)
    # Scoring weight change invalidates all tenants' embeddedness scores
    if "numeric_value" in updates:
        await _enqueue_recompute_all_tenants(session)
    return result


async def delete_embeddedness(session: AsyncSession, id: UUID, current_user: CurrentUser) -> None:
    _require_platform_admin(current_user, "Deleting taxonomy embeddedness indicators")
    obj = await get_embeddedness(session, id)
    await _guard_deletion(session, "embeddedness_indicators", obj)
    await repo.hard_delete(session, obj)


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
    return await repo.create_usage_context(session, obj)


async def update_usage_context(
    session: AsyncSession,
    id: UUID,
    data: TaxonomyUsageContextUpdate,
    current_user: CurrentUser,
) -> TaxonomyUsageContext:
    _require_platform_admin(current_user, "Updating taxonomy usage contexts")
    obj = await get_usage_context(session, id)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return obj
    await _guard_deactivation(session, "usage_contexts", obj, updates)
    return await repo.update_usage_context(session, obj, updates)


async def delete_usage_context(session: AsyncSession, id: UUID, current_user: CurrentUser) -> None:
    _require_platform_admin(current_user, "Deleting taxonomy usage contexts")
    obj = await get_usage_context(session, id)
    await _guard_deletion(session, "usage_contexts", obj)
    await repo.hard_delete(session, obj)


# ─── TaxonomyUpdateFrequency ──────────────────────────────────────────────────

async def list_update_frequencies(
    session: AsyncSession, *, include_inactive: bool = False
) -> list[TaxonomyUpdateFrequency]:
    return await repo.list_update_frequencies(session, include_inactive=include_inactive)


async def get_update_frequency(session: AsyncSession, id: UUID) -> TaxonomyUpdateFrequency:
    obj = await repo.get_update_frequency_by_id(session, id)
    if not obj:
        raise EntityNotFound("TaxonomyUpdateFrequency", id)
    return obj


async def create_update_frequency(
    session: AsyncSession,
    data: TaxonomyUpdateFrequencyCreate,
    current_user: CurrentUser,
) -> TaxonomyUpdateFrequency:
    _require_platform_admin(current_user, "Creating taxonomy update frequencies")
    existing = await repo.get_update_frequency_by_code(session, data.code)
    if existing:
        raise BusinessRuleViolation(
            "DUPLICATE_TAXONOMY_CODE",
            f"A taxonomy update frequency with code '{data.code}' already exists",
        )
    obj = TaxonomyUpdateFrequency(**data.model_dump())
    return await repo.create_update_frequency(session, obj)


async def update_update_frequency(
    session: AsyncSession,
    id: UUID,
    data: TaxonomyUpdateFrequencyUpdate,
    current_user: CurrentUser,
) -> TaxonomyUpdateFrequency:
    _require_platform_admin(current_user, "Updating taxonomy update frequencies")
    obj = await get_update_frequency(session, id)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return obj
    await _guard_deactivation(session, "update_frequencies", obj, updates)
    return await repo.update_update_frequency(session, obj, updates)


async def delete_update_frequency(session: AsyncSession, id: UUID, current_user: CurrentUser) -> None:
    _require_platform_admin(current_user, "Deleting taxonomy update frequencies")
    obj = await get_update_frequency(session, id)
    await _guard_deletion(session, "update_frequencies", obj)
    await repo.hard_delete(session, obj)


# ─── TaxonomyDataType ────────────────────────────────────────────────────────

async def list_data_types(
    session: AsyncSession, *, include_inactive: bool = False
) -> list[TaxonomyDataType]:
    return await repo.list_data_types(session, include_inactive=include_inactive)


async def get_data_type(session: AsyncSession, id: UUID) -> TaxonomyDataType:
    obj = await repo.get_data_type_by_id(session, id)
    if not obj:
        raise EntityNotFound("TaxonomyDataType", id)
    return obj


async def create_data_type(
    session: AsyncSession,
    data: TaxonomyDataTypeCreate,
    current_user: CurrentUser,
) -> TaxonomyDataType:
    _require_platform_admin(current_user, "Creating taxonomy data types")
    existing = await repo.get_data_type_by_code(session, data.code)
    if existing:
        raise BusinessRuleViolation(
            "DUPLICATE_TAXONOMY_CODE",
            f"A taxonomy data type with code '{data.code}' already exists",
        )
    obj = TaxonomyDataType(**data.model_dump())
    return await repo.create_data_type(session, obj)


async def update_data_type(
    session: AsyncSession,
    id: UUID,
    data: TaxonomyDataTypeUpdate,
    current_user: CurrentUser,
) -> TaxonomyDataType:
    from app.shared.reference_checks import check_reference_data_references
    _require_platform_admin(current_user, "Updating taxonomy data types")
    obj = await get_data_type(session, id)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return obj
    if updates.get("is_active") is False and obj.is_active:
        refs = await check_reference_data_references(session, "data_type", obj.data_type_id)
        if refs:
            details = "; ".join(f"{r['table']}.{r['column']}: {r['count']} rows" for r in refs)
            raise DomainException(
                f"Cannot deactivate data type '{obj.code}': still referenced by {details}"
            )
    return await repo.update_data_type(session, obj, updates)


async def delete_data_type(session: AsyncSession, id: UUID, current_user: CurrentUser) -> None:
    from app.shared.reference_checks import check_reference_data_references
    _require_platform_admin(current_user, "Deleting taxonomy data types")
    obj = await get_data_type(session, id)
    refs = await check_reference_data_references(session, "data_type", obj.data_type_id)
    if refs:
        details = "; ".join(f"{r['table']}.{r['column']}: {r['count']} rows" for r in refs)
        raise DomainException(
            f"Cannot delete data type '{obj.code}': still referenced by {details}"
        )
    await repo.hard_delete(session, obj)


# ─── TaxonomyMarketSector ─────────────────────────────────────────────────────

async def list_market_sectors(
    session: AsyncSession, *, include_inactive: bool = False
) -> list[TaxonomyMarketSector]:
    return await repo.list_market_sectors(session, include_inactive=include_inactive)


async def get_market_sector(session: AsyncSession, id: UUID) -> TaxonomyMarketSector:
    obj = await repo.get_market_sector_by_id(session, id)
    if not obj:
        raise EntityNotFound("TaxonomyMarketSector", id)
    return obj


async def create_market_sector(
    session: AsyncSession,
    data: TaxonomyMarketSectorCreate,
    current_user: CurrentUser,
) -> TaxonomyMarketSector:
    _require_platform_admin(current_user, "Creating taxonomy market sectors")
    existing = await repo.get_market_sector_by_code(session, data.code)
    if existing:
        raise BusinessRuleViolation(
            "DUPLICATE_TAXONOMY_CODE",
            f"A taxonomy market sector with code '{data.code}' already exists",
        )
    obj = TaxonomyMarketSector(**data.model_dump())
    return await repo.create_market_sector(session, obj)


async def update_market_sector(
    session: AsyncSession,
    id: UUID,
    data: TaxonomyMarketSectorUpdate,
    current_user: CurrentUser,
) -> TaxonomyMarketSector:
    _require_platform_admin(current_user, "Updating taxonomy market sectors")
    obj = await get_market_sector(session, id)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return obj
    await _guard_deactivation(session, "market_sectors", obj, updates)
    return await repo.update_market_sector(session, obj, updates)


async def delete_market_sector(session: AsyncSession, id: UUID, current_user: CurrentUser) -> None:
    _require_platform_admin(current_user, "Deleting taxonomy market sectors")
    obj = await get_market_sector(session, id)
    await _guard_deletion(session, "market_sectors", obj)
    await repo.hard_delete(session, obj)


# ─── TaxonomyRegion ───────────────────────────────────────────────────────────

async def list_regions(
    session: AsyncSession, *, include_inactive: bool = False
) -> list[TaxonomyRegion]:
    return await repo.list_regions(session, include_inactive=include_inactive)


async def get_region(session: AsyncSession, id: UUID) -> TaxonomyRegion:
    obj = await repo.get_region_by_id(session, id)
    if not obj:
        raise EntityNotFound("TaxonomyRegion", id)
    return obj


async def create_region(
    session: AsyncSession,
    data: TaxonomyRegionCreate,
    current_user: CurrentUser,
) -> TaxonomyRegion:
    _require_platform_admin(current_user, "Creating taxonomy regions")
    existing = await repo.get_region_by_code(session, data.code)
    if existing:
        raise BusinessRuleViolation(
            "DUPLICATE_TAXONOMY_CODE",
            f"A taxonomy region with code '{data.code}' already exists",
        )
    obj = TaxonomyRegion(**data.model_dump())
    return await repo.create_region(session, obj)


async def update_region(
    session: AsyncSession,
    id: UUID,
    data: TaxonomyRegionUpdate,
    current_user: CurrentUser,
) -> TaxonomyRegion:
    _require_platform_admin(current_user, "Updating taxonomy regions")
    obj = await get_region(session, id)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return obj
    await _guard_deactivation(session, "regions", obj, updates)
    return await repo.update_region(session, obj, updates)


async def delete_region(session: AsyncSession, id: UUID, current_user: CurrentUser) -> None:
    _require_platform_admin(current_user, "Deleting taxonomy regions")
    obj = await get_region(session, id)
    await _guard_deletion(session, "regions", obj)
    await repo.hard_delete(session, obj)


# ─── TaxonomyDependencyType ───────────────────────────────────────────────────

async def list_dependency_types(
    session: AsyncSession, *, include_inactive: bool = False
) -> list[TaxonomyDependencyType]:
    return await repo.list_dependency_types(session, include_inactive=include_inactive)


async def get_dependency_type(session: AsyncSession, id: UUID) -> TaxonomyDependencyType:
    obj = await repo.get_dependency_type_by_id(session, id)
    if not obj:
        raise EntityNotFound("TaxonomyDependencyType", id)
    return obj


async def create_dependency_type(
    session: AsyncSession,
    data: TaxonomyDependencyTypeCreate,
    current_user: CurrentUser,
) -> TaxonomyDependencyType:
    _require_platform_admin(current_user, "Creating taxonomy dependency types")
    existing = await repo.get_dependency_type_by_code(session, data.code)
    if existing:
        raise BusinessRuleViolation(
            "DUPLICATE_TAXONOMY_CODE",
            f"A taxonomy dependency type with code '{data.code}' already exists",
        )
    obj = TaxonomyDependencyType(**data.model_dump())
    return await repo.create_dependency_type(session, obj)


async def update_dependency_type(
    session: AsyncSession,
    id: UUID,
    data: TaxonomyDependencyTypeUpdate,
    current_user: CurrentUser,
) -> TaxonomyDependencyType:
    _require_platform_admin(current_user, "Updating taxonomy dependency types")
    obj = await get_dependency_type(session, id)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return obj
    await _guard_deactivation(session, "dependency_types", obj, updates)
    return await repo.update_dependency_type(session, obj, updates)


async def delete_dependency_type(session: AsyncSession, id: UUID, current_user: CurrentUser) -> None:
    _require_platform_admin(current_user, "Deleting taxonomy dependency types")
    obj = await get_dependency_type(session, id)
    await _guard_deletion(session, "dependency_types", obj)
    await repo.hard_delete(session, obj)


# ─── TaxonomyCapability ───────────────────────────────────────────────────────

async def list_capabilities(
    session: AsyncSession, *, include_inactive: bool = False
) -> list[TaxonomyCapability]:
    return await repo.list_capabilities(session, include_inactive=include_inactive)


async def get_capability(session: AsyncSession, id: UUID) -> TaxonomyCapability:
    obj = await repo.get_capability_by_id(session, id)
    if not obj:
        raise EntityNotFound("TaxonomyCapability", id)
    return obj


async def create_capability(
    session: AsyncSession,
    data: TaxonomyCapabilityCreate,
    current_user: CurrentUser,
) -> TaxonomyCapability:
    _require_platform_admin(current_user, "Creating taxonomy capabilities")
    existing = await repo.get_capability_by_code(session, data.code)
    if existing:
        raise BusinessRuleViolation(
            "DUPLICATE_TAXONOMY_CODE",
            f"A taxonomy capability with code '{data.code}' already exists",
        )
    obj = TaxonomyCapability(**data.model_dump())
    return await repo.create_capability(session, obj)


async def update_capability(
    session: AsyncSession,
    id: UUID,
    data: TaxonomyCapabilityUpdate,
    current_user: CurrentUser,
) -> TaxonomyCapability:
    _require_platform_admin(current_user, "Updating taxonomy capabilities")
    obj = await get_capability(session, id)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return obj
    await _guard_deactivation(session, "capabilities", obj, updates)
    return await repo.update_capability(session, obj, updates)


async def delete_capability(session: AsyncSession, id: UUID, current_user: CurrentUser) -> None:
    _require_platform_admin(current_user, "Deleting taxonomy capabilities")
    obj = await get_capability(session, id)
    await _guard_deletion(session, "capabilities", obj)
    await repo.hard_delete(session, obj)


# ─── TaxonomyRatingLevel ──────────────────────────────────────────────────────

async def list_rating_levels(
    session: AsyncSession, *, include_inactive: bool = False
) -> list[TaxonomyRatingLevel]:
    return await repo.list_rating_levels(session, include_inactive=include_inactive)


async def get_rating_level(session: AsyncSession, id: UUID) -> TaxonomyRatingLevel:
    obj = await repo.get_rating_level_by_id(session, id)
    if not obj:
        raise EntityNotFound("TaxonomyRatingLevel", id)
    return obj


async def create_rating_level(
    session: AsyncSession,
    data: TaxonomyRatingLevelCreate,
    current_user: CurrentUser,
) -> TaxonomyRatingLevel:
    _require_platform_admin(current_user, "Creating taxonomy rating levels")
    existing = await repo.get_rating_level_by_code(session, data.code)
    if existing:
        raise BusinessRuleViolation(
            "DUPLICATE_TAXONOMY_CODE",
            f"A taxonomy rating level with code '{data.code}' already exists",
        )
    obj = TaxonomyRatingLevel(**data.model_dump())
    return await repo.create_rating_level(session, obj)


async def update_rating_level(
    session: AsyncSession,
    id: UUID,
    data: TaxonomyRatingLevelUpdate,
    current_user: CurrentUser,
) -> TaxonomyRatingLevel:
    _require_platform_admin(current_user, "Updating taxonomy rating levels")
    obj = await get_rating_level(session, id)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return obj
    await _guard_deactivation(session, "rating_levels", obj, updates)
    return await repo.update_rating_level(session, obj, updates)


async def delete_rating_level(session: AsyncSession, id: UUID, current_user: CurrentUser) -> None:
    _require_platform_admin(current_user, "Deleting taxonomy rating levels")
    obj = await get_rating_level(session, id)
    await _guard_deletion(session, "rating_levels", obj)
    await repo.hard_delete(session, obj)


# ─── TaxonomyLicenseStructure ─────────────────────────────────────────────────

async def list_license_structures(
    session: AsyncSession, *, include_inactive: bool = False
) -> list[TaxonomyLicenseStructure]:
    return await repo.list_license_structures(session, include_inactive=include_inactive)


async def get_license_structure(session: AsyncSession, id: UUID) -> TaxonomyLicenseStructure:
    obj = await repo.get_license_structure_by_id(session, id)
    if not obj:
        raise EntityNotFound("TaxonomyLicenseStructure", str(id))
    return obj


async def create_license_structure(
    session: AsyncSession,
    data: TaxonomyLicenseStructureCreate,
    current_user: CurrentUser,
) -> TaxonomyLicenseStructure:
    _require_platform_admin(current_user, "Creating taxonomy license structures")
    existing = await repo.get_license_structure_by_code(session, data.code)
    if existing:
        raise BusinessRuleViolation(
            "DUPLICATE_CODE",
            f"License structure code '{data.code}' already exists",
        )
    obj = TaxonomyLicenseStructure(
        code=data.code,
        label=data.label,
        description=data.description,
        display_order=data.display_order,
    )
    return await repo.create_license_structure(session, obj)


async def update_license_structure(
    session: AsyncSession,
    id: UUID,
    data: TaxonomyLicenseStructureUpdate,
    current_user: CurrentUser,
) -> TaxonomyLicenseStructure:
    _require_platform_admin(current_user, "Updating taxonomy license structures")
    obj = await get_license_structure(session, id)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return obj
    await _guard_deactivation(session, "license_structures", obj, updates)
    return await repo.update_license_structure(session, obj, updates)


async def delete_license_structure(session: AsyncSession, id: UUID, current_user: CurrentUser) -> None:
    _require_platform_admin(current_user, "Deleting taxonomy license structures")
    obj = await get_license_structure(session, id)
    await _guard_deletion(session, "license_structures", obj)
    await repo.hard_delete(session, obj)


# ─── TaxonomyRegulatoryRelevance ──────────────────────────────────────────────

async def list_regulatory_relevance(
    session: AsyncSession, *, include_inactive: bool = False
) -> list[TaxonomyRegulatoryRelevance]:
    return await repo.list_regulatory_relevance(session, include_inactive=include_inactive)


async def get_regulatory_relevance(session: AsyncSession, id: UUID) -> TaxonomyRegulatoryRelevance:
    obj = await repo.get_regulatory_relevance_by_id(session, id)
    if not obj:
        raise EntityNotFound("TaxonomyRegulatoryRelevance", str(id))
    return obj


async def create_regulatory_relevance(
    session: AsyncSession,
    data: TaxonomyRegulatoryRelevanceCreate,
    current_user: CurrentUser,
) -> TaxonomyRegulatoryRelevance:
    _require_platform_admin(current_user, "Creating taxonomy regulatory relevance")
    existing = await repo.get_regulatory_relevance_by_code(session, data.code)
    if existing:
        raise BusinessRuleViolation(
            "DUPLICATE_CODE",
            f"Regulatory relevance code '{data.code}' already exists",
        )
    obj = TaxonomyRegulatoryRelevance(
        code=data.code,
        label=data.label,
        description=data.description,
        display_order=data.display_order,
    )
    return await repo.create_regulatory_relevance(session, obj)


async def update_regulatory_relevance(
    session: AsyncSession,
    id: UUID,
    data: TaxonomyRegulatoryRelevanceUpdate,
    current_user: CurrentUser,
) -> TaxonomyRegulatoryRelevance:
    _require_platform_admin(current_user, "Updating taxonomy regulatory relevance")
    obj = await get_regulatory_relevance(session, id)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return obj
    await _guard_deactivation(session, "regulatory_relevance", obj, updates)
    return await repo.update_regulatory_relevance(session, obj, updates)


async def delete_regulatory_relevance(session: AsyncSession, id: UUID, current_user: CurrentUser) -> None:
    _require_platform_admin(current_user, "Deleting taxonomy regulatory relevance")
    obj = await get_regulatory_relevance(session, id)
    await _guard_deletion(session, "regulatory_relevance", obj)
    await repo.hard_delete(session, obj)


# ─── TaxonomyBenchmarkAccreditation ──────────────────────────────────────────

async def list_benchmark_accreditations(
    session: AsyncSession, *, include_inactive: bool = False
) -> list[TaxonomyBenchmarkAccreditation]:
    return await repo.list_benchmark_accreditations(session, include_inactive=include_inactive)


async def get_benchmark_accreditation(session: AsyncSession, id: UUID) -> TaxonomyBenchmarkAccreditation:
    obj = await repo.get_benchmark_accreditation_by_id(session, id)
    if not obj:
        raise EntityNotFound("TaxonomyBenchmarkAccreditation", str(id))
    return obj


async def create_benchmark_accreditation(
    session: AsyncSession,
    data: TaxonomyBenchmarkAccreditationCreate,
    current_user: CurrentUser,
) -> TaxonomyBenchmarkAccreditation:
    _require_platform_admin(current_user, "Creating taxonomy benchmark accreditations")
    existing = await repo.get_benchmark_accreditation_by_code(session, data.code)
    if existing:
        raise BusinessRuleViolation(
            "DUPLICATE_CODE",
            f"Benchmark accreditation code '{data.code}' already exists",
        )
    obj = TaxonomyBenchmarkAccreditation(
        code=data.code,
        label=data.label,
        description=data.description,
        display_order=data.display_order,
    )
    return await repo.create_benchmark_accreditation(session, obj)


async def update_benchmark_accreditation(
    session: AsyncSession,
    id: UUID,
    data: TaxonomyBenchmarkAccreditationUpdate,
    current_user: CurrentUser,
) -> TaxonomyBenchmarkAccreditation:
    _require_platform_admin(current_user, "Updating taxonomy benchmark accreditations")
    obj = await get_benchmark_accreditation(session, id)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return obj
    await _guard_deactivation(session, "benchmark_accreditations", obj, updates)
    return await repo.update_benchmark_accreditation(session, obj, updates)


async def delete_benchmark_accreditation(session: AsyncSession, id: UUID, current_user: CurrentUser) -> None:
    _require_platform_admin(current_user, "Deleting taxonomy benchmark accreditations")
    obj = await get_benchmark_accreditation(session, id)
    await _guard_deletion(session, "benchmark_accreditations", obj)
    await repo.hard_delete(session, obj)


# ─── Named wrappers for callers that must not import taxonomy models ──────────

async def validate_usage_context_code(
    session: AsyncSession,
    code: str,
    field_name: str = "usage_context",
) -> None:
    await validate_taxonomy_code(session, TaxonomyUsageContext, code, field_name)


async def validate_rating_level_codes(
    session: AsyncSession,
    codes: list[str],
    field_name: str,
) -> None:
    await validate_taxonomy_codes(session, TaxonomyRatingLevel, codes, field_name)


async def _enqueue_recompute_all_tenants(session: AsyncSession) -> None:
    """Fire-and-forget: enqueue recompute_all_tenant_task for every active tenant.

    Called when a platform-scope scoring weight changes (taxonomy_criticalities.numeric_value
    or taxonomy_embeddedness_indicators.numeric_value), which affects all tenants' scores.
    Errors are swallowed — the nightly 02:00 UTC job covers the change anyway.
    """
    from sqlalchemy import text
    rows = await session.execute(
        text("""
            SELECT tenant_id FROM tenants
            WHERE deleted_at IS NULL
              AND onboarding_status NOT IN ('CHURNED')
        """)
    )
    tenant_ids = [str(r["tenant_id"]) for r in rows.mappings()]
    if not tenant_ids:
        return
    try:
        from app.core.config import settings
        from arq.connections import RedisSettings, create_pool
        pool = await create_pool(RedisSettings.from_dsn(settings.redis_url))
        try:
            for tid in tenant_ids:
                await pool.enqueue_job(
                    "recompute_all_tenant_task", tid, _queue_name="default",
                )
        finally:
            await pool.aclose()
    except Exception as exc:
        import logging
        logging.getLogger(__name__).warning(
            "Could not enqueue global recompute after taxonomy weight change: %s", exc,
        )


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
    return await repo.list_market_hubs(
        session,
        include_inactive=include_inactive,
        domain=domain,
        sector=sector,
        hub_type=hub_type,
        region_code=region_code,
    )


async def get_market_hub(session: AsyncSession, id: UUID) -> TaxonomyMarketHub:
    obj = await repo.get_market_hub_by_id(session, id)
    if not obj:
        raise EntityNotFound("TaxonomyMarketHub", id)
    return obj


async def create_market_hub(
    session: AsyncSession,
    data: TaxonomyMarketHubCreate,
    current_user: CurrentUser,
) -> TaxonomyMarketHub:
    _require_platform_admin(current_user, "Creating taxonomy market hubs")
    existing = await repo.get_market_hub_by_code(session, data.code)
    if existing:
        raise BusinessRuleViolation(
            "DUPLICATE_TAXONOMY_CODE",
            f"A taxonomy market hub with code '{data.code}' already exists",
        )
    region = await repo.get_region_by_code(session, data.region_code)
    if not region or not region.is_active:
        raise BusinessRuleViolation(
            "INVALID_REGION_CODE",
            f"Taxonomy region '{data.region_code}' does not exist or is inactive",
        )
    obj = TaxonomyMarketHub(
        code=data.code,
        label=data.label,
        short_label=data.short_label,
        domain=data.domain,
        sector=data.sector,
        hub_type=data.hub_type,
        region_code=data.region_code,
        description=data.description,
        exchange_mic=data.exchange_mic,
        aliases=data.aliases,
        display_order=data.display_order,
    )
    return await repo.create_market_hub(session, obj)


async def update_market_hub(
    session: AsyncSession,
    id: UUID,
    data: TaxonomyMarketHubUpdate,
    current_user: CurrentUser,
) -> TaxonomyMarketHub:
    _require_platform_admin(current_user, "Updating taxonomy market hubs")
    obj = await get_market_hub(session, id)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return obj
    if "region_code" in updates:
        region = await repo.get_region_by_code(session, updates["region_code"])
        if not region or not region.is_active:
            raise BusinessRuleViolation(
                "INVALID_REGION_CODE",
                f"Taxonomy region '{updates['region_code']}' does not exist or is inactive",
            )
    return await repo.update_market_hub(session, obj, updates)


async def delete_market_hub(session: AsyncSession, id: UUID, current_user: CurrentUser) -> None:
    _require_platform_admin(current_user, "Deleting taxonomy market hubs")
    obj = await get_market_hub(session, id)
    await _guard_deletion(session, "market_hubs", obj)
    await repo.hard_delete(session, obj)
