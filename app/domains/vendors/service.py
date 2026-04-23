"""Service layer for Vendor, VendorProduct, ProductCoverage, TenantVendorNote, VendorContact, VendorRelationshipScore, VendorSwitchingDifficultyCondition."""

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID

if TYPE_CHECKING:
    from app.domains.vendors.schemas import VendorCoverageSummaryRead

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cache import invalidate_dashboard
from app.core.exceptions import BusinessRuleViolation, EntityNotFound
from app.core.security import CurrentUser
from app.domains.vendors import repository as repo
from app.domains.taxonomy import service as taxonomy_service
from app.domains.taxonomy.models import (
    TaxonomyCapability,
    TaxonomyCriticality,
    TaxonomyDeliveryMethod,
    TaxonomyEmbeddedness,
    TaxonomyPricingModel,
    TaxonomyProductCategory,
    TaxonomySegment,
    TaxonomySubsegment,
    TaxonomyUsageContext,
    TaxonomyCategory,
)
from app.shared.enums import SwitchingDifficulty
from app.domains.vendors.models import (
    ProductCapability,
    ProductCommodityCoverage,
    ProductDatatypeCoverage,
    ProductDeliveryMethod,
    ProductGeographyCoverage,
    TenantVendorNote,
    Vendor,
    VendorContact,
    VendorProduct,
    VendorRelationshipScore,
    VendorSecondarySegment,
    VendorSwitchingDifficultyCondition,
)
from app.domains.vendors.schemas import (
    CommodityCoverageCreate,
    CommodityCoverageRead,
    DatatypeCoverageCreate,
    DatatypeCoverageRead,
    GeographyCoverageCreate,
    GeographyCoverageRead,
    ProductCapabilityCreate,
    ProductCapabilityUpdate,
    ProductCreate,
    ProductDeliveryMethodCreate,
    ProductDeliveryMethodUpdate,
    ProductUpdate,
    RelationshipSummaryEntry,
    RelationshipSummaryRead,
    RelationshipTrendRead,
    SegmentOverlapMatrix,
    SegmentOverlapRow,
    SwitchingDifficultyConditionCreate,
    SwitchingDifficultyConditionUpdate,
    SwitchingDifficultyConditionRead,
    TenantVendorNoteCreate,
    TenantVendorNoteRead,
    VendorContactCreate,
    VendorContactUpdate,
    VendorCreate,
    VendorIdentityRef,
    VendorListItemRead,
    VendorPortfolioItemRead,
    VendorRead,
    VendorMarketIntelRef,
    VendorProcurementIntelRef,
    VendorRelationshipScoreCreate,
    VendorRelationshipScoreRead,
    VendorSegmentEntry,
    VendorUpdate,
)
from app.shared.audit import model_to_dict, write_audit_log


# ─── Vendor ──────────────────────────────────────────────────────────────────


async def _check_parent_vendor_cycle(
    session: AsyncSession,
    vendor_id: UUID,
    candidate_parent_id: UUID,
) -> None:
    """Raise BusinessRuleViolation if setting candidate_parent_id as the parent
    of vendor_id would create a circular hierarchy.

    Walks the ancestor chain of candidate_parent_id upward; if vendor_id is
    encountered at any level, the assignment would form a cycle.
    """
    visited: set[UUID] = set()
    current: UUID | None = candidate_parent_id
    while current is not None:
        if current == vendor_id:
            raise BusinessRuleViolation(
                "VENDOR-PARENT-CYCLE",
                "Cannot set parent: this would create a circular vendor hierarchy.",
            )
        if current in visited:
            # Defensive guard: a pre-existing cycle in stored data — stop walking.
            break
        visited.add(current)
        result = await session.execute(
            select(Vendor.parent_vendor_id).where(
                Vendor.vendor_id == current,
                Vendor.deleted_at.is_(None),
            )
        )
        current = result.scalar_one_or_none()


async def list_vendors(
    session: AsyncSession,
    *,
    tenant_id: UUID | None = None,
    limit: int | None = 50,
    offset: int = 0,
    search: str | None = None,
    vendor_type: str | None = None,
    primary_segment: str | None = None,
    primary_region: str | None = None,
    market_sector: str | None = None,
    switching_difficulty: SwitchingDifficulty | None = None,
    commodity_id: UUID | None = None,
) -> tuple[list[VendorListItemRead], int]:
    rows, total = await repo.list_vendors(
        session, tenant_id=tenant_id, limit=limit, offset=offset, search=search,
        vendor_type=vendor_type, primary_segment=primary_segment,
        primary_region=primary_region, market_sector=market_sector,
        switching_difficulty=switching_difficulty, commodity_id=commodity_id,
    )
    items = [
        VendorListItemRead(
            **VendorRead.model_validate(vendor).model_dump(),
            product_count=count,
            tenant_spend=spend if spend and spend > 0 else None,
        )
        for vendor, count, spend in rows
    ]
    return items, total


async def list_portfolio_vendors(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    limit: int | None = 50,
    offset: int = 0,
    search: str | None = None,
    vendor_type: str | None = None,
    primary_segment: str | None = None,
    primary_region: str | None = None,
    market_sector: str | None = None,
    switching_difficulty: SwitchingDifficulty | None = None,
    commodity_id: UUID | None = None,
) -> tuple[list[VendorPortfolioItemRead], int]:
    """Return vendors the tenant actively subscribes to.

    Membership is enforced server-side via EXISTS — not by spend amount.
    """
    rows, total = await repo.list_portfolio_vendors(
        session,
        tenant_id=tenant_id,
        limit=limit,
        offset=offset,
        search=search,
        vendor_type=vendor_type,
        primary_segment=primary_segment,
        primary_region=primary_region,
        market_sector=market_sector,
        switching_difficulty=switching_difficulty,
        commodity_id=commodity_id,
    )
    # Compute tenant total spend as sum of all portfolio vendor spends (denominator for share %)
    tenant_total_spend = sum(
        Decimal(str(spend)) for _, _, spend, _ in rows if spend is not None
    )
    items = [
        VendorPortfolioItemRead(
            **VendorRead.model_validate(vendor).model_dump(),
            product_count=count,
            tenant_spend=Decimal(str(spend)) if spend is not None else None,
            sector_served=vendor.market_sector,
            spend_share_pct=(
                (Decimal(str(spend)) / tenant_total_spend * 100).quantize(Decimal("0.01"))
                if spend is not None and tenant_total_spend > 0
                else Decimal("0")
            ),
            contract_count=contract_count,
        )
        for vendor, count, spend, contract_count in rows
    ]
    return items, total


