"""Service layer for Overlap Analysis.

Business logic orchestration:
  - Full overlap recomputation (R-OVL-01, R-OVL-03)
  - Intentional exclusion management (R-OVL-04)
  - Savings estimation (R-CST-04)
  - Phase 4b: Detail storage, clustering, trending, diff analysis
"""

from datetime import datetime, timezone
from decimal import Decimal
from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select as sa_select
from sqlalchemy.exc import IntegrityError

from app.core.exceptions import BusinessRuleViolation, EntityNotFound
from app.core.security import CurrentUser
from app.domains.overlaps import repository as repo
from app.domains.overlaps.engine import (
    OverlapUsageContext,
    OverlapWeights,
    classify_severity,
    compute_all_pairs,
)
from app.domains.overlaps.models import OverlapAnalysis, OverlapCoverageDetail, OverlapCluster
from app.domains.overlaps.schemas import OverlapExcludeRequest
from app.domains.tenants.service import get_configuration
from app.core.cache import invalidate_dashboard
from app.shared.audit import model_to_dict, write_audit_log
from app.shared.enums import OverlapDimension
from app.shared.fx import get_fx_rate_map

if TYPE_CHECKING:
    from app.domains.overlaps.engine import OverlapResult
    from app.domains.overlaps.schemas import (
        OverlapCapabilityComparisonRead,
        OverlapDetailRead,
        OverlapDiffRead,
        OverlapExpandedContextRead,
        OverlapSummaryRead,
        OverlapTopAlertRead,
        OverlapTrendRead,
    )


# ─── Helpers ───────────────────────────────────────────────────────────────


def _build_weights_from_config(config) -> OverlapWeights:
    """Map TenantConfiguration fields to the engine's OverlapWeights dataclass.

    Validates that overlap weights sum to 1.00 (spec requirement).
    """
    weight_sum = (
        config.overlap_commodity_weight
        + config.overlap_market_weight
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
        market_weight=config.overlap_market_weight,
        datatype_weight=config.overlap_datatype_weight,
        critical_threshold=config.overlap_critical_threshold,
        high_threshold=config.overlap_high_threshold,
        medium_threshold=getattr(config, "overlap_medium_threshold", 40),
        critical_cost_threshold=config.overlap_critical_cost_threshold,
        high_cost_threshold=config.overlap_high_cost_threshold,
    )


async def _store_overlap_details(
    session: AsyncSession,
    overlap_id: UUID,
    result: "OverlapResult",  # from engine.py
) -> None:
    """Store OverlapCoverageDetail records for granular analysis (Phase 4b).

    Creates detail records for each shared commodity, pricing market, datatype,
    pricing model match, and license structure match, including depth comparison
    information for datatypes.
    """
    from app.shared.reference_data import Commodity, DataType
    from app.domains.taxonomy.models import TaxonomyMarketHub, TaxonomyPricingModel, TaxonomyLicenseStructure

    details: list[OverlapCoverageDetail] = []

    # Store shared commodities
    if result.shared_commodity_ids:
        commodity_names_q = sa_select(
            Commodity.commodity_id, Commodity.commodity_name
        ).where(Commodity.commodity_id.in_(result.shared_commodity_ids))
        commodity_result = await session.execute(commodity_names_q)
        for commodity_id, commodity_name in commodity_result.all():
            details.append(
                OverlapCoverageDetail(
                    overlap_id=overlap_id,
                    dimension=OverlapDimension.COMMODITY,
                    item_id=commodity_id,
                    item_name=commodity_name,
                )
            )

    # Store shared markets — look up UUID (for item_id) and label by code
    if result.shared_market_ids:
        market_names_q = sa_select(
            TaxonomyMarketHub.id, TaxonomyMarketHub.label
        ).where(TaxonomyMarketHub.code.in_(result.shared_market_ids))
        market_result = await session.execute(market_names_q)
        for market_uuid, market_label in market_result.all():
            details.append(
                OverlapCoverageDetail(
                    overlap_id=overlap_id,
                    dimension=OverlapDimension.MARKET,
                    item_id=market_uuid,
                    item_name=market_label,
                )
            )

    # Store shared datatypes with depth comparison
    if result.shared_datatype_ids:
        datatype_names_q = sa_select(
            DataType.data_type_id, DataType.label
        ).where(DataType.data_type_id.in_(result.shared_datatype_ids))
        datatype_result = await session.execute(datatype_names_q)
        for datatype_id, datatype_name in datatype_result.all():
            depth_a, depth_b, comparison = result.datatype_depth_info.get(
                datatype_id, (None, None, None)
            )
            details.append(
                OverlapCoverageDetail(
                    overlap_id=overlap_id,
                    dimension=OverlapDimension.DATATYPE,
                    item_id=datatype_id,
                    item_name=datatype_name,
                    depth_product_a=depth_a.value if depth_a else None,
                    depth_product_b=depth_b.value if depth_b else None,
                    depth_comparison=comparison if comparison else None,
                )
            )

    # Store shared pricing model — only when both subscriptions have an identical non-null code
    if result.pricing_model_match and result.pricing_model_a is not None:
        pm_result = await session.execute(
            sa_select(TaxonomyPricingModel.id, TaxonomyPricingModel.label)
            .where(TaxonomyPricingModel.code == result.pricing_model_a)
        )
        pm_row = pm_result.one_or_none()
        if pm_row is not None:
            details.append(
                OverlapCoverageDetail(
                    overlap_id=overlap_id,
                    dimension=OverlapDimension.PRICING_MODEL,
                    item_id=pm_row.id,
                    item_name=pm_row.label,
                    depth_product_a=result.pricing_model_a,
                    depth_product_b=result.pricing_model_b,
                )
            )

    # Store shared license structure — only when both subscriptions have an identical non-null code
    if result.license_structure_match and result.license_structure_a is not None:
        ls_result = await session.execute(
            sa_select(TaxonomyLicenseStructure.id, TaxonomyLicenseStructure.label)
            .where(TaxonomyLicenseStructure.code == result.license_structure_a)
        )
        ls_row = ls_result.one_or_none()
        if ls_row is not None:
            details.append(
                OverlapCoverageDetail(
                    overlap_id=overlap_id,
                    dimension=OverlapDimension.LICENSE_STRUCTURE,
                    item_id=ls_row.id,
                    item_name=ls_row.label,
                    depth_product_a=result.license_structure_a,
                    depth_product_b=result.license_structure_b,
                )
            )

    # Batch insert all detail records
    if details:
        await repo.bulk_create_overlap_details(session, details)


