"""Routers for Vendor, VendorProduct, ProductCoverage, TenantVendorNote, VendorContact, VendorRelationshipScore."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_async_session
from app.core.dependencies import get_current_tenant_session
from app.core.exceptions import BusinessRuleViolation, DomainException
from app.core.permissions import require_role
from app.core.security import CurrentUser, get_current_user
from app.domains.vendors import repository, service
from app.shared.enums import SwitchingDifficulty
from app.domains.vendors.schemas import (
    CommodityCoverageCreate,
    CommodityCoverageRead,
    DatatypeCoverageCreate,
    DatatypeCoverageRead,
    GeographyCoverageCreate,
    GeographyCoverageRead,
    ProductCapabilityCreate,
    ProductCapabilityRead,
    ProductCapabilityUpdate,
    ProductCoverageRead,
    ProductCreate,
    ProductDeliveryMethodCreate,
    ProductDeliveryMethodRead,
    ProductDeliveryMethodUpdate,
    ProductDetailRead,
    ProductRead,
    ProductUpdate,
    RelationshipSummaryRead,
    RelationshipTrendRead,
    SegmentOverlapMatrix,
    TenantVendorNoteCreate,
    TenantVendorNoteRead,
    VendorBulkDeleteFailure,
    VendorBulkDeleteRequest,
    VendorBulkDeleteResponse,
    VendorCoverageSummaryRead,
    VendorPortfolioItemRead,
    VendorContactCreate,
    VendorContactRead,
    VendorContactUpdate,
    VendorCreate,
    VendorDetailRead,
    VendorListItemRead,
    VendorRead,
    VendorRelationshipScoreCreate,
    VendorRelationshipScoreRead,
    VendorUpdate,
    SwitchingDifficultyConditionCreate,
    SwitchingDifficultyConditionRead,
    SwitchingDifficultyConditionUpdate,
)
from app.shared.schemas import MessageResponse, PaginatedResponse

# ─── Vendor Router (shared data — read for all, write for PLATFORM_ADMIN) ───

vendor_router = APIRouter(prefix="/vendors", tags=["vendors"])


@vendor_router.get("", response_model=PaginatedResponse[VendorListItemRead])
async def list_vendors(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    search: str | None = None,
    all_matches: bool = False,
    vendor_type: str | None = None,
    primary_segment: str | None = Query(None, description="Taxonomy segment code e.g. BENCHMARK_PRICE_REPORTING"),
    primary_region: str | None = Query(None, description="Taxonomy region code e.g. EUROPE"),
    market_sector: str | None = Query(None, description="Taxonomy market sector code e.g. CRUDE_PRODUCTS"),
    switching_difficulty: SwitchingDifficulty | None = Query(None),
    commodity_id: UUID | None = None,
):
    """List all active vendors (shared data). Optionally filter by region, market sector, segment, or switching difficulty."""
    items, total = await service.list_vendors(
        session, tenant_id=current_user.tenant_id,
        limit=None if all_matches else limit, offset=offset, search=search,
        vendor_type=vendor_type, primary_segment=primary_segment,
        primary_region=primary_region, market_sector=market_sector,
        switching_difficulty=switching_difficulty, commodity_id=commodity_id,
    )
    return PaginatedResponse(items=items, total=total, limit=limit, offset=offset)


@vendor_router.get(
    "/relationship-summary", response_model=RelationshipSummaryRead
)
async def get_relationship_summary(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Get latest relationship scores for all assessed vendors."""
    return await service.get_relationship_summary(session, current_user)


# ─── Tenant Portfolio (tenant-scoped) ─────────────────────────────────────────
# IMPORTANT: static-path route — must come before /{vendor_id}.


