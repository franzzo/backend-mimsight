"""Service layer for Overlap Analysis.

Business logic orchestration:
  - Full overlap recomputation (R-OVL-01, R-OVL-03)
  - Intentional exclusion management (R-OVL-04)
  - Savings estimation (R-CST-04)
"""

from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BusinessRuleViolation, EntityNotFound
from app.core.security import CurrentUser
from app.domains.overlaps import repository as repo
from app.domains.overlaps.engine import (
    OverlapWeights,
    compute_all_pairs,
    extract_coverage_set,
)
from app.domains.overlaps.models import OverlapAnalysis
from app.domains.overlaps.schemas import OverlapExcludeRequest
from app.domains.tenants.service import get_configuration
from app.core.cache import invalidate_dashboard
from app.shared.audit import model_to_dict, write_audit_log


# ─── Helpers ───────────────────────────────────────────────────────────────


def _build_weights_from_config(config) -> OverlapWeights:
    """Map TenantConfiguration fields to the engine's OverlapWeights dataclass.

    Validates that overlap weights sum to 1.00 (spec requirement).
    """
    weight_sum = (
        config.overlap_commodity_weight
        + config.overlap_geography_weight
        + config.overlap_datatype_weight
    )
    if not (Decimal("0.99") <= weight_sum <= Decimal("1.01")):
        raise BusinessRuleViolation(
            "OVL-WEIGHT-SUM",
            f"Overlap weights must sum to 1.00 (got {weight_sum}). "
            "Update TenantConfiguration to fix.",
        )

    return OverlapWeights(
        commodity_weight=config.overlap_commodity_weight,
        geography_weight=config.overlap_geography_weight,
        datatype_weight=config.overlap_datatype_weight,
        critical_threshold=config.overlap_critical_threshold,
        high_threshold=config.overlap_high_threshold,
        medium_threshold=getattr(config, "overlap_medium_threshold", 40),
        critical_cost_threshold=config.overlap_critical_cost_threshold,
        high_cost_threshold=config.overlap_high_cost_threshold,
    )


# ─── Compute Overlaps ─────────────────────────────────────────────────────


async def compute_overlaps(
    session: AsyncSession,
    current_user: CurrentUser,
) -> dict:
    """Full recomputation of overlap analysis for the tenant.

    1. Load tenant configuration (weights + thresholds).
    2. Load all active subscriptions with eagerly loaded coverage data.
    3. Extract CoverageSets from each subscription.
    4. Get excluded pairs to preserve intentional exclusions.
    5. Delete all non-excluded overlap rows (clean slate).
    6. Compute all pairwise overlaps via the pure engine.
    7. Persist new overlap records.
    8. Audit-log the computation event.
    """
    # 1. Load tenant configuration
    config = await get_configuration(session, current_user.tenant_id)
    weights = _build_weights_from_config(config)

    # 2. Load active subscriptions with coverage
    subscriptions = await repo.get_active_subscriptions_with_coverage(session)

    # 3. Extract coverage sets
    coverage_sets = [extract_coverage_set(sub) for sub in subscriptions]

    # 4. Get excluded pairs (to skip during computation)
    excluded_pairs = await repo.get_excluded_overlap_pairs(session)

    # 5. Delete stale non-excluded overlaps (explicit tenant_id for defense-in-depth)
    await repo.delete_all_non_excluded_overlaps(session, tenant_id=current_user.tenant_id)

    # 6. Compute all pairwise overlaps
    results = compute_all_pairs(coverage_sets, weights, excluded_pairs)

    # 7. Persist new overlap records
    now = datetime.now(timezone.utc)
    overlap_models = [
        OverlapAnalysis(
            tenant_id=current_user.tenant_id,
            product_a_id=r.product_a_id,
            product_b_id=r.product_b_id,
            subscription_a_id=r.subscription_a_id,
            subscription_b_id=r.subscription_b_id,
            commodity_overlap_pct=r.commodity_overlap_pct,
            geography_overlap_pct=r.geography_overlap_pct,
            datatype_overlap_pct=r.datatype_overlap_pct,
            composite_overlap_score=r.composite_overlap_score,
            overlap_severity=r.overlap_severity,
            combined_annual_cost=r.combined_annual_cost,
            potential_savings_low=r.potential_savings_low,
            potential_savings_high=r.potential_savings_high,
            last_computed_at=now,
        )
        for r in results
    ]

    created_count = 0
    if overlap_models:
        created_count = await repo.bulk_create_overlaps(session, overlap_models)

    # 8. Invalidate dashboard cache + audit log
    await invalidate_dashboard(current_user.tenant_id)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="overlap.compute",
        entity_type="OVERLAP_ANALYSIS",
        entity_id=current_user.tenant_id,  # tenant-level operation
        new_values={
            "subscriptions_analysed": len(subscriptions),
            "pairs_computed": len(results),
            "overlaps_created": created_count,
            "excluded_pairs_skipped": len(excluded_pairs),
        },
    )

    return {
        "total_subscriptions_analysed": len(subscriptions),
        "total_pairs_computed": len(results),
        "overlaps_created": created_count,
        "excluded_pairs_skipped": len(excluded_pairs),
    }