# ─── Compute Overlaps ─────────────────────────────────────────────────────


async def compute_overlaps(
    session: AsyncSession,
    current_user: CurrentUser,
) -> dict:
    """Full recomputation of overlap analysis for the tenant.

    Phase 4b: Keeps historical records instead of deleting them, and stores
    granular coverage details for each overlap.

    1. Load tenant configuration (weights + thresholds).
    2. Load all active subscriptions with eagerly loaded coverage data.
    3. Extract CoverageSets from each subscription.
    4. Get excluded pairs to preserve intentional exclusions.
    5. DO NOT delete old overlaps - keep history for trending (Phase 4b).
    6. Compute all pairwise overlaps via the pure engine.
    7. Persist new overlap records with detail storage.
    8. Audit-log the computation event.
    """
    # 1. Load tenant configuration
    config = await get_configuration(session, current_user.tenant_id)
    weights = _build_weights_from_config(config)

    # 2. Load active subscriptions with coverage — returns CoverageSet objects directly
    #    (repo now uses explicit JOINs; no ORM relationship traversal needed)
    raw_coverage_sets = await repo.get_active_subscriptions_with_coverage(session)

    # 3. Fetch FX rates so costs are normalised to reporting_currency before the engine
    #    sees them (Monetary Rule 2 — no cross-currency aggregation).
    from app.domains.tenants.service import get_tenant
    from app.domains.overlaps.engine import CoverageSet as _CS
    tenant = await get_tenant(session, current_user.tenant_id)
    reporting_currency = tenant.reporting_currency
    fx_map = await get_fx_rate_map(session, reporting_currency, current_user.tenant_id)

    # Normalise annual_cost in each CoverageSet to reporting_currency.
    # R-CST-01: subscriptions whose currency has no FX rate are excluded entirely —
    # never mix unconverted amounts with normalised ones via a silent Decimal("1") fallback.
    coverage_sets: list[_CS] = []
    for cs in raw_coverage_sets:
        # GAP 2: a subscription with an unknown fee has no cost to normalise or
        # combine with another subscription's — exclude it from overlap cost math.
        if cs.annual_cost is None:
            continue
        rate = fx_map.get(cs.currency_code)
        if rate is None and cs.currency_code != reporting_currency:
            continue
        normalised_cost = (cs.annual_cost * (rate or Decimal("1"))).quantize(Decimal("0.01"))
        coverage_sets.append(
            _CS(
                subscription_id=cs.subscription_id,
                product_id=cs.product_id,
                annual_cost=normalised_cost,
                currency_code=reporting_currency,
                commodity_ids=cs.commodity_ids,
                market_ids=cs.market_ids,
                datatype_ids=cs.datatype_ids,
                datatype_depths=cs.datatype_depths,
                product_criticality=cs.product_criticality,
                embeddedness_count=cs.embeddedness_count,
                pricing_model=cs.pricing_model,
                license_structure=cs.license_structure,
            )
        )
    # Keep reference to raw coverage sets for usage_by_sub lookups (same set of IDs)
    subscriptions = raw_coverage_sets

    # 4. Get excluded pairs (to skip during computation)
    excluded_pairs = await repo.get_excluded_overlap_pairs(session)

    # 5. Phase 4b: DO NOT delete old overlaps - keep history for trending
    #    Old implementation: await repo.delete_all_non_excluded_overlaps(...)
    #    New: Keep historical records, create new ones alongside

    # 6. Compute all pairwise overlaps (now includes shared coverage details - Phase 4b)
    results = compute_all_pairs(coverage_sets, weights, excluded_pairs)

    # Phase 5: Fetch latest usage + attestation signals per subscription for severity adjustment.
    # Inline import follows the pattern from scenarios/service.py::get_suggestions() (line 716).
    from app.domains.usage import repository as usage_repo
    from app.domains.attestations import repository as attestation_repo

    # Build unique set of subscription IDs across all pairs
    all_sub_ids = set()
    for r in results:
        all_sub_ids.add(r.subscription_a_id)
        all_sub_ids.add(r.subscription_b_id)

    # Fetch latest usage record for each subscription (None if no data)
    usage_by_sub: dict[UUID, object] = {}
    for sub_id in all_sub_ids:
        usage_by_sub[sub_id] = await usage_repo.get_latest_usage_record(session, sub_id)

    # Fetch dominant_frequency per subscription from the latest closed campaign responses.
    # We use get_responses_from_closed_campaigns and group by subscription_id.
    frequency_by_sub: dict[UUID, str | None] = {}
    try:
        closed_rows = await attestation_repo.get_responses_from_closed_campaigns(
            session, current_user.tenant_id
        )
        # Map subscription_id -> list of (usage_frequency, campaign_created_at)
        from collections import defaultdict
        sub_freq_entries: dict[UUID, list] = defaultdict(list)
        for row in closed_rows:
            response = row[0]
            campaign_created_at = row[2]
            freq_val = (
                response.usage_frequency.value
                if hasattr(response.usage_frequency, "value")
                else response.usage_frequency
            )
            sub_freq_entries[response.subscription_id].append((freq_val, campaign_created_at))

        # For each subscription, dominant frequency from most recent campaign's responses
        for sub_id, entries in sub_freq_entries.items():
            if not entries:
                continue
            max_date = max(e[1] for e in entries)
            latest_freqs = [e[0] for e in entries if e[1] == max_date]
            freq_counts: dict[str, int] = {}
            for f in latest_freqs:
                freq_counts[f] = freq_counts.get(f, 0) + 1
            frequency_by_sub[sub_id] = max(freq_counts, key=lambda k: freq_counts[k])
    except Exception:
        # Non-critical enrichment — skip if attestation data unavailable
        pass

    # 7. Persist new overlap records with usage-adjusted severity (Phase 4b + 5)
    now = datetime.now(timezone.utc)

    # Batch-fetch previous scores for all pairs to compute score_delta without N+1
    all_pairs = [(r.subscription_a_id, r.subscription_b_id) for r in results]
    prev_scores = await repo.get_latest_scores_for_pairs(session, all_pairs)

    overlap_models = []
    for r in results:
        usage_a = usage_by_sub.get(r.subscription_a_id)
        usage_b = usage_by_sub.get(r.subscription_b_id)
        usage_context = OverlapUsageContext(
            sub_a_utilisation_pct=usage_a.utilisation_pct if usage_a else None,
            sub_b_utilisation_pct=usage_b.utilisation_pct if usage_b else None,
            sub_a_dominant_frequency=frequency_by_sub.get(r.subscription_a_id),
            sub_b_dominant_frequency=frequency_by_sub.get(r.subscription_b_id),
        )
        adjusted_severity = classify_severity(
            r.composite_overlap_score,
            r.combined_annual_cost,
            weights,
            usage_data=usage_context,
        )
        pair_key = (
            min(r.subscription_a_id, r.subscription_b_id),
            max(r.subscription_a_id, r.subscription_b_id),
        )
        prev_score = prev_scores.get(pair_key)
        delta = (
            r.composite_overlap_score - prev_score
            if prev_score is not None
            else None
        )
        overlap_models.append(
            OverlapAnalysis(
                tenant_id=current_user.tenant_id,
                product_a_id=r.product_a_id,
                product_b_id=r.product_b_id,
                subscription_a_id=r.subscription_a_id,
                subscription_b_id=r.subscription_b_id,
                commodity_overlap_pct=r.commodity_overlap_pct,
                market_overlap_pct=r.market_overlap_pct,
                datatype_overlap_pct=r.datatype_overlap_pct,
                composite_overlap_score=r.composite_overlap_score,
                overlap_severity=adjusted_severity,
                combined_annual_cost=r.combined_annual_cost,
                potential_savings_low=r.potential_savings_low,
                potential_savings_high=r.potential_savings_high,
                currency_code=reporting_currency,  # Bug 18 fix: use actual reporting currency
                score_delta=delta,
                last_computed_at=now,
                pricing_model_match=r.pricing_model_match if r.pricing_model_a is not None and r.pricing_model_b is not None else None,
                license_structure_match=r.license_structure_match if r.license_structure_a is not None and r.license_structure_b is not None else None,
            )
        )

    created_count = 0
    if overlap_models:
        try:
            created_count = await repo.bulk_create_overlaps(session, overlap_models)

            # Phase 4b: Store granular coverage details for each overlap
            for overlap_model, result in zip(overlap_models, results):
                await _store_overlap_details(session, overlap_model.overlap_id, result)
        except IntegrityError as e:
            # FIX Issue #4: Handle race condition where subscriptions/products are deleted
            # between compute and persist phases. Database FK constraints prevent orphaned
            # overlap records. This is a safe fail-fast approach.
            raise BusinessRuleViolation(
                "OVL-FK-VIOLATION",
                "One or more subscriptions or products were deleted during overlap computation. "
                "Please retry the overlap analysis.",
            ) from e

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
    subscription_id: UUID | None = None,
    contract_id: UUID | None = None,
    market_hub_code: str | None = None,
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
        subscription_id=subscription_id,
        contract_id=contract_id,
        market_hub_code=market_hub_code,
        include_excluded=include_excluded,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )


