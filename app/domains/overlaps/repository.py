"""Repository layer for OverlapAnalysis.

All SQL lives here.
"""

from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID

from datetime import datetime, timezone

from sqlalchemy import delete, func, or_, select, over, case, update
from sqlalchemy.ext.asyncio import AsyncSession

if TYPE_CHECKING:
    from app.domains.overlaps.engine import CoverageSet

from app.domains.contracts.models import Subscription  # cross-domain JOIN dependency
from app.domains.overlaps.models import OverlapAnalysis, OverlapCoverageDetail, OverlapCluster, OverlapClusterPair
from app.domains.reporting.repository import _latest_fx_rate_subquery, _normalised_cost_expr  # cross-domain FX helpers
from app.domains.vendors.models import (  # cross-domain JOIN dependency
    Vendor,
    ProductCapability,
    ProductCommodityCoverage,
    ProductDatatypeCoverage,
    ProductMarketCoverage,
    VendorProduct,
)
from app.shared.enums import DatatypeCoverageDepth, OverlapDimension, SubscriptionStatus

OVERLAP_SORT_COLUMNS = {
    "composite_overlap_score": OverlapAnalysis.composite_overlap_score,
    "overlap_severity": OverlapAnalysis.overlap_severity,
    "combined_annual_cost": OverlapAnalysis.combined_annual_cost,
    "commodity_overlap_pct": OverlapAnalysis.commodity_overlap_pct,
    "market_overlap_pct": OverlapAnalysis.market_overlap_pct,
    "datatype_overlap_pct": OverlapAnalysis.datatype_overlap_pct,
    "last_computed_at": OverlapAnalysis.last_computed_at,
    "created_at": OverlapAnalysis.created_at,
}


def _latest_per_pair_subquery():
    """Subquery returning overlap_ids that are the latest computation per subscription pair.

    Canonicalises pairs using LEAST/GREATEST so (A,B) and (B,A) are the same pair.
    Uses ROW_NUMBER window function partitioned by the canonical pair, ordered by
    last_computed_at DESC. Only rows with rn=1 are included (Bug 10 fix).
    """
    canonical_a = func.least(
        OverlapAnalysis.subscription_a_id, OverlapAnalysis.subscription_b_id
    )
    canonical_b = func.greatest(
        OverlapAnalysis.subscription_a_id, OverlapAnalysis.subscription_b_id
    )
    rn = func.row_number().over(
        partition_by=[canonical_a, canonical_b],
        order_by=OverlapAnalysis.last_computed_at.desc(),
    ).label("rn")
    sub = (
        select(OverlapAnalysis.overlap_id, rn)
        .subquery()
    )
    return select(sub.c.overlap_id).where(sub.c.rn == 1).subquery()


# ─── List / Read ───────────────────────────────────────────────────────────


