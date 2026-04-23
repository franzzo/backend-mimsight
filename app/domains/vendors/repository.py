"""Repository layer for Vendor, VendorProduct, ProductCoverage, TenantVendorNote, VendorContact, VendorRelationshipScore, VendorSwitchingDifficultyCondition.

All SQL lives here.
"""

from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.shared.enums import SwitchingDifficulty
from app.shared.reference_data import (  # cross-domain JOIN dependency
    Commodity,
    CommodityCategory,
    DataType,
    Geography,
    GeographyRegion,
)
from app.domains.tenants.models import UserAccount  # cross-domain JOIN dependency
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


VENDOR_SORT_COLUMNS = {
    "vendor_name": Vendor.vendor_name,
    "vendor_type": Vendor.vendor_type,
    "created_at": Vendor.created_at,
    "year_founded": Vendor.year_founded,
}

PRODUCT_SORT_COLUMNS = {
    "product_name": VendorProduct.product_name,
    "product_category": VendorProduct.product_category,
    "created_at": VendorProduct.created_at,
}

# ─── Vendor ──────────────────────────────────────────────────────────────────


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
    sort_by: str | None = None,
    sort_dir: str = "asc",
) -> tuple[list[tuple[Vendor, int, float | None]], int]:
    """List active vendors with per-vendor product counts and tenant spend.

    Uses correlated subqueries so product_count and tenant_spend are fetched in the
    same round-trip as the vendor rows — no N+1 queries.
    """
    from app.domains.contracts.models import Subscription  # cross-domain JOIN dependency

    product_count_subq = (
        select(func.count(VendorProduct.product_id))
        .where(
            VendorProduct.vendor_id == Vendor.vendor_id,
            VendorProduct.deleted_at.is_(None),
            VendorProduct.is_active.is_(True),
        )
        .scalar_subquery()
    )

    # Correlated subquery: sum active subscription spend for this vendor + tenant
    if tenant_id is not None:
        tenant_spend_subq = (
            select(func.coalesce(func.sum(Subscription.annual_cost), 0))
            .join(VendorProduct, Subscription.product_id == VendorProduct.product_id)
            .where(
                VendorProduct.vendor_id == Vendor.vendor_id,
                Subscription.tenant_id == tenant_id,
                Subscription.deleted_at.is_(None),
                VendorProduct.deleted_at.is_(None),
            )
            .scalar_subquery()
        )
    else:
        tenant_spend_subq = None

    cols = [Vendor, product_count_subq.label("product_count")]
    if tenant_spend_subq is not None:
        cols.append(tenant_spend_subq.label("tenant_spend"))

    base = (
        select(*cols)
        .where(Vendor.deleted_at.is_(None), Vendor.is_active.is_(True))
    )
    count_q = select(func.count()).select_from(Vendor).where(
        Vendor.deleted_at.is_(None), Vendor.is_active.is_(True)
    )

    if search:
        pattern = f"%{search}%"
        filt = or_(
            Vendor.vendor_name.ilike(pattern),
            Vendor.vendor_description.ilike(pattern),
        )
        base = base.where(filt)
        count_q = count_q.where(filt)

    if vendor_type:
        base = base.where(Vendor.vendor_type == vendor_type)
        count_q = count_q.where(Vendor.vendor_type == vendor_type)

    if primary_segment:
        base = base.where(Vendor.primary_segment == primary_segment)
        count_q = count_q.where(Vendor.primary_segment == primary_segment)

    if primary_region:
        base = base.where(Vendor.primary_region == primary_region)
        count_q = count_q.where(Vendor.primary_region == primary_region)

    if market_sector:
        base = base.where(Vendor.market_sector == market_sector)
        count_q = count_q.where(Vendor.market_sector == market_sector)

    if switching_difficulty:
        base = base.where(Vendor.switching_difficulty == switching_difficulty)
        count_q = count_q.where(Vendor.switching_difficulty == switching_difficulty)

    if commodity_id:
        # Filter vendors whose products cover the given commodity
        commodity_vendor_ids = (
            select(VendorProduct.vendor_id)
            .join(
                ProductCommodityCoverage,
                and_(
                    VendorProduct.product_id == ProductCommodityCoverage.product_id,
                    ProductCommodityCoverage.deleted_at.is_(None),
                ),
            )
            .where(
                ProductCommodityCoverage.commodity_id == commodity_id,
                VendorProduct.deleted_at.is_(None),
                VendorProduct.is_active.is_(True),
            )
            .distinct()
        )
        base = base.where(Vendor.vendor_id.in_(commodity_vendor_ids))
        count_q = count_q.where(Vendor.vendor_id.in_(commodity_vendor_ids))

    sort_col = VENDOR_SORT_COLUMNS.get(sort_by) if sort_by else None
    if sort_col is not None:
        order = sort_col.desc() if sort_dir == "desc" else sort_col.asc()
    else:
        order = Vendor.vendor_name.asc()

    total = (await session.execute(count_q)).scalar_one()
    q = base.order_by(order)
    if limit is not None:
        q = q.limit(limit).offset(offset)
    result = await session.execute(q)
    rows = result.all()
    if tenant_spend_subq is not None:
        return [(row.Vendor, row.product_count, float(row.tenant_spend) if row.tenant_spend else None) for row in rows], total
    return [(row.Vendor, row.product_count, None) for row in rows], total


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
) -> tuple[list[tuple[Vendor, int, float | None, int]], int]:
    """List vendors the tenant actively subscribes to, with product counts, spend and contract count.

    Membership is defined as: at least one active Subscription → VendorProduct → Vendor.
    Uses an EXISTS subquery — semantically correct (membership, not spend-based).
    tenant_spend and contract_count are correlated subqueries for display purposes.
    """
    from app.domains.contracts.models import Contract, Subscription  # cross-domain JOIN dependency

    product_count_subq = (
        select(func.count(VendorProduct.product_id))
        .where(
            VendorProduct.vendor_id == Vendor.vendor_id,
            VendorProduct.deleted_at.is_(None),
            VendorProduct.is_active.is_(True),
        )
        .scalar_subquery()
    )

    tenant_spend_subq = (
        select(func.coalesce(func.sum(Subscription.annual_cost), 0))
        .join(VendorProduct, Subscription.product_id == VendorProduct.product_id)
        .where(
            VendorProduct.vendor_id == Vendor.vendor_id,
            Subscription.tenant_id == tenant_id,
            Subscription.deleted_at.is_(None),
            VendorProduct.deleted_at.is_(None),
        )
        .scalar_subquery()
    )

    contract_count_subq = (
        select(func.count(func.distinct(Contract.contract_id)))
        .where(
            Contract.vendor_id == Vendor.vendor_id,
            Contract.tenant_id == tenant_id,
            Contract.deleted_at.is_(None),
            Contract.contract_status.notin_(["EXPIRED", "TERMINATED"]),
        )
        .scalar_subquery()
    )

    # EXISTS: vendor is in portfolio iff tenant has ≥1 active subscription to its products
    has_subscription = (
        select(VendorProduct.vendor_id)
        .join(Subscription, Subscription.product_id == VendorProduct.product_id)
        .where(
            VendorProduct.vendor_id == Vendor.vendor_id,
            Subscription.tenant_id == tenant_id,
            Subscription.deleted_at.is_(None),
            VendorProduct.deleted_at.is_(None),
        )
        .exists()
    )

    base = (
        select(
            Vendor,
            product_count_subq.label("product_count"),
            tenant_spend_subq.label("tenant_spend"),
            contract_count_subq.label("contract_count"),
        )
        .where(
            Vendor.deleted_at.is_(None),
            Vendor.is_active.is_(True),
            has_subscription,
        )
    )
    count_q = (
        select(func.count())
        .select_from(Vendor)
        .where(
            Vendor.deleted_at.is_(None),
            Vendor.is_active.is_(True),
            has_subscription,
        )
    )

    if search:
        pattern = f"%{search}%"
        filt = or_(
            Vendor.vendor_name.ilike(pattern),
            Vendor.vendor_description.ilike(pattern),
        )
        base = base.where(filt)
        count_q = count_q.where(filt)

    if vendor_type:
        base = base.where(Vendor.vendor_type == vendor_type)
        count_q = count_q.where(Vendor.vendor_type == vendor_type)

    if primary_segment:
        base = base.where(Vendor.primary_segment == primary_segment)
        count_q = count_q.where(Vendor.primary_segment == primary_segment)

    if primary_region:
        base = base.where(Vendor.primary_region == primary_region)
        count_q = count_q.where(Vendor.primary_region == primary_region)

    if market_sector:
        base = base.where(Vendor.market_sector == market_sector)
        count_q = count_q.where(Vendor.market_sector == market_sector)

    if switching_difficulty:
        base = base.where(Vendor.switching_difficulty == switching_difficulty)
        count_q = count_q.where(Vendor.switching_difficulty == switching_difficulty)

    if commodity_id:
        commodity_vendor_ids = (
            select(VendorProduct.vendor_id)
            .join(
                ProductCommodityCoverage,
                and_(
                    VendorProduct.product_id == ProductCommodityCoverage.product_id,
                    ProductCommodityCoverage.deleted_at.is_(None),
                ),
            )
            .where(
                ProductCommodityCoverage.commodity_id == commodity_id,
                VendorProduct.deleted_at.is_(None),
                VendorProduct.is_active.is_(True),
            )
            .distinct()
        )
        base = base.where(Vendor.vendor_id.in_(commodity_vendor_ids))
        count_q = count_q.where(Vendor.vendor_id.in_(commodity_vendor_ids))

    total = (await session.execute(count_q)).scalar_one()
    q = base.order_by(Vendor.vendor_name.asc())
    if limit is not None:
        q = q.limit(limit).offset(offset)
    result = await session.execute(q)
    rows = result.all()
    return [
        (
            row.Vendor,
            row.product_count,
            float(row.tenant_spend) if row.tenant_spend is not None else None,
            int(row.contract_count) if row.contract_count is not None else 0,
        )
        for row in rows
    ], total


