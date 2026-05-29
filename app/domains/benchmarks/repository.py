"""Repository layer for Benchmark Pricing Network domain.

All SQL lives here. Aggregation queries enforce the ≥5 contributor
anonymity threshold at the data layer.
"""

from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.benchmarks.models import (
    BenchmarkAggregate,
    BenchmarkContribution,
    TenantBenchmarkProfile,
)
from app.domains.benchmarks.utils import _percentile  # re-exported; implementation lives in utils.py
from app.domains.vendors.models import (
    ProductCommodityCoverage,
    ProductMarketCoverage,
    Vendor,
    VendorProduct,
)  # cross-domain JOIN dependency


# ─── TenantBenchmarkProfile ──────────────────────────────────────────────────


async def get_profile_by_tenant(
    session: AsyncSession, tenant_id: UUID
) -> TenantBenchmarkProfile | None:
    result = await session.execute(
        select(TenantBenchmarkProfile).where(
            TenantBenchmarkProfile.tenant_id == tenant_id,
        )
    )
    return result.scalar_one_or_none()


async def create_profile(
    session: AsyncSession, profile: TenantBenchmarkProfile
) -> TenantBenchmarkProfile:
    session.add(profile)
    await session.flush()
    result = await session.execute(select(TenantBenchmarkProfile).where(TenantBenchmarkProfile.profile_id == profile.profile_id))
    return result.scalar_one()


async def update_profile(
    session: AsyncSession, profile: TenantBenchmarkProfile, data: dict
) -> TenantBenchmarkProfile:
    for key, value in data.items():
        setattr(profile, key, value)
    await session.flush()
    await session.refresh(profile)
    return profile


# ─── BenchmarkContribution ───────────────────────────────────────────────────


async def get_contribution_by_tenant_product(
    session: AsyncSession, tenant_id: UUID, product_id: UUID
) -> BenchmarkContribution | None:
    """Return the contribution row for this tenant+product regardless of opt-in state.

    Callers that need only opted-in rows should check is_opted_in themselves.
    Using this without the is_opted_in filter is required to prevent duplicate
    rows on opt-out / re-contribute cycles (see upsert_contribution).
    """
    result = await session.execute(
        select(BenchmarkContribution).where(
            BenchmarkContribution.tenant_id == tenant_id,
            BenchmarkContribution.product_id == product_id,
        )
    )
    return result.scalar_one_or_none()


async def list_tenant_contributions(
    session: AsyncSession, tenant_id: UUID
) -> list[BenchmarkContribution]:
    result = await session.execute(
        select(BenchmarkContribution).where(
            BenchmarkContribution.tenant_id == tenant_id,
        ).order_by(BenchmarkContribution.contributed_at.desc())
    )
    return list(result.scalars().all())


async def list_active_contributions_by_product(
    session: AsyncSession, product_id: UUID
) -> list[BenchmarkContribution]:
    """Return all opted-in, active contributions for a given product."""
    result = await session.execute(
        select(BenchmarkContribution).where(
            BenchmarkContribution.product_id == product_id,
            BenchmarkContribution.is_opted_in.is_(True),
            BenchmarkContribution.is_active.is_(True),
        )
    )
    return list(result.scalars().all())


async def create_contribution(
    session: AsyncSession, contribution: BenchmarkContribution
) -> BenchmarkContribution:
    session.add(contribution)
    await session.flush()
    result = await session.execute(select(BenchmarkContribution).where(BenchmarkContribution.contribution_id == contribution.contribution_id))
    return result.scalar_one()


async def upsert_contribution(
    session: AsyncSession,
    tenant_id: UUID,
    product_id: UUID,
    data: dict,
) -> BenchmarkContribution:
    """Create or update a contribution for this tenant+product pair.

    When updating an existing row, ``is_opted_in`` is intentionally skipped
    so that an explicit opt-out (set by ``deactivate_contribution_by_product``)
    is never silently reversed by a cost-data refresh.  Callers that need to
    re-activate an opted-out contribution must set ``is_opted_in = True``
    explicitly after calling this function (see ``contribute_single_subscription``
    in the service layer).
    """
    existing = await get_contribution_by_tenant_product(session, tenant_id, product_id)
    if existing:
        for key, value in data.items():
            if key == "is_opted_in":
                # Preserve the user-controlled opt-in flag; only dedicated
                # activate / deactivate helpers may change it.
                continue
            setattr(existing, key, value)
        existing.contributed_at = datetime.now(timezone.utc)
        await session.flush()
        await session.refresh(existing)
        return existing
    contribution = BenchmarkContribution(
        tenant_id=tenant_id,
        product_id=product_id,
        contributed_at=datetime.now(timezone.utc),
        **data,
    )
    session.add(contribution)
    await session.flush()
    result = await session.execute(select(BenchmarkContribution).where(BenchmarkContribution.contribution_id == contribution.contribution_id))
    return result.scalar_one()