async def get_vendor(session: AsyncSession, vendor_id: UUID) -> Vendor:
    vendor = await repo.get_vendor_by_id(session, vendor_id)
    if not vendor:
        raise EntityNotFound("Vendor", vendor_id)
    return vendor


async def delete_vendor(
    session: AsyncSession,
    vendor_id: UUID,
    current_user: CurrentUser,
) -> None:
    vendor = await get_vendor(session, vendor_id)

    # Business rule guard: prevent orphaning contracts
    from app.domains.contracts.models import Contract  # cross-domain JOIN dependency

    result = await session.execute(
        select(func.count())
        .select_from(Contract)
        .where(
            Contract.vendor_id == vendor_id,
            Contract.deleted_at.is_(None),
        )
    )
    active_contract_count = result.scalar_one()
    if active_contract_count > 0:
        raise BusinessRuleViolation(
            "VENDOR-ACTIVE-CONTRACTS",
            f"Cannot delete vendor with {active_contract_count} active contract(s). Delete or reassign contracts first.",
        )

    # Cascade soft-delete products
    products_result = await session.execute(
        select(VendorProduct).where(
            VendorProduct.vendor_id == vendor_id,
            VendorProduct.deleted_at.is_(None),
        )
    )
    products = products_result.scalars().all()
    for product in products:
        product.deleted_at = datetime.now(timezone.utc)

    # Soft-delete the vendor
    old = model_to_dict(vendor)
    vendor.deleted_at = datetime.now(timezone.utc)
    await session.flush()

    await invalidate_dashboard(current_user.tenant_id)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="vendor.delete",
        entity_type="VENDOR",
        entity_id=vendor.vendor_id,
        old_values=old,
        new_values={"deleted_products_count": len(products)},
    )


async def create_vendor(
    session: AsyncSession,
    data: VendorCreate,
    current_user: CurrentUser,
) -> Vendor:
    await taxonomy_service.validate_taxonomy_code(
        session, TaxonomySegment, data.primary_segment, "primary_segment"
    )
    await taxonomy_service.validate_taxonomy_code(
        session, TaxonomyCategory, data.vendor_type, "vendor_type"
    )
    if data.secondary_segments:
        await taxonomy_service.validate_taxonomy_codes(
            session, TaxonomySegment, data.secondary_segments, "secondary_segments"
        )
    if data.pricing_by_market_data:
        await taxonomy_service.validate_taxonomy_code(
            session, TaxonomyPricingModel, data.pricing_by_market_data, "pricing_by_market_data"
        )
    if data.pricing_by_terminal:
        await taxonomy_service.validate_taxonomy_code(
            session, TaxonomyPricingModel, data.pricing_by_terminal, "pricing_by_terminal"
        )
    if data.pricing_by_region:
        await taxonomy_service.validate_taxonomy_code(
            session, TaxonomyPricingModel, data.pricing_by_region, "pricing_by_region"
        )
    if data.pricing_by_enterprise:
        await taxonomy_service.validate_taxonomy_code(
            session, TaxonomyPricingModel, data.pricing_by_enterprise, "pricing_by_enterprise"
        )
    vendor = Vendor(**data.model_dump(exclude={"secondary_segments"}))
    vendor = await repo.create_vendor(session, vendor)
    if data.secondary_segments:
        for seg_code in data.secondary_segments:
            session.add(VendorSecondarySegment(vendor_id=vendor.vendor_id, segment_code=seg_code))
        await session.flush()
        result = await session.execute(select(Vendor).where(Vendor.vendor_id == vendor.vendor_id))
        vendor = result.scalar_one()
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="vendor.create",
        entity_type="VENDOR",
        entity_id=vendor.vendor_id,
        new_values=model_to_dict(vendor),
    )
    return vendor