def _overlap_to_read(
    overlap: OverlapAnalysis,
    product_map: "dict[UUID, Any]",
    sub_cost_map: "dict[UUID, Any] | None" = None,
) -> "OverlapRead":
    """Convert a single OverlapAnalysis ORM object to an enriched OverlapRead schema."""
    from app.domains.overlaps.schemas import OverlapRead
    pa = product_map.get(overlap.product_a_id)
    pb = product_map.get(overlap.product_b_id)
    sub_a = sub_cost_map.get(overlap.subscription_a_id) if sub_cost_map else None
    sub_b = sub_cost_map.get(overlap.subscription_b_id) if sub_cost_map else None
    return OverlapRead(
        overlap_id=overlap.overlap_id,
        tenant_id=overlap.tenant_id,
        product_a_id=overlap.product_a_id,
        product_a_name=pa["product_name"] if pa else None,
        vendor_a_name=pa["vendor_name"] if pa else None,
        vendor_a_id=pa["vendor_id"] if pa else None,
        product_b_id=overlap.product_b_id,
        product_b_name=pb["product_name"] if pb else None,
        vendor_b_name=pb["vendor_name"] if pb else None,
        vendor_b_id=pb["vendor_id"] if pb else None,
        subscription_a_id=overlap.subscription_a_id,
        subscription_b_id=overlap.subscription_b_id,
        commodity_overlap_pct=overlap.commodity_overlap_pct,
        market_overlap_pct=overlap.market_overlap_pct,
        datatype_overlap_pct=overlap.datatype_overlap_pct,
        composite_overlap_score=overlap.composite_overlap_score,
        overlap_severity=overlap.overlap_severity,
        combined_annual_cost=overlap.combined_annual_cost,
        subscription_a_annual_cost=sub_a["annual_cost"] if sub_a else None,
        subscription_b_annual_cost=sub_b["annual_cost"] if sub_b else None,
        currency_code=overlap.currency_code,
        potential_savings_low=overlap.potential_savings_low,
        potential_savings_high=overlap.potential_savings_high,
        score_delta=overlap.score_delta,
        is_excluded=overlap.is_excluded,
        exclusion_reason=overlap.exclusion_reason,
        exclusion_reason_type=overlap.exclusion_reason_type,
        last_computed_at=overlap.last_computed_at,
        created_at=overlap.created_at,
        pricing_model_match=overlap.pricing_model_match,
        license_structure_match=overlap.license_structure_match,
    )


async def list_overlaps_read(
    session: AsyncSession,
    **kwargs,
) -> "tuple[list[OverlapRead], int]":
    """Return enriched OverlapRead objects — ORM must not cross the service boundary."""
    from sqlalchemy import select as _select
    from app.domains.vendors.models import VendorProduct, Vendor  # cross-domain JOIN dependency
    from app.domains.contracts.models import Subscription  # cross-domain JOIN dependency

    items, total = await list_overlaps(session, **kwargs)
    if not items:
        return [], total

    # Batch-load product names and vendor names in one JOIN query — avoids N+1
    all_product_ids = list({o.product_a_id for o in items} | {o.product_b_id for o in items})
    rows = (await session.execute(
        _select(
            VendorProduct.product_id,
            VendorProduct.product_name,
            VendorProduct.vendor_id,
            Vendor.vendor_name,
        )
        .select_from(VendorProduct)
        .join(Vendor, Vendor.vendor_id == VendorProduct.vendor_id)
        .where(VendorProduct.product_id.in_(all_product_ids))
    )).all()
    product_map: dict[UUID, dict[str, Any]] = {
        row.product_id: {
            "product_name": row.product_name,
            "vendor_id": row.vendor_id,
            "vendor_name": row.vendor_name,
        }
        for row in rows
    }

    # Batch-load per-subscription annual costs for the two-line cost display
    all_sub_ids = list(
        {o.subscription_a_id for o in items} | {o.subscription_b_id for o in items}
    )
    sub_rows = (await session.execute(
        _select(Subscription.subscription_id, Subscription.annual_cost)
        .where(
            Subscription.subscription_id.in_(all_sub_ids),
            Subscription.deleted_at.is_(None),
        )
    )).all()
    sub_cost_map: dict[UUID, dict[str, Any]] = {
        row.subscription_id: {"annual_cost": row.annual_cost}
        for row in sub_rows
    }

    return [_overlap_to_read(o, product_map, sub_cost_map) for o in items], total


