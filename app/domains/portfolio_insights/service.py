"""Portfolio Insights — service layer.

Session 2a scope (Components 1, 2, 4 + recompute):
  - get_top_concentration, get_risk_distribution, get_risk_distribution_detail
  - get_dependency_matrix
  - recompute_vendor_risk, recompute_all_vendor_risks_for_tenant

Session 2b scope (Component 3 — Embeddedness CRUD):
  - list_product_profiles, upsert_product_profile, delete_product_profile
  - get_subscription_embeddedness, create_subscription_embeddedness
  - update_subscription_embeddedness, get_vendor_embeddedness_rollup

Session 2c scope (Components 5, 6, 7):
  - get_cluster_analysis
  - list_active_insights, acknowledge_insight, dismiss_insight
  - regenerate_insights_for_tenant

Cross-domain imports MUST NOT come from other domains' models.py (§18.5).
"""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BusinessRuleViolation, EntityNotFound
from app.core.security import CurrentUser
from app.domains.portfolio_insights import repository
from app.domains.portfolio_insights.models import (
    ActionableInsight,
    ProductEmbeddednessProfile,
    TenantScoringConfig,
    TenantSubscriptionEmbeddedness,
    VendorRiskScore,
)
from app.domains.portfolio_insights.schemas import (
    ActionableInsightRead,
    ClusterAnalysisResponse,
    ConcentrationResponse,
    DependencyMatrixBubble,
    DependencyMatrixResponse,
    InsightDismissRequest,
    PortfolioOverviewItem,
    ProductEmbeddednessDriver,
    ProductEmbeddednessProfileCreate,
    ProductEmbeddednessProfileRead,
    ProductEmbeddednessProfileUpdate,
    RiskBandCount,
    RiskDistributionDetailResponse,
    RiskDistributionResponse,
    RiskFactorBreakdown,
    ScoringPresetRead,
    SubscriptionEmbeddednessCreate,
    SubscriptionEmbeddednessRead,
    SubscriptionEmbeddednessUpdate,
    TenantScoringConfigRead,
    TenantScoringConfigUpdate,
    VendorConcentrationItem,
    VendorEmbeddednessRollup,
)
from app.domains.portfolio_insights.scoring.concentration import classify_concentration
from app.domains.portfolio_insights.scoring.embeddedness import (
    RATING_VALUE,
    ProductRatingInputs,
    RollupWeights,
    compute_product_embeddedness,
    rollup_to_vendor,
)
from app.domains.portfolio_insights.scoring.insights import _ALL_RULES, run_all_rules
from app.domains.portfolio_insights.scoring.quadrant import classify_quadrant
from app.domains.portfolio_insights.scoring.risk import RiskInputs, compute_risk
from app.domains.portfolio_insights.scoring.weights import resolve_tenant_weights
from app.domains.taxonomy.service import validate_rating_level_codes, validate_usage_context_code
from app.domains.tenants.service import get_tenant
from app.shared.models import utcnow

_PLATFORM_ROLES = {"PLATFORM_ADMIN"}


def _require_platform_admin(current_user: CurrentUser) -> None:
    if current_user.role_name not in _PLATFORM_ROLES:
        raise BusinessRuleViolation(
            "PERMISSION_DENIED",
            "Platform profile management requires PLATFORM_ADMIN role",
        )