# ─── List / Read ───────────────────────────────────────────────────────────


async def list_overlaps(
    session: AsyncSession,
    *,
    limit: int = 50,
    offset: int = 0,
    severity: str | None = None,
    min_score: float | None = None,
    vendor_id: UUID | None = None,
    include_excluded: bool = False,
    sort_by: str | None = None,
    sort_dir: str = "desc",
) -> tuple[list[OverlapAnalysis], int]:
    return await repo.list_overlaps(
        session,
        limit=limit,
        offset=offset,
        severity=severity,
        min_score=min_score,
        vendor_id=vendor_id,
        include_excluded=include_excluded,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )


async def get_overlap(session: AsyncSession, overlap_id: UUID) -> OverlapAnalysis:
    overlap = await repo.get_overlap_by_id(session, overlap_id)
    if not overlap:
        raise EntityNotFound("OverlapAnalysis", overlap_id)
    return overlap


async def get_overlap_detail(
    session: AsyncSession, overlap_id: UUID
) -> "OverlapDetailRead":
    """Return overlap with product/vendor names and coverage breakdown."""
    from sqlalchemy import select as sa_select

    from app.domains.overlaps.schemas import CoverageBreakdown, OverlapDetailRead, OverlapRead
    from app.domains.vendors.models import VendorProduct

    overlap = await get_overlap(session, overlap_id)

    # Load products for both sides
    result_a = await session.execute(
        sa_select(VendorProduct).where(
            VendorProduct.product_id == overlap.product_a_id
        )
    )
    product_a = result_a.scalar_one_or_none()

    result_b = await session.execute(
        sa_select(VendorProduct).where(
            VendorProduct.product_id == overlap.product_b_id
        )
    )
    product_b = result_b.scalar_one_or_none()

    # Build coverage breakdown from eagerly-loaded coverage relations
    coverage_breakdown = None
    shared_commodities: list[str] = []
    shared_geographies: list[str] = []
    shared_data_types: list[str] = []

    if product_a and product_b:
        a_commodity_ids = frozenset(
            c.commodity_id for c in (product_a.commodity_coverages or [])
        )
        b_commodity_ids = frozenset(
            c.commodity_id for c in (product_b.commodity_coverages or [])
        )
        a_geography_ids = frozenset(
            c.geography_id for c in (product_a.geography_coverages or [])
        )
        b_geography_ids = frozenset(
            c.geography_id for c in (product_b.geography_coverages or [])
        )
        a_datatype_ids = frozenset(
            c.data_type_id for c in (product_a.datatype_coverages or [])
        )
        b_datatype_ids = frozenset(
            c.data_type_id for c in (product_b.datatype_coverages or [])
        )

        shared_commodity_ids = sorted(a_commodity_ids & b_commodity_ids)
        shared_geography_ids = sorted(a_geography_ids & b_geography_ids)
        shared_datatype_ids = sorted(a_datatype_ids & b_datatype_ids)

        coverage_breakdown = CoverageBreakdown(
            shared_commodity_ids=shared_commodity_ids,
            shared_geography_ids=shared_geography_ids,
            shared_datatype_ids=shared_datatype_ids,
            product_a_commodity_count=len(a_commodity_ids),
            product_a_geography_count=len(a_geography_ids),
            product_a_datatype_count=len(a_datatype_ids),
            product_b_commodity_count=len(b_commodity_ids),
            product_b_geography_count=len(b_geography_ids),
            product_b_datatype_count=len(b_datatype_ids),
        )

        # Fetch names for frontend compatibility (flat arrays of strings)
        from app.shared.reference_data import Commodity, DataType, Geography

        if shared_commodity_ids:
            comm_result = await session.execute(
                sa_select(Commodity.commodity_name)
                .where(Commodity.commodity_id.in_(shared_commodity_ids))
                .order_by(Commodity.commodity_name)
            )
            shared_commodities = [row[0] for row in comm_result.all()]

        if shared_geography_ids:
            geo_result = await session.execute(
                sa_select(Geography.geography_name)
                .where(Geography.geography_id.in_(shared_geography_ids))
                .order_by(Geography.geography_name)
            )
            shared_geographies = [row[0] for row in geo_result.all()]

        if shared_datatype_ids:
            dt_result = await session.execute(
                sa_select(DataType.type_name)
                .where(DataType.data_type_id.in_(shared_datatype_ids))
                .order_by(DataType.type_name)
            )
            shared_data_types = [row[0] for row in dt_result.all()]

    # Build response dict from ORM model + calculated fields
    overlap_dict = OverlapRead.model_validate(overlap, from_attributes=True).model_dump()
    overlap_dict.update({
        "product_a_name": product_a.product_name if product_a else None,
        "product_b_name": product_b.product_name if product_b else None,
        "vendor_a_name": product_a.vendor.vendor_name if product_a and product_a.vendor else None,
        "vendor_b_name": product_b.vendor.vendor_name if product_b and product_b.vendor else None,
        "shared_commodities": shared_commodities,
        "shared_geographies": shared_geographies,
        "shared_data_types": shared_data_types,
        "coverage_breakdown": coverage_breakdown.model_dump() if coverage_breakdown else None,
    })

    return OverlapDetailRead(**overlap_dict)