async def get_overlap(session: AsyncSession, overlap_id: UUID) -> OverlapAnalysis:
    overlap = await repo.get_overlap_by_id(session, overlap_id)
    if not overlap:
        raise EntityNotFound("OverlapAnalysis", overlap_id)
    return overlap


async def get_overlap_detail(
    session: AsyncSession, overlap_id: UUID
) -> "OverlapDetailRead":
    """Return overlap with product/vendor names and coverage breakdown.

    Phase 2B: Also returns product criticality, embeddedness, and capability comparison.
    """
    from app.domains.overlaps.schemas import CoverageBreakdown, OverlapDetailRead, OverlapRead
    from app.domains.vendors import service as vendor_service

    overlap = await get_overlap(session, overlap_id)

    # Load products via vendor_service (cross-domain boundary compliant)
    product_a = await repo.get_product_for_overlap(session, overlap.product_a_id)
    product_b = await repo.get_product_for_overlap(session, overlap.product_b_id)

    # Build coverage breakdown from eagerly-loaded coverage relations
    coverage_breakdown = None
    shared_commodities: list[str] = []
    shared_markets: list[str] = []
    shared_data_types: list[str] = []

    if product_a and product_b:
        a_commodity_ids = frozenset(
            c.commodity_id for c in (product_a.commodity_coverages or [])
        )
        b_commodity_ids = frozenset(
            c.commodity_id for c in (product_b.commodity_coverages or [])
        )
        a_market_ids = frozenset(
            c.market_hub_code for c in (product_a.market_coverages or [])
        )
        b_market_ids = frozenset(
            c.market_hub_code for c in (product_b.market_coverages or [])
        )
        a_datatype_ids = frozenset(
            c.data_type_id for c in (product_a.datatype_coverages or [])
        )
        b_datatype_ids = frozenset(
            c.data_type_id for c in (product_b.datatype_coverages or [])
        )

        shared_commodity_ids = sorted(a_commodity_ids & b_commodity_ids)
        shared_market_ids = sorted(a_market_ids & b_market_ids)
        shared_datatype_ids = sorted(a_datatype_ids & b_datatype_ids)

        coverage_breakdown = CoverageBreakdown(
            shared_commodity_ids=shared_commodity_ids,
            shared_market_hub_codes=shared_market_ids,
            shared_datatype_ids=shared_datatype_ids,
            product_a_commodity_count=len(a_commodity_ids),
            product_a_market_count=len(a_market_ids),
            product_a_datatype_count=len(a_datatype_ids),
            product_b_commodity_count=len(b_commodity_ids),
            product_b_market_count=len(b_market_ids),
            product_b_datatype_count=len(b_datatype_ids),
        )

        # Fetch names for frontend compatibility (flat arrays of strings)
        from app.shared.reference_data import Commodity, DataType
        from app.domains.taxonomy.models import TaxonomyMarketHub

        if shared_commodity_ids:
            comm_result = await session.execute(
                sa_select(Commodity.commodity_name)
                .where(Commodity.commodity_id.in_(shared_commodity_ids))
                .order_by(Commodity.commodity_name)
            )
            shared_commodities = [row[0] for row in comm_result.all()]

        if shared_market_ids:
            geo_result = await session.execute(
                sa_select(TaxonomyMarketHub.label)
                .where(TaxonomyMarketHub.code.in_(shared_market_ids))
                .order_by(TaxonomyMarketHub.label)
            )
            shared_markets = [row[0] for row in geo_result.all()]

        if shared_datatype_ids:
            dt_result = await session.execute(
                sa_select(DataType.label)
                .where(DataType.data_type_id.in_(shared_datatype_ids))
                .order_by(DataType.label)
            )
            shared_data_types = [row[0] for row in dt_result.all()]

    # Resolve the immediately prior computation for this product pair (Gap 3 fix)
    previous_overlap_id = await repo.get_previous_overlap_id(session, overlap_id)

    # Phase 2B: Fetch product criticality via vendor_service
    product_a_criticality = await vendor_service.get_product_criticality(
        session, overlap.product_a_id
    )
    product_b_criticality = await vendor_service.get_product_criticality(
        session, overlap.product_b_id
    )
    # Embeddedness sourced from portfolio_insights (tenant_subscription_embeddedness).
    # Not available at overlap-pair level — returned as None until caller enriches from PI service.
    product_a_embeddedness = None
    product_b_embeddedness = None

    # Phase 2B: Capability parity comparison between the two overlapping products
    capabilities_comparison = None
    if product_a and product_b:
        capabilities_comparison = await repo.get_capability_comparison(
            session, overlap.product_a_id, overlap.product_b_id
        )

    # Build response dict from ORM model + calculated fields
    overlap_dict = OverlapRead.model_validate(overlap, from_attributes=True).model_dump()
    overlap_dict.update({
        "product_a_name": product_a.product_name if product_a else None,
        "product_b_name": product_b.product_name if product_b else None,
        "vendor_a_name": product_a.vendor_name if product_a else None,
        "vendor_b_name": product_b.vendor_name if product_b else None,
        "shared_commodities": shared_commodities,
        "shared_markets": shared_markets,
        "shared_data_types": shared_data_types,
        "coverage_breakdown": coverage_breakdown.model_dump() if coverage_breakdown else None,
        "previous_overlap_id": previous_overlap_id,
        "product_a_criticality": product_a_criticality,
        "product_b_criticality": product_b_criticality,
        "product_a_embeddedness": product_a_embeddedness,
        "product_b_embeddedness": product_b_embeddedness,
        "capabilities_comparison": capabilities_comparison,
    })

    return OverlapDetailRead(**overlap_dict)


# ─── Exclude (R-OVL-04) ───────────────────────────────────────────────────