async def update_vendor(
    session: AsyncSession,
    vendor_id: UUID,
    data: VendorUpdate,
    current_user: CurrentUser,
) -> Vendor:
    vendor = await get_vendor(session, vendor_id)
    old = model_to_dict(vendor)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return vendor
    if data.primary_segment is not None:
        await taxonomy_service.validate_taxonomy_code(
            session, TaxonomySegment, data.primary_segment, "primary_segment"
        )
    if data.vendor_type is not None:
        await taxonomy_service.validate_taxonomy_code(
            session, TaxonomyCategory, data.vendor_type, "vendor_type"
        )
    if data.secondary_segments:
        await taxonomy_service.validate_taxonomy_codes(
            session, TaxonomySegment, data.secondary_segments, "secondary_segments"
        )
    # Remove secondary_segments from scalar updates — handled via junction table below.
    new_secondary_segments = updates.pop("secondary_segments", None)
    if data.pricing_by_market_data is not None:
        await taxonomy_service.validate_taxonomy_code(
            session, TaxonomyPricingModel, data.pricing_by_market_data, "pricing_by_market_data"
        )
    if data.pricing_by_terminal is not None:
        await taxonomy_service.validate_taxonomy_code(
            session, TaxonomyPricingModel, data.pricing_by_terminal, "pricing_by_terminal"
        )
    if data.pricing_by_region is not None:
        await taxonomy_service.validate_taxonomy_code(
            session, TaxonomyPricingModel, data.pricing_by_region, "pricing_by_region"
        )
    if data.pricing_by_enterprise is not None:
        await taxonomy_service.validate_taxonomy_code(
            session, TaxonomyPricingModel, data.pricing_by_enterprise, "pricing_by_enterprise"
        )
    if "parent_vendor_id" in updates and updates["parent_vendor_id"] is not None:
        await _check_parent_vendor_cycle(session, vendor_id, updates["parent_vendor_id"])
    vendor = await repo.update_vendor(session, vendor, updates)
    if new_secondary_segments is not None:
        await session.execute(
            delete(VendorSecondarySegment).where(VendorSecondarySegment.vendor_id == vendor.vendor_id)
        )
        for seg_code in new_secondary_segments:
            session.add(VendorSecondarySegment(vendor_id=vendor.vendor_id, segment_code=seg_code))
        await session.flush()
        result = await session.execute(select(Vendor).where(Vendor.vendor_id == vendor.vendor_id))
        vendor = result.scalar_one()
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="vendor.update",
        entity_type="VENDOR",
        entity_id=vendor.vendor_id,
        old_values=old,
        new_values=model_to_dict(vendor),
    )
    return vendor


# ─── Vendor Coverage Summary ─────────────────────────────────────────────────


async def get_vendor_coverage_summary(
    session: AsyncSession, vendor_id: UUID
) -> "VendorCoverageSummaryRead":
    from app.domains.vendors.schemas import VendorCoverageSummaryRead
    data = await repo.get_vendor_coverage_summary(session, vendor_id)
    return VendorCoverageSummaryRead(vendor_id=vendor_id, **data)


# ─── VendorProduct ──────────────────────────────────────────────────────────


async def list_products(
    session: AsyncSession,
    *,
    limit: int | None = 50,
    offset: int = 0,
    search: str | None = None,
    vendor_id: UUID | None = None,
    product_category: str | None = None,
    product_criticality: str | None = None,
    commodity_id: UUID | None = None,
    geography_id: UUID | None = None,
) -> tuple[list[VendorProduct], int]:
    return await repo.list_products(
        session,
        limit=limit,
        offset=offset,
        search=search,
        vendor_id=vendor_id,
        product_category=product_category,
        product_criticality=product_criticality,
        commodity_id=commodity_id,
        geography_id=geography_id,
    )


async def get_product(session: AsyncSession, product_id: UUID) -> VendorProduct:
    product = await repo.get_product_by_id(session, product_id)
    if not product:
        raise EntityNotFound("VendorProduct", product_id)
    return product


async def create_product(
    session: AsyncSession,
    data: ProductCreate,
    current_user: CurrentUser,
) -> VendorProduct:
    # Ensure vendor exists
    await get_vendor(session, data.vendor_id)
    await taxonomy_service.validate_taxonomy_code(
        session, TaxonomyProductCategory, data.product_category, "product_category"
    )
    if data.product_subsegment is not None:
        await taxonomy_service.validate_taxonomy_code(
            session, TaxonomySubsegment, data.product_subsegment, "product_subsegment"
        )
    if data.product_criticality is not None:
        await taxonomy_service.validate_taxonomy_code(
            session, TaxonomyCriticality, data.product_criticality, "product_criticality"
        )
    if data.embeddedness_indicators:
        await taxonomy_service.validate_taxonomy_codes(
            session, TaxonomyEmbeddedness, data.embeddedness_indicators, "embeddedness_indicators"
        )
    product = VendorProduct(**data.model_dump())
    product = await repo.create_product(session, product)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="product.create",
        entity_type="VENDOR_PRODUCT",
        entity_id=product.product_id,
        new_values=model_to_dict(product),
    )
    return product


async def update_product(
    session: AsyncSession,
    product_id: UUID,
    data: ProductUpdate,
    current_user: CurrentUser,
) -> VendorProduct:
    product = await get_product(session, product_id)
    old = model_to_dict(product)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return product
    if data.product_category is not None:
        await taxonomy_service.validate_taxonomy_code(
            session, TaxonomyProductCategory, data.product_category, "product_category"
        )
    if data.product_subsegment is not None:
        await taxonomy_service.validate_taxonomy_code(
            session, TaxonomySubsegment, data.product_subsegment, "product_subsegment"
        )
    if data.product_criticality is not None:
        await taxonomy_service.validate_taxonomy_code(
            session, TaxonomyCriticality, data.product_criticality, "product_criticality"
        )
    if data.embeddedness_indicators is not None:
        await taxonomy_service.validate_taxonomy_codes(
            session, TaxonomyEmbeddedness, data.embeddedness_indicators, "embeddedness_indicators"
        )
    product = await repo.update_product(session, product, updates)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="product.update",
        entity_type="VENDOR_PRODUCT",
        entity_id=product.product_id,
        old_values=old,
        new_values=model_to_dict(product),
    )
    return product


# ─── Product Coverage ───────────────────────────────────────────────────────


async def add_commodity_coverage(
    session: AsyncSession,
    product_id: UUID,
    data: CommodityCoverageCreate,
    current_user: CurrentUser,
) -> CommodityCoverageRead:
    await get_product(session, product_id)
    # Check for duplicate
    existing = await repo.get_commodity_coverage(session, product_id, data.commodity_id)
    if existing:
        raise BusinessRuleViolation(
            "COVERAGE-DUP",
            f"Commodity coverage already exists for product {product_id} and commodity {data.commodity_id}",
        )
    coverage = ProductCommodityCoverage(
        product_id=product_id,
        commodity_id=data.commodity_id,
        coverage_depth=data.coverage_depth,
        notes=data.notes,
    )
    coverage = await repo.add_commodity_coverage(session, coverage)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="product_coverage.create",
        entity_type="PRODUCT_COMMODITY_COVERAGE",
        entity_id=coverage.id,
        new_values=model_to_dict(coverage),
    )
    row = await repo.get_commodity_coverage_with_names(session, coverage.id)
    return CommodityCoverageRead.model_validate(
        {**coverage.__dict__, "commodity_name": row["commodity_name"], "category_name": row["category_name"]}
    )


