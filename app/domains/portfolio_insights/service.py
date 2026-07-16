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
    ProductEmbeddednessRating,
    TenantCriticalityWeightOverride,
    TenantEmbeddednessSubscriptionOverride,
    TenantEmbeddednessWeightOverride,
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
    ProductEmbeddednessRatingCreate,
    ProductEmbeddednessRatingRead,
    ProductSwitchingScoreRead,
    RiskBandCount,
    RiskDistributionDetailResponse,
    RiskDistributionResponse,
    RiskFactorBreakdown,
    ScoringPresetRead,
    SubscriptionEmbeddednessCreate,
    SubscriptionEmbeddednessOverrideCreate,
    SubscriptionEmbeddednessOverrideRead,
    SubscriptionEmbeddednessRead,
    SubscriptionEmbeddednessUpdate,
    SubscriptionSwitchingScoreRead,
    TenantCriticalityWeightOverrideCreate,
    TenantCriticalityWeightOverrideRead,
    TenantCriticalityWeightOverrideUpdate,
    TenantEmbeddednessWeightOverrideCreate,
    TenantEmbeddednessWeightOverrideRead,
    TenantEmbeddednessWeightOverrideUpdate,
    TenantScoringConfigRead,
    TenantScoringConfigUpdate,
    VendorConcentrationItem,
    VendorEmbeddednessRollup,
    VendorSwitchingBreakdownResponse,
)
from app.domains.portfolio_insights.scoring.concentration import classify_concentration
from app.domains.portfolio_insights.scoring.embeddedness import (
    RATING_VALUE,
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

async def _resolve_portfolio_filter_vendor_ids(
    session: AsyncSession,
    tenant_id: UUID,
    office_location: str | None,
    business_unit_id: UUID | None,
    vendor_id: UUID | None,
    renewal_window_days: int | None,
) -> list[UUID] | None:
    """Resolve UI filter params to a vendor ID allowlist, or None for no restriction.

    Combines office_location (→ BU IDs) and business_unit_id into a BU scope,
    intersects with the renewal_window_days constraint, then narrows by vendor_id.
    Returns None when no filter is active at all.
    """
    if all(v is None for v in (office_location, business_unit_id, vendor_id, renewal_window_days)):
        return None

    # Fast path: single vendor, no BU/renewal scope needed
    if vendor_id is not None and office_location is None and business_unit_id is None and renewal_window_days is None:
        return [vendor_id]

    # Resolve office_location → BU IDs, then intersect with explicit business_unit_id
    bu_ids: list[UUID] | None = None
    if office_location is not None:
        bu_ids = await repository.get_bu_ids_for_office_location(session, tenant_id, office_location)
    if business_unit_id is not None:
        bu_ids = [business_unit_id] if bu_ids is None else [b for b in bu_ids if b == business_unit_id]

    filtered = await repository.get_filtered_vendor_ids(session, tenant_id, bu_ids, renewal_window_days)

    if filtered is None:
        # Only vendor_id was set (handled above) — shouldn't reach here, but guard
        return [vendor_id] if vendor_id is not None else None

    # Narrow the filtered set by vendor_id when both are present
    if vendor_id is not None:
        filtered = [v for v in filtered if v == vendor_id]

    return filtered


async def get_top_concentration(
    session: AsyncSession,
    current_user: CurrentUser,
    *,
    office_location: str | None = None,
    business_unit_id: UUID | None = None,
    vendor_id: UUID | None = None,
    renewal_window_days: int | None = None,
) -> ConcentrationResponse:
    """Compute Blue/Yellow/Grey spend split per vendor; filter to Strategic Lock-In vendors.

    Returns all STRATEGIC_LOCKIN vendors sorted by total_spend descending.
    The STRATEGIC_LOCKIN quadrant filter is the natural bound on result size —
    no artificial limit is applied.
    """
    tenant_id = current_user.tenant_id
    tenant = await get_tenant(session, tenant_id)
    reporting_currency = tenant.reporting_currency

    vendor_ids = await _resolve_portfolio_filter_vendor_ids(
        session, tenant_id, office_location, business_unit_id, vendor_id, renewal_window_days,
    )

    # Live concentration split from subscriptions + overlaps + usage
    subs = await repository.get_subs_with_overlap_and_utilisation(session, tenant_id, vendor_ids=vendor_ids)
    if not subs:
        return ConcentrationResponse(
            items=[],
            tenant_total_spend=Decimal("0"),
            currency_code=reporting_currency,
            as_of=datetime.now(timezone.utc),
        )

    weights_cfg = await resolve_tenant_weights(session, tenant_id)
    vendor_concentrations = classify_concentration(
        subs,
        overlap_threshold=weights_cfg.concentration_overlap_threshold,
        grey_util_threshold=weights_cfg.concentration_grey_util_threshold,
    )

    # Total spend from live data
    tenant_total = sum(v.total_spend for v in vendor_concentrations)
    if tenant_total == 0:
        tenant_total = Decimal("0")

    # Load vendor_risk_scores to get quadrant + risk_level per vendor
    scores = await repository.get_vendor_risk_scores(session, tenant_id, vendor_ids=vendor_ids)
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
        core_pct = (vc.core_spend / vc.total_spend * 100).quantize(Decimal("0.01")) if vc.total_spend > 0 else Decimal("0")
        overlap_pct = (vc.overlap_spend / vc.total_spend * 100).quantize(Decimal("0.01")) if vc.total_spend > 0 else Decimal("0")
        # grey_pct is computed as remainder so core + overlap + grey = exactly 100.00
        grey_pct = (Decimal("100") - core_pct - overlap_pct) if vc.total_spend > 0 else Decimal("0")

        items.append(VendorConcentrationItem(
            vendor_id=vc.vendor_id,
            vendor_name=score.vendor_name,
            total_spend=vc.total_spend,
            total_pct=total_pct.quantize(Decimal("0.01")),
            core_spend=vc.core_spend,
            core_pct=core_pct,
            overlap_spend=vc.overlap_spend,
            overlap_pct=overlap_pct,
            grey_spend=vc.grey_spend,
            grey_pct=grey_pct,
            quadrant=score.quadrant,
        ))

    # Sort by total_spend descending — all Strategic Lock-In vendors returned
    items.sort(key=lambda x: x.total_spend, reverse=True)

    return ConcentrationResponse(
        items=items,
        tenant_total_spend=tenant_total,
        currency_code=reporting_currency,
        as_of=datetime.now(timezone.utc),
    )


# ─── Component 2: Risk Distribution ──────────────────────────────────────────

async def get_risk_distribution(
    session: AsyncSession,
    current_user: CurrentUser,
    *,
    office_location: str | None = None,
    business_unit_id: UUID | None = None,
    vendor_id: UUID | None = None,
    renewal_window_days: int | None = None,
) -> RiskDistributionResponse:
    """Aggregate vendor_risk_scores rows by risk_level → band counts + shares."""
    vendor_ids = await _resolve_portfolio_filter_vendor_ids(
        session, current_user.tenant_id, office_location, business_unit_id, vendor_id, renewal_window_days,
    )
    scores = await repository.get_vendor_risk_scores(session, current_user.tenant_id, vendor_ids=vendor_ids)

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
    session: AsyncSession,
    current_user: CurrentUser,
    *,
    office_location: str | None = None,
    business_unit_id: UUID | None = None,
    vendor_id: UUID | None = None,
    renewal_window_days: int | None = None,
) -> DependencyMatrixResponse:
    """Return all vendor bubbles for this tenant's dependency matrix."""
    vendor_ids = await _resolve_portfolio_filter_vendor_ids(
        session, current_user.tenant_id, office_location, business_unit_id, vendor_id, renewal_window_days,
    )
    tenant = await get_tenant(session, current_user.tenant_id)
    scores = await repository.get_vendor_risk_scores(session, current_user.tenant_id, vendor_ids=vendor_ids)
    weights_cfg = await resolve_tenant_weights(session, current_user.tenant_id)

    bubbles = [
        DependencyMatrixBubble(
            vendor_id=s.vendor_id,
            vendor_name=s.vendor_name,
            x_switching_difficulty=s.switching_difficulty,
            x_switching_difficulty_max=s.switching_difficulty_max,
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


async def get_vendor_switching_breakdown(
    session: AsyncSession,
    tenant_id: UUID,
    vendor_id: UUID,
) -> VendorSwitchingBreakdownResponse:
    """Return 3-level switching difficulty breakdown for one vendor.

    Product scores are pre-computed by recompute_vendor_risk; this reads and
    assembles them. Raises EntityNotFound("VendorRiskScore", vendor_id) if the
    vendor has no computed risk score yet.
    """
    vendor_score = await repository.get_vendor_risk_score_by_vendor(session, tenant_id, vendor_id)
    if vendor_score is None:
        raise EntityNotFound("VendorRiskScore", vendor_id)

    product_rows = await repository.get_product_switching_scores(session, tenant_id, vendor_id)

    products: list[ProductSwitchingScoreRead] = []
    for prod in product_rows:
        sub_rows = await repository.get_subscription_switching_scores_for_product(
            session, tenant_id, prod.product_id
        )
        products.append(
            ProductSwitchingScoreRead(
                product_id=prod.product_id,
                vendor_id=prod.vendor_id,
                product_name=prod.product_name,
                switching_difficulty_avg=prod.switching_difficulty_avg,
                switching_difficulty_max=prod.switching_difficulty_max,
                subscription_count=prod.subscription_count,
                total_spend=prod.total_spend,
                dominant_pricing_model=prod.dominant_pricing_model,
                dominant_license_structure=prod.dominant_license_structure,
                computed_at=prod.computed_at,
                subscriptions=[
                    SubscriptionSwitchingScoreRead.model_validate(sub)
                    for sub in sub_rows
                ],
            )
        )

    return VendorSwitchingBreakdownResponse(
        vendor_id=vendor_score.vendor_id,
        vendor_name=vendor_score.vendor_name,
        switching_difficulty_avg=vendor_score.switching_difficulty,
        switching_difficulty_max=vendor_score.switching_difficulty_max,
        products=products,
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
    # Resolve weights first — sw_weights are needed by get_vendor_risk_recompute_data
    tenant = await get_tenant(session, tenant_id)
    weights_cfg = await resolve_tenant_weights(session, tenant_id)

    data = await repository.get_vendor_risk_recompute_data(
        session, tenant_id, vendor_id, sw_weights=weights_cfg.sw_weights,
    )
    if data is None:
        # No active subscriptions for this vendor+tenant — nothing to compute
        return

    # Capture previous quadrant before upserting — used for quadrant-change alert below
    previous_score = await repository.get_vendor_risk_score_by_vendor(
        session, tenant_id, vendor_id
    )
    previous_quadrant = previous_score.quadrant if previous_score else None

    # Embeddedness rollup — use the weighted formula (cost + seat + criticality),
    # not a plain SQL AVG.  get_subscription_rollup_inputs() returns only subscriptions
    # that have an active tenant_subscription_embeddedness row, which is correct:
    # unrated subscriptions must not silently drag the score toward zero.
    rollup_inputs = await repository.get_subscription_rollup_inputs(session, tenant_id, vendor_id)
    embeddedness_rollup_score, _ = rollup_to_vendor(
        rollup_inputs,
        RollupWeights(
            ew_cost=weights_cfg.embedded_rollup_weights.ew_cost,
            ew_seat_count=weights_cfg.embedded_rollup_weights.ew_seat_count,
            ew_criticality=weights_cfg.embedded_rollup_weights.ew_criticality,
        ),
        high_band=weights_cfg.embed_high_band,
        medium_band=weights_cfg.embed_medium_band,
    )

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

    rationale_json = {
        **result.rationale,
        "pricing": {
            **result.rationale.get("pricing", {}),
            "pricing_model": data.dominant_pricing_model,
            "license_structure": data.dominant_license_structure,
        },
    }

    score_row = VendorRiskScore(
        tenant_id=tenant_id,
        vendor_id=data.vendor_id,
        vendor_name=data.vendor_name,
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
        switching_difficulty_max=data.switching_difficulty_max_score,
        embeddedness_rollup=embeddedness_rollup_score,
        quadrant=quadrant,
        tenant_spend=data.vendor_total_spend,
        currency_code=tenant.reporting_currency,
        spend_share_pct=spend_share,
        rationale_json=rationale_json,
    )

    await repository.upsert_vendor_risk_score(session, score_row)

    # Phase 4 alert: notify when vendor enters STRATEGIC_LOCKIN quadrant
    if quadrant == "STRATEGIC_LOCKIN" and previous_quadrant != "STRATEGIC_LOCKIN":
        await _fire_strategic_lockin_alert(session, tenant_id, vendor_id, data.vendor_name)


async def _fire_strategic_lockin_alert(
    session: AsyncSession,
    tenant_id: UUID,
    vendor_id: UUID,
    vendor_name: str,
) -> None:
    """Fire an in-app notification when a vendor enters the STRATEGIC_LOCKIN quadrant.

    Uses create_notification_if_not_exists so repeated recomputes don't spam.
    The dedup_key includes the current month so the alert refreshes monthly.
    """
    from app.shared.enums import AlertChannel, AlertPriority, DigestSchedule, NotificationType
    from app.domains.notifications.service import create_notification_if_not_exists

    month_key = date.today().strftime("%Y-%m")
    await create_notification_if_not_exists(
        session,
        tenant_id=tenant_id,
        notification_type=NotificationType.ESCALATION,
        priority=AlertPriority.HIGH,
        entity_type="VENDOR",
        entity_id=vendor_id,
        title=f"Strategic lock-in detected: {vendor_name}",
        message=(
            f"{vendor_name} has entered the Strategic Lock-in quadrant — "
            f"high business criticality combined with high switching difficulty. "
            f"Review renewal strategy and consider early negotiation."
        ),
        assigned_to=None,
        channel=AlertChannel.IN_APP,
        digest_schedule=DigestSchedule.NONE,
        dedup_key=f"strategic-lockin-{vendor_id}-{tenant_id}-{month_key}",
    )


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


async def _load_rating_values(session: AsyncSession) -> dict[str, Decimal]:
    """Load numeric values from taxonomy_rating_levels for live embeddedness scoring.

    Returns {code: numeric_value} e.g. {"HIGH": Decimal("3"), "MEDIUM": Decimal("2"), "LOW": Decimal("1")}.
    Falls back to module-level RATING_VALUE dict if the table is empty (should not happen).
    """
    rows = await session.execute(
        text("SELECT code, numeric_value FROM taxonomy_rating_levels")
    )
    result = {r["code"]: Decimal(str(r["numeric_value"])) for r in rows.mappings()}
    return result if result else dict(RATING_VALUE)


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
    tenant_id: UUID,
    rating_values: dict[str, Decimal] | None = None,
    indicator_weights: dict[str, Decimal] | None = None,
    high_band: int = 9,
    medium_band: int = 6,
) -> tuple[dict[str, str], Decimal, str]:
    """Load product ratings from junction table and compute score.

    Resolution priority:
      1. product_embeddedness_ratings junction table (platform baseline)
      2. "LOW" safe default for any indicator with no rating

    rating_values + indicator_weights should be pre-loaded by the caller and passed in
    to avoid redundant DB round-trips when scoring multiple subscriptions.

    Returns (resolved_ratings, score_0_to_12, label).
    """
    ratings = await repository.load_product_embeddedness_ratings(session, product_id)

    weights = indicator_weights
    if weights is None:
        weights = await repository.load_indicator_weights_for_tenant(session, tenant_id)

    score, label = compute_product_embeddedness(ratings, weights, rating_values, high_band, medium_band)
    return ratings, score, label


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

    # Phase 1b: block scoring when the platform profile is incomplete
    missing = await repository.get_missing_indicator_ratings(session, product_id)
    if missing:
        raise BusinessRuleViolation(
            "INCOMPLETE_PRODUCT_EMBEDDEDNESS",
            f"Product {product_id} is missing platform ratings for indicators: "
            + ", ".join(missing)
            + ". A PLATFORM_ADMIN must rate all active indicators before tenant scoring.",
        )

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

    weights_cfg = await resolve_tenant_weights(session, current_user.tenant_id)
    rating_values = await _load_rating_values(session)
    indicator_weights = await repository.load_indicator_weights_for_tenant(
        session, current_user.tenant_id
    )

    # Resolve dimensions + compute score
    _resolved, score, label = await _resolve_and_score(
        session,
        product_id,
        current_user.tenant_id,
        rating_values=rating_values,
        indicator_weights=indicator_weights,
        high_band=weights_cfg.embed_high_band,
        medium_band=weights_cfg.embed_medium_band,
    )

    row = TenantSubscriptionEmbeddedness(
        tenant_id=current_user.tenant_id,
        subscription_id=payload.subscription_id,
        usage_context=payload.usage_context,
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

    # L2 validation on updated values
    if payload.usage_context is not None:
        await validate_usage_context_code(session, payload.usage_context)

    weights_cfg = await resolve_tenant_weights(session, current_user.tenant_id)
    rating_values = await _load_rating_values(session)
    indicator_weights = await repository.load_indicator_weights_for_tenant(
        session, current_user.tenant_id
    )

    # Re-resolve dimensions from updated usage context
    _resolved, score, label = await _resolve_and_score(
        session,
        product_id,
        current_user.tenant_id,
        rating_values=rating_values,
        indicator_weights=indicator_weights,
        high_band=weights_cfg.embed_high_band,
        medium_band=weights_cfg.embed_medium_band,
    )

    row.usage_context = new_usage_context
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

    rollup_score, rollup_label = rollup_to_vendor(
        rollup_inputs,
        rollup_weights,
        high_band=weights_cfg.embed_high_band,
        medium_band=weights_cfg.embed_medium_band,
    )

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
    "LICENSE_RISK": "LICENSE_RISK",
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


async def reopen_insight(
    session: AsyncSession, insight_id: UUID, current_user: CurrentUser,
) -> ActionableInsightRead:
    """Reopen a dismissed or acknowledged insight, returning it to the active list."""
    row = await repository.get_insight_by_id(session, current_user.tenant_id, insight_id)
    if row is None:
        raise EntityNotFound("ActionableInsight", insight_id)
    row.acknowledged_at = None
    row.acknowledged_by = None
    row.dismissed_at = None
    row.dismissed_by = None
    row.dismissed_reason = None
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

    # Run all rules (pure — no DB), passing tenant-resolved thresholds
    rule_results = run_all_rules(ctx, params=weights_cfg.insight_rule_params)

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
        "concentration_overlap_threshold": str(cfg.concentration_overlap_threshold),
        "concentration_grey_util_threshold": str(cfg.concentration_grey_util_threshold),
        "embed_high_band": str(cfg.embed_high_band),
        "embed_medium_band": str(cfg.embed_medium_band),
        "insight_rule_params": cfg.insight_rule_params,
        "sw_weight_embed": str(cfg.sw_weight_embed),
        "sw_weight_time": str(cfg.sw_weight_time),
        "sw_weight_cost": str(cfg.sw_weight_cost),
        "sw_weight_no_alternative": str(cfg.sw_weight_no_alternative),
        "sw_weight_regulatory": str(cfg.sw_weight_regulatory),
        "sw_time_normaliser_days": cfg.sw_time_normaliser_days,
    }


async def _enqueue_recompute_for_product(session: AsyncSession, product_id: UUID) -> None:
    """Fire-and-forget: recompute all tenant-vendor pairs that subscribe to this product.

    Called when product_embeddedness_ratings changes for a product — affects every
    tenant that has an active subscription to that product's vendor.
    """
    rows = await session.execute(
        text("""
            SELECT DISTINCT c.tenant_id, vp.vendor_id
            FROM vendor_products vp
            JOIN subscriptions s ON s.product_id = vp.product_id
            JOIN contracts c ON c.contract_id = s.contract_id
            WHERE vp.product_id = CAST(:pid AS uuid)
              AND vp.deleted_at IS NULL
              AND s.deleted_at IS NULL
              AND c.deleted_at IS NULL
        """).bindparams(pid=str(product_id))
    )
    pairs = [(str(r["tenant_id"]), str(r["vendor_id"])) for r in rows.mappings()]
    if not pairs:
        return
    try:
        from app.core.config import settings
        from arq.connections import RedisSettings, create_pool
        pool = await create_pool(RedisSettings.from_dsn(settings.redis_url))
        try:
            for tid, vid in pairs:
                await pool.enqueue_job(
                    "recompute_vendor_risk_task", tid, vid, _queue_name="default",
                )
        finally:
            await pool.aclose()
    except Exception as exc:
        import logging
        logging.getLogger(__name__).warning(
            "Could not enqueue recompute after product rating change (product=%s): %s",
            product_id, exc,
        )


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

async def initialise_tenant_scoring_config(
    session: AsyncSession,
    tenant_id: UUID,
    preset_code: str = "PHYSICAL_COMMODITY",
) -> TenantScoringConfig:
    """Create tenant_scoring_configs from a preset during tenant onboarding.

    Idempotent — if a row already exists for this tenant, returns it unchanged.
    Falls back to GENERIC preset if the requested preset_code is not found.
    Called from tenants/service.py::create_tenant_admin() so every new tenant
    receives a scoring config on creation without requiring a manual step.
    Default is PHYSICAL_COMMODITY — the primary market for this product.
    """
    existing = await repository.get_tenant_scoring_config(session, tenant_id)
    if existing is not None:
        return existing

    preset = await repository.get_scoring_preset_by_code(session, preset_code)
    if preset is None:
        preset = await repository.get_scoring_preset_by_code(session, "GENERIC")
    if preset is None:
        raise EntityNotFound("ScoringPreset", preset_code)

    cfg = TenantScoringConfig(
        tenant_id=tenant_id,
        preset_code=preset.preset_code,
        w_renewal=preset.w_renewal,
        w_concentration=preset.w_concentration,
        w_overlap=preset.w_overlap,
        w_pricing=preset.w_pricing,
        w_usage=preset.w_usage,
        w_governance=preset.w_governance,
        threshold_high=preset.threshold_high,
        threshold_moderate=preset.threshold_moderate,
        criticality_cutoff=preset.criticality_cutoff,
        switching_cutoff=preset.switching_cutoff,
        ew_cost=preset.ew_cost,
        ew_seat_count=preset.ew_seat_count,
        ew_criticality=preset.ew_criticality,
        insight_cooldown_days=preset.insight_cooldown_days,
        concentration_overlap_threshold=preset.concentration_overlap_threshold,
        concentration_grey_util_threshold=preset.concentration_grey_util_threshold,
        embed_high_band=preset.embed_high_band,
        embed_medium_band=preset.embed_medium_band,
        insight_rule_params=preset.insight_rule_params,
        sw_weight_embed=preset.sw_weight_embed,
        sw_weight_time=preset.sw_weight_time,
        sw_weight_cost=preset.sw_weight_cost,
        sw_weight_no_alternative=preset.sw_weight_no_alternative,
        sw_weight_regulatory=preset.sw_weight_regulatory,
        sw_time_normaliser_days=preset.sw_time_normaliser_days,
    )
    return await repository.create_tenant_scoring_config(session, cfg)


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
        cfg.concentration_overlap_threshold = preset.concentration_overlap_threshold
        cfg.concentration_grey_util_threshold = preset.concentration_grey_util_threshold
        cfg.embed_high_band = preset.embed_high_band
        cfg.embed_medium_band = preset.embed_medium_band
        cfg.insight_rule_params = preset.insight_rule_params
        cfg.sw_weight_embed = preset.sw_weight_embed
        cfg.sw_weight_time = preset.sw_weight_time
        cfg.sw_weight_cost = preset.sw_weight_cost
        cfg.sw_weight_no_alternative = preset.sw_weight_no_alternative
        cfg.sw_weight_regulatory = preset.sw_weight_regulatory
        cfg.sw_time_normaliser_days = preset.sw_time_normaliser_days

    # Step 2 — apply individual field overrides (only fields explicitly sent in the request).
    _weight_fields = (
        "w_renewal", "w_concentration", "w_overlap", "w_pricing", "w_usage", "w_governance",
        "threshold_high", "threshold_moderate", "criticality_cutoff", "switching_cutoff",
        "ew_cost", "ew_seat_count", "ew_criticality",
        "concentration_overlap_threshold", "concentration_grey_util_threshold",
        "embed_high_band", "embed_medium_band",
        "sw_weight_embed", "sw_weight_time", "sw_weight_cost",
        "sw_weight_no_alternative", "sw_weight_regulatory",
    )
    for field_name in _weight_fields:
        if field_name in payload.model_fields_set:
            new_val = getattr(payload, field_name)
            if new_val is not None:
                setattr(cfg, field_name, new_val)

    if "insight_cooldown_days" in payload.model_fields_set and payload.insight_cooldown_days is not None:
        cfg.insight_cooldown_days = payload.insight_cooldown_days

    if "insight_rule_params" in payload.model_fields_set and payload.insight_rule_params is not None:
        cfg.insight_rule_params = payload.insight_rule_params.model_dump()

    if "sw_time_normaliser_days" in payload.model_fields_set and payload.sw_time_normaliser_days is not None:
        cfg.sw_time_normaliser_days = payload.sw_time_normaliser_days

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

    if cfg.embed_high_band <= cfg.embed_medium_band:
        raise BusinessRuleViolation(
            "INVALID_BANDS",
            f"embed_high_band ({cfg.embed_high_band}) must be greater than "
            f"embed_medium_band ({cfg.embed_medium_band}).",
        )

    sw_sum = (
        cfg.sw_weight_embed + cfg.sw_weight_time + cfg.sw_weight_cost
        + cfg.sw_weight_no_alternative + cfg.sw_weight_regulatory
    )
    if abs(sw_sum - Decimal("1.000")) > Decimal("0.001"):
        raise BusinessRuleViolation(
            "INVALID_WEIGHTS",
            f"Switching difficulty weights must sum to 1.000 (got {sw_sum:.3f}). "
            "Adjust sw_weight_embed + sw_weight_time + sw_weight_cost "
            "+ sw_weight_no_alternative + sw_weight_regulatory = 1.000.",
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
    *,
    office_location: str | None = None,
    business_unit_id: UUID | None = None,
    vendor_id: UUID | None = None,
    renewal_window_days: int | None = None,
) -> list[PortfolioOverviewItem]:
    """Return one row per vendor in the tenant's portfolio, ordered by spend descending."""
    vendor_ids = await _resolve_portfolio_filter_vendor_ids(
        session, current_user.tenant_id, office_location, business_unit_id, vendor_id, renewal_window_days,
    )
    return await repository.get_portfolio_overview_rows(session, current_user.tenant_id, vendor_ids=vendor_ids)


# ─── Tenant Embeddedness Weight Overrides ─────────────────────────────────────

async def list_embeddedness_weight_overrides(
    session: AsyncSession,
    current_user: CurrentUser,
) -> list[TenantEmbeddednessWeightOverrideRead]:
    rows = await repository.list_embeddedness_weight_overrides(
        session, current_user.tenant_id
    )
    return [TenantEmbeddednessWeightOverrideRead.model_validate(r) for r in rows]


async def set_embeddedness_weight_override(
    session: AsyncSession,
    data: TenantEmbeddednessWeightOverrideCreate,
    current_user: CurrentUser,
) -> TenantEmbeddednessWeightOverrideRead:
    _require_procurement_manager(current_user)

    # Validate indicator_code exists in taxonomy
    from app.domains.taxonomy.service import validate_taxonomy_code
    from app.domains.taxonomy.models import TaxonomyEmbeddedness
    await validate_taxonomy_code(
        session, TaxonomyEmbeddedness, data.indicator_code, "indicator_code"
    )

    existing = await repository.get_embeddedness_weight_override_by_indicator_any(
        session, current_user.tenant_id, data.indicator_code
    )

    if existing is not None:
        # Update in place — one active override per tenant per indicator. Also
        # resurrects a previously-cleared (soft-deleted) row for this pair.
        updated = await repository.update_embeddedness_weight_override(
            session, existing,
            {
                "numeric_value": data.numeric_value,
                "updated_by": current_user.user_id,
                "deleted_at": None,
            },
        )
        return TenantEmbeddednessWeightOverrideRead.model_validate(updated)

    obj = TenantEmbeddednessWeightOverride(
        tenant_id=current_user.tenant_id,
        indicator_code=data.indicator_code,
        numeric_value=data.numeric_value,
        created_by=current_user.user_id,
        updated_by=current_user.user_id,
    )
    row = await repository.upsert_embeddedness_weight_override(session, obj)
    return TenantEmbeddednessWeightOverrideRead.model_validate(row)


async def update_embeddedness_weight_override(
    session: AsyncSession,
    override_id: UUID,
    data: TenantEmbeddednessWeightOverrideUpdate,
    current_user: CurrentUser,
) -> TenantEmbeddednessWeightOverrideRead:
    _require_procurement_manager(current_user)

    obj = await repository.get_embeddedness_weight_override_by_id(session, override_id)
    if obj is None or obj.tenant_id != current_user.tenant_id:
        raise EntityNotFound("TenantEmbeddednessWeightOverride", override_id)

    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return TenantEmbeddednessWeightOverrideRead.model_validate(obj)
    updates["updated_by"] = current_user.user_id
    updated = await repository.update_embeddedness_weight_override(session, obj, updates)
    return TenantEmbeddednessWeightOverrideRead.model_validate(updated)


async def delete_embeddedness_weight_override(
    session: AsyncSession,
    override_id: UUID,
    current_user: CurrentUser,
) -> None:
    _require_procurement_manager(current_user)

    obj = await repository.get_embeddedness_weight_override_by_id(session, override_id)
    if obj is None or obj.tenant_id != current_user.tenant_id:
        raise EntityNotFound("TenantEmbeddednessWeightOverride", override_id)

    await repository.delete_embeddedness_weight_override(session, obj)


# ─── Product Embeddedness Ratings (PLATFORM_ADMIN) ───────────────────────────

async def list_product_embeddedness_ratings(
    session: AsyncSession,
    product_id: UUID,
    current_user: CurrentUser,
) -> list[ProductEmbeddednessRatingRead]:
    rows = await repository.list_product_embeddedness_ratings(session, product_id)
    return [ProductEmbeddednessRatingRead.model_validate(r) for r in rows]


async def set_product_embeddedness_rating(
    session: AsyncSession,
    data: ProductEmbeddednessRatingCreate,
    current_user: CurrentUser,
) -> ProductEmbeddednessRatingRead:
    _require_platform_admin(current_user)

    from app.domains.taxonomy.service import validate_taxonomy_code
    from app.domains.taxonomy.models import TaxonomyEmbeddedness, TaxonomyRatingLevel
    await validate_taxonomy_code(session, TaxonomyEmbeddedness, data.indicator_code, "indicator_code")
    await validate_taxonomy_code(session, TaxonomyRatingLevel, data.rating_code, "rating_code")

    existing = await repository.get_product_embeddedness_rating_by_indicator_any(
        session, data.product_id, data.indicator_code
    )

    if existing is not None:
        existing.rating_code = data.rating_code
        existing.updated_by = current_user.user_id
        existing.deleted_at = None
        row = await repository.upsert_product_embeddedness_rating(session, existing)
        await _enqueue_recompute_for_product(session, data.product_id)
        return ProductEmbeddednessRatingRead.model_validate(row)

    obj = ProductEmbeddednessRating(
        product_id=data.product_id,
        indicator_code=data.indicator_code,
        rating_code=data.rating_code,
        created_by=current_user.user_id,
        updated_by=current_user.user_id,
    )
    row = await repository.upsert_product_embeddedness_rating(session, obj)
    await _enqueue_recompute_for_product(session, data.product_id)
    return ProductEmbeddednessRatingRead.model_validate(row)


async def delete_product_embeddedness_rating(
    session: AsyncSession,
    rating_id: UUID,
    current_user: CurrentUser,
) -> None:
    _require_platform_admin(current_user)

    obj = await repository.get_product_embeddedness_rating_by_id(session, rating_id)
    if obj is None:
        raise EntityNotFound("ProductEmbeddednessRating", rating_id)

    product_id = obj.product_id
    await repository.delete_product_embeddedness_rating(session, obj)
    await _enqueue_recompute_for_product(session, product_id)


# ─── Tenant Criticality Weight Overrides ──────────────────────────────────────

async def list_criticality_weight_overrides(
    session: AsyncSession,
    current_user: CurrentUser,
) -> list[TenantCriticalityWeightOverrideRead]:
    rows = await repository.list_criticality_weight_overrides(
        session, current_user.tenant_id
    )
    return [TenantCriticalityWeightOverrideRead.model_validate(r) for r in rows]


async def set_criticality_weight_override(
    session: AsyncSession,
    data: TenantCriticalityWeightOverrideCreate,
    current_user: CurrentUser,
) -> TenantCriticalityWeightOverrideRead:
    _require_procurement_manager(current_user)

    from app.domains.taxonomy.service import validate_taxonomy_code
    from app.domains.taxonomy.models import TaxonomyCriticality
    await validate_taxonomy_code(
        session, TaxonomyCriticality, data.criticality_code, "criticality_code"
    )

    existing = await repository.get_criticality_weight_override_by_criticality_any(
        session, current_user.tenant_id, data.criticality_code
    )

    if existing is not None:
        # Also resurrects a previously-cleared (soft-deleted) row for this pair.
        updated = await repository.update_criticality_weight_override(
            session, existing,
            {
                "numeric_value": data.numeric_value,
                "updated_by": current_user.user_id,
                "deleted_at": None,
            },
        )
        return TenantCriticalityWeightOverrideRead.model_validate(updated)

    obj = TenantCriticalityWeightOverride(
        tenant_id=current_user.tenant_id,
        criticality_code=data.criticality_code,
        numeric_value=data.numeric_value,
        created_by=current_user.user_id,
        updated_by=current_user.user_id,
    )
    row = await repository.upsert_criticality_weight_override(session, obj)
    return TenantCriticalityWeightOverrideRead.model_validate(row)


async def update_criticality_weight_override(
    session: AsyncSession,
    override_id: UUID,
    data: TenantCriticalityWeightOverrideUpdate,
    current_user: CurrentUser,
) -> TenantCriticalityWeightOverrideRead:
    _require_procurement_manager(current_user)

    obj = await repository.get_criticality_weight_override_by_id(session, override_id)
    if obj is None or obj.tenant_id != current_user.tenant_id:
        raise EntityNotFound("TenantCriticalityWeightOverride", override_id)

    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return TenantCriticalityWeightOverrideRead.model_validate(obj)
    updates["updated_by"] = current_user.user_id
    updated = await repository.update_criticality_weight_override(session, obj, updates)
    return TenantCriticalityWeightOverrideRead.model_validate(updated)


async def delete_criticality_weight_override(
    session: AsyncSession,
    override_id: UUID,
    current_user: CurrentUser,
) -> None:
    _require_procurement_manager(current_user)

    obj = await repository.get_criticality_weight_override_by_id(session, override_id)
    if obj is None or obj.tenant_id != current_user.tenant_id:
        raise EntityNotFound("TenantCriticalityWeightOverride", override_id)

    await repository.delete_criticality_weight_override(session, obj)


# ─── Subscription Embeddedness Overrides (PROCUREMENT_MANAGER) ───────────────

async def list_subscription_embeddedness_overrides(
    session: AsyncSession,
    subscription_id: UUID,
    current_user: CurrentUser,
) -> list[SubscriptionEmbeddednessOverrideRead]:
    _require_procurement_manager(current_user)
    rows = await repository.list_subscription_embeddedness_overrides(
        session, current_user.tenant_id, subscription_id
    )
    return [SubscriptionEmbeddednessOverrideRead.model_validate(r) for r in rows]


async def set_subscription_embeddedness_override(
    session: AsyncSession,
    subscription_id: UUID,
    data: SubscriptionEmbeddednessOverrideCreate,
    current_user: CurrentUser,
) -> SubscriptionEmbeddednessOverrideRead:
    _require_procurement_manager(current_user)

    from app.domains.taxonomy.service import validate_taxonomy_code
    from app.domains.taxonomy.models import TaxonomyEmbeddedness, TaxonomyRatingLevel
    await validate_taxonomy_code(session, TaxonomyEmbeddedness, data.indicator_code, "indicator_code")
    await validate_taxonomy_code(session, TaxonomyRatingLevel, data.rating_override, "rating_override")

    existing = await repository.get_subscription_embeddedness_override_by_indicator_any(
        session, current_user.tenant_id, subscription_id, data.indicator_code
    )

    if existing is not None:
        # Also resurrects a previously-cleared (soft-deleted) row for this triple.
        existing.rating_override = data.rating_override
        existing.updated_by = current_user.user_id
        existing.deleted_at = None
        row = await repository.upsert_subscription_embeddedness_override(session, existing)
        return SubscriptionEmbeddednessOverrideRead.model_validate(row)

    obj = TenantEmbeddednessSubscriptionOverride(
        tenant_id=current_user.tenant_id,
        subscription_id=subscription_id,
        indicator_code=data.indicator_code,
        rating_override=data.rating_override,
        created_by=current_user.user_id,
        updated_by=current_user.user_id,
    )
    row = await repository.upsert_subscription_embeddedness_override(session, obj)
    return SubscriptionEmbeddednessOverrideRead.model_validate(row)


async def delete_subscription_embeddedness_override(
    session: AsyncSession,
    override_id: UUID,
    current_user: CurrentUser,
) -> None:
    _require_procurement_manager(current_user)

    obj = await repository.get_subscription_embeddedness_override_by_id(session, override_id)
    if obj is None or obj.tenant_id != current_user.tenant_id:
        raise EntityNotFound("SubscriptionEmbeddednessOverride", override_id)

    await repository.delete_subscription_embeddedness_override(session, obj)