async def list_overlaps(
    session: AsyncSession,
    *,
    limit: int = 50,
    offset: int = 0,
    severity: str | None = None,
    min_score: float | None = None,
    vendor_id: UUID | None = None,
    subscription_id: UUID | None = None,
    contract_id: UUID | None = None,
    geographic_market_code: str | None = None,
    include_excluded: bool = False,
    sort_by: str | None = None,
    sort_dir: str = "desc",
) -> tuple[list[OverlapAnalysis], int]:
    # Bug 10 fix: only show the latest computation per subscription pair
    latest_ids = _latest_per_pair_subquery()
    base = select(OverlapAnalysis).where(OverlapAnalysis.overlap_id.in_(select(latest_ids.c.overlap_id)))
    count_q = select(func.count()).select_from(OverlapAnalysis).where(OverlapAnalysis.overlap_id.in_(select(latest_ids.c.overlap_id)))

    # By default, hide excluded overlaps unless explicitly requested
    if not include_excluded:
        base = base.where(OverlapAnalysis.is_excluded.is_(False))
        count_q = count_q.where(OverlapAnalysis.is_excluded.is_(False))

    if severity:
        base = base.where(OverlapAnalysis.overlap_severity == severity)
        count_q = count_q.where(OverlapAnalysis.overlap_severity == severity)

    if min_score is not None:
        base = base.where(OverlapAnalysis.composite_overlap_score >= min_score)
        count_q = count_q.where(OverlapAnalysis.composite_overlap_score >= min_score)

    if vendor_id:
        # Filter overlaps where either product belongs to the given vendor
        product_ids_q = (
            select(VendorProduct.product_id)
            .where(VendorProduct.vendor_id == vendor_id)
        )
        vendor_filter = (
            OverlapAnalysis.product_a_id.in_(product_ids_q)
            | OverlapAnalysis.product_b_id.in_(product_ids_q)
        )
        base = base.where(vendor_filter)
        count_q = count_q.where(vendor_filter)

    if subscription_id is not None:
        sub_filter = or_(
            OverlapAnalysis.subscription_a_id == subscription_id,
            OverlapAnalysis.subscription_b_id == subscription_id,
        )
        base = base.where(sub_filter)
        count_q = count_q.where(sub_filter)

    if contract_id is not None:
        sub_ids = select(Subscription.subscription_id).where(
            Subscription.contract_id == contract_id,
            Subscription.deleted_at.is_(None),
        )
        contract_filter = or_(
            OverlapAnalysis.subscription_a_id.in_(sub_ids),
            OverlapAnalysis.subscription_b_id.in_(sub_ids),
        )
        base = base.where(contract_filter)
        count_q = count_q.where(contract_filter)

    if geographic_market_code is not None:
        # Both products must cover the geographic market — the overlap is only
        # meaningful in this market's context when both sides have coverage there.
        products_in_market = select(ProductMarketCoverage.product_id).where(
            ProductMarketCoverage.geographic_market_code == geographic_market_code,
            ProductMarketCoverage.deleted_at.is_(None),
        )
        market_filter = (
            OverlapAnalysis.product_a_id.in_(products_in_market)
            & OverlapAnalysis.product_b_id.in_(products_in_market)
        )
        base = base.where(market_filter)
        count_q = count_q.where(market_filter)

    sort_col = OVERLAP_SORT_COLUMNS.get(sort_by) if sort_by else None
    if sort_col is not None:
        order = sort_col.desc() if sort_dir == "desc" else sort_col.asc()
    else:
        order = OverlapAnalysis.composite_overlap_score.desc()

    total = (await session.execute(count_q)).scalar_one()
    result = await session.execute(
        base.order_by(order).limit(limit).offset(offset)
    )
    return list(result.scalars().all()), total


async def get_overlap_by_id(
    session: AsyncSession, overlap_id: UUID
) -> OverlapAnalysis | None:
    result = await session.execute(
        select(OverlapAnalysis).where(
            OverlapAnalysis.overlap_id == overlap_id,
        )
    )
    return result.scalar_one_or_none()


# ─── Write ─────────────────────────────────────────────────────────────────


async def create_overlap(
    session: AsyncSession, overlap: OverlapAnalysis
) -> OverlapAnalysis:
    session.add(overlap)
    await session.flush()
    result = await session.execute(select(OverlapAnalysis).where(OverlapAnalysis.overlap_id == overlap.overlap_id))
    return result.scalar_one()


async def bulk_create_overlaps(
    session: AsyncSession, overlaps: list[OverlapAnalysis]
) -> int:
    """Add multiple overlap records in a single flush. Returns the count created."""
    session.add_all(overlaps)
    await session.flush()
    return len(overlaps)


async def update_overlap(
    session: AsyncSession, overlap: OverlapAnalysis, data: dict
) -> OverlapAnalysis:
    for key, value in data.items():
        setattr(overlap, key, value)
    await session.flush()
    await session.refresh(overlap)
    return overlap