async def exclude_overlap(
    session: AsyncSession,
    overlap_id: UUID,
    data: OverlapExcludeRequest,
    current_user: CurrentUser,
) -> "OverlapRead":
    """Mark an overlap pair as intentionally excluded.

    R-OVL-04: PROCUREMENT_MANAGER+ can exclude pairs with mandatory justification.
    """
    from sqlalchemy import select as _select
    from app.domains.vendors.models import VendorProduct, Vendor  # cross-domain JOIN dependency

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
            "exclusion_reason_type": data.reason,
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

    rows = (await session.execute(
        _select(
            VendorProduct.product_id,
            VendorProduct.product_name,
            VendorProduct.vendor_id,
            Vendor.vendor_name,
        )
        .select_from(VendorProduct)
        .join(Vendor, Vendor.vendor_id == VendorProduct.vendor_id)
        .where(VendorProduct.product_id.in_([overlap.product_a_id, overlap.product_b_id]))
    )).all()
    product_map = {
        row.product_id: {
            "product_name": row.product_name,
            "vendor_id": row.vendor_id,
            "vendor_name": row.vendor_name,
        }
        for row in rows
    }
    return _overlap_to_read(overlap, product_map)


# ─── Summary ──────────────────────────────────────────────────────────────


async def get_summary(
    session: AsyncSession,
    current_user: CurrentUser,
    market_hub_code: str | None = None,
) -> "OverlapSummaryRead":
    """Return aggregate overlap statistics normalised to the tenant's reporting currency."""
    from app.domains.overlaps.schemas import OverlapSummaryRead
    from app.domains.tenants.service import get_tenant

    tenant = await get_tenant(session, current_user.tenant_id)
    result = await repo.get_overlap_summary(
        session,
        reporting_currency=tenant.reporting_currency,
        tenant_id=current_user.tenant_id,
        market_hub_code=market_hub_code,
    )
    return OverlapSummaryRead(**result)


# ─── Phase 4b: Overlap Trending and Diff Analysis ─────────────────────────


async def get_overlap_trend(
    session: AsyncSession,
    product_a_id: UUID,
    product_b_id: UUID,
    tenant_id: UUID,
) -> "OverlapTrendRead":
    """Get historical overlap scores for a product pair (Phase 4b).

    Returns all OverlapAnalysis records ordered by computed_at showing
    how overlap has changed over time.
    """
    from app.domains.overlaps.schemas import OverlapTrendPoint, OverlapTrendRead

    overlaps = await repo.get_overlap_history(session, product_a_id, product_b_id, tenant_id)

    # Get product names via cross-domain repo query (hybrid_property removed — cross-domain FK only)
    product_a_name: str | None = None
    product_b_name: str | None = None
    if overlaps:
        prod_a = await repo.get_product_for_overlap(session, product_a_id)
        prod_b = await repo.get_product_for_overlap(session, product_b_id)
        product_a_name = prod_a.product_name if prod_a else None
        product_b_name = prod_b.product_name if prod_b else None

    trend_points = [
        OverlapTrendPoint(
            computed_at=overlap.last_computed_at,
            composite_overlap_score=overlap.composite_overlap_score,
            commodity_overlap_pct=overlap.commodity_overlap_pct,
            market_overlap_pct=overlap.market_overlap_pct,
            datatype_overlap_pct=overlap.datatype_overlap_pct,
        )
        for overlap in overlaps
    ]

    return OverlapTrendRead(
        product_a_id=product_a_id,
        product_b_id=product_b_id,
        product_a_name=product_a_name,
        product_b_name=product_b_name,
        trend_points=trend_points,
    )


async def get_overlap_diff(
    session: AsyncSession,
    overlap_id: UUID,
    previous_overlap_id: UUID,
    tenant_id: UUID,
) -> "OverlapDiffRead":
    """Differential analysis: what changed between two overlap computations (Phase 4b).

    Compares OverlapCoverageDetail records between two analyses:
    - Items added to overlap (newly shared)
    - Items removed from overlap (no longer shared)
    - Score change
    """
    from app.domains.overlaps.schemas import OverlapDiffItem, OverlapDiffRead

    # Get both overlaps
    current_overlap = await repo.get_overlap_by_id(session, overlap_id)
    previous_overlap = await repo.get_overlap_by_id(session, previous_overlap_id)

    if not current_overlap or not previous_overlap:
        raise EntityNotFound("OverlapAnalysis", overlap_id if not current_overlap else previous_overlap_id)

    # Get detail records for both
    current_details = await repo.get_overlap_coverage_details(session, overlap_id)
    previous_details = await repo.get_overlap_coverage_details(session, previous_overlap_id)

    # Build sets of (dimension, item_id) for comparison
    current_items = {(d.dimension, d.item_id) for d in current_details}
    previous_items = {(d.dimension, d.item_id) for d in previous_details}

    # Create lookup dicts for item names
    current_lookup = {(d.dimension, d.item_id): d.item_name for d in current_details}
    previous_lookup = {(d.dimension, d.item_id): d.item_name for d in previous_details}

    # Find added and removed items
    added_items = current_items - previous_items
    removed_items = previous_items - current_items

    items_added = [
        OverlapDiffItem(
            dimension=dimension,
            item_id=item_id,
            item_name=current_lookup[(dimension, item_id)],
            change_type="ADDED",
        )
        for dimension, item_id in added_items
    ]

    items_removed = [
        OverlapDiffItem(
            dimension=dimension,
            item_id=item_id,
            item_name=previous_lookup[(dimension, item_id)],
            change_type="REMOVED",
        )
        for dimension, item_id in removed_items
    ]

    # Calculate score change
    score_change = current_overlap.composite_overlap_score - previous_overlap.composite_overlap_score

    return OverlapDiffRead(
        overlap_id=overlap_id,
        previous_overlap_id=previous_overlap_id,
        items_added=items_added,
        items_removed=items_removed,
        score_change=score_change,
    )


# ─── Phase 4b: Overlap Cluster Computation ────────────────────────────────