async def deactivate_contribution_by_product(
    session: AsyncSession, tenant_id: UUID, product_id: UUID
) -> bool:
    """Mark a contribution as opted-out. Returns True if a record was found."""
    contribution = await get_contribution_by_tenant_product(session, tenant_id, product_id)
    if not contribution:
        return False
    contribution.is_opted_in = False
    await session.flush()
    return True


async def get_active_product_ids_for_tenant(
    session: AsyncSession, tenant_id: UUID
) -> list[UUID]:
    """Return product IDs for which this tenant has active opted-in contributions."""
    result = await session.execute(
        select(BenchmarkContribution.product_id).where(
            BenchmarkContribution.tenant_id == tenant_id,
            BenchmarkContribution.is_opted_in.is_(True),
            BenchmarkContribution.is_active.is_(True),
        )
    )
    return list(result.scalars().all())


# ─── BenchmarkAggregate ──────────────────────────────────────────────────────

MIN_CONTRIBUTORS = 5  # Anonymity threshold — never relax without privacy review


async def get_latest_aggregate(
    session: AsyncSession, product_id: UUID
) -> BenchmarkAggregate | None:
    """Return the most recently computed aggregate with ≥5 contributors."""
    result = await session.execute(
        select(BenchmarkAggregate).where(
            BenchmarkAggregate.product_id == product_id,
            BenchmarkAggregate.contributor_count >= MIN_CONTRIBUTORS,
        ).order_by(BenchmarkAggregate.computed_at.desc()).limit(1)
    )
    return result.scalar_one_or_none()


async def get_aggregate_by_period(
    session: AsyncSession,
    product_id: UUID,
    time_period: str,
    pricing_model: str | None = None,
    license_structure: str | None = None,
) -> BenchmarkAggregate | None:
    query = select(BenchmarkAggregate).where(
        BenchmarkAggregate.product_id == product_id,
        BenchmarkAggregate.time_period == time_period,
    )
    if pricing_model is None:
        query = query.where(BenchmarkAggregate.pricing_model.is_(None))
    else:
        query = query.where(BenchmarkAggregate.pricing_model == pricing_model)
    if license_structure is None:
        query = query.where(BenchmarkAggregate.license_structure.is_(None))
    else:
        query = query.where(BenchmarkAggregate.license_structure == license_structure)
    result = await session.execute(query)
    return result.scalar_one_or_none()


async def get_aggregate_history(
    session: AsyncSession, product_id: UUID
) -> list[BenchmarkAggregate]:
    """Return all historical aggregates for a product (≥5 contributors only)."""
    result = await session.execute(
        select(BenchmarkAggregate).where(
            BenchmarkAggregate.product_id == product_id,
            BenchmarkAggregate.contributor_count >= MIN_CONTRIBUTORS,
        ).order_by(BenchmarkAggregate.time_period.asc())
    )
    return list(result.scalars().all())


async def save_aggregate(
    session: AsyncSession, aggregate: BenchmarkAggregate
) -> BenchmarkAggregate:
    session.add(aggregate)
    await session.flush()
    result = await session.execute(select(BenchmarkAggregate).where(BenchmarkAggregate.aggregate_id == aggregate.aggregate_id))
    return result.scalar_one()


async def get_aggregates_by_vendor(
    session: AsyncSession, vendor_id: UUID
) -> list[BenchmarkAggregate]:
    """Return latest aggregate per product for a vendor (≥5 contributors only).

    Uses a sub-query to pick the most recent aggregate per product_id.
    """
    # Subquery: most recent aggregate per product
    latest_sub = (
        select(
            BenchmarkAggregate.product_id,
            func.max(BenchmarkAggregate.computed_at).label("max_computed_at"),
        )
        .where(BenchmarkAggregate.contributor_count >= MIN_CONTRIBUTORS)
        .group_by(BenchmarkAggregate.product_id)
        .subquery()
    )

    result = await session.execute(
        select(BenchmarkAggregate)
        .join(
            latest_sub,
            (BenchmarkAggregate.product_id == latest_sub.c.product_id)
            & (BenchmarkAggregate.computed_at == latest_sub.c.max_computed_at),
        )
        .join(
            VendorProduct,
            BenchmarkAggregate.product_id == VendorProduct.product_id,
        )
        .where(VendorProduct.vendor_id == vendor_id)
    )
    return list(result.scalars().all())