async def delete_all_non_excluded_overlaps(
    session: AsyncSession,
    tenant_id: "UUID | None" = None,
) -> int:
    """Delete all non-excluded overlap records for the tenant.

    Defense-in-depth: explicit tenant_id filter alongside RLS (R-ACC-01).
    Returns the number of rows deleted.
    """
    q = delete(OverlapAnalysis).where(
        OverlapAnalysis.is_excluded.is_(False),
    )
    if tenant_id is not None:
        q = q.where(OverlapAnalysis.tenant_id == tenant_id)
    result = await session.execute(q)
    await session.flush()
    return result.rowcount


# ─── Subscriptions with coverage (for engine input) ───────────────────────


async def get_active_subscriptions_with_coverage(
    session: AsyncSession,
) -> list["CoverageSet"]:
    """Load all active subscriptions with coverage data via explicit JOINs.

    R-OVL-03: Only active subscriptions within the current tenant (RLS-scoped).
    Returns CoverageSet objects directly — no ORM relationship traversal.
    """
    from app.domains.overlaps.engine import CoverageSet

    # Fetch active subscriptions
    sub_result = await session.execute(
        select(
            Subscription.subscription_id,
            Subscription.product_id,
            Subscription.annual_cost,
            Subscription.currency_code,
            VendorProduct.product_criticality,
        )
        .join(VendorProduct, Subscription.product_id == VendorProduct.product_id)
        .where(
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status.in_(
                [SubscriptionStatus.ACTIVE, SubscriptionStatus.PENDING_RENEWAL]
            ),
        )
    )
    sub_rows = sub_result.all()

    if not sub_rows:
        return []

    product_ids = list({row.product_id for row in sub_rows})

    # Fetch commodity coverages for all products
    comm_result = await session.execute(
        select(ProductCommodityCoverage.product_id, ProductCommodityCoverage.commodity_id)
        .where(
            ProductCommodityCoverage.product_id.in_(product_ids),
            ProductCommodityCoverage.deleted_at.is_(None),
        )
    )
    commodity_map: dict = {}
    for row in comm_result.all():
        commodity_map.setdefault(row.product_id, set()).add(row.commodity_id)

    # Fetch market coverages for all products
    geo_result = await session.execute(
        select(ProductMarketCoverage.product_id, ProductMarketCoverage.geographic_market_code)
        .where(
            ProductMarketCoverage.product_id.in_(product_ids),
            ProductMarketCoverage.deleted_at.is_(None),
        )
    )
    market_map: dict = {}
    for row in geo_result.all():
        market_map.setdefault(row.product_id, set()).add(row.geographic_market_code)

    # Fetch datatype coverages for all products
    dt_result = await session.execute(
        select(
            ProductDatatypeCoverage.product_id,
            ProductDatatypeCoverage.data_type_id,
            ProductDatatypeCoverage.coverage_depth,
        )
        .where(
            ProductDatatypeCoverage.product_id.in_(product_ids),
            ProductDatatypeCoverage.deleted_at.is_(None),
        )
    )
    datatype_map: dict = {}  # product_id -> {data_type_id: depth}
    for row in dt_result.all():
        if row.product_id not in datatype_map:
            datatype_map[row.product_id] = {}
        datatype_map[row.product_id][row.data_type_id] = row.coverage_depth

    coverage_sets = []
    for row in sub_rows:
        pid = row.product_id
        dt_depths = datatype_map.get(pid, {})
        coverage_sets.append(CoverageSet(
            subscription_id=row.subscription_id,
            product_id=pid,
            annual_cost=row.annual_cost,
            currency_code=row.currency_code,
            commodity_ids=frozenset(commodity_map.get(pid, set())),
            market_ids=frozenset(market_map.get(pid, set())),
            datatype_ids=frozenset(dt_depths.keys()),
            datatype_depths=dt_depths,
            product_criticality=row.product_criticality,
            embeddedness_count=0,
        ))

    return coverage_sets


# ─── Excluded pairs ───────────────────────────────────────────────────────