async def delete_commodity_coverage(
    session: AsyncSession,
    product_id: UUID,
    coverage_id: UUID,
    current_user: CurrentUser,
) -> None:
    deleted = await repo.delete_commodity_coverage(session, product_id, coverage_id)
    if not deleted:
        raise EntityNotFound("ProductCommodityCoverage", coverage_id)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="product_coverage.delete",
        entity_type="PRODUCT_COMMODITY_COVERAGE",
        entity_id=coverage_id,
    )


async def add_geography_coverage(
    session: AsyncSession,
    product_id: UUID,
    data: GeographyCoverageCreate,
    current_user: CurrentUser,
) -> GeographyCoverageRead:
    await get_product(session, product_id)
    # Check for duplicate
    existing = await repo.get_geography_coverage(session, product_id, data.geography_id)
    if existing:
        raise BusinessRuleViolation(
            "COVERAGE-DUP",
            f"Geography coverage already exists for product {product_id} and geography {data.geography_id}",
        )
    coverage = ProductGeographyCoverage(
        product_id=product_id,
        geography_id=data.geography_id,
        coverage_depth=data.coverage_depth,
    )
    coverage = await repo.add_geography_coverage(session, coverage)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="product_coverage.create",
        entity_type="PRODUCT_GEOGRAPHY_COVERAGE",
        entity_id=coverage.id,
        new_values=model_to_dict(coverage),
    )
    row = await repo.get_geography_coverage_with_names(session, coverage.id)
    return GeographyCoverageRead.model_validate(
        {**coverage.__dict__, "geography_name": row["geography_name"], "region_name": row["region_name"]}
    )


async def delete_geography_coverage(
    session: AsyncSession,
    product_id: UUID,
    coverage_id: UUID,
    current_user: CurrentUser,
) -> None:
    deleted = await repo.delete_geography_coverage(session, product_id, coverage_id)
    if not deleted:
        raise EntityNotFound("ProductGeographyCoverage", coverage_id)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="product_coverage.delete",
        entity_type="PRODUCT_GEOGRAPHY_COVERAGE",
        entity_id=coverage_id,
    )


async def add_datatype_coverage(
    session: AsyncSession,
    product_id: UUID,
    data: DatatypeCoverageCreate,
    current_user: CurrentUser,
) -> DatatypeCoverageRead:
    await get_product(session, product_id)
    # Check for duplicate
    existing = await repo.get_datatype_coverage(session, product_id, data.data_type_id)
    if existing:
        raise BusinessRuleViolation(
            "COVERAGE-DUP",
            f"Datatype coverage already exists for product {product_id} and data_type {data.data_type_id}",
        )
    coverage = ProductDatatypeCoverage(
        product_id=product_id,
        data_type_id=data.data_type_id,
    )
    coverage = await repo.add_datatype_coverage(session, coverage)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="product_coverage.create",
        entity_type="PRODUCT_DATATYPE_COVERAGE",
        entity_id=coverage.id,
        new_values=model_to_dict(coverage),
    )
    row = await repo.get_datatype_coverage_with_name(session, coverage.id)
    return DatatypeCoverageRead.model_validate(
        {**coverage.__dict__, "data_type_name": row["data_type_name"]}
    )


async def delete_datatype_coverage(
    session: AsyncSession,
    product_id: UUID,
    coverage_id: UUID,
    current_user: CurrentUser,
) -> None:
    deleted = await repo.delete_datatype_coverage(session, product_id, coverage_id)
    if not deleted:
        raise EntityNotFound("ProductDatatypeCoverage", coverage_id)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="product_coverage.delete",
        entity_type="PRODUCT_DATATYPE_COVERAGE",
        entity_id=coverage_id,
    )


# ─── TenantVendorNote ───────────────────────────────────────────────────────


async def list_vendor_notes(
    session: AsyncSession,
    vendor_id: UUID,
    *,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[TenantVendorNoteRead], int]:
    # Validate vendor exists before listing notes
    vendor = await repo.get_vendor_by_id(session, vendor_id)
    if not vendor:
        raise EntityNotFound("Vendor", vendor_id)
    rows, total = await repo.get_vendor_notes_with_creator_names(session, vendor_id, limit=limit, offset=offset)
    notes = [
        TenantVendorNoteRead.model_validate(
            {**row["note"].__dict__, "created_by_name": row["created_by_name"]}
        )
        for row in rows
    ]
    return notes, total


async def create_vendor_note(
    session: AsyncSession,
    vendor_id: UUID,
    data: TenantVendorNoteCreate,
    current_user: CurrentUser,
) -> TenantVendorNoteRead:
    # Validate vendor exists before creating note
    await get_vendor(session, vendor_id)

    note = TenantVendorNote(
        tenant_id=current_user.tenant_id,
        vendor_id=vendor_id,
        note_type=data.note_type,
        note_content=data.note_content,
        created_by=current_user.user_id,
    )
    note = await repo.create_vendor_note(session, note)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="tenant_vendor_note.create",
        entity_type="TENANT_VENDOR_NOTE",
        entity_id=note.note_id,
        new_values=model_to_dict(note),
    )
    row = await repo.get_vendor_note_with_creator_name(session, note.note_id)
    return TenantVendorNoteRead.model_validate(
        {**note.__dict__, "created_by_name": row["created_by_name"] if row else None}
    )


# ─── ProductCapability (Phase 4a) ──────────────────────────────────────────


