"""Portfolio Insights — service layer (Components 1, 2, 4 + recompute).

Session 2a scope:
  - get_top_concentration       (Component 1)
  - get_risk_distribution       (Component 2)
  - get_risk_distribution_detail (Component 2 detail)
  - get_dependency_matrix       (Component 4)
  - recompute_vendor_risk       (recompute engine, single vendor)
  - recompute_all_vendor_risks_for_tenant (bulk trigger, returns count)

Cross-domain imports MUST NOT come from other domains' models.py (§18.5).
"""

from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import CurrentUser
from app.domains.portfolio_insights import repository
from app.domains.portfolio_insights.models import VendorRiskScore
from app.domains.portfolio_insights.schemas import (
    ConcentrationResponse,
    DependencyMatrixBubble,
    DependencyMatrixResponse,
    RiskBandCount,
    RiskDistributionDetailResponse,
    RiskDistributionResponse,
    RiskFactorBreakdown,
    VendorConcentrationItem,
)
from app.domains.portfolio_insights.scoring.concentration import classify_concentration
from app.domains.portfolio_insights.scoring.quadrant import classify_quadrant
from app.domains.portfolio_insights.scoring.risk import RiskInputs, compute_risk
from app.domains.portfolio_insights.scoring.weights import resolve_tenant_weights
from app.shared.models import utcnow


# ─── Component 1: Top Vendor Concentration ────────────────────────────────────

async def get_top_concentration(
    session: AsyncSession,
    current_user: CurrentUser,
    limit: int = 10,
) -> ConcentrationResponse:
    """Compute Blue/Yellow/Grey spend split per vendor; filter to strategic vendors.

    Reads live subscriptions+overlaps for the Blue/Yellow/Grey classification,
    then joins in vendor_risk_scores for quadrant classification.
    """
    tenant_id = current_user.tenant_id

    # Live concentration split from subscriptions + overlaps + usage
    subs = await repository.get_subs_with_overlap_and_utilisation(session, tenant_id)
    if not subs:
        return ConcentrationResponse(
            items=[],
            tenant_total_spend=Decimal("0"),
            currency_code="USD",
            as_of=datetime.now(timezone.utc),
        )

    vendor_concentrations = classify_concentration(subs)

    # Total spend from live data
    tenant_total = sum(v.total_spend for v in vendor_concentrations)
    if tenant_total == 0:
        tenant_total = Decimal("0")

    # Load vendor_risk_scores to get quadrant + risk_level per vendor
    scores = await repository.get_vendor_risk_scores(session, tenant_id)
    score_by_vendor: dict[UUID, VendorRiskScore] = {s.vendor_id: s for s in scores}

    items: list[VendorConcentrationItem] = []
    for vc in vendor_concentrations:
        score = score_by_vendor.get(vc.vendor_id)
        if score is None:
            # Skip vendors without a computed risk score (not yet recomputed)
            continue
        if score.quadrant != "STRATEGIC_LOCKIN":
            # Per §7: filter to top-right quadrant (high criticality + high switching = STRATEGIC_LOCKIN)
            continue

        total_pct = (vc.total_spend / tenant_total * 100) if tenant_total > 0 else Decimal("0")
        core_pct = (vc.core_spend / vc.total_spend * 100) if vc.total_spend > 0 else Decimal("0")
        overlap_pct = (vc.overlap_spend / vc.total_spend * 100) if vc.total_spend > 0 else Decimal("0")
        grey_pct = (vc.grey_spend / vc.total_spend * 100) if vc.total_spend > 0 else Decimal("0")

        items.append(VendorConcentrationItem(
            vendor_id=vc.vendor_id,
            vendor_name=score.vendor_name,
            total_spend=vc.total_spend,
            total_pct=total_pct.quantize(Decimal("0.01")),
            core_spend=vc.core_spend,
            core_pct=core_pct.quantize(Decimal("0.01")),
            overlap_spend=vc.overlap_spend,
            overlap_pct=overlap_pct.quantize(Decimal("0.01")),
            grey_spend=vc.grey_spend,
            grey_pct=grey_pct.quantize(Decimal("0.01")),
            quadrant=score.quadrant,
        ))

    # Sort by total_spend descending, return top-N
    items.sort(key=lambda x: x.total_spend, reverse=True)
    items = items[:limit]

    return ConcentrationResponse(
        items=items,
        tenant_total_spend=tenant_total,
        currency_code="USD",
        as_of=datetime.now(timezone.utc),
    )