async def get_excluded_overlap_pairs(
    session: AsyncSession,
) -> set[tuple[UUID, UUID]]:
    """Return set of canonicalised (sub_a, sub_b) tuples for excluded overlaps."""
    result = await session.execute(
        select(
            OverlapAnalysis.subscription_a_id,
            OverlapAnalysis.subscription_b_id,
        ).where(OverlapAnalysis.is_excluded.is_(True))
    )
    pairs: set[tuple[UUID, UUID]] = set()
    for row in result.all():
        pairs.add(tuple(sorted((row[0], row[1]))))
    return pairs


# ─── Overlaps with savings (for currency-normalised aggregation) ──────────


async def get_non_excluded_overlaps_with_savings(
    session: AsyncSession,
    tenant_id: "UUID | None" = None,
) -> list[OverlapAnalysis]:
    """Return non-excluded overlap records that have potential savings.

    Used by the cost engine to normalise savings to reporting currency
    before aggregation (R-CST-01 + R-CST-05).
    """
    # Bug 10 fix: only return the latest computation per subscription pair
    latest_ids = _latest_per_pair_subquery()
    q = (
        select(OverlapAnalysis)
        .where(
            OverlapAnalysis.is_excluded.is_(False),
            OverlapAnalysis.potential_savings_low.isnot(None),
            OverlapAnalysis.overlap_id.in_(select(latest_ids.c.overlap_id)),
        )
    )
    if tenant_id is not None:
        q = q.where(OverlapAnalysis.tenant_id == tenant_id)
    result = await session.execute(q)
    return list(result.scalars().all())


# ─── Summary / Aggregates ─────────────────────────────────────────────────


async def get_overlap_summary(
    session: AsyncSession,
    *,
    reporting_currency: str,
    tenant_id: "UUID | None" = None,
    geographic_market_code: "str | None" = None,
) -> dict:
    """Aggregate overlap statistics for the tenant dashboard.

    Returns counts by severity, total potential savings range normalised to
    reporting_currency (R-CST-01), and the number of excluded pairs.
    When geographic_market_code is given, all counts are scoped to pairs where
    both products cover that geographic market.
    """
    # Bug 10 fix: only aggregate the latest computation per subscription pair
    latest_ids = _latest_per_pair_subquery()
    latest_filter = OverlapAnalysis.overlap_id.in_(select(latest_ids.c.overlap_id))

    # Optional geographic market scope — same semantics as list_overlaps filter.
    market_filter = None
    if geographic_market_code is not None:
        products_in_market = select(ProductMarketCoverage.product_id).where(
            ProductMarketCoverage.geographic_market_code == geographic_market_code,
            ProductMarketCoverage.deleted_at.is_(None),
        )
        market_filter = (
            OverlapAnalysis.product_a_id.in_(products_in_market)
            & OverlapAnalysis.product_b_id.in_(products_in_market)
        )

    # Severity counts (non-excluded only)
    severity_q = (
        select(
            OverlapAnalysis.overlap_severity,
            func.count().label("cnt"),
        )
        .where(OverlapAnalysis.is_excluded.is_(False), latest_filter)
        .group_by(OverlapAnalysis.overlap_severity)
    )
    if market_filter is not None:
        severity_q = severity_q.where(market_filter)
    severity_result = await session.execute(severity_q)
    severity_counts = {row[0]: row[1] for row in severity_result.all()}

    # Total potential savings — FX-normalised to reporting_currency (R-CST-01).
    # Join the latest FX rate per currency so that savings in any currency are
    # converted before aggregation. COALESCE(rate, 1) handles the same-currency
    # identity case (no FX row required).
    fx = _latest_fx_rate_subquery(reporting_currency, tenant_id=tenant_id)
    savings_q = (
        select(
            func.coalesce(
                func.sum(_normalised_cost_expr(fx, OverlapAnalysis.potential_savings_low)), 0
            ),
            func.coalesce(
                func.sum(_normalised_cost_expr(fx, OverlapAnalysis.potential_savings_high)), 0
            ),
        )
        .outerjoin(fx, OverlapAnalysis.currency_code == fx.c.from_currency)
        .where(
            OverlapAnalysis.is_excluded.is_(False),
            OverlapAnalysis.potential_savings_low.isnot(None),
            latest_filter,
        )
    )
    if market_filter is not None:
        savings_q = savings_q.where(market_filter)
    savings_result = await session.execute(savings_q)
    savings_row = savings_result.one()

    # Total overlap count and excluded count (latest per pair only)
    total_q = select(func.count()).select_from(OverlapAnalysis).where(latest_filter)
    if market_filter is not None:
        total_q = total_q.where(market_filter)
    total_count = (await session.execute(total_q)).scalar_one()

    excluded_q = (
        select(func.count())
        .select_from(OverlapAnalysis)
        .where(OverlapAnalysis.is_excluded.is_(True), latest_filter)
    )
    if market_filter is not None:
        excluded_q = excluded_q.where(market_filter)
    excluded_count = (await session.execute(excluded_q)).scalar_one()

    # Average composite score (non-excluded only)
    avg_q = select(
        func.coalesce(func.avg(OverlapAnalysis.composite_overlap_score), 0)
    ).where(OverlapAnalysis.is_excluded.is_(False), latest_filter)
    if market_filter is not None:
        avg_q = avg_q.where(market_filter)
    avg_score = (await session.execute(avg_q)).scalar_one()

    return {
        "total_overlaps": total_count - excluded_count,
        "excluded_count": excluded_count,
        "severity_counts": {
            "CRITICAL": severity_counts.get("CRITICAL", 0),
            "HIGH": severity_counts.get("HIGH", 0),
            "MEDIUM": severity_counts.get("MEDIUM", 0),
            "LOW": severity_counts.get("LOW", 0),
        },
        "total_potential_savings_low": savings_row[0],
        "total_potential_savings_high": savings_row[1],
        "average_composite_score": avg_score,
        "reporting_currency": reporting_currency,
    }