async def get_all_benchmarked_product_ids(session: AsyncSession) -> list[UUID]:
    """Return all product IDs that have at least one contribution."""
    result = await session.execute(
        select(BenchmarkContribution.product_id)
        .where(
            BenchmarkContribution.is_opted_in.is_(True),
            BenchmarkContribution.is_active.is_(True),
        )
        .distinct()
    )
    return list(result.scalars().all())


async def get_product_coverage_counts(
    session: AsyncSession, product_id: UUID
) -> tuple[int, int]:
    """Return (commodity_count, market_count) for a product.

    Used by service layer for per-coverage-unit cost normalisation.
    Vendor model imports are top-level (cross-domain JOIN dependency).
    """
    commodity_count_result = await session.execute(
        select(func.count(ProductCommodityCoverage.id)).where(
            ProductCommodityCoverage.product_id == product_id,
            ProductCommodityCoverage.deleted_at.is_(None),
        )
    )
    commodity_count = commodity_count_result.scalar_one() or 0

    geo_count_result = await session.execute(
        select(func.count(ProductMarketCoverage.id)).where(
            ProductMarketCoverage.product_id == product_id,
            ProductMarketCoverage.deleted_at.is_(None),
        )
    )
    geo_count = geo_count_result.scalar_one() or 0

    return commodity_count, geo_count


async def get_aggregates_by_vendor_filtered(
    session: AsyncSession,
    vendor_id: UUID,
    product_criticality: str | None = None,
    pricing_model: str | None = None,
    license_structure: str | None = None,
) -> list[BenchmarkAggregate]:
    """Return latest aggregate per product for a vendor, optionally filtered.

    pricing_model and license_structure filter on BenchmarkAggregate columns
    (set from the product catalog at compute time) rather than joining through
    VendorProduct — avoids the stale-proxy bug where the filter used the catalog
    default instead of the value actually stored on the aggregate row.

    product_criticality still filters through VendorProduct (that field is not
    denormalized onto the aggregate).
    """
    # Subquery: most recent aggregate per product
    latest_sub = (
        select(
            BenchmarkAggregate.product_id,
            func.max(BenchmarkAggregate.computed_at).label("max_computed_at"),
        )
        .where(BenchmarkAggregate.contributor_count >= MIN_CONTRIBUTORS)
        .group_by(BenchmarkAggregate.product_id)
        .subquery()
    )

    query = (
        select(BenchmarkAggregate)
        .join(
            latest_sub,
            (BenchmarkAggregate.product_id == latest_sub.c.product_id)
            & (BenchmarkAggregate.computed_at == latest_sub.c.max_computed_at),
        )
        .join(
            VendorProduct,
            BenchmarkAggregate.product_id == VendorProduct.product_id,
        )
        .where(VendorProduct.vendor_id == vendor_id)
    )

    if product_criticality is not None:
        query = query.where(VendorProduct.product_criticality == product_criticality)

    if pricing_model is not None:
        query = query.where(BenchmarkAggregate.pricing_model == pricing_model)

    if license_structure is not None:
        query = query.where(BenchmarkAggregate.license_structure == license_structure)

    result = await session.execute(query)
    return list(result.scalars().all())


async def get_product_pricing_dimensions(
    session: AsyncSession, product_id: UUID
) -> tuple[str | None, str | None]:
    """Return (pricing_model, license_structure) from the product catalog.

    Used by service layer to resolve the effective pricing dimensions when
    building contribution records and tagging aggregate rows. Cross-domain
    JOIN dependency — VendorProduct import is top-level in this module.
    """
    result = await session.execute(
        select(VendorProduct.pricing_model, VendorProduct.license_structure).where(
            VendorProduct.product_id == product_id
        )
    )
    row = result.one_or_none()
    if row is None:
        return None, None
    return row[0], row[1]


async def get_product_and_vendor_names(
    session: AsyncSession, product_id: UUID
) -> tuple[str | None, str | None, UUID | None]:
    """Return (product_name, vendor_name, vendor_id) for a product via explicit JOIN.

    Replaces hybrid_property traversals removed from BenchmarkContribution
    and BenchmarkAggregate models. Cross-domain JOIN dependency.
    """
    result = await session.execute(
        select(VendorProduct.product_name, Vendor.vendor_name, Vendor.vendor_id)
        .join(Vendor, VendorProduct.vendor_id == Vendor.vendor_id)
        .where(VendorProduct.product_id == product_id)
    )
    row = result.one_or_none()
    if row is None:
        return None, None, None
    return row[0], row[1], row[2]