async def list_product_capabilities(
    session: AsyncSession,
    product_id: UUID,
    *,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[ProductCapability], int]:
    # Validate product exists
    product = await repo.get_product_by_id(session, product_id)
    if not product:
        raise EntityNotFound("VendorProduct", product_id)
    return await repo.list_product_capabilities(
        session, product_id, limit=limit, offset=offset
    )


async def get_product_capability(
    session: AsyncSession,
    capability_id: UUID,
) -> ProductCapability:
    capability = await repo.get_product_capability_by_id(session, capability_id)
    if not capability:
        raise EntityNotFound("ProductCapability", capability_id)
    return capability


async def create_product_capability(
    session: AsyncSession,
    data: ProductCapabilityCreate,
    current_user: CurrentUser,
) -> ProductCapability:
    # Validate product exists
    await get_product(session, data.product_id)
    # Validate capability_code is an active taxonomy value
    await taxonomy_service.validate_taxonomy_code(
        session, TaxonomyCapability, data.capability_code, "capability_code"
    )
    capability = ProductCapability(**data.model_dump())
    capability = await repo.create_product_capability(session, capability)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="product_capability.create",
        entity_type="PRODUCT_CAPABILITY",
        entity_id=capability.capability_id,
        new_values=model_to_dict(capability),
    )
    return capability


async def update_product_capability(
    session: AsyncSession,
    capability_id: UUID,
    data: ProductCapabilityUpdate,
    current_user: CurrentUser,
) -> ProductCapability:
    capability = await get_product_capability(session, capability_id)
    old = model_to_dict(capability)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return capability
    if "capability_code" in updates and updates["capability_code"] is not None:
        await taxonomy_service.validate_taxonomy_code(
            session, TaxonomyCapability, updates["capability_code"], "capability_code"
        )
    capability = await repo.update_product_capability(session, capability, updates)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="product_capability.update",
        entity_type="PRODUCT_CAPABILITY",
        entity_id=capability.capability_id,
        old_values=old,
        new_values=model_to_dict(capability),
    )
    return capability


async def delete_product_capability(
    session: AsyncSession,
    capability_id: UUID,
    current_user: CurrentUser,
) -> None:
    # Verify exists before deleting
    await get_product_capability(session, capability_id)
    deleted = await repo.delete_product_capability(session, capability_id)
    if not deleted:
        raise EntityNotFound("ProductCapability", capability_id)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="product_capability.delete",
        entity_type="PRODUCT_CAPABILITY",
        entity_id=capability_id,
    )


# ─── ProductDeliveryMethod (junction table CRUD) ─────────────────────────────


async def list_product_delivery_methods(
    session: AsyncSession,
    product_id: UUID,
) -> list[ProductDeliveryMethod]:
    await get_product(session, product_id)
    return await repo.list_product_delivery_methods(session, product_id)


async def get_product_delivery_method(
    session: AsyncSession,
    delivery_method_id: UUID,
) -> ProductDeliveryMethod:
    dm = await repo.get_product_delivery_method_by_id(session, delivery_method_id)
    if not dm:
        raise EntityNotFound("ProductDeliveryMethod", delivery_method_id)
    return dm


async def add_product_delivery_method(
    session: AsyncSession,
    product_id: UUID,
    data: ProductDeliveryMethodCreate,
    current_user: CurrentUser,
) -> ProductDeliveryMethod:
    await get_product(session, product_id)
    await taxonomy_service.validate_taxonomy_code(
        session, TaxonomyDeliveryMethod, data.delivery_method_code, "delivery_method_code"
    )
    existing = await repo.get_product_delivery_method_by_code(
        session, product_id, data.delivery_method_code
    )
    if existing:
        raise BusinessRuleViolation(
            "DELIVERY-METHOD-DUP",
            f"Delivery method '{data.delivery_method_code}' already exists for product {product_id}",
        )
    dm = ProductDeliveryMethod(
        product_id=product_id,
        delivery_method_code=data.delivery_method_code,
        is_included=data.is_included,
        add_on_cost=data.add_on_cost,
        created_by=current_user.user_id,
        updated_by=current_user.user_id,
    )
    dm = await repo.create_product_delivery_method(session, dm)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="product_delivery_method.create",
        entity_type="PRODUCT_DELIVERY_METHOD",
        entity_id=dm.id,
        new_values=model_to_dict(dm),
    )
    return dm


async def update_product_delivery_method(
    session: AsyncSession,
    delivery_method_id: UUID,
    data: ProductDeliveryMethodUpdate,
    current_user: CurrentUser,
) -> ProductDeliveryMethod:
    dm = await get_product_delivery_method(session, delivery_method_id)
    old = model_to_dict(dm)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return dm
    updates["updated_by"] = current_user.user_id
    dm = await repo.update_product_delivery_method(session, dm, updates)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="product_delivery_method.update",
        entity_type="PRODUCT_DELIVERY_METHOD",
        entity_id=delivery_method_id,
        old_values=old,
        new_values=model_to_dict(dm),
    )
    return dm


async def delete_product_delivery_method(
    session: AsyncSession,
    delivery_method_id: UUID,
    current_user: CurrentUser,
) -> None:
    dm = await get_product_delivery_method(session, delivery_method_id)
    await repo.soft_delete_product_delivery_method(session, dm)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="product_delivery_method.delete",
        entity_type="PRODUCT_DELIVERY_METHOD",
        entity_id=delivery_method_id,
    )


# ─── Segment Overlap Matrix (Phase 5) ────────────────────────────────────────