@vendor_router.get("/portfolio", response_model=PaginatedResponse[VendorPortfolioItemRead])
async def list_portfolio_vendors(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    search: str | None = None,
    all_matches: bool = False,
    vendor_type: str | None = None,
    primary_segment: str | None = Query(None, description="Taxonomy segment code e.g. BENCHMARK_PRICE_REPORTING"),
    primary_region: str | None = Query(None, description="Taxonomy region code e.g. EUROPE"),
    market_sector: str | None = Query(None, description="Taxonomy market sector code e.g. CRUDE_PRODUCTS"),
    switching_difficulty: SwitchingDifficulty | None = Query(None),
    commodity_id: UUID | None = None,
):
    """Vendors the current tenant actively subscribes to.

    Membership is defined server-side as: at least one active Subscription
    linking to a VendorProduct belonging to the vendor. Spend amount is
    irrelevant — a £0 subscription still qualifies.
    """
    items, total = await service.list_portfolio_vendors(
        session,
        tenant_id=current_user.tenant_id,
        limit=None if all_matches else limit,
        offset=offset,
        search=search,
        vendor_type=vendor_type,
        primary_segment=primary_segment,
        primary_region=primary_region,
        market_sector=market_sector,
        switching_difficulty=switching_difficulty,
        commodity_id=commodity_id,
    )
    return PaginatedResponse(items=items, total=total, limit=limit, offset=offset)


# ─── Bulk Delete (PLATFORM_ADMIN) ─────────────────────────────────────────────
# IMPORTANT: static-path routes MUST come before /{vendor_id} so FastAPI
# does not attempt to parse the path segment as a UUID.


