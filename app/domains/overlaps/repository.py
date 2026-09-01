"""Repository layer for OverlapAnalysis.

All SQL lives here.
"""

from decimal import Decimal
from datetime import date as date_cls, datetime, timedelta, timezone
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import delete, func, or_, select, over, case, update
from sqlalchemy.ext.asyncio import AsyncSession

if TYPE_CHECKING:
    from app.domains.overlaps.engine import CoverageSet

from app.domains.contracts.models import Contract, Subscription, SubscriptionDependency, SubscriptionUserAssignment  # cross-domain JOIN dependency
from app.domains.portfolio_insights.models import ProductSwitchingScore  # cross-domain JOIN dependency
from app.domains.overlaps.models import OverlapAnalysis, OverlapCoverageDetail, OverlapCluster, OverlapClusterPair
from app.domains.reporting.repository import _latest_fx_rate_subquery, _normalised_cost_expr  # cross-domain FX helpers
from app.domains.vendors.models import (  # cross-domain JOIN dependency
    ProductCapability,
    ProductCommodityCoverage,
    ProductDatatypeCoverage,
    ProductDeliveryMethod,
    ProductMarketCoverage,
    VendorProduct,
    Vendor,
)
from app.domains.usage.models import UsageRecord  # cross-domain JOIN dependency
from app.shared.enums import DatatypeCoverageDepth, OverlapDimension, SubscriptionStatus, UsageType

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
    market_hub_code: str | None = None,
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

    if market_hub_code is not None:
        # Both products must cover the market hub — the overlap is only
        # meaningful in this hub's context when both sides have coverage there.
        products_in_market = select(ProductMarketCoverage.product_id).where(
            ProductMarketCoverage.market_hub_code == market_hub_code,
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
            VendorProduct.pricing_model,
            VendorProduct.license_structure,
        )
        .join(VendorProduct, Subscription.product_id == VendorProduct.product_id)
        .where(
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status.in_(
                [SubscriptionStatus.ACTIVE, SubscriptionStatus.PENDING_RENEWAL]
            ),
            # GAP 2: CoverageSet.annual_cost is typed as a non-optional Decimal —
            # a subscription with an unknown fee has no cost to normalise or combine
            # with another's, so it must never reach the pure engine. Filtering here
            # (not just in the service-layer loop) keeps that type contract true at
            # construction time.
            Subscription.annual_cost.isnot(None),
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
        select(ProductMarketCoverage.product_id, ProductMarketCoverage.market_hub_code)
        .where(
            ProductMarketCoverage.product_id.in_(product_ids),
            ProductMarketCoverage.deleted_at.is_(None),
        )
    )
    market_map: dict = {}
    for row in geo_result.all():
        market_map.setdefault(row.product_id, set()).add(row.market_hub_code)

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
            pricing_model=row.pricing_model,
            license_structure=row.license_structure,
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
    market_hub_code: "str | None" = None,
) -> dict:
    """Aggregate overlap statistics for the tenant dashboard.

    Returns counts by severity, total potential savings range normalised to
    reporting_currency (R-CST-01), and the number of excluded pairs.
    When market_hub_code is given, all counts are scoped to pairs where
    both products cover that market hub.
    """
    # Bug 10 fix: only aggregate the latest computation per subscription pair
    latest_ids = _latest_per_pair_subquery()
    latest_filter = OverlapAnalysis.overlap_id.in_(select(latest_ids.c.overlap_id))

    # Optional market hub scope — same semantics as list_overlaps filter.
    market_filter = None
    if market_hub_code is not None:
        products_in_market = select(ProductMarketCoverage.product_id).where(
            ProductMarketCoverage.market_hub_code == market_hub_code,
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


async def get_latest_scores_for_pairs(
    session: AsyncSession,
    subscription_pairs: list[tuple[UUID, UUID]],
) -> dict[tuple[UUID, UUID], Decimal]:
    """Batch-fetch the most recent composite_overlap_score for each subscription pair.

    Returns a dict keyed by canonical (min_id, max_id) tuple → score.
    Used by compute_overlaps to populate score_delta without N+1 queries.
    """
    if not subscription_pairs:
        return {}

    canonical = _latest_per_pair_subquery()
    result = await session.execute(
        select(
            OverlapAnalysis.subscription_a_id,
            OverlapAnalysis.subscription_b_id,
            OverlapAnalysis.composite_overlap_score,
        )
        .where(OverlapAnalysis.overlap_id.in_(select(canonical.c.overlap_id)))
    )
    scores: dict[tuple[UUID, UUID], Decimal] = {}
    for row in result.all():
        key = (
            min(row.subscription_a_id, row.subscription_b_id),
            max(row.subscription_a_id, row.subscription_b_id),
        )
        scores[key] = row.composite_overlap_score
    return scores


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
            "pricing_model": cs.pricing_model,
            "license_structure": cs.license_structure,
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

    Returns dict with product_a_only, product_b_only, shared capability lists,
    and vendor names for Venn diagram labels.
    Cross-domain query (ProductCapability, VendorProduct, Vendor) kept in repository layer.
    """
    stmt_a = select(ProductCapability.capability_code).where(
        ProductCapability.product_id == product_a_id
    )
    stmt_b = select(ProductCapability.capability_code).where(
        ProductCapability.product_id == product_b_id
    )

    caps_a = set((await session.execute(stmt_a)).scalars().all())
    caps_b = set((await session.execute(stmt_b)).scalars().all())

    # Fetch vendor names for Venn circle labels
    vn_result = await session.execute(
        select(VendorProduct.product_id, Vendor.vendor_name)
        .select_from(VendorProduct)
        .join(Vendor, Vendor.vendor_id == VendorProduct.vendor_id)
        .where(VendorProduct.product_id.in_([product_a_id, product_b_id]))
    )
    vn_map = {row.product_id: row.vendor_name for row in vn_result.all()}

    return {
        "product_a_only": list(caps_a - caps_b),
        "product_b_only": list(caps_b - caps_a),
        "shared": list(caps_a & caps_b),
        "vendor_name_a": vn_map.get(product_a_id),
        "vendor_name_b": vn_map.get(product_b_id),
    }


# ─── Expanded Row Context ──────────────────────────────────────────────────


async def get_overlap_expanded_context(
    session: AsyncSession,
    overlap_id: UUID,
) -> dict:
    """Fetch all data for the 4-panel expanded row in a single aggregated call.

    Cross-domain queries: contracts (Contract, Subscription, SubscriptionUserAssignment),
    vendors (ProductDeliveryMethod), usage (UsageRecord).
    Returns a plain dict; service layer builds the Pydantic schema.
    """
    overlap = await get_overlap_by_id(session, overlap_id)
    if overlap is None:
        return {}

    sub_ids = [overlap.subscription_a_id, overlap.subscription_b_id]

    # Fetch subscription + contract + vendor name in one JOIN
    sub_result = await session.execute(
        select(
            Subscription.subscription_id,
            Subscription.product_id,
            Subscription.annual_cost,
            Subscription.licensed_seats,
            Subscription.actual_users,
            Subscription.pricing_model,
            Subscription.license_structure,
            Contract.contract_end_date,
            Contract.notice_period_days,
            Vendor.vendor_name,
        )
        .select_from(Subscription)
        .join(Contract, Contract.contract_id == Subscription.contract_id)
        .join(VendorProduct, VendorProduct.product_id == Subscription.product_id)
        .join(Vendor, Vendor.vendor_id == VendorProduct.vendor_id)
        .where(
            Subscription.subscription_id.in_(sub_ids),
            Subscription.deleted_at.is_(None),
        )
    )
    sub_rows: dict[UUID, object] = {row.subscription_id: row for row in sub_result.all()}

    # Latest utilisation per subscription (most recent period_end)
    util_data: dict[UUID, Decimal | None] = {}
    for sub_id in sub_ids:
        util_result = await session.execute(
            select(UsageRecord.utilisation_pct)
            .where(UsageRecord.subscription_id == sub_id)
            .order_by(UsageRecord.period_end.desc())
            .limit(1)
        )
        util_data[sub_id] = util_result.scalar_one_or_none()

    # Latest last_access_date per subscription (MAX across all active assignments)
    last_access: dict[UUID, date_cls | None] = {}
    for sub_id in sub_ids:
        la_result = await session.execute(
            select(func.max(SubscriptionUserAssignment.last_access_date))
            .where(
                SubscriptionUserAssignment.subscription_id == sub_id,
                SubscriptionUserAssignment.deleted_at.is_(None),
            )
        )
        last_access[sub_id] = la_result.scalar_one_or_none()

    # Average sessions per week: AVG(usage_value) where usage_type = SESSIONS_PER_WEEK
    avg_sessions: dict[UUID, Decimal | None] = {}
    for sub_id in sub_ids:
        sess_result = await session.execute(
            select(func.avg(UsageRecord.usage_value))
            .where(
                UsageRecord.subscription_id == sub_id,
                UsageRecord.usage_type == UsageType.SESSIONS_PER_WEEK,
            )
        )
        avg_sessions[sub_id] = sess_result.scalar_one_or_none()

    # Shared delivery methods — query once, partition by product_id
    row_a = sub_rows.get(overlap.subscription_a_id)
    row_b = sub_rows.get(overlap.subscription_b_id)
    shared_delivery: list[str] = []
    if row_a and row_b:
        dm_result = await session.execute(
            select(
                ProductDeliveryMethod.delivery_method_code,
                ProductDeliveryMethod.product_id,
            )
            .where(
                ProductDeliveryMethod.product_id.in_([row_a.product_id, row_b.product_id]),
                ProductDeliveryMethod.deleted_at.is_(None),
            )
        )
        all_dm = dm_result.all()
        methods_a = {r.delivery_method_code for r in all_dm if r.product_id == row_a.product_id}
        methods_b = {r.delivery_method_code for r in all_dm if r.product_id == row_b.product_id}
        shared_delivery = sorted(methods_a & methods_b)

    # Preferred vendor: lower annual_cost wins (LOWER_COST rule),
    # UNLESS switching_difficulty_avg > 7 OR cheaper sub has MISSION_CRITICAL dependency
    # then retain the harder-to-replace subscription (HARDER_TO_REPLACE rule).
    preferred_sub_id: UUID | None = None
    preferred_reason: str | None = None
    # GAP 2: the LOWER_COST rule can't be applied when either subscription's fee
    # is unknown — leave preferred_sub_id unset rather than guessing which is cheaper.
    if row_a and row_b and row_a.annual_cost is not None and row_b.annual_cost is not None:
        cheaper_sub_id = (
            overlap.subscription_a_id
            if row_a.annual_cost <= row_b.annual_cost
            else overlap.subscription_b_id
        )
        cheaper_product_id = (
            row_a.product_id if cheaper_sub_id == overlap.subscription_a_id else row_b.product_id
        )
        other_sub_id = (
            overlap.subscription_b_id
            if cheaper_sub_id == overlap.subscription_a_id
            else overlap.subscription_a_id
        )

        # Check switching_difficulty_avg for the cheaper product
        sd_result = await session.execute(
            select(ProductSwitchingScore.switching_difficulty_avg)
            .where(
                ProductSwitchingScore.product_id == cheaper_product_id,
                ProductSwitchingScore.deleted_at.is_(None),
            )
            .order_by(ProductSwitchingScore.computed_at.desc())
            .limit(1)
        )
        switching_difficulty_avg = sd_result.scalar_one_or_none()
        hard_to_switch = (
            switching_difficulty_avg is not None and switching_difficulty_avg > Decimal("70")
        )

        # Check for MISSION_CRITICAL dependencies on the cheaper subscription
        mc_result = await session.execute(
            select(func.count())
            .select_from(SubscriptionDependency)
            .where(
                SubscriptionDependency.subscription_id == cheaper_sub_id,
                SubscriptionDependency.criticality == "MISSION_CRITICAL",
                SubscriptionDependency.deleted_at.is_(None),
            )
        )
        has_mission_critical = (mc_result.scalar_one() or 0) > 0

        if hard_to_switch or has_mission_critical:
            preferred_sub_id = other_sub_id
            preferred_reason = "HARDER_TO_REPLACE"
        else:
            preferred_sub_id = cheaper_sub_id
            preferred_reason = "LOWER_COST"

    sub_a = sub_rows.get(overlap.subscription_a_id)
    sub_b = sub_rows.get(overlap.subscription_b_id)

    return {
        "overlap_id": overlap_id,
        "contract_a_end_date": sub_a.contract_end_date if sub_a else None,
        "contract_a_notice_period_days": sub_a.notice_period_days if sub_a else None,
        "contract_b_end_date": sub_b.contract_end_date if sub_b else None,
        "contract_b_notice_period_days": sub_b.notice_period_days if sub_b else None,
        "vendor_name_a": sub_a.vendor_name if sub_a else None,
        "vendor_name_b": sub_b.vendor_name if sub_b else None,
        "preferred_retain_subscription_id": preferred_sub_id,
        "preferred_retain_reason": preferred_reason,
        "shared_delivery_methods": shared_delivery,
        "pricing_model_a": sub_a.pricing_model if sub_a else None,
        "pricing_model_b": sub_b.pricing_model if sub_b else None,
        "license_structure_a": sub_a.license_structure if sub_a else None,
        "license_structure_b": sub_b.license_structure if sub_b else None,
        "subscription_a": {
            "licensed_seats": sub_a.licensed_seats if sub_a else None,
            "actual_users": sub_a.actual_users if sub_a else None,
            "utilisation_pct": util_data.get(overlap.subscription_a_id),
            "last_access_date": last_access.get(overlap.subscription_a_id),
            "avg_sessions_per_week": avg_sessions.get(overlap.subscription_a_id),
        },
        "subscription_b": {
            "licensed_seats": sub_b.licensed_seats if sub_b else None,
            "actual_users": sub_b.actual_users if sub_b else None,
            "utilisation_pct": util_data.get(overlap.subscription_b_id),
            "last_access_date": last_access.get(overlap.subscription_b_id),
            "avg_sessions_per_week": avg_sessions.get(overlap.subscription_b_id),
        },
    }


# ─── Top Alert ────────────────────────────────────────────────────────────


async def get_top_alert_overlap(
    session: AsyncSession,
    tenant_id: UUID,
) -> dict | None:
    """Find the highest-priority non-excluded CRITICAL/HIGH overlap with renewal urgency.

    Priority = composite_overlap_score × urgency_multiplier
    urgency_multiplier = 1 + max(0, (90 - days_to_notice_deadline) / 90)

    Fetches at most 20 candidates by score, then evaluates renewal urgency in Python
    to avoid a complex correlated subquery. Cross-domain: contracts domain.
    """
    today = date_cls.today()

    latest_ids = _latest_per_pair_subquery()
    candidates_result = await session.execute(
        select(
            OverlapAnalysis.overlap_id,
            OverlapAnalysis.product_a_id,
            OverlapAnalysis.product_b_id,
            OverlapAnalysis.subscription_a_id,
            OverlapAnalysis.subscription_b_id,
            OverlapAnalysis.composite_overlap_score,
            OverlapAnalysis.combined_annual_cost,
            OverlapAnalysis.potential_savings_high,
            OverlapAnalysis.currency_code,
        )
        .where(
            OverlapAnalysis.overlap_id.in_(select(latest_ids.c.overlap_id)),
            OverlapAnalysis.is_excluded.is_(False),
            OverlapAnalysis.overlap_severity.in_(["CRITICAL", "HIGH"]),
            OverlapAnalysis.tenant_id == tenant_id,
            OverlapAnalysis.deleted_at.is_(None),
        )
        .order_by(OverlapAnalysis.composite_overlap_score.desc())
        .limit(20)
    )
    candidates = candidates_result.all()
    if not candidates:
        return None

    # Collect all subscription IDs across candidates for a batch contract fetch
    all_sub_ids = list({
        sub_id
        for row in candidates
        for sub_id in (row.subscription_a_id, row.subscription_b_id)
    })

    contract_result = await session.execute(
        select(
            Subscription.subscription_id,
            Subscription.product_id,
            Contract.contract_end_date,
            Contract.notice_period_days,
            Contract.notice_deadline_date,
        )
        .select_from(Subscription)
        .join(Contract, Contract.contract_id == Subscription.contract_id)
        .where(
            Subscription.subscription_id.in_(all_sub_ids),
            Subscription.deleted_at.is_(None),
        )
    )
    contract_map: dict[UUID, object] = {row.subscription_id: row for row in contract_result.all()}

    # Score each candidate with urgency multiplier
    best_row = None
    best_priority = Decimal("-1")
    best_days: int | None = None
    best_urgent_product_id: UUID | None = None

    for row in candidates:
        min_days: int | None = None
        urgent_product_id: UUID | None = None

        for sub_id in (row.subscription_a_id, row.subscription_b_id):
            cr = contract_map.get(sub_id)
            if cr and cr.contract_end_date and cr.notice_period_days:
                # Prefer precomputed notice_deadline_date when available; fall back to calculation
                if cr.notice_deadline_date is not None:
                    deadline = cr.notice_deadline_date
                else:
                    deadline = cr.contract_end_date - timedelta(days=cr.notice_period_days)
                days = (deadline - today).days
                # Only consider future deadlines — past deadlines are no longer actionable
                if days >= 0 and (min_days is None or days < min_days):
                    min_days = days
                    urgent_product_id = cr.product_id

        urgency = Decimal("1")
        if min_days is not None:
            days_clamped = max(0, min_days)
            urgency = Decimal("1") + max(
                Decimal("0"),
                (Decimal("90") - Decimal(str(days_clamped))) / Decimal("90"),
            )

        priority = row.composite_overlap_score * urgency
        if priority > best_priority:
            best_priority = priority
            best_row = row
            best_days = min_days
            best_urgent_product_id = urgent_product_id

    if best_row is None:
        return None

    # Batch-fetch product/vendor names for best pair + urgent product
    product_ids_needed = list({best_row.product_a_id, best_row.product_b_id})
    if best_urgent_product_id:
        product_ids_needed.append(best_urgent_product_id)

    pv_result = await session.execute(
        select(VendorProduct.product_id, VendorProduct.product_name, Vendor.vendor_name)
        .select_from(VendorProduct)
        .join(Vendor, Vendor.vendor_id == VendorProduct.vendor_id)
        .where(VendorProduct.product_id.in_(product_ids_needed))
    )
    product_map: dict[UUID, tuple[str | None, str | None]] = {
        r.product_id: (r.product_name, r.vendor_name) for r in pv_result.all()
    }

    pa = product_map.get(best_row.product_a_id, (None, None))
    pb = product_map.get(best_row.product_b_id, (None, None))
    urgent_vendor = (
        product_map.get(best_urgent_product_id, (None, None))[1]
        if best_urgent_product_id
        else None
    )

    return {
        "overlap_id": best_row.overlap_id,
        "product_a_name": pa[0],
        "product_b_name": pb[0],
        "vendor_a_name": pa[1],
        "composite_overlap_score": best_row.composite_overlap_score,
        "combined_annual_cost": best_row.combined_annual_cost,
        "potential_savings_high": best_row.potential_savings_high,
        "currency_code": best_row.currency_code,
        "urgent_vendor_name": urgent_vendor,
        "days_to_notice_deadline": best_days,
    }