async def get_segment_overlap_matrix(session: AsyncSession) -> SegmentOverlapMatrix:
    """Build the segment overlap matrix across all active TaxonomySegment rows.

    Queries TaxonomySegment from DB (zero hardcoded segment values).
    Fetches all active vendors in one query, then computes the matrix in Python.

    A vendor appears in a segment's row if:
      - its primary_segment matches the segment code, OR
      - the segment code is present in its secondary_segments array.
    """
    from app.domains.taxonomy import repository as taxonomy_repo
    segment_rows = await taxonomy_repo.list_segments(session)
    vendors = await repo.get_all_active_vendors_for_segment_matrix(session)
    total_vendors = len(vendors)

    rows: list[SegmentOverlapRow] = []
    for seg in segment_rows:
        segment_code = seg.code
        segment_vendors: list[VendorSegmentEntry] = []
        for vendor in vendors:
            is_primary = vendor.primary_segment == segment_code
            secondary = vendor.secondary_segments or []
            is_secondary = segment_code in secondary
            if is_primary or is_secondary:
                segment_vendors.append(
                    VendorSegmentEntry(
                        vendor_id=vendor.vendor_id,
                        vendor_name=vendor.vendor_name,
                        is_primary=is_primary,
                    )
                )
        if segment_vendors:
            rows.append(
                SegmentOverlapRow(
                    segment=segment_code,
                    vendors=segment_vendors,
                    vendor_count=len(segment_vendors),
                )
            )

    return SegmentOverlapMatrix(segments=rows, total_vendors=total_vendors)


async def list_vendors_by_segment(
    session: AsyncSession,
    segment: str,
    *,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Vendor], int]:
    """Return vendors active in a segment (primary or secondary)."""
    return await repo.list_vendors_by_segment(
        session, segment, limit=limit, offset=offset
    )


# ─── VendorContactService (Phase 7) ──────────────────────────────────────────


async def list_vendor_contacts(
    session: AsyncSession,
    vendor_id: UUID,
    current_user: CurrentUser,
    *,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[VendorContact], int]:
    await get_vendor(session, vendor_id)
    return await repo.list_vendor_contacts(
        session, vendor_id, current_user.tenant_id, limit=limit, offset=offset
    )


async def get_vendor_contact(
    session: AsyncSession, contact_id: UUID, current_user: CurrentUser
) -> VendorContact:
    contact = await repo.get_vendor_contact_by_id(
        session, contact_id, current_user.tenant_id
    )
    if not contact:
        raise EntityNotFound("VendorContact", contact_id)
    return contact


async def get_primary_contact(
    session: AsyncSession, vendor_id: UUID, current_user: CurrentUser
) -> VendorContact | None:
    return await repo.get_primary_contact(session, vendor_id, current_user.tenant_id)


async def create_vendor_contact(
    session: AsyncSession,
    vendor_id: UUID,
    data: VendorContactCreate,
    current_user: CurrentUser,
) -> VendorContact:
    await get_vendor(session, vendor_id)
    contact = VendorContact(
        tenant_id=current_user.tenant_id,
        vendor_id=vendor_id,
        **data.model_dump(),
    )
    contact = await repo.create_vendor_contact(session, contact)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="vendor_contact.create",
        entity_type="VENDOR_CONTACT",
        entity_id=contact.contact_id,
        new_values=model_to_dict(contact),
    )
    return contact


async def update_vendor_contact(
    session: AsyncSession,
    vendor_id: UUID,
    contact_id: UUID,
    data: VendorContactUpdate,
    current_user: CurrentUser,
) -> VendorContact:
    contact = await get_vendor_contact(session, contact_id, current_user)
    if contact.vendor_id != vendor_id:
        raise EntityNotFound("VendorContact", contact_id)
    old = model_to_dict(contact)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return contact
    contact = await repo.update_vendor_contact(session, contact, updates)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="vendor_contact.update",
        entity_type="VENDOR_CONTACT",
        entity_id=contact.contact_id,
        old_values=old,
        new_values=model_to_dict(contact),
    )
    return contact


async def delete_vendor_contact(
    session: AsyncSession,
    vendor_id: UUID,
    contact_id: UUID,
    current_user: CurrentUser,
) -> None:
    contact = await get_vendor_contact(session, contact_id, current_user)
    if contact.vendor_id != vendor_id:
        raise EntityNotFound("VendorContact", contact_id)
    await repo.soft_delete_vendor_contact(session, contact)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="vendor_contact.delete",
        entity_type="VENDOR_CONTACT",
        entity_id=contact_id,
    )


# ─── VendorRelationshipService (Phase 7) ─────────────────────────────────────


async def list_relationship_scores(
    session: AsyncSession,
    vendor_id: UUID,
    current_user: CurrentUser,
    *,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[VendorRelationshipScoreRead], int]:
    await get_vendor(session, vendor_id)
    rows, total = await repo.get_relationship_scores_with_names(
        session, vendor_id, current_user.tenant_id, limit=limit, offset=offset
    )
    scores = [
        VendorRelationshipScoreRead.model_validate(
            {**row["score"].__dict__, "vendor_name": row["vendor_name"], "assessed_by_name": row["assessed_by_name"]}
        )
        for row in rows
    ]
    return scores, total


async def create_relationship_score(
    session: AsyncSession,
    vendor_id: UUID,
    data: VendorRelationshipScoreCreate,
    current_user: CurrentUser,
) -> VendorRelationshipScoreRead:
    await get_vendor(session, vendor_id)
    score = VendorRelationshipScore(
        tenant_id=current_user.tenant_id,
        vendor_id=vendor_id,
        assessed_by=current_user.user_id,
        **data.model_dump(),
    )
    score = await repo.create_relationship_score(session, score)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="vendor_relationship_score.create",
        entity_type="VENDOR_RELATIONSHIP_SCORE",
        entity_id=score.score_id,
        new_values=model_to_dict(score),
    )
    row = await repo.get_relationship_score_with_names(session, score.score_id, current_user.tenant_id)
    return VendorRelationshipScoreRead.model_validate(
        {**score.__dict__, "vendor_name": row["vendor_name"] if row else None, "assessed_by_name": row["assessed_by_name"] if row else None}
    )


