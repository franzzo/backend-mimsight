"""Service layer for Vendor, VendorProduct, ProductCoverage, TenantVendorNote."""

from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BusinessRuleViolation, EntityNotFound
from app.core.security import CurrentUser
from app.domains.vendors import repository as repo
from app.domains.vendors.models import (
    ProductCapability,
    ProductCommodityCoverage,
    ProductDatatypeCoverage,
    ProductGeographyCoverage,
    TenantVendorNote,
    Vendor,
    VendorProduct,
)
from app.domains.vendors.schemas import (
    CommodityCoverageCreate,
    DatatypeCoverageCreate,
    GeographyCoverageCreate,
    ProductCapabilityCreate,
    ProductCapabilityUpdate,
    ProductCreate,
    ProductUpdate,
    TenantVendorNoteCreate,
    VendorCreate,
    VendorUpdate,
)
from app.shared.audit import model_to_dict, write_audit_log


# ─── Vendor ──────────────────────────────────────────────────────────────────


async def list_vendors(
    session: AsyncSession,
    *,
    limit: int = 50,
    offset: int = 0,
    search: str | None = None,
    vendor_type: str | None = None,
    commodity_id: UUID | None = None,
) -> tuple[list[Vendor], int]:
    return await repo.list_vendors(
        session, limit=limit, offset=offset, search=search, vendor_type=vendor_type,
        commodity_id=commodity_id,
    )


async def get_vendor(session: AsyncSession, vendor_id: UUID) -> Vendor:
    vendor = await repo.get_vendor_by_id(session, vendor_id)
    if not vendor:
        raise EntityNotFound("Vendor", vendor_id)
    return vendor


async def create_vendor(
    session: AsyncSession,
    data: VendorCreate,
    current_user: CurrentUser,
) -> Vendor:
    vendor = Vendor(**data.model_dump())
    vendor = await repo.create_vendor(session, vendor)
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
    vendor = await repo.update_vendor(session, vendor, updates)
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


# ─── VendorProduct ──────────────────────────────────────────────────────────


async def list_products(
    session: AsyncSession,
    *,
    limit: int = 50,
    offset: int = 0,
    search: str | None = None,
    vendor_id: UUID | None = None,
    product_category: str | None = None,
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
    product_data = data.model_dump()
    product_data["delivery_method"] = [m.value for m in data.delivery_method]
    product = VendorProduct(**product_data)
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
    if "delivery_method" in updates and updates["delivery_method"] is not None:
        updates["delivery_method"] = [m.value for m in data.delivery_method]
    if not updates:
        return product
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
) -> ProductCommodityCoverage:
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
    return coverage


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
) -> ProductGeographyCoverage:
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
    return coverage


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
) -> ProductDatatypeCoverage:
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
    return coverage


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
) -> tuple[list[TenantVendorNote], int]:
    # Validate vendor exists before listing notes
    vendor = await repo.get_vendor_by_id(session, vendor_id)
    if not vendor:
        raise EntityNotFound("Vendor", vendor_id)
    return await repo.list_vendor_notes(session, vendor_id, limit=limit, offset=offset)


async def create_vendor_note(
    session: AsyncSession,
    vendor_id: UUID,
    data: TenantVendorNoteCreate,
    current_user: CurrentUser,
) -> TenantVendorNote:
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
    return note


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