# ─── Component 2: Risk Distribution ──────────────────────────────────────────

async def get_risk_distribution(
    session: AsyncSession, current_user: CurrentUser,
) -> RiskDistributionResponse:
    """Aggregate vendor_risk_scores rows by risk_level → band counts + shares."""
    scores = await repository.get_vendor_risk_scores(session, current_user.tenant_id)

    counts: dict[str, int] = {"HIGH": 0, "MODERATE": 0, "LOW": 0}
    for s in scores:
        if s.risk_level in counts:
            counts[s.risk_level] += 1

    total = len(scores)
    bands = [
        RiskBandCount(
            risk_level=level,
            vendor_count=cnt,
            share_pct=(Decimal(cnt) / total * 100).quantize(Decimal("0.01")) if total > 0 else Decimal("0"),
        )
        for level, cnt in counts.items()
    ]

    return RiskDistributionResponse(
        bands=bands,
        total_vendors=total,
        as_of=datetime.now(timezone.utc),
    )


async def get_risk_distribution_detail(
    session: AsyncSession, current_user: CurrentUser,
) -> RiskDistributionDetailResponse:
    """Per-vendor 6-factor breakdown for the 'How It's Calculated' page."""
    scores = await repository.get_vendor_risk_scores(session, current_user.tenant_id)
    weights_cfg = await resolve_tenant_weights(session, current_user.tenant_id)

    breakdowns = [
        RiskFactorBreakdown(
            vendor_id=s.vendor_id,
            vendor_name=s.vendor_name,
            renewal_factor=s.renewal_factor,
            concentration_factor=s.concentration_factor,
            overlap_factor=s.overlap_factor,
            pricing_factor=s.pricing_factor,
            usage_factor=s.usage_factor,
            governance_factor=s.governance_factor,
            final_score=s.final_score,
            risk_level=s.risk_level,
            rationale=s.rationale_json,
        )
        for s in scores
    ]

    weights_dict = {
        "w_renewal": float(weights_cfg.risk_weights.w_renewal),
        "w_concentration": float(weights_cfg.risk_weights.w_concentration),
        "w_overlap": float(weights_cfg.risk_weights.w_overlap),
        "w_pricing": float(weights_cfg.risk_weights.w_pricing),
        "w_usage": float(weights_cfg.risk_weights.w_usage),
        "w_governance": float(weights_cfg.risk_weights.w_governance),
    }
    thresholds_dict = {
        "threshold_high": float(weights_cfg.threshold_high),
        "threshold_moderate": float(weights_cfg.threshold_moderate),
    }

    return RiskDistributionDetailResponse(
        weights=weights_dict,
        thresholds=thresholds_dict,
        vendor_breakdowns=breakdowns,
    )


# ─── Component 4: Dependency Matrix ──────────────────────────────────────────

async def get_dependency_matrix(
    session: AsyncSession, current_user: CurrentUser,
) -> DependencyMatrixResponse:
    """Return all vendor bubbles for this tenant's dependency matrix."""
    scores = await repository.get_vendor_risk_scores(session, current_user.tenant_id)
    weights_cfg = await resolve_tenant_weights(session, current_user.tenant_id)

    bubbles = [
        DependencyMatrixBubble(
            vendor_id=s.vendor_id,
            vendor_name=s.vendor_name,
            x_switching_difficulty=s.switching_difficulty,
            y_business_criticality=s.business_criticality,
            spend=s.tenant_spend,
            risk_score=s.final_score,
            risk_level=s.risk_level,
            quadrant=s.quadrant,
        )
        for s in scores
    ]

    return DependencyMatrixResponse(
        bubbles=bubbles,
        criticality_cutoff=weights_cfg.criticality_cutoff,
        switching_cutoff=weights_cfg.switching_cutoff,
        currency_code="USD",
    )