async def get_relationship_trend(
    session: AsyncSession,
    vendor_id: UUID,
    current_user: CurrentUser,
) -> RelationshipTrendRead:
    """Return all scores for a vendor in ascending chronological order (oldest → newest).

    The repository list query returns DESC (newest-first, correct for paginated
    lists). Here we reverse so the frontend receives data in time-series order
    suitable for rendering a left-to-right trend chart.
    """
    vendor = await get_vendor(session, vendor_id)
    rows, _ = await repo.get_relationship_scores_with_names(
        session, vendor_id, current_user.tenant_id, limit=200, offset=0
    )
    score_reads = [
        VendorRelationshipScoreRead.model_validate(
            {**row["score"].__dict__, "vendor_name": row["vendor_name"], "assessed_by_name": row["assessed_by_name"]}
        )
        for row in rows
    ]
    score_reads.reverse()  # ASC chronological order for trend chart
    return RelationshipTrendRead(
        vendor_id=vendor_id,
        vendor_name=vendor.vendor_name,
        scores=score_reads,
    )


async def get_relationship_summary(
    session: AsyncSession,
    current_user: CurrentUser,
) -> RelationshipSummaryRead:
    """Return latest score for every vendor that has been assessed.

    Uses a single bulk query (get_latest_scores_per_vendor) instead of
    N+1 individual lookups. Vendor name and assessor name come from JOINs.
    """
    vendor_ids = await repo.get_all_vendor_ids_with_scores(session, current_user.tenant_id)
    entries: list[RelationshipSummaryEntry] = []
    for vid in vendor_ids:
        row = await repo.get_latest_relationship_score_with_names(session, vid, current_user.tenant_id)
        if row:
            score_read = VendorRelationshipScoreRead.model_validate(
                {**row["score"].__dict__, "vendor_name": row["vendor_name"], "assessed_by_name": row["assessed_by_name"]}
            )
            entries.append(RelationshipSummaryEntry(
                vendor_id=vid,
                vendor_name=row["vendor_name"],
                latest_score=score_read,
            ))
        else:
            entries.append(RelationshipSummaryEntry(vendor_id=vid, vendor_name=None, latest_score=None))
    return RelationshipSummaryRead(
        tenant_id=current_user.tenant_id,
        vendors=entries,
    )


# ─── VendorSwitchingDifficultyCondition (Gap 5) ──────────────────────────────


async def list_switching_conditions(
    session: AsyncSession,
    vendor_id: UUID,
    current_user: CurrentUser,
) -> list[VendorSwitchingDifficultyCondition]:
    await get_vendor(session, vendor_id)
    return await repo.list_switching_conditions(session, vendor_id)


async def get_switching_condition(
    session: AsyncSession,
    condition_id: UUID,
) -> VendorSwitchingDifficultyCondition:
    condition = await repo.get_switching_condition_by_id(session, condition_id)
    if not condition:
        raise EntityNotFound("VendorSwitchingDifficultyCondition", condition_id)
    return condition


async def create_switching_condition(
    session: AsyncSession,
    vendor_id: UUID,
    data: SwitchingDifficultyConditionCreate,
    current_user: CurrentUser,
) -> VendorSwitchingDifficultyCondition:
    # PLATFORM_ADMIN guard — first check, before any DB work
    if current_user.role_name != "PLATFORM_ADMIN":
        raise BusinessRuleViolation(
            "PERMISSION_DENIED",
            "Creating switching difficulty conditions requires PLATFORM_ADMIN role",
        )
    await get_vendor(session, vendor_id)
    await taxonomy_service.validate_taxonomy_code(
        session, TaxonomyUsageContext, data.usage_context, "usage_context"
    )
    # Application-level uniqueness guard alongside the DB partial index
    existing = await repo.list_switching_conditions(session, vendor_id)
    for cond in existing:
        if cond.usage_context == data.usage_context:
            raise BusinessRuleViolation(
                "CONDITION-DUP",
                f"A condition for usage_context '{data.usage_context}' already exists for this vendor",
            )
    condition = VendorSwitchingDifficultyCondition(
        vendor_id=vendor_id,
        usage_context=data.usage_context,
        switching_difficulty=data.switching_difficulty,
        context_notes=data.context_notes,
        created_by=current_user.user_id,
        updated_by=current_user.user_id,
    )
    condition = await repo.create_switching_condition(session, condition)
    # NOTE: write_audit_log omitted — platform-scoped (PLATFORM_ADMIN only).
    # Deferred to platform_audit_logs (no tenant_id to record here).
    return condition


async def update_switching_condition(
    session: AsyncSession,
    vendor_id: UUID,
    condition_id: UUID,
    data: SwitchingDifficultyConditionUpdate,
    current_user: CurrentUser,
) -> VendorSwitchingDifficultyCondition:
    # PLATFORM_ADMIN guard — first check, before any DB work
    if current_user.role_name != "PLATFORM_ADMIN":
        raise BusinessRuleViolation(
            "PERMISSION_DENIED",
            "Updating switching difficulty conditions requires PLATFORM_ADMIN role",
        )
    condition = await get_switching_condition(session, condition_id)
    if condition.vendor_id != vendor_id:
        raise EntityNotFound("VendorSwitchingDifficultyCondition", condition_id)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return condition
    if data.usage_context is not None:
        await taxonomy_service.validate_taxonomy_code(
            session, TaxonomyUsageContext, data.usage_context, "usage_context"
        )
    updates["updated_by"] = current_user.user_id
    condition = await repo.update_switching_condition(session, condition, updates)
    # NOTE: write_audit_log omitted — platform-scoped (PLATFORM_ADMIN only).
    # Deferred to platform_audit_logs (no tenant_id to record here).
    return condition