async def get_vendor_by_id(session: AsyncSession, vendor_id: UUID) -> Vendor | None:
    result = await session.execute(
        select(Vendor).where(Vendor.vendor_id == vendor_id, Vendor.deleted_at.is_(None))
    )
    return result.scalar_one_or_none()


async def create_vendor(session: AsyncSession, vendor: Vendor) -> Vendor:
    session.add(vendor)
    await session.flush()
    result = await session.execute(select(Vendor).where(Vendor.vendor_id == vendor.vendor_id))
    return result.scalar_one()


async def update_vendor(session: AsyncSession, vendor: Vendor, data: dict) -> Vendor:
    for key, value in data.items():
        setattr(vendor, key, value)
    await session.flush()
    await session.refresh(vendor)
    return vendor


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
    sort_by: str | None = None,
    sort_dir: str = "asc",
) -> tuple[list[VendorProduct], int]:
    base = select(VendorProduct).where(
        VendorProduct.deleted_at.is_(None), VendorProduct.is_active.is_(True)
    )
    count_q = select(func.count()).select_from(VendorProduct).where(
        VendorProduct.deleted_at.is_(None), VendorProduct.is_active.is_(True)
    )

    if vendor_id:
        base = base.where(VendorProduct.vendor_id == vendor_id)
        count_q = count_q.where(VendorProduct.vendor_id == vendor_id)

    if product_category:
        base = base.where(VendorProduct.product_category == product_category)
        count_q = count_q.where(VendorProduct.product_category == product_category)

    if product_criticality:
        base = base.where(VendorProduct.product_criticality == product_criticality)
        count_q = count_q.where(VendorProduct.product_criticality == product_criticality)

    if commodity_id:
        cov_join = and_(
            VendorProduct.product_id == ProductCommodityCoverage.product_id,
            ProductCommodityCoverage.deleted_at.is_(None),
        )
        base = base.join(
            ProductCommodityCoverage, cov_join,
        ).where(ProductCommodityCoverage.commodity_id == commodity_id)
        count_q = count_q.join(
            ProductCommodityCoverage, cov_join,
        ).where(ProductCommodityCoverage.commodity_id == commodity_id)

    if geography_id:
        geo_join = and_(
            VendorProduct.product_id == ProductGeographyCoverage.product_id,
            ProductGeographyCoverage.deleted_at.is_(None),
        )
        base = base.join(
            ProductGeographyCoverage, geo_join,
        ).where(ProductGeographyCoverage.geography_id == geography_id)
        count_q = count_q.join(
            ProductGeographyCoverage, geo_join,
        ).where(ProductGeographyCoverage.geography_id == geography_id)

    if search:
        pattern = f"%{search}%"
        # Combobox displays "vendor_name — product_name" so both must be searchable.
        # vendor_id filter uses .where() (no JOIN), so joining Vendor here is safe.
        base = base.join(Vendor, VendorProduct.vendor_id == Vendor.vendor_id)
        count_q = count_q.join(Vendor, VendorProduct.vendor_id == Vendor.vendor_id)
        filt = or_(
            VendorProduct.product_name.ilike(pattern),
            Vendor.vendor_name.ilike(pattern),
        )
        base = base.where(filt)
        count_q = count_q.where(filt)

    sort_col = PRODUCT_SORT_COLUMNS.get(sort_by) if sort_by else None
    if sort_col is not None:
        order = sort_col.desc() if sort_dir == "desc" else sort_col.asc()
    else:
        order = VendorProduct.product_name.asc()

    total = (await session.execute(count_q)).scalar_one()
    q = base.order_by(order)
    if limit is not None:
        q = q.limit(limit).offset(offset)
    result = await session.execute(q)
    return list(result.scalars().all()), total