# ─── Exclude (R-OVL-04) ───────────────────────────────────────────────────


async def exclude_overlap(
    session: AsyncSession,
    overlap_id: UUID,
    data: OverlapExcludeRequest,
    current_user: CurrentUser,
) -> OverlapAnalysis:
    """Mark an overlap pair as intentionally excluded.

    R-OVL-04: PROCUREMENT_MANAGER+ can exclude pairs with mandatory justification.
    """
    overlap = await get_overlap(session, overlap_id)
    old = model_to_dict(overlap)

    if overlap.is_excluded:
        raise BusinessRuleViolation(
            "OVL-ALREADY-EXCLUDED",
            "This overlap pair is already excluded",
        )

    exclusion_text = f"[{data.reason.value}] {data.justification}"
    overlap = await repo.update_overlap(
        session,
        overlap,
        {
            "is_excluded": True,
            "exclusion_reason": exclusion_text,
        },
    )

    await invalidate_dashboard(current_user.tenant_id)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="overlap.exclude",
        entity_type="OVERLAP_ANALYSIS",
        entity_id=overlap.overlap_id,
        old_values=old,
        new_values=model_to_dict(overlap),
    )
    return overlap


# ─── Summary ──────────────────────────────────────────────────────────────


async def get_summary(session: AsyncSession) -> dict:
    return await repo.get_overlap_summary(session)