# ─── Recompute ────────────────────────────────────────────────────────────────

async def recompute_vendor_risk(
    session: AsyncSession, tenant_id: UUID, vendor_id: UUID,
) -> None:
    """Compute all 6 risk factors + quadrant + embeddedness rollup for (tenant, vendor).

    Upserts vendor_risk_scores row. Follows §18.1 re-select pattern.
    Tenant context is set explicitly in queries (not via RLS) so this works from
    both API-session and background-worker contexts.
    """
    data = await repository.get_vendor_risk_recompute_data(session, tenant_id, vendor_id)
    if data is None:
        # No active subscriptions for this vendor+tenant — nothing to compute
        return

    weights_cfg = await resolve_tenant_weights(session, tenant_id)

    risk_inputs = RiskInputs(
        days_to_expiry=data.days_to_expiry,
        has_owner=data.has_owner,
        auto_renewal=data.auto_renewal,
        notice_deadline_days=data.notice_deadline_days,
        vendor_spend=data.vendor_total_spend,
        tenant_total_spend=data.tenant_total_spend,
        composite_overlap_score=data.composite_overlap_score,
        overlap_segment_match=data.overlap_segment_match,
        benchmark_delta_pct=data.benchmark_delta_pct,
        discount_vs_typical_pct=data.discount_vs_typical_pct,
        avg_utilisation_pct=data.avg_utilisation_pct,
        missing_attestations_count=data.missing_attestations_count,
    )

    result = compute_risk(
        risk_inputs,
        weights_cfg.risk_weights,
        weights_cfg.threshold_high,
        weights_cfg.threshold_moderate,
    )

    quadrant = classify_quadrant(
        business_criticality=data.max_criticality_score,
        switching_difficulty=data.switching_difficulty_score,
        criticality_cutoff=weights_cfg.criticality_cutoff,
        switching_cutoff=weights_cfg.switching_cutoff,
    )

    spend_share = (
        (data.vendor_total_spend / data.tenant_total_spend * 100).quantize(Decimal("0.01"))
        if data.tenant_total_spend > 0
        else Decimal("0")
    )

    score_row = VendorRiskScore(
        tenant_id=tenant_id,
        vendor_id=data.vendor_id,
        computed_at=utcnow(),
        renewal_factor=result.renewal_factor,
        concentration_factor=result.concentration_factor,
        overlap_factor=result.overlap_factor,
        pricing_factor=result.pricing_factor,
        usage_factor=result.usage_factor,
        governance_factor=result.governance_factor,
        final_score=result.final_score,
        risk_level=result.risk_level,
        business_criticality=data.max_criticality_score,
        switching_difficulty=data.switching_difficulty_score,
        embeddedness_rollup=data.embeddedness_rollup_score,
        quadrant=quadrant,
        tenant_spend=data.vendor_total_spend,
        currency_code="USD",
        spend_share_pct=spend_share,
        rationale_json=result.rationale,
    )

    await repository.upsert_vendor_risk_score(session, score_row)


async def recompute_all_vendor_risks_for_tenant(
    session: AsyncSession, tenant_id: UUID,
) -> int:
    """Recompute every vendor with active subscriptions for this tenant.

    Returns the count of vendor risk scores upserted.

    Commits after each vendor so partial progress is persisted on failure.
    All recompute queries use explicit tenant_id params — no RLS / SET LOCAL needed.

    Note: this function commits internally so it is safe to call directly from a
    background worker that manages its own session.  Do NOT wrap in a router commit
    path, as the per-vendor commits are already issued here.
    """
    vendor_ids = await repository.get_active_vendor_ids_for_tenant(session, tenant_id)
    count = 0
    for vid in vendor_ids:
        await recompute_vendor_risk(session, tenant_id, vid)
        await session.commit()
        count += 1
    return count