# ─── Phase 4b: Overlap Coverage Details ───────────────────────────────────


async def bulk_create_overlap_details(
    session: AsyncSession, details: list[OverlapCoverageDetail]
) -> int:
    """Add multiple overlap detail records in a single flush. Returns the count created."""
    session.add_all(details)
    await session.flush()
    return len(details)


async def get_overlap_coverage_details(
    session: AsyncSession,
    overlap_id: UUID,
    dimension: OverlapDimension | None = None,
) -> list[OverlapCoverageDetail]:
    """Get all detail records for an overlap, optionally filtered by dimension."""
    q = select(OverlapCoverageDetail).where(
        OverlapCoverageDetail.overlap_id == overlap_id
    )
    if dimension:
        q = q.where(OverlapCoverageDetail.dimension == dimension)
    q = q.order_by(OverlapCoverageDetail.item_name)
    result = await session.execute(q)
    return list(result.scalars().all())


async def get_previous_overlap_id(
    session: AsyncSession,
    overlap_id: UUID,
) -> UUID | None:
    """Return the overlap_id of the computation immediately before this one for the same product pair.

    Used to populate previous_overlap_id in OverlapDetailRead so the frontend
    diff panel can activate without requiring a separate API call.
    """
    # Fetch the current overlap to get its product pair + timestamp
    current_result = await session.execute(
        select(
            OverlapAnalysis.product_a_id,
            OverlapAnalysis.product_b_id,
            OverlapAnalysis.last_computed_at,
        ).where(OverlapAnalysis.overlap_id == overlap_id)
    )
    row = current_result.one_or_none()
    if row is None:
        return None

    prod_a, prod_b, computed_at = row

    # Find the most recent prior overlap for the same product pair (either direction)
    prior_result = await session.execute(
        select(OverlapAnalysis.overlap_id)
        .where(
            OverlapAnalysis.last_computed_at < computed_at,
            (
                (
                    (OverlapAnalysis.product_a_id == prod_a)
                    & (OverlapAnalysis.product_b_id == prod_b)
                )
                | (
                    (OverlapAnalysis.product_a_id == prod_b)
                    & (OverlapAnalysis.product_b_id == prod_a)
                )
            ),
        )
        .order_by(OverlapAnalysis.last_computed_at.desc())
        .limit(1)
    )
    return prior_result.scalar_one_or_none()