async def compute_overlap_clusters(
    session: AsyncSession,
    tenant_id: UUID,
) -> list[OverlapCluster]:
    """Compute overlap clusters via connected-component graph traversal.

    Algorithm:
    1. Load all pairwise overlap edges above the materiality threshold from
       overlap_analyses (composite_overlap_score >= 15%).
    2. Build an undirected subscription overlap graph from those edges.
    3. Find connected components via BFS — each component is a candidate cluster.
    4. For each component with >= MIN_CLUSTER_SIZE subscriptions:
       a. Compute typed coverage sets (commodity, market, datatype) per subscription.
       b. Derive the nucleus: coverage points shared by >= 2 subscriptions.
       c. Compute full / partial redundancy percentages over the union of all coverage.
       d. Resolve human-readable names for nucleus and unique-coverage display.
       e. Find the minimum-cost subset via cost-efficiency-greedy set cover.
       f. Persist the cluster and its constituent overlap pair IDs.
    """
    from collections import defaultdict, deque

    MIN_CLUSTER_SIZE = 2
    MATERIALITY_THRESHOLD = Decimal("15.0")

    await repo.delete_all_clusters(session, tenant_id)

    pairs = await repo.get_active_overlap_pairs_for_clustering(
        session, tenant_id, MATERIALITY_THRESHOLD
    )
    if not pairs:
        return []

    # Build adjacency list and pair lookup indexed by canonical (min, max) sub pair
    graph: dict[UUID, set[UUID]] = defaultdict(set)
    pair_lookup: dict[tuple[UUID, UUID], UUID] = {}

    for pair in pairs:
        a, b = pair.subscription_a_id, pair.subscription_b_id
        graph[a].add(b)
        graph[b].add(a)
        pair_lookup[(min(a, b), max(a, b))] = pair.overlap_id

    # BFS connected components
    visited: set[UUID] = set()
    components: list[list[UUID]] = []

    for start in graph:
        if start in visited:
            continue
        component: list[UUID] = []
        queue: deque[UUID] = deque([start])
        while queue:
            node = queue.popleft()
            if node in visited:
                continue
            visited.add(node)
            component.append(node)
            queue.extend(graph[node] - visited)
        if len(component) >= MIN_CLUSTER_SIZE:
            components.append(component)

    if not components:
        return []

    # FX normalisation
    from app.domains.tenants.service import get_tenant
    tenant = await get_tenant(session, tenant_id)
    reporting_currency = tenant.reporting_currency
    fx_map = await get_fx_rate_map(session, reporting_currency, tenant_id)

    def _normalised_cost(sub: dict) -> Decimal | None:
        # GAP 2: None when the subscription's fee hasn't been itemized yet.
        if sub.get("annual_cost") is None:
            return None
        rate = fx_map.get(sub.get("currency_code", reporting_currency), Decimal("1"))
        return (Decimal(str(sub["annual_cost"])) * rate).quantize(Decimal("0.01"))

    # Load coverage data for all subscriptions involved in clusters
    all_subs_raw = await repo.get_subscriptions_with_coverage(session, tenant_id)
    sub_lookup: dict[UUID, dict] = {s["subscription_id"]: s for s in all_subs_raw}

    # Typed coverage tuples: ("c", uuid), ("m", str_code), ("d", uuid)
    def _cov(sub: dict) -> set[tuple]:
        return (
            {("c", c) for c in sub["commodity_ids"]}
            | {("m", m) for m in sub["market_ids"]}
            | {("d", d) for d in sub["datatype_ids"]}
        )

    clusters: list[OverlapCluster] = []

    for component in components:
        subs = [sub_lookup[s] for s in component if s in sub_lookup]
        if len(subs) < MIN_CLUSTER_SIZE:
            continue

        all_coverage: set[tuple] = set()
        for sub in subs:
            all_coverage.update(_cov(sub))

        if not all_coverage:
            continue

        # Count how many subscriptions cover each point
        coverage_count: dict[tuple, int] = defaultdict(int)
        for sub in subs:
            for point in _cov(sub):
                coverage_count[point] += 1

        # Nucleus: points shared by >= 2 subscriptions
        nucleus_commodity_ids = [p[1] for p, cnt in coverage_count.items() if p[0] == "c" and cnt >= 2]
        nucleus_market_ids    = [p[1] for p, cnt in coverage_count.items() if p[0] == "m" and cnt >= 2]
        nucleus_datatype_ids  = [p[1] for p, cnt in coverage_count.items() if p[0] == "d" and cnt >= 2]

        # Pricing model and license structure codes shared by >= 2 subscriptions.
        # These are subscription-level attributes, not coverage set points, so
        # they are counted directly from the subscription dicts rather than _cov().
        from collections import Counter
        pm_counter: Counter[str] = Counter(
            sub.get("pricing_model")
            for sub in subs
            if sub.get("pricing_model") is not None
        )
        ls_counter: Counter[str] = Counter(
            sub.get("license_structure")
            for sub in subs
            if sub.get("license_structure") is not None
        )
        nucleus_pricing_model_codes = [code for code, cnt in pm_counter.items() if cnt >= 2]
        nucleus_license_structure_codes = [code for code, cnt in ls_counter.items() if cnt >= 2]

        # Redundancy over the full coverage union
        n = len(subs)
        total = len(all_coverage)
        fully_redundant    = sum(1 for cnt in coverage_count.values() if cnt == n)
        partially_redundant = sum(1 for cnt in coverage_count.values() if cnt >= 2)
        full_redundancy_pct = (
            Decimal(fully_redundant) / Decimal(total) * 100
        ).quantize(Decimal("0.01"))
        partial_redundancy_pct = (
            Decimal(partially_redundant) / Decimal(total) * 100
        ).quantize(Decimal("0.01"))

        # Human-readable names for unique coverage and nucleus
        unique_coverage = await _compute_unique_coverage_with_names(session, subs, _cov)
        nucleus_coverage = await _compute_nucleus_coverage_names(
            session,
            nucleus_commodity_ids,
            nucleus_market_ids,
            nucleus_datatype_ids,
            nucleus_pricing_model_codes,
            nucleus_license_structure_codes,
        )

        # GAP 2: exclude subscriptions with an unknown fee from cost aggregation
        # rather than treating an unknown fee as zero cost.
        total_combined_cost = sum(
            (c for c in (_normalised_cost(s) for s in subs) if c is not None),
            Decimal("0"),
        )
        minimum_cost = _find_minimum_cost_subset(subs, all_coverage, _cov, _normalised_cost)

        # Constituent overlap pair IDs for traceability
        sub_ids = [s["subscription_id"] for s in subs]
        constituent_overlap_ids = [
            pair_lookup[(min(a, b), max(a, b))]
            for i, a in enumerate(sub_ids)
            for b in sub_ids[i + 1:]
            if (min(a, b), max(a, b)) in pair_lookup
        ]

        cluster = OverlapCluster(
            tenant_id=tenant_id,
            cluster_commodity_ids=nucleus_commodity_ids,
            cluster_market_ids=nucleus_market_ids,
            cluster_datatype_ids=nucleus_datatype_ids,
            nucleus_coverage=nucleus_coverage,
            subscription_ids=sub_ids,
            unique_coverage_by_subscription=unique_coverage,
            full_redundancy_pct=float(full_redundancy_pct),
            partial_redundancy_pct=float(partial_redundancy_pct),
            total_combined_cost=total_combined_cost,
            minimum_cost_to_maintain_coverage=float(minimum_cost),
            currency_code=reporting_currency,
            computed_at=datetime.now(timezone.utc),
        )
        saved = await repo.save_overlap_cluster(session, cluster)
        await repo.save_overlap_cluster_pairs(
            session, saved.cluster_id, constituent_overlap_ids, tenant_id
        )
        clusters.append(saved)

    return clusters