async def get_product_by_id(
    session: AsyncSession, product_id: UUID
) -> VendorProduct | None:
    result = await session.execute(
        select(VendorProduct).where(
            VendorProduct.product_id == product_id,
            VendorProduct.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def create_product(
    session: AsyncSession, product: VendorProduct
) -> VendorProduct:
    session.add(product)
    await session.flush()
    result = await session.execute(select(VendorProduct).where(VendorProduct.product_id == product.product_id))
    return result.scalar_one()


async def update_product(
    session: AsyncSession, product: VendorProduct, data: dict
) -> VendorProduct:
    for key, value in data.items():
        setattr(product, key, value)
    await session.flush()
    await session.refresh(product)
    return product


# ─── Product Coverage ───────────────────────────────────────────────────────


async def get_commodity_coverage(
    session: AsyncSession, product_id: UUID, commodity_id: UUID
) -> ProductCommodityCoverage | None:
    """Check if a product+commodity coverage mapping already exists (non-deleted)."""
    result = await session.execute(
        select(ProductCommodityCoverage).where(
            ProductCommodityCoverage.product_id == product_id,
            ProductCommodityCoverage.commodity_id == commodity_id,
            ProductCommodityCoverage.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def get_geography_coverage(
    session: AsyncSession, product_id: UUID, geography_id: UUID
) -> ProductGeographyCoverage | None:
    """Check if a product+geography coverage mapping already exists (non-deleted)."""
    result = await session.execute(
        select(ProductGeographyCoverage).where(
            ProductGeographyCoverage.product_id == product_id,
            ProductGeographyCoverage.geography_id == geography_id,
            ProductGeographyCoverage.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def get_datatype_coverage(
    session: AsyncSession, product_id: UUID, data_type_id: UUID
) -> ProductDatatypeCoverage | None:
    """Check if a product+datatype coverage mapping already exists (non-deleted)."""
    result = await session.execute(
        select(ProductDatatypeCoverage).where(
            ProductDatatypeCoverage.product_id == product_id,
            ProductDatatypeCoverage.data_type_id == data_type_id,
            ProductDatatypeCoverage.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def add_commodity_coverage(
    session: AsyncSession, coverage: ProductCommodityCoverage
) -> ProductCommodityCoverage:
    session.add(coverage)
    await session.flush()
    result = await session.execute(select(ProductCommodityCoverage).where(ProductCommodityCoverage.id == coverage.id))
    return result.scalar_one()


async def delete_commodity_coverage(
    session: AsyncSession, product_id: UUID, coverage_id: UUID
) -> bool:
    result = await session.execute(
        select(ProductCommodityCoverage).where(
            ProductCommodityCoverage.id == coverage_id,
            ProductCommodityCoverage.product_id == product_id,
            ProductCommodityCoverage.deleted_at.is_(None),
        )
    )
    item = result.scalar_one_or_none()
    if item:
        item.deleted_at = datetime.now(timezone.utc)
        await session.flush()
        return True
    return False


async def add_geography_coverage(
    session: AsyncSession, coverage: ProductGeographyCoverage
) -> ProductGeographyCoverage:
    session.add(coverage)
    await session.flush()
    result = await session.execute(select(ProductGeographyCoverage).where(ProductGeographyCoverage.id == coverage.id))
    return result.scalar_one()


async def delete_geography_coverage(
    session: AsyncSession, product_id: UUID, coverage_id: UUID
) -> bool:
    result = await session.execute(
        select(ProductGeographyCoverage).where(
            ProductGeographyCoverage.id == coverage_id,
            ProductGeographyCoverage.product_id == product_id,
            ProductGeographyCoverage.deleted_at.is_(None),
        )
    )
    item = result.scalar_one_or_none()
    if item:
        item.deleted_at = datetime.now(timezone.utc)
        await session.flush()
        return True
    return False


async def add_datatype_coverage(
    session: AsyncSession, coverage: ProductDatatypeCoverage
) -> ProductDatatypeCoverage:
    session.add(coverage)
    await session.flush()
    result = await session.execute(select(ProductDatatypeCoverage).where(ProductDatatypeCoverage.id == coverage.id))
    return result.scalar_one()


async def delete_datatype_coverage(
    session: AsyncSession, product_id: UUID, coverage_id: UUID
) -> bool:
    result = await session.execute(
        select(ProductDatatypeCoverage).where(
            ProductDatatypeCoverage.id == coverage_id,
            ProductDatatypeCoverage.product_id == product_id,
            ProductDatatypeCoverage.deleted_at.is_(None),
        )
    )
    item = result.scalar_one_or_none()
    if item:
        item.deleted_at = datetime.now(timezone.utc)
        await session.flush()
        return True
    return False


# ─── Coverage JOIN-based reads (cross-domain data — no hybrid_property) ──────


async def get_commodity_coverage_with_names(
    session: AsyncSession, coverage_id: UUID
) -> dict | None:
    """Return commodity coverage row with commodity_name and category_name via JOIN.

    Replaces hybrid_property traversal removed from ProductCommodityCoverage.
    """
    result = await session.execute(
        select(
            ProductCommodityCoverage,
            Commodity.commodity_name,
            CommodityCategory.category_name,
        )
        .join(Commodity, ProductCommodityCoverage.commodity_id == Commodity.commodity_id)
        .join(CommodityCategory, Commodity.category_id == CommodityCategory.category_id)
        .where(ProductCommodityCoverage.id == coverage_id)
    )
    row = result.one_or_none()
    if row is None:
        return None
    cov, commodity_name, category_name = row
    return {"coverage": cov, "commodity_name": commodity_name, "category_name": category_name}


async def get_commodity_coverages_for_product_with_names(
    session: AsyncSession, product_id: UUID
) -> list[dict]:
    """Return all commodity coverages for a product with joined names."""
    result = await session.execute(
        select(
            ProductCommodityCoverage,
            Commodity.commodity_name,
            CommodityCategory.category_name,
        )
        .join(Commodity, ProductCommodityCoverage.commodity_id == Commodity.commodity_id)
        .join(CommodityCategory, Commodity.category_id == CommodityCategory.category_id)
        .where(
            ProductCommodityCoverage.product_id == product_id,
            ProductCommodityCoverage.deleted_at.is_(None),
        )
        .order_by(Commodity.commodity_name)
    )
    return [
        {"coverage": row[0], "commodity_name": row[1], "category_name": row[2]}
        for row in result.all()
    ]


async def get_geography_coverage_with_names(
    session: AsyncSession, coverage_id: UUID
) -> dict | None:
    """Return geography coverage row with geography_name and region_name via JOIN."""
    result = await session.execute(
        select(
            ProductGeographyCoverage,
            Geography.geography_name,
            GeographyRegion.region_name,
        )
        .join(Geography, ProductGeographyCoverage.geography_id == Geography.geography_id)
        .join(GeographyRegion, Geography.region_id == GeographyRegion.region_id)
        .where(ProductGeographyCoverage.id == coverage_id)
    )
    row = result.one_or_none()
    if row is None:
        return None
    cov, geography_name, region_name = row
    return {"coverage": cov, "geography_name": geography_name, "region_name": region_name}


async def get_geography_coverages_for_product_with_names(
    session: AsyncSession, product_id: UUID
) -> list[dict]:
    """Return all geography coverages for a product with joined names."""
    result = await session.execute(
        select(
            ProductGeographyCoverage,
            Geography.geography_name,
            GeographyRegion.region_name,
        )
        .join(Geography, ProductGeographyCoverage.geography_id == Geography.geography_id)
        .join(GeographyRegion, Geography.region_id == GeographyRegion.region_id)
        .where(
            ProductGeographyCoverage.product_id == product_id,
            ProductGeographyCoverage.deleted_at.is_(None),
        )
        .order_by(Geography.geography_name)
    )
    return [
        {"coverage": row[0], "geography_name": row[1], "region_name": row[2]}
        for row in result.all()
    ]


async def get_datatype_coverage_with_name(
    session: AsyncSession, coverage_id: UUID
) -> dict | None:
    """Return datatype coverage row with data_type_name (label) via JOIN."""
    result = await session.execute(
        select(
            ProductDatatypeCoverage,
            DataType.label,
        )
        .join(DataType, ProductDatatypeCoverage.data_type_id == DataType.data_type_id)
        .where(ProductDatatypeCoverage.id == coverage_id)
    )
    row = result.one_or_none()
    if row is None:
        return None
    cov, data_type_name = row
    return {"coverage": cov, "data_type_name": data_type_name}


async def get_datatype_coverages_for_product_with_names(
    session: AsyncSession, product_id: UUID
) -> list[dict]:
    """Return all datatype coverages for a product with joined names."""
    result = await session.execute(
        select(
            ProductDatatypeCoverage,
            DataType.label,
        )
        .join(DataType, ProductDatatypeCoverage.data_type_id == DataType.data_type_id)
        .where(
            ProductDatatypeCoverage.product_id == product_id,
            ProductDatatypeCoverage.deleted_at.is_(None),
        )
        .order_by(DataType.label)
    )
    return [
        {"coverage": row[0], "data_type_name": row[1]}
        for row in result.all()
    ]


async def get_vendor_note_with_creator_name(
    session: AsyncSession, note_id: UUID
) -> dict | None:
    """Return vendor note with created_by_name via JOIN to user_accounts."""
    result = await session.execute(
        select(TenantVendorNote, UserAccount.full_name)
        .outerjoin(UserAccount, TenantVendorNote.created_by == UserAccount.user_id)
        .where(TenantVendorNote.note_id == note_id)
    )
    row = result.one_or_none()
    if row is None:
        return None
    note, created_by_name = row
    return {"note": note, "created_by_name": created_by_name}


async def get_vendor_notes_with_creator_names(
    session: AsyncSession, vendor_id: UUID, *, limit: int = 50, offset: int = 0
) -> tuple[list[dict], int]:
    """Return vendor notes with creator names for list endpoint."""
    count_q = (
        select(func.count())
        .select_from(TenantVendorNote)
        .where(TenantVendorNote.vendor_id == vendor_id)
    )
    total = (await session.execute(count_q)).scalar_one()

    result = await session.execute(
        select(TenantVendorNote, UserAccount.full_name)
        .outerjoin(UserAccount, TenantVendorNote.created_by == UserAccount.user_id)
        .where(TenantVendorNote.vendor_id == vendor_id)
        .order_by(TenantVendorNote.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    return [
        {"note": row[0], "created_by_name": row[1]}
        for row in result.all()
    ], total


async def get_relationship_score_with_names(
    session: AsyncSession, score_id: UUID, tenant_id: UUID
) -> dict | None:
    """Return relationship score with vendor_name and assessed_by_name via JOIN."""
    result = await session.execute(
        select(VendorRelationshipScore, Vendor.vendor_name, UserAccount.full_name)
        .join(Vendor, VendorRelationshipScore.vendor_id == Vendor.vendor_id)
        .outerjoin(UserAccount, VendorRelationshipScore.assessed_by == UserAccount.user_id)
        .where(
            VendorRelationshipScore.score_id == score_id,
            VendorRelationshipScore.tenant_id == tenant_id,
        )
    )
    row = result.one_or_none()
    if row is None:
        return None
    score, vendor_name, assessed_by_name = row
    return {"score": score, "vendor_name": vendor_name, "assessed_by_name": assessed_by_name}


async def get_relationship_scores_with_names(
    session: AsyncSession, vendor_id: UUID, tenant_id: UUID, *, limit: int = 50, offset: int = 0
) -> tuple[list[dict], int]:
    """Return relationship scores with vendor_name and assessed_by_name for list endpoint."""
    count_q = (
        select(func.count())
        .select_from(VendorRelationshipScore)
        .where(
            VendorRelationshipScore.vendor_id == vendor_id,
            VendorRelationshipScore.tenant_id == tenant_id,
        )
    )
    total = (await session.execute(count_q)).scalar_one()

    result = await session.execute(
        select(VendorRelationshipScore, Vendor.vendor_name, UserAccount.full_name)
        .join(Vendor, VendorRelationshipScore.vendor_id == Vendor.vendor_id)
        .outerjoin(UserAccount, VendorRelationshipScore.assessed_by == UserAccount.user_id)
        .where(
            VendorRelationshipScore.vendor_id == vendor_id,
            VendorRelationshipScore.tenant_id == tenant_id,
        )
        .order_by(VendorRelationshipScore.assessment_date.desc())
        .limit(limit)
        .offset(offset)
    )
    return [
        {"score": row[0], "vendor_name": row[1], "assessed_by_name": row[2]}
        for row in result.all()
    ], total


async def get_latest_relationship_score_with_names(
    session: AsyncSession, vendor_id: UUID, tenant_id: UUID
) -> dict | None:
    """Return latest relationship score with vendor_name and assessed_by_name."""
    result = await session.execute(
        select(VendorRelationshipScore, Vendor.vendor_name, UserAccount.full_name)
        .join(Vendor, VendorRelationshipScore.vendor_id == Vendor.vendor_id)
        .outerjoin(UserAccount, VendorRelationshipScore.assessed_by == UserAccount.user_id)
        .where(
            VendorRelationshipScore.vendor_id == vendor_id,
            VendorRelationshipScore.tenant_id == tenant_id,
        )
        .order_by(VendorRelationshipScore.assessment_date.desc())
        .limit(1)
    )
    row = result.one_or_none()
    if row is None:
        return None
    score, vendor_name, assessed_by_name = row
    return {"score": score, "vendor_name": vendor_name, "assessed_by_name": assessed_by_name}


# ─── ProductCapability (Phase 4a) ──────────────────────────────────────────


async def create_product_capability(
    session: AsyncSession,
    capability: ProductCapability,
) -> ProductCapability:
    """Create a new product capability."""
    session.add(capability)
    await session.flush()
    result = await session.execute(select(ProductCapability).where(ProductCapability.capability_id == capability.capability_id))
    return result.scalar_one()


async def get_product_capability_by_id(
    session: AsyncSession,
    capability_id: UUID,
) -> ProductCapability | None:
    """Get capability by ID."""
    result = await session.execute(
        select(ProductCapability).where(
            ProductCapability.capability_id == capability_id,
            ProductCapability.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def list_product_capabilities(
    session: AsyncSession,
    product_id: UUID,
    *,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[ProductCapability], int]:
    """List capabilities for a product with pagination."""
    base = select(ProductCapability).where(
        ProductCapability.product_id == product_id,
        ProductCapability.deleted_at.is_(None),
    )
    count_q = select(func.count()).select_from(ProductCapability).where(
        ProductCapability.product_id == product_id,
        ProductCapability.deleted_at.is_(None),
    )
    total = (await session.execute(count_q)).scalar_one()
    result = await session.execute(
        base.order_by(ProductCapability.created_at.desc())
            .limit(limit)
            .offset(offset)
    )
    return list(result.scalars().all()), total


async def update_product_capability(
    session: AsyncSession,
    capability: ProductCapability,
    data: dict,
) -> ProductCapability:
    """Update a capability."""
    for key, value in data.items():
        setattr(capability, key, value)
    await session.flush()
    await session.refresh(capability)
    return capability


async def delete_product_capability(
    session: AsyncSession,
    capability_id: UUID,
) -> bool:
    """Soft delete a capability."""
    result = await session.execute(
        select(ProductCapability).where(
            ProductCapability.capability_id == capability_id,
            ProductCapability.deleted_at.is_(None),
        )
    )
    capability = result.scalar_one_or_none()
    if capability:
        capability.deleted_at = datetime.now(timezone.utc)
        await session.flush()
        return True
    return False


# ─── TenantVendorNote ───────────────────────────────────────────────────────


async def list_vendor_notes(
    session: AsyncSession,
    vendor_id: UUID,
    *,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[TenantVendorNote], int]:
    base = select(TenantVendorNote).where(TenantVendorNote.vendor_id == vendor_id)
    count_q = (
        select(func.count())
        .select_from(TenantVendorNote)
        .where(TenantVendorNote.vendor_id == vendor_id)
    )

    total = (await session.execute(count_q)).scalar_one()
    result = await session.execute(
        base.order_by(TenantVendorNote.created_at.desc()).limit(limit).offset(offset)
    )
    return list(result.scalars().all()), total


async def create_vendor_note(
    session: AsyncSession, note: TenantVendorNote
) -> TenantVendorNote:
    session.add(note)
    await session.flush()
    result = await session.execute(select(TenantVendorNote).where(TenantVendorNote.note_id == note.note_id))
    return result.scalar_one()


# ─── Vendor Detail Enrichment ──────────────────────────────────────────────


async def get_vendor_enrichment(
    session: AsyncSession, vendor_id: UUID, tenant_id: UUID,
    reporting_currency: str | None = None,
) -> dict:
    """Calculate tenant-specific enrichment fields for VendorDetailRead.

    Returns:
        dict with keys: product_count, tenant_spend, tenant_subscription_count
    """
    from app.domains.contracts.models import Subscription
    from app.domains.reporting.repository import _latest_fx_rate_subquery, _normalised_cost_expr  # cross-domain FX helpers

    # Product count: count of active products for this vendor
    product_count_query = (
        select(func.count(VendorProduct.product_id))
        .where(
            VendorProduct.vendor_id == vendor_id,
            VendorProduct.deleted_at.is_(None),
            VendorProduct.is_active.is_(True),
        )
    )
    product_count = (await session.execute(product_count_query)).scalar_one()

    # Tenant spend: sum of annual costs, FX-normalised to reporting_currency (Bug 8 fix)
    if reporting_currency:
        fx = _latest_fx_rate_subquery(reporting_currency, tenant_id=tenant_id)
        tenant_spend_query = (
            select(func.coalesce(func.sum(_normalised_cost_expr(fx)), 0))
            .join(VendorProduct, Subscription.product_id == VendorProduct.product_id)
            .outerjoin(fx, Subscription.currency_code == fx.c.from_currency)
            .where(
                VendorProduct.vendor_id == vendor_id,
                Subscription.tenant_id == tenant_id,
                Subscription.deleted_at.is_(None),
                VendorProduct.deleted_at.is_(None),
            )
        )
    else:
        tenant_spend_query = (
            select(func.coalesce(func.sum(Subscription.annual_cost), 0))
            .join(VendorProduct, Subscription.product_id == VendorProduct.product_id)
            .where(
                VendorProduct.vendor_id == vendor_id,
                Subscription.tenant_id == tenant_id,
                Subscription.deleted_at.is_(None),
                VendorProduct.deleted_at.is_(None),
            )
        )
    tenant_spend = (await session.execute(tenant_spend_query)).scalar_one()

    # Tenant subscription count: count of active subscriptions for this vendor's products
    subscription_count_query = (
        select(func.count(Subscription.subscription_id))
        .join(VendorProduct, Subscription.product_id == VendorProduct.product_id)
        .where(
            VendorProduct.vendor_id == vendor_id,
            Subscription.tenant_id == tenant_id,
            Subscription.deleted_at.is_(None),
            VendorProduct.deleted_at.is_(None),
        )
    )
    subscription_count = (await session.execute(subscription_count_query)).scalar_one()

    return {
        "product_count": product_count,
        "tenant_spend": tenant_spend if tenant_spend > 0 else None,
        "tenant_subscription_count": subscription_count if subscription_count > 0 else None,
    }


# ─── Vendor Coverage Summary ─────────────────────────────────────────────────


async def get_vendor_coverage_summary(
    session: AsyncSession, vendor_id: UUID
) -> dict:
    """Return distinct display names across all 5 product coverage tables for a vendor.

    Five separate SELECT DISTINCT queries — each is a single indexed JOIN.
    All filter on VendorProduct.vendor_id + deleted_at guards on both sides.
    """
    from app.shared.reference_data import Commodity, Geography, DataType  # cross-domain JOIN dependency
    from app.domains.taxonomy.models import TaxonomyDeliveryMethod, TaxonomyCapability  # cross-domain JOIN dependency

    active_products = (
        VendorProduct.vendor_id == vendor_id,
        VendorProduct.deleted_at.is_(None),
    )

    # 1. Commodities
    comm_rows = await session.execute(
        select(Commodity.commodity_name)
        .join(ProductCommodityCoverage, ProductCommodityCoverage.commodity_id == Commodity.commodity_id)
        .join(VendorProduct, VendorProduct.product_id == ProductCommodityCoverage.product_id)
        .where(*active_products, ProductCommodityCoverage.deleted_at.is_(None))
        .distinct()
        .order_by(Commodity.commodity_name)
    )

    # 2. Geographies
    geo_rows = await session.execute(
        select(Geography.geography_name)
        .join(ProductGeographyCoverage, ProductGeographyCoverage.geography_id == Geography.geography_id)
        .join(VendorProduct, VendorProduct.product_id == ProductGeographyCoverage.product_id)
        .where(*active_products, ProductGeographyCoverage.deleted_at.is_(None))
        .distinct()
        .order_by(Geography.geography_name)
    )

    # 3. Data types
    dt_rows = await session.execute(
        select(DataType.label)
        .join(ProductDatatypeCoverage, ProductDatatypeCoverage.data_type_id == DataType.data_type_id)
        .join(VendorProduct, VendorProduct.product_id == ProductDatatypeCoverage.product_id)
        .where(*active_products, ProductDatatypeCoverage.deleted_at.is_(None))
        .distinct()
        .order_by(DataType.label)
    )

    # 4. Delivery methods
    dm_rows = await session.execute(
        select(TaxonomyDeliveryMethod.label)
        .join(ProductDeliveryMethod, ProductDeliveryMethod.delivery_method_code == TaxonomyDeliveryMethod.code)
        .join(VendorProduct, VendorProduct.product_id == ProductDeliveryMethod.product_id)
        .where(*active_products, ProductDeliveryMethod.deleted_at.is_(None))
        .distinct()
        .order_by(TaxonomyDeliveryMethod.label)
    )

    # 5. Capabilities
    cap_rows = await session.execute(
        select(TaxonomyCapability.label)
        .join(ProductCapability, ProductCapability.capability_code == TaxonomyCapability.code)
        .join(VendorProduct, VendorProduct.product_id == ProductCapability.product_id)
        .where(*active_products, ProductCapability.deleted_at.is_(None))
        .distinct()
        .order_by(TaxonomyCapability.label)
    )

    return {
        "commodities": [r[0] for r in comm_rows],
        "geographies": [r[0] for r in geo_rows],
        "data_types": [r[0] for r in dt_rows],
        "delivery_methods": [r[0] for r in dm_rows],
        "capabilities": [r[0] for r in cap_rows],
    }


# ─── VendorContact (Phase 7) ──────────────────────────────────────────────────


async def list_vendor_contacts(
    session: AsyncSession,
    vendor_id: UUID,
    tenant_id: UUID,
    *,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[VendorContact], int]:
    base = select(VendorContact).where(
        VendorContact.vendor_id == vendor_id,
        VendorContact.tenant_id == tenant_id,
        VendorContact.deleted_at.is_(None),
    )
    count_q = select(func.count()).select_from(VendorContact).where(
        VendorContact.vendor_id == vendor_id,
        VendorContact.tenant_id == tenant_id,
        VendorContact.deleted_at.is_(None),
    )
    total = (await session.execute(count_q)).scalar_one()
    items = (
        await session.execute(
            base.order_by(VendorContact.is_primary.desc(), VendorContact.contact_name)
            .offset(offset)
            .limit(limit)
        )
    ).scalars().all()
    return list(items), total


async def get_vendor_contact_by_id(
    session: AsyncSession, contact_id: UUID, tenant_id: UUID
) -> VendorContact | None:
    result = await session.execute(
        select(VendorContact).where(
            VendorContact.contact_id == contact_id,
            VendorContact.tenant_id == tenant_id,
            VendorContact.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def get_primary_contact(
    session: AsyncSession, vendor_id: UUID, tenant_id: UUID
) -> VendorContact | None:
    result = await session.execute(
        select(VendorContact).where(
            VendorContact.vendor_id == vendor_id,
            VendorContact.tenant_id == tenant_id,
            VendorContact.is_primary.is_(True),
            VendorContact.deleted_at.is_(None),
        ).limit(1)
    )
    return result.scalar_one_or_none()


async def create_vendor_contact(
    session: AsyncSession, contact: VendorContact
) -> VendorContact:
    session.add(contact)
    await session.flush()
    result = await session.execute(select(VendorContact).where(VendorContact.contact_id == contact.contact_id))
    return result.scalar_one()


async def update_vendor_contact(
    session: AsyncSession,
    contact: VendorContact,
    updates: dict,
) -> VendorContact:
    for key, val in updates.items():
        setattr(contact, key, val)
    await session.flush()
    await session.refresh(contact)
    return contact


async def soft_delete_vendor_contact(
    session: AsyncSession, contact: VendorContact
) -> None:
    contact.deleted_at = datetime.now(timezone.utc)
    await session.flush()


# ─── VendorRelationshipScore (Phase 7) ────────────────────────────────────────


async def list_relationship_scores(
    session: AsyncSession,
    vendor_id: UUID,
    tenant_id: UUID,
    *,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[VendorRelationshipScore], int]:
    base = select(VendorRelationshipScore).where(
        VendorRelationshipScore.vendor_id == vendor_id,
        VendorRelationshipScore.tenant_id == tenant_id,
    )
    count_q = select(func.count()).select_from(VendorRelationshipScore).where(
        VendorRelationshipScore.vendor_id == vendor_id,
        VendorRelationshipScore.tenant_id == tenant_id,
    )
    total = (await session.execute(count_q)).scalar_one()
    items = (
        await session.execute(
            base.order_by(VendorRelationshipScore.assessment_date.desc())
            .offset(offset)
            .limit(limit)
        )
    ).scalars().all()
    return list(items), total


async def get_relationship_score_by_id(
    session: AsyncSession, score_id: UUID, tenant_id: UUID
) -> VendorRelationshipScore | None:
    result = await session.execute(
        select(VendorRelationshipScore).where(
            VendorRelationshipScore.score_id == score_id,
            VendorRelationshipScore.tenant_id == tenant_id,
        )
    )
    return result.scalar_one_or_none()


async def get_latest_relationship_score(
    session: AsyncSession, vendor_id: UUID, tenant_id: UUID
) -> VendorRelationshipScore | None:
    result = await session.execute(
        select(VendorRelationshipScore)
        .where(
            VendorRelationshipScore.vendor_id == vendor_id,
            VendorRelationshipScore.tenant_id == tenant_id,
        )
        .order_by(VendorRelationshipScore.assessment_date.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def create_relationship_score(
    session: AsyncSession, score: VendorRelationshipScore
) -> VendorRelationshipScore:
    session.add(score)
    await session.flush()
    result = await session.execute(select(VendorRelationshipScore).where(VendorRelationshipScore.score_id == score.score_id))
    return result.scalar_one()


async def get_all_vendor_ids_with_scores(
    session: AsyncSession, tenant_id: UUID
) -> list[UUID]:
    """Get distinct vendor IDs that have at least one relationship score."""
    result = await session.execute(
        select(VendorRelationshipScore.vendor_id)
        .where(VendorRelationshipScore.tenant_id == tenant_id)
        .distinct()
    )
    return list(result.scalars().all())


# ─── Segment Overlap Matrix (Phase 5) ────────────────────────────────────────


async def get_all_active_vendors_for_segment_matrix(
    session: AsyncSession,
) -> list[Vendor]:
    """Fetch all active, non-deleted vendors for in-Python segment matrix computation.

    A single query is used (simpler and correct for ~30 vendors). The matrix
    itself is computed in the service layer.
    """
    result = await session.execute(
        select(Vendor)
        .where(Vendor.deleted_at.is_(None), Vendor.is_active.is_(True))
        .order_by(Vendor.vendor_name.asc())
    )
    return list(result.scalars().all())


async def list_vendors_by_segment(
    session: AsyncSession,
    segment: str,
    *,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Vendor], int]:
    """Return vendors whose primary_segment equals segment OR whose
    vendor_secondary_segments junction table contains segment.
    """
    secondary_match = select(VendorSecondarySegment.vendor_id).where(
        VendorSecondarySegment.segment_code == segment
    )
    filt = or_(
        Vendor.primary_segment == segment,
        Vendor.vendor_id.in_(secondary_match),
    )
    base = select(Vendor).where(
        Vendor.deleted_at.is_(None), Vendor.is_active.is_(True), filt
    )
    count_q = select(func.count()).select_from(Vendor).where(
        Vendor.deleted_at.is_(None), Vendor.is_active.is_(True), filt
    )
    total = (await session.execute(count_q)).scalar_one()
    result = await session.execute(
        base.order_by(Vendor.vendor_name.asc()).limit(limit).offset(offset)
    )
    return list(result.scalars().all()), total


async def get_latest_scores_per_vendor(
    session: AsyncSession, tenant_id: UUID
) -> list[VendorRelationshipScore]:
    """Get the latest relationship score for every vendor in a single query.

    Uses PostgreSQL DISTINCT ON (vendor_id) ordered by assessment_date DESC,
    created_at DESC so the single most recent row per vendor is always returned.
    The previous GROUP BY + join approach returned multiple rows when two scores
    shared the same assessment_date for the same vendor, producing duplicate
    vendor entries in RelationshipSummaryRead.
    """
    result = await session.execute(
        select(VendorRelationshipScore)
        .distinct(VendorRelationshipScore.vendor_id)
        .where(VendorRelationshipScore.tenant_id == tenant_id)
        .order_by(
            VendorRelationshipScore.vendor_id,
            VendorRelationshipScore.assessment_date.desc(),
            VendorRelationshipScore.created_at.desc(),
        )
    )
    return list(result.scalars().all())


# ─── VendorSwitchingDifficultyCondition (Gap 5) ──────────────────────────────


async def list_switching_conditions(
    session: AsyncSession,
    vendor_id: UUID,
) -> list[VendorSwitchingDifficultyCondition]:
    """Return all active switching difficulty conditions for a vendor, ordered by usage_context."""
    result = await session.execute(
        select(VendorSwitchingDifficultyCondition)
        .where(
            VendorSwitchingDifficultyCondition.vendor_id == vendor_id,
            VendorSwitchingDifficultyCondition.deleted_at.is_(None),
        )
        .order_by(VendorSwitchingDifficultyCondition.usage_context)
    )
    return list(result.scalars().all())


async def get_switching_condition_by_id(
    session: AsyncSession,
    condition_id: UUID,
) -> VendorSwitchingDifficultyCondition | None:
    result = await session.execute(
        select(VendorSwitchingDifficultyCondition).where(
            VendorSwitchingDifficultyCondition.id == condition_id,
            VendorSwitchingDifficultyCondition.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def create_switching_condition(
    session: AsyncSession,
    condition: VendorSwitchingDifficultyCondition,
) -> VendorSwitchingDifficultyCondition:
    session.add(condition)
    await session.flush()
    result = await session.execute(select(VendorSwitchingDifficultyCondition).where(VendorSwitchingDifficultyCondition.id == condition.id))
    return result.scalar_one()


async def update_switching_condition(
    session: AsyncSession,
    condition: VendorSwitchingDifficultyCondition,
    updates: dict,
) -> VendorSwitchingDifficultyCondition:
    for key, val in updates.items():
        setattr(condition, key, val)
    await session.flush()
    return condition


async def soft_delete_switching_condition(
    session: AsyncSession,
    condition: VendorSwitchingDifficultyCondition,
) -> None:
    condition.deleted_at = datetime.now(timezone.utc)
    await session.flush()


# ─── ProductDeliveryMethod ────────────────────────────────────────────────────


async def list_product_delivery_methods(
    session: AsyncSession,
    product_id: UUID,
) -> list[ProductDeliveryMethod]:
    """Return all active delivery methods for a product."""
    result = await session.execute(
        select(ProductDeliveryMethod).where(
            ProductDeliveryMethod.product_id == product_id,
            ProductDeliveryMethod.deleted_at.is_(None),
        ).order_by(ProductDeliveryMethod.delivery_method_code)
    )
    return list(result.scalars().all())


async def get_product_delivery_method_by_id(
    session: AsyncSession,
    delivery_method_id: UUID,
) -> ProductDeliveryMethod | None:
    result = await session.execute(
        select(ProductDeliveryMethod).where(
            ProductDeliveryMethod.id == delivery_method_id,
            ProductDeliveryMethod.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def get_product_delivery_method_by_code(
    session: AsyncSession,
    product_id: UUID,
    delivery_method_code: str,
) -> ProductDeliveryMethod | None:
    """Check if a product+delivery_method_code mapping already exists (non-deleted)."""
    result = await session.execute(
        select(ProductDeliveryMethod).where(
            ProductDeliveryMethod.product_id == product_id,
            ProductDeliveryMethod.delivery_method_code == delivery_method_code,
            ProductDeliveryMethod.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def create_product_delivery_method(
    session: AsyncSession,
    delivery_method: ProductDeliveryMethod,
) -> ProductDeliveryMethod:
    session.add(delivery_method)
    await session.flush()
    result = await session.execute(
        select(ProductDeliveryMethod).where(ProductDeliveryMethod.id == delivery_method.id)
    )
    return result.scalar_one()


async def update_product_delivery_method(
    session: AsyncSession,
    delivery_method: ProductDeliveryMethod,
    data: dict,
) -> ProductDeliveryMethod:
    for key, value in data.items():
        setattr(delivery_method, key, value)
    await session.flush()
    await session.refresh(delivery_method)
    return delivery_method


async def soft_delete_product_delivery_method(
    session: AsyncSession,
    delivery_method: ProductDeliveryMethod,
) -> None:
    delivery_method.deleted_at = datetime.now(timezone.utc)
    await session.flush()