async def get_overlap_history(
    session: AsyncSession,
    product_a_id: UUID,
    product_b_id: UUID,
    tenant_id: UUID,
) -> list[OverlapAnalysis]:
    """Get all historical overlap records for a product pair, ordered by computed_at."""
    # Order can be either (a, b) or (b, a) - check both
    q = (
        select(OverlapAnalysis)
        .where(
            OverlapAnalysis.tenant_id == tenant_id,
            (
                (
                    (OverlapAnalysis.product_a_id == product_a_id)
                    & (OverlapAnalysis.product_b_id == product_b_id)
                )
                | (
                    (OverlapAnalysis.product_a_id == product_b_id)
                    & (OverlapAnalysis.product_b_id == product_a_id)
                )
            ),
        )
        .order_by(OverlapAnalysis.last_computed_at)
    )
    result = await session.execute(q)
    return list(result.scalars().all())


# ─── Phase 4b: Overlap Clusters ───────────────────────────────────────────


async def delete_all_clusters(
    session: AsyncSession,
    tenant_id: UUID,
) -> int:
    """Soft-delete all overlap clusters and hard-delete their pair links."""
    # Hard-delete cluster pair links first (no soft-delete on join table)
    active_cluster_ids_q = (
        select(OverlapCluster.cluster_id)
        .where(OverlapCluster.tenant_id == tenant_id)
        .where(OverlapCluster.deleted_at.is_(None))
    )
    await session.execute(
        delete(OverlapClusterPair).where(
            OverlapClusterPair.cluster_id.in_(active_cluster_ids_q)
        )
    )
    # Soft-delete the clusters themselves
    q = (
        update(OverlapCluster)
        .where(OverlapCluster.tenant_id == tenant_id)
        .where(OverlapCluster.deleted_at.is_(None))
        .values(deleted_at=datetime.now(timezone.utc))
    )
    result = await session.execute(q)
    await session.flush()
    return result.rowcount


async def save_overlap_cluster_pairs(
    session: AsyncSession,
    cluster_id: UUID,
    overlap_ids: list[UUID],
    tenant_id: UUID,
) -> None:
    """Bulk-insert cluster-pair link records."""
    if not overlap_ids:
        return
    pairs = [
        OverlapClusterPair(cluster_id=cluster_id, overlap_id=oid, tenant_id=tenant_id)
        for oid in overlap_ids
    ]
    session.add_all(pairs)
    await session.flush()


async def get_subscription_display_names(
    session: AsyncSession,
    subscription_ids: list[UUID],
) -> dict[str, str]:
    """Return {subscription_id_str: 'Vendor — Product'} for the given IDs.

    Used to enrich OverlapClusterRead without storing names in the DB.
    Batches all IDs in a single query; cross-domain JOIN on vendor_products and vendors.
    """
    if not subscription_ids:
        return {}
    q = (
        select(Subscription.subscription_id, Vendor.vendor_name, VendorProduct.product_name)
        .select_from(Subscription)
        .join(VendorProduct, VendorProduct.product_id == Subscription.product_id)
        .join(Vendor, Vendor.vendor_id == VendorProduct.vendor_id)
        .where(Subscription.subscription_id.in_(subscription_ids))
        .where(Subscription.deleted_at.is_(None))
    )
    result = await session.execute(q)
    return {
        str(row[0]): f"{row[1]} — {row[2]}"
        for row in result.all()
    }