@vendor_router.post("/bulk-delete", response_model=VendorBulkDeleteResponse)
async def bulk_delete_vendors(
    body: VendorBulkDeleteRequest,
    current_user: CurrentUser = Depends(require_role("PLATFORM_ADMIN")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Bulk soft-delete vendors and their products. Tolerates partial failures."""
    deleted_count = 0
    failed: list[VendorBulkDeleteFailure] = []

    for vid in body.vendor_ids:
        try:
            await service.delete_vendor(session, vid, current_user)
            deleted_count += 1
        except BusinessRuleViolation as exc:
            failed.append(VendorBulkDeleteFailure(vendor_id=str(vid), reason=exc.message))
        except DomainException as exc:
            failed.append(VendorBulkDeleteFailure(vendor_id=str(vid), reason=exc.message))

    await session.commit()
    return VendorBulkDeleteResponse(deleted_count=deleted_count, failed=failed)


# ─── Segment Overlap Matrix (Phase 5) ────────────────────────────────────────
# IMPORTANT: these static-path routes MUST come before /{vendor_id} so FastAPI
# does not attempt to parse "segment-overlap-matrix" or "by-segment" as a UUID.


@vendor_router.get("/segment-overlap-matrix", response_model=SegmentOverlapMatrix)
async def get_segment_overlap_matrix(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    """Strategic segment overlap matrix.

    Returns all active market segment buckets, each listing vendors active in that
    segment (primary or secondary). Use this for a fast, coarse view of which
    vendors compete across your market segments.
    """
    return await service.get_segment_overlap_matrix(session)


@vendor_router.get(
    "/by-segment/{segment}", response_model=PaginatedResponse[VendorRead]
)
async def list_vendors_by_segment(
    segment: str,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    """List vendors active in a given market segment (primary or secondary coverage)."""
    items, total = await service.list_vendors_by_segment(
        session, segment, limit=limit, offset=offset
    )
    return PaginatedResponse(items=items, total=total, limit=limit, offset=offset)


@vendor_router.get("/{vendor_id}/coverage-summary", response_model=VendorCoverageSummaryRead)
async def get_vendor_coverage_summary(
    vendor_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    """Aggregated commodity, geography, data type, delivery method, and capability
    coverage across all active products for a vendor.  Used by the Coverage Breakdown
    card on the Vendor Profile page."""
    return await service.get_vendor_coverage_summary(session, vendor_id)


@vendor_router.get("/{vendor_id}", response_model=VendorDetailRead)
async def get_vendor(
    vendor_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    """Vendor detail including products and tenant-specific enrichments."""
    vendor = await service.get_vendor(session, vendor_id)
    # Fetch tenant reporting_currency for FX-normalised spend (Bug 8 fix)
    from app.domains.tenants.service import get_tenant
    tenant = await get_tenant(session, current_user.tenant_id)
    enrichment = await repository.get_vendor_enrichment(
        session, vendor_id, current_user.tenant_id,
        reporting_currency=tenant.reporting_currency,
    )
    # Construct VendorDetailRead with enrichment fields
    return VendorDetailRead(
        **VendorRead.model_validate(vendor).model_dump(),
        product_count=enrichment["product_count"],
        tenant_spend=enrichment["tenant_spend"],
        tenant_subscription_count=enrichment["tenant_subscription_count"],
    )


@vendor_router.post("", response_model=VendorRead, status_code=201)
async def create_vendor(
    body: VendorCreate,
    current_user: CurrentUser = Depends(require_role("PLATFORM_ADMIN")),
    session: AsyncSession = Depends(get_async_session),
):
    vendor = await service.create_vendor(session, body, current_user)
    await session.commit()
    return vendor


@vendor_router.patch("/{vendor_id}", response_model=VendorRead)
async def update_vendor(
    vendor_id: UUID,
    body: VendorUpdate,
    current_user: CurrentUser = Depends(require_role("PLATFORM_ADMIN")),
    session: AsyncSession = Depends(get_async_session),
):
    vendor = await service.update_vendor(session, vendor_id, body, current_user)
    await session.commit()
    return vendor


@vendor_router.delete("/{vendor_id}", response_model=MessageResponse)
async def delete_vendor(
    vendor_id: UUID,
    current_user: CurrentUser = Depends(require_role("PLATFORM_ADMIN")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    await service.delete_vendor(session, vendor_id, current_user)
    await session.commit()
    return MessageResponse(detail="Vendor and associated products deleted")


@vendor_router.get("/{vendor_id}/products", response_model=PaginatedResponse[ProductRead])
async def list_vendor_products(
    vendor_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    """List products for a specific vendor."""
    items, total = await service.list_products(
        session, limit=limit, offset=offset, vendor_id=vendor_id
    )
    return PaginatedResponse(items=items, total=total, limit=limit, offset=offset)


# ─── Vendor Notes (tenant-scoped) ───────────────────────────────────────────


@vendor_router.get("/{vendor_id}/notes", response_model=PaginatedResponse[TenantVendorNoteRead])
async def list_vendor_notes(
    vendor_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    """Tenant's private notes on a vendor."""
    items, total = await service.list_vendor_notes(
        session, vendor_id, limit=limit, offset=offset
    )
    return PaginatedResponse(items=items, total=total, limit=limit, offset=offset)


@vendor_router.post("/{vendor_id}/notes", response_model=TenantVendorNoteRead, status_code=201)
async def create_vendor_note(
    vendor_id: UUID,
    body: TenantVendorNoteCreate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Add a tenant-private note on a vendor."""
    note = await service.create_vendor_note(session, vendor_id, body, current_user)
    await session.commit()
    return note


# ─── Product Router (shared data) ───────────────────────────────────────────

product_router = APIRouter(prefix="/products", tags=["products"])


@product_router.get("", response_model=PaginatedResponse[ProductRead])
async def list_products(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    search: str | None = None,
    all_matches: bool = False,
    vendor_id: UUID | None = None,
    product_category: str | None = None,
    product_criticality: str | None = Query(None, description="Taxonomy criticality code e.g. CONTRACT_BENCHMARK"),
    commodity_id: UUID | None = None,
    geography_id: UUID | None = None,
):
    items, total = await service.list_products(
        session,
        limit=None if all_matches else limit,
        offset=offset,
        search=search,
        vendor_id=vendor_id,
        product_category=product_category,
        product_criticality=product_criticality,
        commodity_id=commodity_id,
        geography_id=geography_id,
    )
    return PaginatedResponse(items=items, total=total, limit=limit, offset=offset)


@product_router.get("/{product_id}", response_model=ProductDetailRead)
async def get_product(
    product_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    product = await service.get_product(session, product_id)
    comm_rows = await repository.get_commodity_coverages_for_product_with_names(session, product_id)
    geo_rows = await repository.get_geography_coverages_for_product_with_names(session, product_id)
    dt_rows = await repository.get_datatype_coverages_for_product_with_names(session, product_id)
    return ProductDetailRead.model_validate(
        {
            **product.__dict__,
            "vendor_name": product.vendor_name,
            "commodity_coverage_count": len(comm_rows),
            "geography_coverage_count": len(geo_rows),
            "datatype_coverage_count": len(dt_rows),
            "commodity_coverages": [
                CommodityCoverageRead.model_validate({**r["coverage"].__dict__, "commodity_name": r["commodity_name"], "category_name": r["category_name"]})
                for r in comm_rows
            ],
            "geography_coverages": [
                GeographyCoverageRead.model_validate({**r["coverage"].__dict__, "geography_name": r["geography_name"], "region_name": r["region_name"]})
                for r in geo_rows
            ],
            "datatype_coverages": [
                DatatypeCoverageRead.model_validate({**r["coverage"].__dict__, "data_type_name": r["data_type_name"]})
                for r in dt_rows
            ],
        }
    )


@product_router.post("", response_model=ProductRead, status_code=201)
async def create_product(
    body: ProductCreate,
    current_user: CurrentUser = Depends(require_role("PLATFORM_ADMIN")),
    session: AsyncSession = Depends(get_async_session),
):
    product = await service.create_product(session, body, current_user)
    await session.commit()
    return product


@product_router.patch("/{product_id}", response_model=ProductRead)
async def update_product(
    product_id: UUID,
    body: ProductUpdate,
    current_user: CurrentUser = Depends(require_role("PLATFORM_ADMIN")),
    session: AsyncSession = Depends(get_async_session),
):
    product = await service.update_product(session, product_id, body, current_user)
    await session.commit()
    return product


@product_router.get("/{product_id}/coverage", response_model=ProductCoverageRead)
async def get_product_coverage(
    product_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    from app.domains.vendors.schemas import CommodityCoverageRead, GeographyCoverageRead, DatatypeCoverageRead
    await service.get_product(session, product_id)  # validate product exists
    comm_rows = await repository.get_commodity_coverages_for_product_with_names(session, product_id)
    geo_rows = await repository.get_geography_coverages_for_product_with_names(session, product_id)
    dt_rows = await repository.get_datatype_coverages_for_product_with_names(session, product_id)
    return ProductCoverageRead(
        commodity_coverages=[
            CommodityCoverageRead.model_validate({**r["coverage"].__dict__, "commodity_name": r["commodity_name"], "category_name": r["category_name"]})
            for r in comm_rows
        ],
        geography_coverages=[
            GeographyCoverageRead.model_validate({**r["coverage"].__dict__, "geography_name": r["geography_name"], "region_name": r["region_name"]})
            for r in geo_rows
        ],
        datatype_coverages=[
            DatatypeCoverageRead.model_validate({**r["coverage"].__dict__, "data_type_name": r["data_type_name"]})
            for r in dt_rows
        ],
    )


# ─── Coverage Management (PLATFORM_ADMIN) ───────────────────────────────────


@product_router.post(
    "/{product_id}/coverage/commodity",
    response_model=CommodityCoverageRead,
    status_code=201,
)
async def add_commodity_coverage(
    product_id: UUID,
    body: CommodityCoverageCreate,
    current_user: CurrentUser = Depends(require_role("PLATFORM_ADMIN")),
    session: AsyncSession = Depends(get_async_session),
):
    cov = await service.add_commodity_coverage(session, product_id, body, current_user)
    await session.commit()
    return cov


@product_router.delete("/{product_id}/coverage/commodity/{coverage_id}", response_model=MessageResponse)
async def delete_commodity_coverage(
    product_id: UUID,
    coverage_id: UUID,
    current_user: CurrentUser = Depends(require_role("PLATFORM_ADMIN")),
    session: AsyncSession = Depends(get_async_session),
):
    await service.delete_commodity_coverage(session, product_id, coverage_id, current_user)
    await session.commit()
    return MessageResponse(detail="Commodity coverage removed")


@product_router.post(
    "/{product_id}/coverage/geography",
    response_model=GeographyCoverageRead,
    status_code=201,
)
async def add_geography_coverage(
    product_id: UUID,
    body: GeographyCoverageCreate,
    current_user: CurrentUser = Depends(require_role("PLATFORM_ADMIN")),
    session: AsyncSession = Depends(get_async_session),
):
    cov = await service.add_geography_coverage(session, product_id, body, current_user)
    await session.commit()
    return cov


@product_router.delete("/{product_id}/coverage/geography/{coverage_id}", response_model=MessageResponse)
async def delete_geography_coverage(
    product_id: UUID,
    coverage_id: UUID,
    current_user: CurrentUser = Depends(require_role("PLATFORM_ADMIN")),
    session: AsyncSession = Depends(get_async_session),
):
    await service.delete_geography_coverage(session, product_id, coverage_id, current_user)
    await session.commit()
    return MessageResponse(detail="Geography coverage removed")


@product_router.post(
    "/{product_id}/coverage/datatype",
    response_model=DatatypeCoverageRead,
    status_code=201,
)
async def add_datatype_coverage(
    product_id: UUID,
    body: DatatypeCoverageCreate,
    current_user: CurrentUser = Depends(require_role("PLATFORM_ADMIN")),
    session: AsyncSession = Depends(get_async_session),
):
    cov = await service.add_datatype_coverage(session, product_id, body, current_user)
    await session.commit()
    return cov


@product_router.delete("/{product_id}/coverage/datatype/{coverage_id}", response_model=MessageResponse)
async def delete_datatype_coverage(
    product_id: UUID,
    coverage_id: UUID,
    current_user: CurrentUser = Depends(require_role("PLATFORM_ADMIN")),
    session: AsyncSession = Depends(get_async_session),
):
    await service.delete_datatype_coverage(session, product_id, coverage_id, current_user)
    await session.commit()
    return MessageResponse(detail="Data type coverage removed")


# ─── ProductCapability Management (Phase 4a) ────────────────────────────────


@product_router.post(
    "/{product_id}/capabilities",
    response_model=ProductCapabilityRead,
    status_code=201,
)
async def create_product_capability(
    product_id: UUID,
    body: ProductCapabilityCreate,
    current_user: CurrentUser = Depends(require_role("PLATFORM_ADMIN")),
    session: AsyncSession = Depends(get_async_session),
):
    """Create a new product capability."""
    # Override product_id from path
    data = body.model_copy(update={"product_id": product_id})
    capability = await service.create_product_capability(session, data, current_user)
    await session.commit()
    return capability


@product_router.get(
    "/{product_id}/capabilities",
    response_model=PaginatedResponse[ProductCapabilityRead],
)
async def list_product_capabilities(
    product_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    """List all capabilities for a product."""
    items, total = await service.list_product_capabilities(
        session, product_id, limit=limit, offset=offset
    )
    return PaginatedResponse(items=items, total=total, limit=limit, offset=offset)


# ─── Product Delivery Methods (shared catalog, PLATFORM_ADMIN writes) ────────


@product_router.get(
    "/{product_id}/delivery-methods",
    response_model=list[ProductDeliveryMethodRead],
)
async def list_product_delivery_methods(
    product_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    """List all delivery methods for a product."""
    return await service.list_product_delivery_methods(session, product_id)


@product_router.post(
    "/{product_id}/delivery-methods",
    response_model=ProductDeliveryMethodRead,
    status_code=201,
)
async def add_product_delivery_method(
    product_id: UUID,
    body: ProductDeliveryMethodCreate,
    current_user: CurrentUser = Depends(require_role("PLATFORM_ADMIN")),
    session: AsyncSession = Depends(get_async_session),
):
    """Add a delivery method to a product."""
    dm = await service.add_product_delivery_method(session, product_id, body, current_user)
    await session.commit()
    return dm


@product_router.patch(
    "/{product_id}/delivery-methods/{delivery_method_id}",
    response_model=ProductDeliveryMethodRead,
)
async def update_product_delivery_method(
    product_id: UUID,
    delivery_method_id: UUID,
    body: ProductDeliveryMethodUpdate,
    current_user: CurrentUser = Depends(require_role("PLATFORM_ADMIN")),
    session: AsyncSession = Depends(get_async_session),
):
    """Update is_included or add_on_cost for a product delivery method."""
    dm = await service.update_product_delivery_method(
        session, delivery_method_id, body, current_user
    )
    await session.commit()
    return dm


@product_router.delete(
    "/{product_id}/delivery-methods/{delivery_method_id}",
    response_model=MessageResponse,
)
async def delete_product_delivery_method(
    product_id: UUID,
    delivery_method_id: UUID,
    current_user: CurrentUser = Depends(require_role("PLATFORM_ADMIN")),
    session: AsyncSession = Depends(get_async_session),
):
    """Soft-delete a delivery method from a product."""
    await service.delete_product_delivery_method(session, delivery_method_id, current_user)
    await session.commit()
    return MessageResponse(detail="Product delivery method removed")


# ─── Capability Router (shared data) ────────────────────────────────────────

capability_router = APIRouter(prefix="/capabilities", tags=["Capabilities"])


@capability_router.get(
    "/{capability_id}",
    response_model=ProductCapabilityRead,
)
async def get_product_capability(
    capability_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    """Get a specific capability by ID."""
    capability = await service.get_product_capability(session, capability_id)
    return capability


@capability_router.patch(
    "/{capability_id}",
    response_model=ProductCapabilityRead,
)
async def update_product_capability(
    capability_id: UUID,
    body: ProductCapabilityUpdate,
    current_user: CurrentUser = Depends(require_role("PLATFORM_ADMIN")),
    session: AsyncSession = Depends(get_async_session),
):
    """Update a capability."""
    capability = await service.update_product_capability(
        session, capability_id, body, current_user
    )
    await session.commit()
    return capability


@capability_router.delete(
    "/{capability_id}",
    response_model=MessageResponse,
)
async def delete_product_capability(
    capability_id: UUID,
    current_user: CurrentUser = Depends(require_role("PLATFORM_ADMIN")),
    session: AsyncSession = Depends(get_async_session),
):
    """Delete a capability."""
    await service.delete_product_capability(session, capability_id, current_user)
    await session.commit()
    return MessageResponse(detail="Product capability deleted")


# ─── Vendor Contacts (Phase 7, tenant-scoped) ────────────────────────────────


@vendor_router.get(
    "/{vendor_id}/contacts/primary", response_model=VendorContactRead
)
async def get_primary_vendor_contact(
    vendor_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Get the designated primary contact for a vendor.

    Returns 404 if no contact has been marked is_primary=True for this vendor.
    Use GET /vendors/{vendor_id}/contacts to list all contacts.
    """
    from app.core.exceptions import EntityNotFound
    contact = await service.get_primary_contact(session, vendor_id, current_user)
    if not contact:
        raise EntityNotFound("primary VendorContact for vendor", vendor_id)
    return contact


@vendor_router.get(
    "/{vendor_id}/contacts", response_model=PaginatedResponse[VendorContactRead]
)
async def list_vendor_contacts(
    vendor_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    """List all contacts for a vendor (tenant-scoped)."""
    items, total = await service.list_vendor_contacts(
        session, vendor_id, current_user, limit=limit, offset=offset
    )
    return PaginatedResponse(items=items, total=total, limit=limit, offset=offset)


@vendor_router.post(
    "/{vendor_id}/contacts", response_model=VendorContactRead, status_code=201
)
async def create_vendor_contact(
    vendor_id: UUID,
    body: VendorContactCreate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Add a contact for a vendor."""
    contact = await service.create_vendor_contact(
        session, vendor_id, body, current_user
    )
    await session.commit()
    return contact


@vendor_router.put(
    "/{vendor_id}/contacts/{contact_id}", response_model=VendorContactRead
)
async def update_vendor_contact(
    vendor_id: UUID,
    contact_id: UUID,
    body: VendorContactUpdate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Update a vendor contact."""
    contact = await service.update_vendor_contact(session, vendor_id, contact_id, body, current_user)
    await session.commit()
    return contact


@vendor_router.delete(
    "/{vendor_id}/contacts/{contact_id}", response_model=MessageResponse
)
async def delete_vendor_contact(
    vendor_id: UUID,
    contact_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Remove a vendor contact (soft delete)."""
    await service.delete_vendor_contact(session, vendor_id, contact_id, current_user)
    await session.commit()
    return MessageResponse(detail="Vendor contact removed")


# ─── Vendor Relationship Scores (Phase 7, tenant-scoped) ─────────────────────


@vendor_router.get(
    "/{vendor_id}/relationship-scores",
    response_model=PaginatedResponse[VendorRelationshipScoreRead],
)
async def list_relationship_scores(
    vendor_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    """List relationship scores for a vendor."""
    items, total = await service.list_relationship_scores(
        session, vendor_id, current_user, limit=limit, offset=offset
    )
    return PaginatedResponse(items=items, total=total, limit=limit, offset=offset)


@vendor_router.post(
    "/{vendor_id}/relationship-scores",
    response_model=VendorRelationshipScoreRead,
    status_code=201,
)
async def create_relationship_score(
    vendor_id: UUID,
    body: VendorRelationshipScoreCreate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Add a relationship score assessment for a vendor."""
    score = await service.create_relationship_score(
        session, vendor_id, body, current_user
    )
    await session.commit()
    return score


@vendor_router.get(
    "/{vendor_id}/relationship-trend", response_model=RelationshipTrendRead
)
async def get_relationship_trend(
    vendor_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Get trend of relationship scores over time for a vendor."""
    return await service.get_relationship_trend(session, vendor_id, current_user)


# ─── Vendor Switching Difficulty Conditions (Gap 5, platform-admin owned) ────


@vendor_router.get(
    "/{vendor_id}/switching-difficulty-conditions",
    response_model=list[SwitchingDifficultyConditionRead],
)
async def list_switching_conditions(
    vendor_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    """List all switching difficulty conditions for a vendor (shared platform data)."""
    return await service.list_switching_conditions(session, vendor_id, current_user)


@vendor_router.post(
    "/{vendor_id}/switching-difficulty-conditions",
    response_model=SwitchingDifficultyConditionRead,
    status_code=201,
)
async def create_switching_condition(
    vendor_id: UUID,
    body: SwitchingDifficultyConditionCreate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    """Create a switching difficulty condition for a vendor. Requires PLATFORM_ADMIN."""
    condition = await service.create_switching_condition(session, vendor_id, body, current_user)
    await session.commit()
    return condition


@vendor_router.patch(
    "/{vendor_id}/switching-difficulty-conditions/{condition_id}",
    response_model=SwitchingDifficultyConditionRead,
)
async def update_switching_condition(
    vendor_id: UUID,
    condition_id: UUID,
    body: SwitchingDifficultyConditionUpdate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    """Update a switching difficulty condition. Requires PLATFORM_ADMIN."""
    condition = await service.update_switching_condition(
        session, vendor_id, condition_id, body, current_user
    )
    await session.commit()
    return condition


@vendor_router.delete(
    "/{vendor_id}/switching-difficulty-conditions/{condition_id}",
    status_code=204,
)
async def delete_switching_condition(
    vendor_id: UUID,
    condition_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    """Soft-delete a switching difficulty condition. Requires PLATFORM_ADMIN."""
    await service.delete_switching_condition(session, vendor_id, condition_id, current_user)
    await session.commit()