def _require_procurement_manager(current_user: CurrentUser) -> None:
    # Mirrors require_role("PROCUREMENT_MANAGER") hierarchy: allows ranks ≤ 2
    allowed_roles = {"PLATFORM_ADMIN", "TENANT_ADMIN", "PROCUREMENT_MANAGER"}
    if current_user.role_name not in allowed_roles:
        raise BusinessRuleViolation(
            "PERMISSION_DENIED",
            "Subscription embeddedness management requires PROCUREMENT_MANAGER role or above",
        )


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
    tenant = await get_tenant(session, tenant_id)
    reporting_currency = tenant.reporting_currency

    # Live concentration split from subscriptions + overlaps + usage
    subs = await repository.get_subs_with_overlap_and_utilisation(session, tenant_id)
    if not subs:
        return ConcentrationResponse(
            items=[],
            tenant_total_spend=Decimal("0"),
            currency_code=reporting_currency,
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
        currency_code=reporting_currency,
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
    tenant = await get_tenant(session, current_user.tenant_id)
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
        currency_code=tenant.reporting_currency,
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

    tenant = await get_tenant(session, tenant_id)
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
        currency_code=tenant.reporting_currency,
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


# ─── Resolution helper (pure — no DB access; tested independently) ────────────

def _resolve_dimensions(
    baseline: ProductEmbeddednessProfile | None,
    api_integrated_override: str | None,
    used_in_model_override: str | None,
    benchmark_dependency_override: str | None,
    reporting_dependency_override: str | None,
) -> dict[str, str]:
    """Resolve 4 embeddedness dimension values from platform baseline + tenant overrides.

    Priority (per §7):
      1. Tenant override (if present) → use override
      2. Platform baseline (if found) → use baseline value
      3. Neither → "LOW" (neutral safe default)

    Returns a dict with keys: api_integrated, used_in_model,
    benchmark_dependency, reporting_dependency.
    """
    _FALLBACK = "LOW"

    def _pick(override: str | None, baseline_val: str | None) -> str:
        if override is not None:
            return override
        if baseline_val is not None:
            return baseline_val
        return _FALLBACK

    base_api = baseline.api_integrated if baseline else None
    base_model = baseline.used_in_model if baseline else None
    base_bench = baseline.benchmark_dependency if baseline else None
    base_report = baseline.reporting_dependency if baseline else None

    return {
        "api_integrated": _pick(api_integrated_override, base_api),
        "used_in_model": _pick(used_in_model_override, base_model),
        "benchmark_dependency": _pick(benchmark_dependency_override, base_bench),
        "reporting_dependency": _pick(reporting_dependency_override, base_report),
    }


async def _get_subscription_vendor_and_product(
    session: AsyncSession, tenant_id: UUID, subscription_id: UUID,
) -> tuple[UUID, UUID] | None:
    """Return (vendor_id, product_id) for an active subscription owned by this tenant.

    Returns None if the subscription does not exist, belongs to a different tenant,
    or is under an EXPIRED / TERMINATED contract (inactive subscriptions cannot be rated
    because they are excluded from rollup calculations).
    """
    row = await session.execute(
        text("""
            SELECT c.vendor_id, s.product_id
            FROM subscriptions s
            JOIN contracts c ON c.contract_id = s.contract_id
            WHERE s.subscription_id = CAST(:sid AS uuid)
              AND c.tenant_id = CAST(:tid AS uuid)
              AND s.deleted_at IS NULL
              AND c.deleted_at IS NULL
              AND c.contract_status NOT IN ('EXPIRED', 'TERMINATED')
        """).bindparams(sid=str(subscription_id), tid=str(tenant_id))
    )
    r = row.mappings().first()
    if r is None:
        return None
    return UUID(str(r["vendor_id"])), UUID(str(r["product_id"]))


async def _resolve_and_score(
    session: AsyncSession,
    product_id: UUID,
    usage_context: str,
    api_integrated_override: str | None,
    used_in_model_override: str | None,
    benchmark_dependency_override: str | None,
    reporting_dependency_override: str | None,
) -> tuple[dict[str, str], Decimal, str]:
    """Look up platform baseline, apply overrides, compute score+label.

    Returns (resolved_dims, score, label).
    """
    baseline = await repository.get_product_profile(session, product_id, usage_context)
    if baseline is None:
        # Fallback: try the default (NULL) baseline for this product
        baseline = await repository.get_product_profile(session, product_id, None)

    resolved = _resolve_dimensions(
        baseline,
        api_integrated_override,
        used_in_model_override,
        benchmark_dependency_override,
        reporting_dependency_override,
    )

    inputs = ProductRatingInputs(
        api_integrated=resolved["api_integrated"],
        used_in_model=resolved["used_in_model"],
        benchmark_dependency=resolved["benchmark_dependency"],
        reporting_dependency=resolved["reporting_dependency"],
    )
    score, label = compute_product_embeddedness(inputs, RATING_VALUE)
    return resolved, score, label


# ─── Component 3: Platform profile CRUD (PLATFORM_ADMIN) ─────────────────────

async def list_product_profiles(
    session: AsyncSession,
    product_id: UUID | None = None,
) -> list[ProductEmbeddednessProfileRead]:
    """List all active platform embeddedness profiles, optionally filtered by product."""
    rows = await repository.list_product_profiles(session, product_id=product_id)
    return [ProductEmbeddednessProfileRead.model_validate(r) for r in rows]


async def upsert_product_profile(
    session: AsyncSession,
    payload: ProductEmbeddednessProfileCreate,
    current_user: CurrentUser,
) -> ProductEmbeddednessProfileRead:
    """Create or update a platform embeddedness profile.

    Upserts on (product_id, usage_context) key — if an active row already exists,
    its dimension fields are updated in place.
    L2 taxonomy validation (§18.8) fires before any write.
    """
    _require_platform_admin(current_user)

    # L2 validation — usage_context (nullable)
    if payload.usage_context is not None:
        await validate_usage_context_code(session, payload.usage_context)

    # L2 validation — four rating level dimensions
    rating_codes = [
        payload.api_integrated,
        payload.used_in_model,
        payload.benchmark_dependency,
        payload.reporting_dependency,
    ]
    await validate_rating_level_codes(session, rating_codes, "rating level dimensions")

    existing = await repository.get_product_profile(
        session, payload.product_id, payload.usage_context,
    )

    if existing is not None:
        existing.api_integrated = payload.api_integrated
        existing.used_in_model = payload.used_in_model
        existing.benchmark_dependency = payload.benchmark_dependency
        existing.reporting_dependency = payload.reporting_dependency
        existing.last_reviewed_at = payload.last_reviewed_at
        existing.last_reviewed_by = current_user.user_id
        existing.notes = payload.notes
        existing.updated_by = current_user.user_id
        row = await repository.upsert_product_profile(session, existing)
    else:
        row = ProductEmbeddednessProfile(
            product_id=payload.product_id,
            usage_context=payload.usage_context,
            api_integrated=payload.api_integrated,
            used_in_model=payload.used_in_model,
            benchmark_dependency=payload.benchmark_dependency,
            reporting_dependency=payload.reporting_dependency,
            last_reviewed_at=payload.last_reviewed_at,
            last_reviewed_by=current_user.user_id,
            notes=payload.notes,
            created_by=current_user.user_id,
            updated_by=current_user.user_id,
        )
        row = await repository.upsert_product_profile(session, row)

    return ProductEmbeddednessProfileRead.model_validate(row)


async def delete_product_profile(
    session: AsyncSession, profile_id: UUID, current_user: CurrentUser,
) -> None:
    """Soft-delete a platform embeddedness profile."""
    _require_platform_admin(current_user)

    row = await repository.get_product_profile_by_id(session, profile_id)
    if row is None:
        raise EntityNotFound("ProductEmbeddednessProfile", profile_id)

    row.deleted_at = utcnow()
    row.updated_by = current_user.user_id
    await session.flush()


# ─── Component 3: Tenant subscription embeddedness CRUD (PROCUREMENT_MANAGER) ─

async def get_subscription_embeddedness(
    session: AsyncSession, subscription_id: UUID, current_user: CurrentUser,
) -> SubscriptionEmbeddednessRead | None:
    """Return the active embeddedness rating for a subscription, or None."""
    row = await repository.get_subscription_embeddedness_by_subscription(
        session, current_user.tenant_id, subscription_id,
    )
    if row is None:
        return None
    return SubscriptionEmbeddednessRead.model_validate(row)


async def create_subscription_embeddedness(
    session: AsyncSession,
    payload: SubscriptionEmbeddednessCreate,
    current_user: CurrentUser,
) -> SubscriptionEmbeddednessRead:
    """Create a tenant subscription embeddedness rating.

    Resolution (§7): platform baseline (product_id, usage_context)
    → fallback to (product_id, NULL) → apply tenant overrides → compute score.
    Cascades recompute_vendor_risk for the affected vendor.
    """
    _require_procurement_manager(current_user)

    # Verify subscription belongs to this tenant + get vendor/product
    ids = await _get_subscription_vendor_and_product(
        session, current_user.tenant_id, payload.subscription_id,
    )
    if ids is None:
        raise EntityNotFound("Subscription", payload.subscription_id)
    vendor_id, product_id = ids

    # Guard: no active row already exists
    existing = await repository.get_subscription_embeddedness_by_subscription(
        session, current_user.tenant_id, payload.subscription_id,
    )
    if existing is not None:
        raise BusinessRuleViolation(
            "DUPLICATE_EMBEDDEDNESS",
            f"Subscription {payload.subscription_id} already has an active embeddedness rating. "
            "Use PUT to update it.",
        )

    # L2 validation
    await validate_usage_context_code(session, payload.usage_context)
    overrides = [v for v in [
        payload.api_integrated_override,
        payload.used_in_model_override,
        payload.benchmark_dependency_override,
        payload.reporting_dependency_override,
    ] if v is not None]
    if overrides:
        await validate_rating_level_codes(session, overrides, "rating level overrides")

    # Resolve dimensions + compute score
    resolved, score, label = await _resolve_and_score(
        session,
        product_id,
        payload.usage_context,
        payload.api_integrated_override,
        payload.used_in_model_override,
        payload.benchmark_dependency_override,
        payload.reporting_dependency_override,
    )

    row = TenantSubscriptionEmbeddedness(
        tenant_id=current_user.tenant_id,
        subscription_id=payload.subscription_id,
        usage_context=payload.usage_context,
        api_integrated_override=payload.api_integrated_override,
        used_in_model_override=payload.used_in_model_override,
        benchmark_dependency_override=payload.benchmark_dependency_override,
        reporting_dependency_override=payload.reporting_dependency_override,
        resolved_api_integrated=resolved["api_integrated"],
        resolved_used_in_model=resolved["used_in_model"],
        resolved_benchmark_dependency=resolved["benchmark_dependency"],
        resolved_reporting_dependency=resolved["reporting_dependency"],
        embeddedness_score=score,
        embeddedness_label=label,
        last_reviewed_at=payload.last_reviewed_at,
        last_reviewed_by=current_user.user_id,
        notes=payload.notes,
        created_by=current_user.user_id,
        updated_by=current_user.user_id,
    )
    row = await repository.upsert_subscription_embeddedness(session, row)

    # Cascade: recompute vendor risk so vendor_risk_scores.embeddedness_rollup stays fresh
    await recompute_vendor_risk(session, current_user.tenant_id, vendor_id)

    return SubscriptionEmbeddednessRead.model_validate(row)


async def update_subscription_embeddedness(
    session: AsyncSession,
    embeddedness_id: UUID,
    payload: SubscriptionEmbeddednessUpdate,
    current_user: CurrentUser,
) -> SubscriptionEmbeddednessRead:
    """Update an existing subscription embeddedness rating and re-resolve dimensions."""
    _require_procurement_manager(current_user)

    row = await repository.get_subscription_embeddedness_by_id(
        session, current_user.tenant_id, embeddedness_id,
    )
    if row is None:
        raise EntityNotFound("TenantSubscriptionEmbeddedness", embeddedness_id)

    # Get vendor/product ids for cascade
    ids = await _get_subscription_vendor_and_product(
        session, current_user.tenant_id, row.subscription_id,
    )
    if ids is None:
        raise EntityNotFound("Subscription", row.subscription_id)
    vendor_id, product_id = ids

    # Apply mutable fields from payload
    new_usage_context = payload.usage_context if payload.usage_context is not None else row.usage_context
    new_api_override = payload.api_integrated_override if "api_integrated_override" in payload.model_fields_set else row.api_integrated_override
    new_model_override = payload.used_in_model_override if "used_in_model_override" in payload.model_fields_set else row.used_in_model_override
    new_bench_override = payload.benchmark_dependency_override if "benchmark_dependency_override" in payload.model_fields_set else row.benchmark_dependency_override
    new_report_override = payload.reporting_dependency_override if "reporting_dependency_override" in payload.model_fields_set else row.reporting_dependency_override

    # L2 validation on updated values
    if payload.usage_context is not None:
        await validate_usage_context_code(session, payload.usage_context)
    new_overrides = [v for v in [
        new_api_override, new_model_override, new_bench_override, new_report_override,
    ] if v is not None]
    if new_overrides:
        await validate_rating_level_codes(session, new_overrides, "rating level overrides")

    # Re-resolve dimensions from updated overrides
    resolved, score, label = await _resolve_and_score(
        session,
        product_id,
        new_usage_context,
        new_api_override,
        new_model_override,
        new_bench_override,
        new_report_override,
    )

    row.usage_context = new_usage_context
    row.api_integrated_override = new_api_override
    row.used_in_model_override = new_model_override
    row.benchmark_dependency_override = new_bench_override
    row.reporting_dependency_override = new_report_override
    row.resolved_api_integrated = resolved["api_integrated"]
    row.resolved_used_in_model = resolved["used_in_model"]
    row.resolved_benchmark_dependency = resolved["benchmark_dependency"]
    row.resolved_reporting_dependency = resolved["reporting_dependency"]
    row.embeddedness_score = score
    row.embeddedness_label = label
    if payload.last_reviewed_at is not None:
        row.last_reviewed_at = payload.last_reviewed_at
    row.last_reviewed_by = current_user.user_id
    if "notes" in payload.model_fields_set:
        row.notes = payload.notes
    row.updated_by = current_user.user_id

    row = await repository.update_subscription_embeddedness(session, row)

    # Cascade: recompute vendor risk
    await recompute_vendor_risk(session, current_user.tenant_id, vendor_id)

    return SubscriptionEmbeddednessRead.model_validate(row)


# ─── Component 3: Vendor embeddedness rollup ─────────────────────────────────

async def get_vendor_embeddedness_rollup(
    session: AsyncSession, vendor_id: UUID, current_user: CurrentUser,
) -> VendorEmbeddednessRollup:
    """Weighted average of subscription embeddedness scores for a vendor → rollup."""
    tenant_id = current_user.tenant_id
    weights_cfg = await resolve_tenant_weights(session, tenant_id)

    rollup_inputs = await repository.get_subscription_rollup_inputs(session, tenant_id, vendor_id)

    rollup_weights = RollupWeights(
        ew_cost=weights_cfg.embedded_rollup_weights.ew_cost,
        ew_seat_count=weights_cfg.embedded_rollup_weights.ew_seat_count,
        ew_criticality=weights_cfg.embedded_rollup_weights.ew_criticality,
    )

    rollup_score, rollup_label = rollup_to_vendor(rollup_inputs, rollup_weights)

    # Batch-load product names for all rollup inputs in a single query
    product_name_map: dict[UUID, str] = {}
    if rollup_inputs:
        unique_product_ids = list({inp.product_id for inp in rollup_inputs})
        pid_list = "{" + ",".join(str(p) for p in unique_product_ids) + "}"
        pnames = await session.execute(
            text("""
                SELECT product_id, product_name
                FROM vendor_products
                WHERE product_id = ANY(CAST(:pids AS uuid[]))
            """).bindparams(pids=pid_list)
        )
        for pr in pnames.mappings():
            product_name_map[UUID(str(pr["product_id"]))] = pr["product_name"]

    # Build per-product driver list
    drivers: list[ProductEmbeddednessDriver] = []
    for inp in rollup_inputs:
        product_name = product_name_map.get(inp.product_id, str(inp.product_id))

        dims_label: str
        if inp.score_0_to_12 >= 9:
            dims_label = "HIGH"
        elif inp.score_0_to_12 >= 6:
            dims_label = "MEDIUM"
        else:
            dims_label = "LOW"

        drivers.append(ProductEmbeddednessDriver(
            product_id=inp.product_id,
            product_name=product_name,
            embeddedness_label=dims_label,
            weighted_contribution=inp.score_0_to_12.quantize(Decimal("0.01")),
        ))

    # Get vendor name from vendor_risk_scores (already has the relationship loaded)
    scores = await repository.get_vendor_risk_scores(session, tenant_id)
    vendor_name = str(vendor_id)  # fallback
    for s in scores:
        if s.vendor_id == vendor_id:
            vendor_name = s.vendor_name
            break

    if not vendor_name or vendor_name == str(vendor_id):
        vrow = await session.execute(
            text("SELECT vendor_name FROM vendors WHERE vendor_id = CAST(:vid AS uuid)")
            .bindparams(vid=str(vendor_id))
        )
        vr = vrow.mappings().first()
        if vr:
            vendor_name = vr["vendor_name"]

    return VendorEmbeddednessRollup(
        vendor_id=vendor_id,
        vendor_name=vendor_name,
        rollup_score=rollup_score.quantize(Decimal("0.01")),
        rollup_label=rollup_label,
        drivers=drivers,
    )


# ─── Component 5: Cluster Analysis ───────────────────────────────────────────

async def get_cluster_analysis(
    session: AsyncSession,
    current_user: CurrentUser,
    grouping: str,
) -> ClusterAnalysisResponse:
    """Group portfolio vendors by segment or market_sector; compute combined spend and overlap."""
    tenant_id = current_user.tenant_id
    tenant = await get_tenant(session, tenant_id)
    if grouping == "market_sector":
        rows = await repository.get_cluster_rows_by_market_sector(session, tenant_id)
    else:
        rows = await repository.get_cluster_rows_by_segment(session, tenant_id)
    return ClusterAnalysisResponse(
        grouping=grouping,  # type: ignore[arg-type]
        rows=rows,
        currency_code=tenant.reporting_currency,
    )


# ─── Component 7: Actionable Insights ────────────────────────────────────────

# Map rule insight_type codes (from scoring/insights.py) to DB CHECK constraint values
_INSIGHT_TYPE_MAP: dict[str, str] = {
    "OVERLAP": "OVERLAP_ALERT",
    "RENEWAL": "HIGH_RISK_RENEWAL",
    "CONCENTRATION": "CONCENTRATION_RISK",
    "PRICING": "MARKET_PRICING",
    "USAGE": "USAGE_WASTE",
    "GOVERNANCE": "GOVERNANCE_GAP",
    "EMBEDDEDNESS": "EMBEDDEDNESS_ALERT",
    "RISK": "CONCENTRATION_RISK",
}


async def list_active_insights(
    session: AsyncSession,
    current_user: CurrentUser,
    insight_type: str | None = None,
) -> list[ActionableInsightRead]:
    """Return active (non-dismissed) insights for the current tenant."""
    rule_code: str | None = None
    rows = await repository.get_active_insights(session, current_user.tenant_id, rule_code=rule_code)
    results = [ActionableInsightRead.model_validate(r) for r in rows]
    if insight_type is not None:
        results = [r for r in results if r.insight_type == insight_type]
    return results


async def acknowledge_insight(
    session: AsyncSession, insight_id: UUID, current_user: CurrentUser,
) -> ActionableInsightRead:
    """Mark an insight as acknowledged; preserves it in the active list."""
    row = await repository.get_insight_by_id(session, current_user.tenant_id, insight_id)
    if row is None:
        raise EntityNotFound("ActionableInsight", insight_id)
    row.acknowledged_at = utcnow()
    row.acknowledged_by = current_user.user_id
    await session.flush()
    return ActionableInsightRead.model_validate(row)


async def dismiss_insight(
    session: AsyncSession,
    insight_id: UUID,
    payload: InsightDismissRequest,
    current_user: CurrentUser,
) -> ActionableInsightRead:
    """Dismiss an insight; it will be excluded from future list responses."""
    row = await repository.get_insight_by_id(session, current_user.tenant_id, insight_id)
    if row is None:
        raise EntityNotFound("ActionableInsight", insight_id)
    row.dismissed_at = utcnow()
    row.dismissed_by = current_user.user_id
    row.dismissed_reason = payload.reason
    await session.flush()
    return ActionableInsightRead.model_validate(row)


async def regenerate_insights_for_tenant(
    session: AsyncSession, tenant_id: UUID,
) -> int:
    """Run all insight rules, write new rows, expire stale ones. Returns new-row count.

    Cooldown: skip a rule result when an active (non-dismissed) insight with the
    same rule_code and overlapping primary vendor_id was generated within the last
    insight_cooldown_days days.  The cooldown window is resolved from
    tenant_scoring_configs.insight_cooldown_days (§8.5 / §16 Q3).
    """
    weights_cfg = await resolve_tenant_weights(session, tenant_id)
    cooldown_days = weights_cfg.insight_cooldown_days

    # Load full analytics context (all snapshots, one pass)
    ctx = await repository.load_tenant_analytics_context(session, tenant_id)

    # Run all rules (pure — no DB)
    rule_results = run_all_rules(ctx)

    # Expire insights older than cooldown_days that haven't been acknowledged/dismissed
    cutoff = datetime.now(timezone.utc) - timedelta(days=cooldown_days)
    existing_all = await repository.get_active_insights(session, tenant_id, include_expired=True)
    for existing in existing_all:
        if existing.acknowledged_at is None and existing.generated_at < cutoff:
            existing.expires_at = utcnow()
    await session.flush()

    # Load still-active (non-expired) insights for cooldown deduplication
    cooldown_active = await repository.get_active_insights(session, tenant_id)

    # Build index: rule_code → set of primary vendor_ids (first vendor in list)
    active_primary_by_rule: dict[str, set[UUID]] = {}
    for ai in cooldown_active:
        primary_vendor = ai.vendor_ids[0] if ai.vendor_ids else None
        if primary_vendor is not None:
            active_primary_by_rule.setdefault(ai.rule_code, set()).add(primary_vendor)

    # Build rule_code → insight_type lookup once (avoids repeated list scans)
    rule_type_lookup: dict[str, str] = {
        r.code: _INSIGHT_TYPE_MAP.get(r.insight_type, "CONCENTRATION_RISK")
        for r in _ALL_RULES
    }

    # Build new ActionableInsight rows, respecting cooldown
    new_rows: list[ActionableInsight] = []
    for result in rule_results:
        primary_vendor = result.vendor_ids[0] if result.vendor_ids else None
        existing_primaries = active_primary_by_rule.get(result.rule_code, set())
        if primary_vendor is not None and primary_vendor in existing_primaries:
            continue  # cooldown hit

        db_insight_type = rule_type_lookup.get(result.rule_code, "CONCENTRATION_RISK")

        new_rows.append(ActionableInsight(
            tenant_id=tenant_id,
            rule_code=result.rule_code,
            insight_type=db_insight_type,
            severity=result.severity,
            vendor_ids=result.vendor_ids,
            subscription_ids=result.subscription_ids,
            message=result.message,
            suggested_action=result.suggested_action,
            metric_json=result.metric_json,
            confidence_score=result.confidence.quantize(Decimal("0.01")),
            generated_at=utcnow(),
        ))

    count = await repository.insert_actionable_insights(session, new_rows)
    return count


# ─── B2: Portfolio Embeddedness Summary ──────────────────────────────────────

async def get_portfolio_embeddedness_summary(
    session: AsyncSession,
    current_user: CurrentUser,
) -> "PortfolioEmbednessSummaryResponse":
    """Aggregate embeddedness dimension counts across the tenant portfolio."""
    from app.domains.portfolio_insights.schemas import PortfolioEmbednessSummaryResponse
    return await repository.get_portfolio_embeddedness_summary(session, current_user.tenant_id)


# ─── B3+B6: Procurement Risk Panel ───────────────────────────────────────────

async def get_risk_panel(
    session: AsyncSession,
    current_user: CurrentUser,
) -> "RiskPanelResponse":
    """Return Procurement Risk Panel stats and compound key narrative."""
    from app.domains.portfolio_insights.schemas import RiskPanelResponse
    return await repository.get_risk_panel_data(session, current_user.tenant_id)


# ─── Scoring config helpers ───────────────────────────────────────────────────

def _config_to_snapshot(cfg: TenantScoringConfig) -> dict:
    return {
        "preset_code": cfg.preset_code,
        "w_renewal": str(cfg.w_renewal),
        "w_concentration": str(cfg.w_concentration),
        "w_overlap": str(cfg.w_overlap),
        "w_pricing": str(cfg.w_pricing),
        "w_usage": str(cfg.w_usage),
        "w_governance": str(cfg.w_governance),
        "threshold_high": str(cfg.threshold_high),
        "threshold_moderate": str(cfg.threshold_moderate),
        "criticality_cutoff": str(cfg.criticality_cutoff),
        "switching_cutoff": str(cfg.switching_cutoff),
        "ew_cost": str(cfg.ew_cost),
        "ew_seat_count": str(cfg.ew_seat_count),
        "ew_criticality": str(cfg.ew_criticality),
        "insight_cooldown_days": cfg.insight_cooldown_days,
    }


async def _enqueue_recompute_all(tenant_id: UUID) -> None:
    """Fire-and-forget: enqueue full-tenant risk recompute after a scoring config change.

    Creates a short-lived arq pool (same pattern as ingestion/service.py::_enqueue_arq_job).
    Errors are logged but not re-raised — the nightly 02:00 UTC job covers the change anyway.
    """
    try:
        from app.core.config import settings
        from arq.connections import RedisSettings, create_pool
        pool = await create_pool(RedisSettings.from_dsn(settings.redis_url))
        try:
            await pool.enqueue_job(
                "recompute_all_tenant_task", str(tenant_id), _queue_name="default",
            )
        finally:
            await pool.aclose()
    except Exception as exc:
        import logging
        logging.getLogger(__name__).warning(
            "Could not enqueue recompute_all_tenant_task after scoring config update "
            "(tenant=%s): %s — nightly job will apply the change",
            tenant_id, exc,
        )


# ─── Tenant Scoring Configuration (PROCUREMENT_MANAGER) ──────────────────────

async def list_scoring_presets(session: AsyncSession) -> list[ScoringPresetRead]:
    """Return all active industry-vertical presets for the scoring config UI."""
    rows = await repository.get_scoring_presets(session)
    return [ScoringPresetRead.model_validate(r) for r in rows]


async def get_tenant_scoring_config(
    session: AsyncSession, current_user: CurrentUser,
) -> TenantScoringConfigRead:
    """Return the tenant's current scoring configuration.

    Raises EntityNotFound if the tenant has not yet been onboarded with a preset
    (should not happen after the tenant creation flow per §17 Q4).
    """
    cfg = await repository.get_tenant_scoring_config(session, current_user.tenant_id)
    if cfg is None:
        raise EntityNotFound("TenantScoringConfig", current_user.tenant_id)
    return TenantScoringConfigRead.model_validate(cfg)


async def update_tenant_scoring_config(
    session: AsyncSession,
    payload: TenantScoringConfigUpdate,
    current_user: CurrentUser,
) -> TenantScoringConfigRead:
    """Update the tenant's scoring weights/thresholds.

    1. If preset_code changes: load the preset and apply its values as the new baseline.
    2. Apply individual field overrides from the payload (only explicitly-set fields).
    3. Validate that both weight groups still sum to 1.000.
    4. Write a history row (previous → new snapshot) before mutating.
    5. Flush — DB CHECK constraints enforce the sums as a second safety net.
    6. Enqueue full-tenant risk recompute (fire-and-forget) so vendor_risk_scores
       reflects the new weights as quickly as possible.

    Only PROCUREMENT_MANAGER (or above) may call this endpoint (per §17 Q4).
    """
    _require_procurement_manager(current_user)

    cfg = await repository.get_tenant_scoring_config(session, current_user.tenant_id)
    if cfg is None:
        raise EntityNotFound("TenantScoringConfig", current_user.tenant_id)

    previous_snapshot = _config_to_snapshot(cfg)

    # Step 1 — if preset is changing, load it and apply its values as the new baseline.
    if payload.preset_code is not None and payload.preset_code != cfg.preset_code:
        preset = await repository.get_scoring_preset_by_code(session, payload.preset_code)
        if preset is None:
            raise EntityNotFound("ScoringPreset", payload.preset_code)
        cfg.preset_code = preset.preset_code
        cfg.w_renewal = preset.w_renewal
        cfg.w_concentration = preset.w_concentration
        cfg.w_overlap = preset.w_overlap
        cfg.w_pricing = preset.w_pricing
        cfg.w_usage = preset.w_usage
        cfg.w_governance = preset.w_governance
        cfg.threshold_high = preset.threshold_high
        cfg.threshold_moderate = preset.threshold_moderate
        cfg.criticality_cutoff = preset.criticality_cutoff
        cfg.switching_cutoff = preset.switching_cutoff
        cfg.ew_cost = preset.ew_cost
        cfg.ew_seat_count = preset.ew_seat_count
        cfg.ew_criticality = preset.ew_criticality
        cfg.insight_cooldown_days = preset.insight_cooldown_days

    # Step 2 — apply individual field overrides (only fields explicitly sent in the request).
    _weight_fields = (
        "w_renewal", "w_concentration", "w_overlap", "w_pricing", "w_usage", "w_governance",
        "threshold_high", "threshold_moderate", "criticality_cutoff", "switching_cutoff",
        "ew_cost", "ew_seat_count", "ew_criticality",
    )
    for field_name in _weight_fields:
        if field_name in payload.model_fields_set:
            new_val = getattr(payload, field_name)
            if new_val is not None:
                setattr(cfg, field_name, new_val)

    if "insight_cooldown_days" in payload.model_fields_set and payload.insight_cooldown_days is not None:
        cfg.insight_cooldown_days = payload.insight_cooldown_days

    # Step 3 — validate weight sums before touching the DB.
    risk_sum = (
        cfg.w_renewal + cfg.w_concentration + cfg.w_overlap
        + cfg.w_pricing + cfg.w_usage + cfg.w_governance
    )
    if abs(risk_sum - Decimal("1.000")) > Decimal("0.001"):
        raise BusinessRuleViolation(
            "INVALID_WEIGHTS",
            f"Risk factor weights must sum to 1.000 (got {risk_sum:.3f}). "
            "Adjust individual weights so w_renewal + w_concentration + w_overlap "
            "+ w_pricing + w_usage + w_governance = 1.000.",
        )

    embed_sum = cfg.ew_cost + cfg.ew_seat_count + cfg.ew_criticality
    if abs(embed_sum - Decimal("1.000")) > Decimal("0.001"):
        raise BusinessRuleViolation(
            "INVALID_WEIGHTS",
            f"Embeddedness rollup weights must sum to 1.000 (got {embed_sum:.3f}). "
            "Adjust ew_cost + ew_seat_count + ew_criticality = 1.000.",
        )

    cfg.updated_by = current_user.user_id

    new_snapshot = _config_to_snapshot(cfg)

    # Step 4 — write history row (before flush so both writes land in the same transaction).
    await repository.write_scoring_config_history(
        session,
        tenant_id=current_user.tenant_id,
        changed_by=current_user.user_id,
        previous=previous_snapshot,
        new=new_snapshot,
        reason=payload.change_reason,
    )

    # Step 5 — flush: DB CHECK constraints enforce weight sums as the final safety net.
    await session.flush()

    # Step 6 — enqueue full-tenant recompute (fire-and-forget, after flush).
    await _enqueue_recompute_all(current_user.tenant_id)

    return TenantScoringConfigRead.model_validate(cfg)


# ─── Component 6: Portfolio Overview ─────────────────────────────────────────

async def get_portfolio_overview(
    session: AsyncSession,
    current_user: CurrentUser,
) -> list[PortfolioOverviewItem]:
    """Return one row per vendor in the tenant's portfolio, ordered by spend descending."""
    return await repository.get_portfolio_overview_rows(session, current_user.tenant_id)