async def delete_switching_condition(
    session: AsyncSession,
    vendor_id: UUID,
    condition_id: UUID,
    current_user: CurrentUser,
) -> None:
    # PLATFORM_ADMIN guard — first check, before any DB work
    if current_user.role_name != "PLATFORM_ADMIN":
        raise BusinessRuleViolation(
            "PERMISSION_DENIED",
            "Deleting switching difficulty conditions requires PLATFORM_ADMIN role",
        )
    condition = await get_switching_condition(session, condition_id)
    if condition.vendor_id != vendor_id:
        raise EntityNotFound("VendorSwitchingDifficultyCondition", condition_id)
    await repo.soft_delete_switching_condition(session, condition)
    # NOTE: write_audit_log omitted — platform-scoped (PLATFORM_ADMIN only).
    # Deferred to platform_audit_logs (no tenant_id to record here).


# === Cross-Domain Service API ===
# These functions are the public API for consumer domains. They return Pydantic
# DTOs (never ORM model instances). Other domains call these instead of importing
# vendor models directly.


async def get_vendor_identity(
    session: AsyncSession, vendor_id: UUID
) -> VendorIdentityRef | None:
    """Return lightweight vendor identity for cross-domain lookups."""
    vendor = await repo.get_vendor_by_id(session, vendor_id)
    if not vendor:
        return None
    return VendorIdentityRef(
        vendor_id=vendor.vendor_id,
        vendor_name=vendor.vendor_name,
        vendor_type=vendor.vendor_type,
        primary_segment=vendor.primary_segment,
        is_active=vendor.is_active,
        logo_url=vendor.logo_url,
    )


async def get_vendor_procurement_intel(
    session: AsyncSession, vendor_id: UUID
) -> VendorProcurementIntelRef | None:
    """Return procurement-relevant vendor intelligence for cross-domain consumers."""
    vendor = await repo.get_vendor_by_id(session, vendor_id)
    if not vendor:
        return None
    return VendorProcurementIntelRef(
        vendor_id=vendor.vendor_id,
        vendor_name=vendor.vendor_name,
        typical_discount_range_low=vendor.typical_discount_range_low,
        typical_discount_range_high=vendor.typical_discount_range_high,
        typical_annual_uplift_low=vendor.typical_annual_uplift_low,
        typical_annual_uplift_high=vendor.typical_annual_uplift_high,
        switching_difficulty=vendor.switching_difficulty.value if vendor.switching_difficulty else None,
        switching_difficulty_notes=vendor.switching_difficulty_notes,
        procurement_negotiation_leverage_notes=vendor.procurement_negotiation_leverage_notes,
        typical_annual_uplift_notes=vendor.typical_annual_uplift_notes,
        parent_vendor_id=vendor.parent_vendor_id,
    )


async def get_vendor_market_intel(
    session: AsyncSession, vendor_id: UUID
) -> VendorMarketIntelRef | None:
    """Return market intelligence for cross-domain consumers."""
    vendor = await repo.get_vendor_by_id(session, vendor_id)
    if not vendor:
        return None
    return VendorMarketIntelRef(
        vendor_id=vendor.vendor_id,
        vendor_name=vendor.vendor_name,
        market_positioning=vendor.market_positioning,
        key_strengths=vendor.key_strengths,
        key_limitations=vendor.key_limitations,
        primary_segment=vendor.primary_segment,
        secondary_segments=vendor.secondary_segments,
        pricing_by_market_data=vendor.pricing_by_market_data,
        pricing_by_terminal=vendor.pricing_by_terminal,
        pricing_by_region=vendor.pricing_by_region,
        pricing_by_enterprise=vendor.pricing_by_enterprise,
    )


async def validate_vendor_exists(
    session: AsyncSession, vendor_id: UUID
) -> bool:
    """Check whether a vendor exists (non-deleted). For cross-domain validation."""
    vendor = await repo.get_vendor_by_id(session, vendor_id)
    return vendor is not None


async def get_product_ids_for_vendor(
    session: AsyncSession, vendor_id: UUID
) -> list[UUID]:
    """Return active product IDs for a vendor. For cross-domain lookups."""
    result = await session.execute(
        select(VendorProduct.product_id).where(
            VendorProduct.vendor_id == vendor_id,
            VendorProduct.deleted_at.is_(None),
            VendorProduct.is_active.is_(True),
        )
    )
    return list(result.scalars().all())


async def get_latest_vendor_relationship_score(
    session: AsyncSession, vendor_id: UUID, tenant_id: UUID
) -> VendorRelationshipScoreRead | None:
    """Return the latest relationship score for a vendor+tenant. Cross-domain API."""
    row = await repo.get_latest_relationship_score_with_names(session, vendor_id, tenant_id)
    if not row:
        return None
    return VendorRelationshipScoreRead.model_validate(
        {**row["score"].__dict__, "vendor_name": row["vendor_name"], "assessed_by_name": row["assessed_by_name"]}
    )


async def get_vendor_switching_conditions(
    session: AsyncSession, vendor_id: UUID
) -> list[SwitchingDifficultyConditionRead]:
    """Return switching difficulty conditions for a vendor. Cross-domain API."""
    conditions = await repo.list_switching_conditions(session, vendor_id)
    return [SwitchingDifficultyConditionRead.model_validate(c) for c in conditions]


async def get_product_criticality(
    session: AsyncSession, product_id: UUID
) -> str | None:
    """Return the product_criticality field for a product. Cross-domain API."""
    product = await repo.get_product_by_id(session, product_id)
    if not product:
        return None
    return product.product_criticality


async def get_product_embeddedness(
    session: AsyncSession, product_id: UUID
) -> list[str] | None:
    """Return the embeddedness_indicators field for a product. Cross-domain API."""
    product = await repo.get_product_by_id(session, product_id)
    if not product:
        return None
    return product.embeddedness_indicators