# ─── Cluster read enrichment ──────────────────────────────────────────────────


async def _cluster_to_read(
    session: AsyncSession,
    cluster: OverlapCluster,
) -> "OverlapClusterRead":
    """Enrich an OverlapCluster ORM object into a fully-resolved OverlapClusterRead.

    subscription_names is a cross-domain field (requires JOIN to vendors) that is
    absent from the ORM model — the _xxx_to_read() pattern is mandatory here per
    the Service Boundary Rule in CLAUDE.md.
    """
    from app.domains.overlaps.schemas import OverlapClusterRead
    names = await repo.get_subscription_display_names(session, cluster.subscription_ids)
    return OverlapClusterRead.model_validate(
        {**cluster.__dict__, "subscription_names": names}
    )


# ─── Cluster computation helpers ──────────────────────────────────────────────


async def _resolve_coverage_names(
    session: AsyncSession,
    commodity_ids: list,
    market_codes: list[str],
    datatype_ids: list,
) -> tuple[dict, dict, dict]:
    """Batch-resolve human-readable names for coverage dimension items."""
    from app.shared.reference_data import Commodity, DataType
    from app.domains.taxonomy.models import TaxonomyMarketHub

    commodity_names: dict = {}
    market_names: dict[str, str] = {}
    datatype_names: dict = {}

    if commodity_ids:
        rows = await session.execute(
            sa_select(Commodity.commodity_id, Commodity.commodity_name)
            .where(Commodity.commodity_id.in_(commodity_ids))
        )
        commodity_names = {row[0]: row[1] for row in rows.all()}

    if market_codes:
        rows = await session.execute(
            sa_select(TaxonomyMarketHub.code, TaxonomyMarketHub.label)
            .where(TaxonomyMarketHub.code.in_(market_codes))
        )
        market_names = {row[0]: row[1] for row in rows.all()}

    if datatype_ids:
        rows = await session.execute(
            sa_select(DataType.data_type_id, DataType.label)
            .where(DataType.data_type_id.in_(datatype_ids))
        )
        datatype_names = {row[0]: row[1] for row in rows.all()}

    return commodity_names, market_names, datatype_names


async def _compute_unique_coverage_with_names(
    session: AsyncSession,
    subscriptions: list[dict],
    cov_fn,
) -> dict:
    """Compute unique coverage per subscription with human-readable names."""
    all_commodity_ids = {p[1] for sub in subscriptions for p in cov_fn(sub) if p[0] == "c"}
    all_market_codes  = {p[1] for sub in subscriptions for p in cov_fn(sub) if p[0] == "m"}
    all_datatype_ids  = {p[1] for sub in subscriptions for p in cov_fn(sub) if p[0] == "d"}

    commodity_names, market_names, datatype_names = await _resolve_coverage_names(
        session, list(all_commodity_ids), list(all_market_codes), list(all_datatype_ids)
    )

    result: dict = {}
    for sub in subscriptions:
        sub_cov = cov_fn(sub)
        other_cov: set[tuple] = set()
        for other in subscriptions:
            if other["subscription_id"] != sub["subscription_id"]:
                other_cov.update(cov_fn(other))
        unique = sub_cov - other_cov
        result[str(sub["subscription_id"])] = {
            "commodities": [commodity_names.get(p[1], str(p[1])) for p in unique if p[0] == "c"],
            "markets":     [market_names.get(p[1], p[1])         for p in unique if p[0] == "m"],
            "datatypes":   [datatype_names.get(p[1], str(p[1]))  for p in unique if p[0] == "d"],
        }
    return result


async def _compute_nucleus_coverage_names(
    session: AsyncSession,
    commodity_ids: list,
    market_codes: list[str],
    datatype_ids: list,
    pricing_model_codes: list[str] | None = None,
    license_structure_codes: list[str] | None = None,
) -> dict:
    """Resolve human-readable names for the cluster nucleus coverage."""
    from app.domains.taxonomy.models import TaxonomyPricingModel, TaxonomyLicenseStructure

    commodity_names, market_names, datatype_names = await _resolve_coverage_names(
        session, commodity_ids, market_codes, datatype_ids
    )

    pricing_model_names: list[str] = []
    if pricing_model_codes:
        rows = await session.execute(
            sa_select(TaxonomyPricingModel.code, TaxonomyPricingModel.label)
            .where(TaxonomyPricingModel.code.in_(pricing_model_codes))
        )
        pm_name_map = {row[0]: row[1] for row in rows.all()}
        pricing_model_names = [pm_name_map.get(c, c) for c in pricing_model_codes]

    license_structure_names: list[str] = []
    if license_structure_codes:
        rows = await session.execute(
            sa_select(TaxonomyLicenseStructure.code, TaxonomyLicenseStructure.label)
            .where(TaxonomyLicenseStructure.code.in_(license_structure_codes))
        )
        ls_name_map = {row[0]: row[1] for row in rows.all()}
        license_structure_names = [ls_name_map.get(c, c) for c in license_structure_codes]

    return {
        "commodities":       [commodity_names.get(c, str(c)) for c in commodity_ids],
        "markets":           [market_names.get(m, m)         for m in market_codes],
        "datatypes":         [datatype_names.get(d, str(d))  for d in datatype_ids],
        "pricing_models":    pricing_model_names,
        "license_structures": license_structure_names,
    }


# ─── Expanded Row Context ─────────────────────────────────────────────────


async def get_overlap_expanded_context(
    session: AsyncSession,
    overlap_id: UUID,
) -> "OverlapExpandedContextRead":
    """Return all data for the 4-panel expanded row view."""
    from app.domains.overlaps.schemas import (
        OverlapExpandedContextRead,
        SubscriptionUsageContext,
    )

    data = await repo.get_overlap_expanded_context(session, overlap_id)
    if not data:
        raise EntityNotFound("OverlapAnalysis", overlap_id)

    return OverlapExpandedContextRead(
        overlap_id=data["overlap_id"],
        contract_a_end_date=data["contract_a_end_date"],
        contract_a_notice_period_days=data["contract_a_notice_period_days"],
        contract_b_end_date=data["contract_b_end_date"],
        contract_b_notice_period_days=data["contract_b_notice_period_days"],
        vendor_name_a=data.get("vendor_name_a"),
        vendor_name_b=data.get("vendor_name_b"),
        preferred_retain_subscription_id=data["preferred_retain_subscription_id"],
        preferred_retain_reason=data["preferred_retain_reason"],
        shared_delivery_methods=data["shared_delivery_methods"],
        pricing_model_a=data.get("pricing_model_a"),
        pricing_model_b=data.get("pricing_model_b"),
        license_structure_a=data.get("license_structure_a"),
        license_structure_b=data.get("license_structure_b"),
        subscription_a=SubscriptionUsageContext(**data["subscription_a"]),
        subscription_b=SubscriptionUsageContext(**data["subscription_b"]),
    )