async def get_active_overlap_pairs_for_clustering(
    session: AsyncSession,
    tenant_id: UUID,
    min_composite_score: Decimal | None = None,
) -> list[OverlapAnalysis]:
    """Get latest non-excluded overlap pairs above the materiality threshold."""
    threshold = min_composite_score if min_composite_score is not None else Decimal("15.0")
    latest_ids = _latest_per_pair_subquery()
    q = (
        select(OverlapAnalysis)
        .where(OverlapAnalysis.overlap_id.in_(select(latest_ids.c.overlap_id)))
        .where(OverlapAnalysis.tenant_id == tenant_id)
        .where(OverlapAnalysis.deleted_at.is_(None))
        .where(OverlapAnalysis.is_excluded.is_(False))
        .where(OverlapAnalysis.composite_overlap_score >= threshold)
    )
    result = await session.execute(q)
    return list(result.scalars().all())


async def save_overlap_cluster(
    session: AsyncSession,
    cluster: OverlapCluster,
) -> OverlapCluster:
    """Save a computed overlap cluster."""
    session.add(cluster)
    await session.flush()
    result = await session.execute(select(OverlapCluster).where(OverlapCluster.cluster_id == cluster.cluster_id))
    return result.scalar_one()


async def get_overlap_clusters(
    session: AsyncSession,
    tenant_id: UUID,
    skip: int = 0,
    limit: int = 100,
) -> list[OverlapCluster]:
    """List active (non-soft-deleted) overlap clusters for tenant."""
    q = (
        select(OverlapCluster)
        .where(OverlapCluster.tenant_id == tenant_id)
        .where(OverlapCluster.deleted_at.is_(None))
        .order_by(OverlapCluster.computed_at.desc())
        .limit(limit)
        .offset(skip)
    )
    result = await session.execute(q)
    return list(result.scalars().all())


async def get_overlap_cluster(
    session: AsyncSession,
    cluster_id: UUID,
    tenant_id: UUID,
) -> OverlapCluster | None:
    """Get specific active cluster by ID."""
    result = await session.execute(
        select(OverlapCluster).where(
            OverlapCluster.cluster_id == cluster_id,
            OverlapCluster.tenant_id == tenant_id,
            OverlapCluster.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def get_subscriptions_with_coverage(
    session: AsyncSession,
    tenant_id: UUID,
) -> list[dict]:
    """Get all active subscriptions with their coverage details for clustering.

    Returns list of dicts with subscription info + coverage arrays.
    Uses CoverageSet objects from get_active_subscriptions_with_coverage (no ORM traversal).
    """
    coverage_sets = await get_active_subscriptions_with_coverage(session)

    return [
        {
            "subscription_id": cs.subscription_id,
            "product_id": cs.product_id,
            "annual_cost": cs.annual_cost,
            "currency_code": cs.currency_code,
            "commodity_ids": list(cs.commodity_ids),
            "market_ids": list(cs.market_ids),
            "datatype_ids": list(cs.datatype_ids),
        }
        for cs in coverage_sets
    ]


# ─── Phase 2B: Product queries for overlap detail enrichment ───────────────


async def get_product_for_overlap(
    session: AsyncSession, product_id: UUID
) -> VendorProduct | None:
    """Load a VendorProduct with coverage relationships for overlap detail display.

    Cross-domain query (VendorProduct) kept in repository layer per boundary rules.
    """
    result = await session.execute(
        select(VendorProduct).where(VendorProduct.product_id == product_id)
    )
    return result.scalar_one_or_none()


async def get_capability_comparison(
    session: AsyncSession, product_a_id: UUID, product_b_id: UUID
) -> dict:
    """Compare ProductCapability records between two products.

    Returns dict with product_a_only, product_b_only, and shared capability lists.
    Cross-domain query (ProductCapability) kept in repository layer per boundary rules.
    """
    stmt_a = select(ProductCapability.capability_code).where(
        ProductCapability.product_id == product_a_id
    )
    stmt_b = select(ProductCapability.capability_code).where(
        ProductCapability.product_id == product_b_id
    )

    caps_a = set((await session.execute(stmt_a)).scalars().all())
    caps_b = set((await session.execute(stmt_b)).scalars().all())

    return {
        "product_a_only": list(caps_a - caps_b),
        "product_b_only": list(caps_b - caps_a),
        "shared": list(caps_a & caps_b),
    }