def _build_recommendation_text(
    vendor_name_a: str | None,
    vendor_name_b: str | None,
    preferred_retain_subscription_id: "UUID | None",
    subscription_a_id: "UUID",
    preferred_retain_reason: str | None,
    savings_low: "Decimal | None",
    savings_high: "Decimal | None",
    currency_code: str,
    shared_commodity_names: list[str],
) -> str | None:
    """Generate a plain-English consolidation recommendation."""
    from decimal import Decimal as _Dec

    if not preferred_retain_reason or not vendor_name_a or not vendor_name_b:
        return None

    retained_vendor = (
        vendor_name_a
        if preferred_retain_subscription_id == subscription_a_id
        else vendor_name_b
    )
    cancelled_vendor = vendor_name_b if retained_vendor == vendor_name_a else vendor_name_a

    savings_str = ""
    if savings_low is not None and savings_high is not None:
        def _fmt(v: "Decimal") -> str:
            k = int(v) // 1000
            return f"${k:,}K" if k >= 1 else f"${int(v):,}"
        savings_str = f" Estimated net saving: {_fmt(savings_low)}–{_fmt(savings_high)}/year."

    if preferred_retain_reason == "LOWER_COST":
        commodity_clause = ""
        if shared_commodity_names:
            names = ", ".join(shared_commodity_names[:3])
            commodity_clause = f" Negotiate {retained_vendor} scope expansion to cover {names}."
        return (
            f"Do not renew {cancelled_vendor}.{commodity_clause}{savings_str}"
        )

    # HARDER_TO_REPLACE
    return (
        f"Consider renegotiating {retained_vendor} contract terms. "
        f"{cancelled_vendor} has significant coverage overlap.{savings_str}"
    )


async def get_overlap_capabilities(
    session: AsyncSession,
    overlap_id: UUID,
) -> "OverlapCapabilityComparisonRead":
    """Return capability Venn diagram data, vendor labels, and recommendation for an overlap pair."""
    from app.domains.overlaps.schemas import OverlapCapabilityComparisonRead
    from app.domains.overlaps.models import OverlapCoverageDetail
    from sqlalchemy import select as _sel
    from app.shared.enums import OverlapDimension as _Dim

    overlap = await get_overlap(session, overlap_id)
    caps = await repo.get_capability_comparison(session, overlap.product_a_id, overlap.product_b_id)

    # Fetch preferred-retain data and savings from expanded context for recommendation
    context_data = await repo.get_overlap_expanded_context(session, overlap_id)

    # Fetch shared commodity names for recommendation text
    shared_commodity_result = await session.execute(
        _sel(OverlapCoverageDetail.item_name)
        .where(
            OverlapCoverageDetail.overlap_id == overlap_id,
            OverlapCoverageDetail.dimension == _Dim.COMMODITY,
            OverlapCoverageDetail.deleted_at.is_(None),
        )
        .limit(5)
    )
    shared_commodity_names = list(shared_commodity_result.scalars().all())

    recommendation = _build_recommendation_text(
        vendor_name_a=context_data.get("vendor_name_a"),
        vendor_name_b=context_data.get("vendor_name_b"),
        preferred_retain_subscription_id=context_data.get("preferred_retain_subscription_id"),
        subscription_a_id=overlap.subscription_a_id,
        preferred_retain_reason=context_data.get("preferred_retain_reason"),
        savings_low=overlap.potential_savings_low,
        savings_high=overlap.potential_savings_high,
        currency_code=overlap.currency_code,
        shared_commodity_names=shared_commodity_names,
    )

    return OverlapCapabilityComparisonRead(
        overlap_id=overlap_id,
        product_a_id=overlap.product_a_id,
        product_b_id=overlap.product_b_id,
        vendor_name_a=caps.get("vendor_name_a"),
        vendor_name_b=caps.get("vendor_name_b"),
        composite_overlap_score=overlap.composite_overlap_score,
        product_a_only=caps["product_a_only"],
        shared=caps["shared"],
        product_b_only=caps["product_b_only"],
        recommendation_text=recommendation,
    )


async def get_top_alert(
    session: AsyncSession,
    current_user: CurrentUser,
) -> "OverlapTopAlertRead | None":
    """Return the highest-priority overlap for the alert banner, or None."""
    from app.domains.overlaps.schemas import OverlapTopAlertRead

    data = await repo.get_top_alert_overlap(session, current_user.tenant_id)
    if not data:
        return None
    overlap_id = data["overlap_id"]
    return OverlapTopAlertRead(
        **data,
        plan_consolidation_url=f"/scenarios/new?overlap_id={overlap_id}",
    )


def _find_minimum_cost_subset(
    subscriptions: list[dict],
    all_coverage: set[tuple],
    cov_fn,
    normalised_cost_fn,
) -> Decimal:
    """Cost-efficiency greedy set cover: pick subscription with highest new-coverage/cost ratio.

    Iteratively selects the subscription that adds the most uncovered points
    per reporting-currency dollar until full coverage is achieved.

    GAP 2: subscriptions with an unknown fee can't be compared on cost-efficiency
    and are excluded from selection — their coverage simply isn't removable by
    this greedy pass, same as if they contributed no points at all.
    """
    remaining = set(all_coverage)
    selected_cost = Decimal("0.00")
    unselected = [s for s in subscriptions if normalised_cost_fn(s) is not None]

    while remaining and unselected:
        best = None
        best_efficiency = Decimal("-1")
        for sub in unselected:
            new_pts = cov_fn(sub) & remaining
            if not new_pts:
                continue
            cost = normalised_cost_fn(sub)
            if cost <= 0:
                cost = Decimal("0.01")
            efficiency = Decimal(len(new_pts)) / cost
            if efficiency > best_efficiency:
                best_efficiency = efficiency
                best = sub

        if best is None:
            break

        selected_cost += normalised_cost_fn(best)
        remaining -= cov_fn(best)
        unselected.remove(best)

    return selected_cost
