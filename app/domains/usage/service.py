"""Service layer for Usage Engine.

Key business logic:
- R-USG-01: Utilisation calculation (auto-select method, compute pct)
- R-USG-02: Under-utilisation detection (threshold, waste cost, dormant)
- R-USG-03: Confidence level (staleness downgrade)
"""

import asyncio
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import EntityNotFound
from app.core.security import CurrentUser
from app.domains.contracts import repository as contract_repo
from app.domains.contracts.models import Subscription
from app.domains.tenants.service import get_configuration
from app.domains.usage import repository as repo
from app.domains.usage.models import UsageRecord, UsageMetric
from app.domains.usage.schemas import (
    DormantSubscriptionRead,
    KpiComparisonRead,
    UnderUtilisedRead,
    UsageDeclineAlertRead,
    UsageInsightCard,
    UsageMetricRead,
    UsageRecordCreate,
    UsageMetricCreate,
    UsageMetricUpdate,
    UtilisationSummaryRead,
)
from app.domains.portfolio_insights import service as pi_service
from app.domains.vendors import service as vendor_service
from app.domains.vendors.schemas import VendorIdentityRef
from app.core.cache import invalidate_dashboard
from app.shared.audit import model_to_dict, write_audit_log
from app.shared.fx import get_fx_rate_map
from app.shared.enums import (
    ConfidenceLevel,
    DataSource,
    UsageType,
    UtilisationMethod,
)

# ─── Pure helpers ───────────────────────────────────────────────────────────

STALENESS_THRESHOLD_DAYS = 180  # 6 months

# Insight callout card fires when utilisation drops below this threshold.
# Deliberately looser than under_utilised_threshold_pct (the formal classification
# threshold, default 50%) so the callout catches subscriptions heading toward
# under-utilisation before they cross the formal line — early warning for the
# procurement manager, vs the analyst's audit artifact.
INSIGHT_CALLOUT_THRESHOLD_PCT = Decimal("60")

# Gap 7: taxonomy codes that indicate a platform-assigned "high criticality" product
_TAXONOMY_HIGH = frozenset({"MISSION_CRITICAL", "COMPLIANCE_REQUIRED", "OPERATIONAL_SIGNAL"})
# Gap 7: taxonomy codes that indicate a platform-assigned "low criticality" product
_TAXONOMY_LOW = frozenset({"NICE_TO_HAVE", "RESEARCH_ONLY"})
# Gap 7: attestation values where users perceive the product as high-value
_USER_HIGH = frozenset({"MISSION_CRITICAL", "IMPORTANT"})
# Gap 7: attestation values where users perceive the product as low-value
_USER_LOW = frozenset({"NICE_TO_HAVE", "NOT_NEEDED"})


def _is_criticality_divergence(product_criticality: str | None, user_criticality: str | None) -> bool:
    """Return True when user-perceived and taxonomy criticality pull in opposite directions."""
    if not product_criticality or not user_criticality:
        return False
    tax = product_criticality.upper()
    usr = user_criticality.upper()
    return (tax in _TAXONOMY_HIGH and usr in _USER_LOW) or (usr in _USER_HIGH and tax in _TAXONOMY_LOW)


# CRITICAL products use a tighter decline threshold (60% of normal).
# E.g. if normal threshold is 25%, CRITICAL products alert at 15%.
CRITICAL_DECLINE_MULTIPLIER = Decimal("0.6")


async def _resolve_vendor_ref(
    session: AsyncSession,
    vendor_id: UUID,
    cache: dict[UUID, VendorIdentityRef | None],
) -> VendorIdentityRef | None:
    """Resolve full vendor identity ref via vendor_service, with in-request caching."""
    if vendor_id in cache:
        return cache[vendor_id]
    ref = await vendor_service.get_vendor_identity(session, vendor_id)
    cache[vendor_id] = ref
    return ref


async def _resolve_vendor_name(
    session: AsyncSession,
    vendor_id: UUID,
    cache: dict[UUID, str],
) -> str:
    """Resolve vendor_name via vendor_service, with in-request caching."""
    if vendor_id in cache:
        return cache[vendor_id]
    ref = await vendor_service.get_vendor_identity(session, vendor_id)
    name = ref.vendor_name if ref else "Unknown"
    cache[vendor_id] = name
    return name


def determine_utilisation_method(subscription: Subscription) -> UtilisationMethod:
    pricing_model = subscription.pricing_model
    license_structure = subscription.license_structure

    if pricing_model in ("PER_API_CALL", "USAGE_BASED", "TIERED"):
        return UtilisationMethod.API_VOLUME
    if (
        pricing_model in ("PER_SEAT", "MODULE_BASED")
        and license_structure in ("NAMED_USER", "CONCURRENT_USER")
        and subscription.licensed_seats
        and subscription.licensed_seats > 0
    ):
        return UtilisationMethod.SEAT_BASED
    if license_structure == "ENTERPRISE_WIDE":
        return UtilisationMethod.QUALITATIVE
    if license_structure == "MACHINE_READABLE_LICENSE":
        return UtilisationMethod.API_VOLUME
    return UtilisationMethod.QUALITATIVE


def _method_from_usage_type(usage_type: UsageType) -> UtilisationMethod:
    """Map usage_type to the best utilisation method."""
    mapping = {
        UsageType.LOGIN_COUNT: UtilisationMethod.LOGIN_FREQUENCY,
        UsageType.ACTIVE_USERS: UtilisationMethod.SEAT_BASED,
        UsageType.API_CALLS: UtilisationMethod.API_VOLUME,
    }
    return mapping.get(usage_type, UtilisationMethod.QUALITATIVE)


def compute_utilisation_pct(
    usage_value: Decimal,
    capacity: Decimal | None,
    subscription: Subscription,
) -> Decimal | None:
    effective_capacity = capacity
    if effective_capacity is None or effective_capacity <= 0:
        if (
            subscription.pricing_model in ("PER_SEAT", "MODULE_BASED")
            and subscription.license_structure in ("NAMED_USER", "CONCURRENT_USER")
            and subscription.licensed_seats
            and subscription.licensed_seats > 0
        ):
            effective_capacity = Decimal(subscription.licensed_seats)
    if effective_capacity is None or effective_capacity <= 0:
        return None
    pct = (usage_value / effective_capacity) * Decimal("100")
    return min(pct, Decimal("999.99")).quantize(Decimal("0.01"))


def adjust_confidence_for_staleness(
    confidence: ConfidenceLevel,
    latest_date: datetime | None,
) -> ConfidenceLevel:
    """R-USG-03: Confidence level adjustment.

    - No usage data at all -> NONE (signals "do not show utilisation metrics")
    - Stale data (>6 months since last usage record) -> auto-downgrade to LOW
    """
    if latest_date is None:
        return ConfidenceLevel.NONE
    now = datetime.now(timezone.utc)
    if (now - latest_date).days > STALENESS_THRESHOLD_DAYS:
        return ConfidenceLevel.LOW
    return confidence


# ─── Service functions ──────────────────────────────────────────────────────


async def create_usage_record(
    session: AsyncSession,
    data: UsageRecordCreate,
    current_user: CurrentUser,
) -> UsageRecord:
    """Create a usage record.

    - Validates subscription exists
    - Computes utilisation_pct (R-USG-01)
    - Adjusts confidence for staleness (R-USG-03)
    - Writes audit log
    """
    # Validate subscription exists
    subscription = await contract_repo.get_subscription_by_id(
        session, data.subscription_id
    )
    if not subscription:
        raise EntityNotFound("Subscription", data.subscription_id)

    # Compute utilisation_pct
    utilisation_pct = compute_utilisation_pct(
        data.usage_value, data.licensed_capacity, subscription
    )

    # R-USG-03: Store the user-submitted confidence level as-is during creation.
    # Staleness adjustment is applied on the READ path (get_utilisation_summary)
    # where it correctly uses period_end to determine data freshness.
    # Applying staleness during writes would incorrectly override user input
    # (e.g. the first record would always get NONE since no prior record exists).

    record = UsageRecord(
        tenant_id=current_user.tenant_id,
        subscription_id=data.subscription_id,
        period_start=data.period_start,
        period_end=data.period_end,
        usage_type=data.usage_type,
        usage_value=data.usage_value,
        licensed_capacity=data.licensed_capacity,
        utilisation_pct=utilisation_pct,
        data_source=data.data_source,
        confidence_level=data.confidence_level,
        confidence_reason=data.confidence_reason,
        notes=data.notes,
    )
    record = await repo.create_usage_record(session, record)

    await invalidate_dashboard(current_user.tenant_id)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="usage_record.create",
        entity_type="USAGE_RECORD",
        entity_id=record.usage_record_id,
        new_values=model_to_dict(record),
    )
    return record


async def list_usage_records(
    session: AsyncSession,
    subscription_id: UUID,
    *,
    limit: int = 50,
    offset: int = 0,
    sort_by: str | None = None,
    sort_dir: str = "asc",
) -> tuple[list[UsageRecord], int]:
    """List usage records for a subscription. Validates subscription exists."""
    subscription = await contract_repo.get_subscription_by_id(
        session, subscription_id
    )
    if not subscription:
        raise EntityNotFound("Subscription", subscription_id)
    return await repo.list_usage_records_for_subscription(
        session,
        subscription_id,
        limit=limit,
        offset=offset,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )


async def get_utilisation_summary(
    session: AsyncSession,
    current_user: CurrentUser,
    *,
    bu_ids: list[UUID] | None = None,
    contract_id: UUID | None = None,
) -> list[UtilisationSummaryRead]:
    """R-USG-01 + R-USG-03: Utilisation summary across all active subscriptions.

    For each subscription, determine the utilisation method, compute the pct
    from the latest usage record, and adjust confidence for staleness.
    """
    rows = await repo.get_all_subscriptions_with_latest_usage(
        session, bu_ids=bu_ids, contract_id=contract_id
    )

    # FX-normalise annual_cost to reporting_currency (Bug 6 fix)
    from app.domains.tenants.service import get_tenant
    tenant = await get_tenant(session, current_user.tenant_id)
    fx_map = await get_fx_rate_map(session, tenant.reporting_currency, current_user.tenant_id)

    def _fx_convert(amount: Decimal | None, currency_code: str) -> Decimal | None:
        if amount is None:
            return None
        rate = fx_map.get(currency_code, Decimal("1"))
        return (amount * rate).quantize(Decimal("0.01"))

    # Gap 7: batch-fetch dominant user-perceived criticality for all subscriptions
    all_sub_ids = [sub.subscription_id for sub, _ in rows]
    user_criticality_map = await repo.get_dominant_criticality_per_subscription(session, all_sub_ids)

    util_sub_names = await contract_repo.get_subscription_names_batch(session, all_sub_ids)
    all_product_ids = list({sub.product_id for sub, _ in rows})
    util_delivery_map = await repo.get_delivery_methods_by_product_ids(session, all_product_ids)

    vendor_name_cache: dict[UUID, str] = {}
    summaries: list[UtilisationSummaryRead] = []
    for sub, usage in rows:
        # Determine utilisation method
        method = determine_utilisation_method(sub)
        # Refine method from usage_type if not SEAT_BASED
        if method == UtilisationMethod.QUALITATIVE and usage is not None:
            method = _method_from_usage_type(usage.usage_type)

        # Get utilisation_pct from latest record
        utilisation_pct = usage.utilisation_pct if usage else None

        # Get latest usage date and confidence.
        # Use period_end (when usage actually occurred) for staleness,
        # consistent with the repository which determines "latest" by period_end.
        latest_period_end = usage.period_end if usage else None
        latest_date: datetime | None = None
        if latest_period_end is not None:
            latest_date = datetime.combine(
                latest_period_end, datetime.min.time()
            ).replace(tzinfo=timezone.utc)
        confidence = usage.confidence_level if usage else ConfidenceLevel.NONE
        confidence = adjust_confidence_for_staleness(confidence, latest_date)

        # Staleness check
        is_stale = False
        if latest_date is None:
            is_stale = True
        elif (datetime.now(timezone.utc) - latest_date).days > STALENESS_THRESHOLD_DAYS:
            is_stale = True

        _unames = util_sub_names.get(sub.subscription_id, {})
        product_name = _unames.get("product_name") or "Unknown"
        vendor_name = await _resolve_vendor_name(session, sub.vendor_id, vendor_name_cache)
        bu_name = _unames.get("business_unit_name") or "Unknown"

        delivery_method = util_delivery_map.get(sub.product_id)
        criticality = await vendor_service.get_product_criticality(session, sub.product_id)
        embed = await pi_service.get_subscription_embeddedness(
            session, sub.subscription_id, current_user
        )
        embeddedness_label = embed.embeddedness_label if embed else None

        # Phase 5: Derive data_source_label for frontend display
        data_source_label: str | None = None
        if usage is not None:
            usage_data_source = usage.data_source
            if usage_data_source == DataSource.SELF_REPORTED:
                data_source_label = "Attestation Survey"
            elif usage_data_source == DataSource.SYSTEM_TRACKED:
                data_source_label = "System Tracked"
            elif usage_data_source in (DataSource.USER_PROVIDED, DataSource.CLIENT_PROVIDED):
                data_source_label = "Manual Entry"
            elif usage_data_source in (DataSource.VENDOR_REPORT, DataSource.ESTIMATED, DataSource.INFERRED):
                data_source_label = usage_data_source.value.replace("_", " ").title()

        # Gap 7: surface user-perceived criticality and flag divergence from taxonomy
        user_criticality = user_criticality_map.get(sub.subscription_id)
        criticality_divergence = _is_criticality_divergence(criticality, user_criticality)

        normalised_cost = _fx_convert(sub.annual_cost, sub.currency_code)
        summaries.append(
            UtilisationSummaryRead(
                subscription_id=sub.subscription_id,
                product_name=product_name,
                vendor_id=sub.vendor_id,
                vendor_name=vendor_name,
                business_unit_name=bu_name,
                annual_cost=normalised_cost,
                utilisation_method=method,
                utilisation_pct=utilisation_pct,
                confidence_level=confidence,
                confidence_reason=usage.confidence_reason if usage else None,
                licensed_seats=sub.licensed_seats,
                actual_users=sub.actual_users,
                latest_usage_date=latest_date,
                is_stale=is_stale,
                pricing_model=sub.pricing_model,
                license_structure=sub.license_structure,
                delivery_method=delivery_method,
                product_criticality=criticality,
                embeddedness_label=embeddedness_label,
                data_source_label=data_source_label,
                user_criticality=user_criticality,
                criticality_divergence=criticality_divergence,
            )
        )

    return summaries


async def get_under_utilised(
    session: AsyncSession,
    current_user: CurrentUser,
    *,
    bu_ids: list[UUID] | None = None,
    contract_id: UUID | None = None,
) -> list[UnderUtilisedRead]:
    """R-USG-02: Under-utilisation detection with waste cost calculation.

    Flag subscriptions below under_utilised_threshold_pct.
    Compute waste_cost = annual_cost * (1 - utilisation_pct / 100).
    """
    config = await get_configuration(session, current_user.tenant_id)
    threshold_pct = config.under_utilised_threshold_pct

    rows = await repo.get_under_utilised_subscriptions(
        session, threshold_pct, bu_ids=bu_ids, contract_id=contract_id
    )

    # FX-normalise costs to reporting_currency (Bug 6 fix)
    from app.domains.tenants.service import get_tenant
    tenant = await get_tenant(session, current_user.tenant_id)
    fx_map = await get_fx_rate_map(session, tenant.reporting_currency, current_user.tenant_id)

    def _fx_convert(amount: Decimal, currency_code: str) -> Decimal:
        rate = fx_map.get(currency_code, Decimal("1"))
        return (amount * rate).quantize(Decimal("0.01"))

    under_sub_ids = [sub.subscription_id for sub, _ in rows]
    under_sub_names = await contract_repo.get_subscription_names_batch(session, under_sub_ids)
    under_product_ids = list({sub.product_id for sub, _ in rows})
    under_delivery_map = await repo.get_delivery_methods_by_product_ids(session, under_product_ids)

    from app.domains.portfolio_insights import repository as pi_repo  # cross-domain service call

    vendor_ref_cache: dict[UUID, VendorIdentityRef | None] = {}
    results: list[UnderUtilisedRead] = []
    for sub, usage in rows:
        # GAP 2: waste_cost is undefined without a known fee — exclude rather
        # than silently treat an unknown fee as zero cost / zero waste.
        if sub.annual_cost is None:
            continue
        utilisation_pct = usage.utilisation_pct or Decimal("0")
        normalised_cost = _fx_convert(sub.annual_cost, sub.currency_code)
        if sub.pricing_model == "USAGE_BASED":
            waste_cost = Decimal("0")
        else:
            ls, au = sub.licensed_seats, sub.actual_users
            if ls and ls > 0 and au is not None:
                # Spec formula: (Licensed Seats − Actual Users) × (Annual Cost ÷ Licensed Seats)
                # Uses current contract position, not a potentially stale usage record pct.
                waste_cost = (Decimal(ls) - Decimal(au)) * (normalised_cost / Decimal(ls))
            else:
                waste_cost = normalised_cost * (Decimal("1") - utilisation_pct / Decimal("100"))
        waste_cost = max(Decimal("0"), waste_cost).quantize(Decimal("0.01"))

        _un = under_sub_names.get(sub.subscription_id, {})
        product_name = _un.get("product_name") or "Unknown"
        vendor_ref = await _resolve_vendor_ref(session, sub.vendor_id, vendor_ref_cache)
        vendor_name = vendor_ref.vendor_name if vendor_ref else "Unknown"
        vendor_logo_url = vendor_ref.logo_url if vendor_ref else None
        bu_name = _un.get("business_unit_name") or "Unknown"

        delivery_method = under_delivery_map.get(sub.product_id)
        criticality = await vendor_service.get_product_criticality(session, sub.product_id)
        embed = await pi_service.get_subscription_embeddedness(
            session, sub.subscription_id, current_user
        )
        embeddedness_label = embed.embeddedness_label if embed else None

        vendor_risk = await pi_repo.get_vendor_risk_score_by_vendor(
            session, current_user.tenant_id, sub.vendor_id
        )
        vendor_switching_difficulty = vendor_risk.switching_difficulty if vendor_risk else None
        if vendor_switching_difficulty is None:
            cancellation_friction_level = None
        elif vendor_switching_difficulty >= 70:
            cancellation_friction_level = "HIGH"
        elif vendor_switching_difficulty >= 40:
            cancellation_friction_level = "MEDIUM"
        else:
            cancellation_friction_level = "LOW"

        results.append(
            UnderUtilisedRead(
                subscription_id=sub.subscription_id,
                product_name=product_name,
                vendor_id=sub.vendor_id,
                vendor_name=vendor_name,
                vendor_logo_url=vendor_logo_url,
                business_unit_name=bu_name,
                annual_cost=normalised_cost,
                utilisation_pct=utilisation_pct,
                waste_cost=waste_cost,
                confidence_level=usage.confidence_level,
                confidence_reason=usage.confidence_reason,
                licensed_seats=sub.licensed_seats,
                actual_users=sub.actual_users,
                delivery_method=delivery_method,
                product_criticality=criticality,
                embeddedness_label=embeddedness_label,
                contract_reference=sub.contract.contract_reference if sub.contract else None,
                pricing_model=sub.pricing_model,
                license_structure=sub.license_structure,
                vendor_switching_difficulty=vendor_switching_difficulty,
                cancellation_friction_level=cancellation_friction_level,
            )
        )

    return results


async def get_dormant_subscriptions(
    session: AsyncSession,
    current_user: CurrentUser,
    *,
    bu_ids: list[UUID] | None = None,
    contract_id: UUID | None = None,
) -> list[DormantSubscriptionRead]:
    """R-USG-02: Dormant detection.

    Flag subscriptions with no usage for dormant_threshold_months.
    For dormant: waste_cost = annual_cost (100% waste).
    """
    config = await get_configuration(session, current_user.tenant_id)
    dormant_months = config.dormant_threshold_months

    dormant_subs = await repo.get_dormant_subscriptions(
        session, dormant_months, bu_ids=bu_ids, contract_id=contract_id
    )

    # FX-normalise costs to reporting_currency (Bug 7 fix)
    from app.domains.tenants.service import get_tenant
    tenant = await get_tenant(session, current_user.tenant_id)
    fx_map = await get_fx_rate_map(session, tenant.reporting_currency, current_user.tenant_id)

    def _fx_convert(amount: Decimal, currency_code: str) -> Decimal:
        rate = fx_map.get(currency_code, Decimal("1"))
        return (amount * rate).quantize(Decimal("0.01"))

    dorm_sub_names = await contract_repo.get_subscription_names_batch(
        session, [s.subscription_id for s in dormant_subs]
    )
    dorm_product_ids = list({s.product_id for s in dormant_subs})
    dorm_delivery_map = await repo.get_delivery_methods_by_product_ids(session, dorm_product_ids)

    vendor_name_cache: dict[UUID, str] = {}
    results: list[DormantSubscriptionRead] = []
    for sub in dormant_subs:
        # GAP 2: waste_cost is undefined without a known fee — exclude rather
        # than silently treat an unknown fee as zero cost / zero waste.
        if sub.annual_cost is None:
            continue

        # Get the last usage record (if any) to report last_usage_date.
        # Uses period_end (when usage actually occurred), not created_at (when entered).
        latest = await repo.get_latest_usage_record(session, sub.subscription_id)
        last_usage_date = latest.period_end if latest else None

        # Calculate months dormant from the last usage period, not entry date
        if last_usage_date is not None:
            delta = date.today() - last_usage_date
            months_dormant = max(delta.days // 30, dormant_months)
        else:
            # No usage record ever — dormant since subscription start
            delta = date.today() - sub.start_date
            months_dormant = max(delta.days // 30, dormant_months)

        _dn = dorm_sub_names.get(sub.subscription_id, {})
        product_name = _dn.get("product_name") or "Unknown"
        vendor_name = await _resolve_vendor_name(session, sub.vendor_id, vendor_name_cache)
        bu_name = _dn.get("business_unit_name") or "Unknown"

        delivery_method = dorm_delivery_map.get(sub.product_id)
        criticality = await vendor_service.get_product_criticality(session, sub.product_id)
        embed = await pi_service.get_subscription_embeddedness(
            session, sub.subscription_id, current_user
        )
        embeddedness_label = embed.embeddedness_label if embed else None

        normalised_cost = _fx_convert(sub.annual_cost, sub.currency_code)
        waste_cost = Decimal("0") if sub.pricing_model == "USAGE_BASED" else normalised_cost
        results.append(
            DormantSubscriptionRead(
                subscription_id=sub.subscription_id,
                product_name=product_name,
                vendor_id=sub.vendor_id,
                vendor_name=vendor_name,
                business_unit_name=bu_name,
                annual_cost=normalised_cost,
                waste_cost=waste_cost,
                months_dormant=months_dormant,
                last_usage_date=last_usage_date,
                licensed_seats=sub.licensed_seats,
                pricing_model=sub.pricing_model,
                license_structure=sub.license_structure,
                delivery_method=delivery_method,
                product_criticality=criticality,
                embeddedness_label=embeddedness_label,
            )
        )

    return results


async def get_usage_decline_alerts(
    session: AsyncSession,
    current_user: CurrentUser,
    *,
    bu_ids: list[UUID] | None = None,
    contract_id: UUID | None = None,
) -> list[UsageDeclineAlertRead]:
    """R-USG-02: Month-over-month usage decline detection.

    Compares the two most recent usage records per subscription.
    Alerts when: current_usage / prior_usage < (1 - usage_decline_alert_pct / 100).
    Reads threshold from TenantConfiguration.usage_decline_alert_pct (default 25%).
    """
    config = await get_configuration(session, current_user.tenant_id)
    base_threshold_pct = config.usage_decline_alert_pct

    sub_ids = await repo.get_subscriptions_with_multiple_usage_records(
        session, bu_ids=bu_ids, contract_id=contract_id
    )

    vendor_name_cache: dict[UUID, str] = {}
    results: list[UsageDeclineAlertRead] = []
    for sub_id in sub_ids:
        records = await repo.get_two_most_recent_usage_records(session, sub_id)
        if len(records) < 2:
            continue

        current_record = records[0]  # most recent
        prior_record = records[1]    # second most recent

        if prior_record.usage_value <= 0:
            continue

        # Fetch subscription for product context
        subscription = await contract_repo.get_subscription_by_id(session, sub_id)
        if not subscription:
            continue

        if subscription.pricing_model == "USAGE_BASED":
            continue

        # Tier 1a: tighter threshold for CRITICAL products
        criticality = await vendor_service.get_product_criticality(
            session, subscription.product_id
        )
        if criticality == "CRITICAL":
            threshold_pct = int(
                (Decimal(base_threshold_pct) * CRITICAL_DECLINE_MULTIPLIER)
                .quantize(Decimal("1"))
            )
        else:
            threshold_pct = base_threshold_pct

        decline_ratio = current_record.usage_value / prior_record.usage_value
        decline_threshold = Decimal("1") - Decimal(threshold_pct) / Decimal("100")

        if decline_ratio < decline_threshold:
            decline_pct = ((Decimal("1") - decline_ratio) * Decimal("100")).quantize(
                Decimal("0.01")
            )

            decline_names = await contract_repo.get_subscription_cross_domain_names(
                session, sub_id
            )
            product_name = decline_names.get("product_name") or "Unknown"
            vendor_name = await _resolve_vendor_name(
                session, subscription.vendor_id, vendor_name_cache
            )
            bu_name = decline_names.get("business_unit_name") or "Unknown"

            decline_delivery = await repo.get_delivery_methods_by_product_ids(
                session, [subscription.product_id]
            )
            delivery_method = decline_delivery.get(subscription.product_id)
            embed = await pi_service.get_subscription_embeddedness(
                session, sub_id, current_user
            )
            embeddedness_label = embed.embeddedness_label if embed else None

            results.append(
                UsageDeclineAlertRead(
                    subscription_id=sub_id,
                    product_name=product_name,
                    vendor_name=vendor_name,
                    business_unit_name=bu_name,
                    current_period_end=current_record.period_end,
                    current_usage_value=current_record.usage_value,
                    prior_period_end=prior_record.period_end,
                    prior_usage_value=prior_record.usage_value,
                    decline_pct=decline_pct,
                    threshold_pct=threshold_pct,
                    pricing_model=subscription.pricing_model,
                    license_structure=subscription.license_structure,
                    delivery_method=delivery_method,
                    product_criticality=criticality,
                    embeddedness_label=embeddedness_label,
                )
            )

    return results


# ─── KPI Comparison ────────────────────────────────────────────────────────


def _fmt_currency(amount: Decimal, currency: str) -> str:
    """Format a monetary amount as a short human-readable string for insight card body text."""
    symbol_map = {"USD": "$", "SGD": "$", "AUD": "$", "CAD": "$", "EUR": "€", "GBP": "£"}
    symbol = symbol_map.get(currency, f"{currency} ")
    if amount >= 1_000_000:
        return f"{symbol}{amount / 1_000_000:.1f}M"
    if amount >= 1_000:
        return f"{symbol}{int(amount / 1_000)}K"
    return f"{symbol}{int(amount)}"


async def _compute_raw_kpis(
    session: AsyncSession,
    current_user: CurrentUser,
    config,
    tenant,
    fx_map: dict,
    *,
    bu_ids: list[UUID] | None,
    contract_id: UUID | None,
    as_of_date: date | None = None,
) -> dict:
    """Lightweight KPI aggregation without cross-domain enrichment.

    Used for both the current snapshot and the prior-quarter snapshot in
    get_kpi_comparison().  Skips vendor/portfolio calls to keep latency low.
    """

    def _fx(amount: Decimal, currency_code: str) -> Decimal:
        rate = fx_map.get(currency_code, Decimal("1"))
        return amount * rate

    util_rows = await repo.get_all_subscriptions_with_latest_usage(
        session, bu_ids=bu_ids, contract_id=contract_id, as_of_date=as_of_date
    )
    under_rows = await repo.get_under_utilised_subscriptions(
        session,
        config.under_utilised_threshold_pct,
        bu_ids=bu_ids,
        contract_id=contract_id,
        as_of_date=as_of_date,
    )
    dormant_subs = await repo.get_dormant_subscriptions(
        session,
        config.dormant_threshold_months,
        bu_ids=bu_ids,
        contract_id=contract_id,
        as_of_date=as_of_date,
    )

    # CRITICAL-4: exclude NONE-confidence records and non-seat-based methods.
    # The avg utilisation KPI is defined as Actual Users ÷ Licensed Seats — a ratio
    # that only exists for seat-licensed subscriptions.  API-volume and qualitative
    # utilisation_pct values use different denominators (API call capacity, survey
    # estimates) and must not be mixed into the same average.  Enterprise/unlimited
    # subscriptions without a seat count are excluded by the SEAT_BASED filter.
    valid_pcts = [
        usage.utilisation_pct
        for sub, usage in util_rows
        if usage
        and usage.utilisation_pct is not None
        and usage.confidence_level != ConfidenceLevel.NONE
        and determine_utilisation_method(sub) == UtilisationMethod.SEAT_BASED
    ]
    avg_util: Decimal | None = None
    if valid_pcts:
        avg_util = (sum(valid_pcts) / Decimal(len(valid_pcts))).quantize(Decimal("0.01"))

    # MODERATE-7: use spec formula (Licensed Seats − Actual Users) × (Annual Cost ÷ Licensed Seats)
    # when seat data is available — this reflects the live contract position rather
    # than a potentially stale utilisation_pct stored in the usage record.
    # Dormant subscriptions are excluded from under_waste: a subscription with no
    # recent usage AND utilisation_pct < threshold appears in both lists.  Counting
    # it in both components doubles its annual_cost in the total waste figure.
    # Dormant waste = 100% of annual_cost; that already captures the full amount.
    dormant_ids = {sub.subscription_id for sub in dormant_subs}
    under_waste = Decimal("0")
    for sub, usage in under_rows:
        if sub.pricing_model == "USAGE_BASED":
            continue
        if sub.subscription_id in dormant_ids:
            continue
        # GAP 2: waste is undefined without a known fee — exclude rather than
        # silently treat an unknown fee as zero cost / zero waste.
        if sub.annual_cost is None:
            continue
        normalised = _fx(sub.annual_cost, sub.currency_code)
        ls, au = sub.licensed_seats, sub.actual_users
        if ls and ls > 0 and au is not None:
            sub_waste = (Decimal(ls) - Decimal(au)) * (normalised / Decimal(ls))
        else:
            sub_waste = normalised * (Decimal("1") - (usage.utilisation_pct or Decimal("0")) / Decimal("100"))
        under_waste += max(Decimal("0"), sub_waste)
    dormant_waste = sum(
        _fx(sub.annual_cost, sub.currency_code)
        for sub in dormant_subs
        if sub.pricing_model != "USAGE_BASED" and sub.annual_cost is not None
    )
    total_waste = (under_waste + dormant_waste).quantize(Decimal("0.01"))

    data_dates = [usage.period_end for _, usage in util_rows if usage]
    data_as_of = max(data_dates) if data_dates else None

    return {
        "avg_util_pct": avg_util,
        "under_count": len(under_rows),
        "dormant_count": len(dormant_subs),
        "estimated_waste": total_waste,
        "active_sub_count": len(util_rows),
        "data_as_of": data_as_of,
    }


async def get_kpi_comparison(
    session: AsyncSession,
    current_user: CurrentUser,
    *,
    bu_ids: list[UUID] | None = None,
    contract_id: UUID | None = None,
) -> KpiComparisonRead:
    """Return current KPIs alongside a 90-day-ago snapshot for QoQ trend lines."""
    from app.domains.tenants.service import get_tenant

    config = await get_configuration(session, current_user.tenant_id)
    tenant = await get_tenant(session, current_user.tenant_id)
    fx_map = await get_fx_rate_map(session, tenant.reporting_currency, current_user.tenant_id)

    today = date.today()
    prior_date = today - timedelta(days=90)

    current, prior = await asyncio.gather(
        _compute_raw_kpis(
            session, current_user, config, tenant, fx_map,
            bu_ids=bu_ids, contract_id=contract_id, as_of_date=None,
        ),
        _compute_raw_kpis(
            session, current_user, config, tenant, fx_map,
            bu_ids=bu_ids, contract_id=contract_id, as_of_date=prior_date,
        ),
    )

    avg_delta: Decimal | None = None
    if current["avg_util_pct"] is not None and prior["avg_util_pct"] is not None:
        avg_delta = (current["avg_util_pct"] - prior["avg_util_pct"]).quantize(Decimal("0.01"))

    return KpiComparisonRead(
        current_avg_util_pct=current["avg_util_pct"],
        current_under_utilised_count=current["under_count"],
        current_dormant_count=current["dormant_count"],
        current_estimated_waste=current["estimated_waste"],
        prior_avg_util_pct=prior["avg_util_pct"],
        prior_under_utilised_count=prior["under_count"],
        prior_dormant_count=prior["dormant_count"],
        prior_estimated_waste=prior["estimated_waste"],
        avg_util_delta_pct=avg_delta,
        under_utilised_delta=current["under_count"] - prior["under_count"],
        dormant_delta=current["dormant_count"] - prior["dormant_count"],
        waste_delta=(current["estimated_waste"] - prior["estimated_waste"]).quantize(Decimal("0.01")),
        reporting_currency=tenant.reporting_currency,
        data_as_of_date=current["data_as_of"],
        active_subscription_count=current["active_sub_count"],
    )


# ─── Smart Insight Cards ────────────────────────────────────────────────────


async def generate_insights(
    session: AsyncSession,
    current_user: CurrentUser,
    *,
    bu_ids: list[UUID] | None = None,
    contract_id: UUID | None = None,
) -> list[UsageInsightCard]:
    """Generate up to 3 actionable insight cards for the Usage Insights overview.

    Cards are ordered: danger → warning → success.
    """
    from app.domains.tenants.service import get_tenant

    config = await get_configuration(session, current_user.tenant_id)
    tenant = await get_tenant(session, current_user.tenant_id)
    currency = tenant.reporting_currency

    # MODERATE-6: Card 2 now uses util_list filtered at INSIGHT_CALLOUT_THRESHOLD_PCT (60%)
    # rather than the formal under_list (50% threshold).  The two thresholds serve
    # different audiences: this callout is the early-warning for the procurement
    # manager; the formal under-utilised tab is the analyst's audit artifact.
    dormant_list, util_list = await asyncio.gather(
        get_dormant_subscriptions(session, current_user, bu_ids=bu_ids, contract_id=contract_id),
        get_utilisation_summary(session, current_user, bu_ids=bu_ids, contract_id=contract_id),
    )

    insights: list[UsageInsightCard] = []

    # ── Card 1: Dormant alert ──────────────────────────────────────────────
    if dormant_list:
        total_waste = sum(d.waste_cost for d in dormant_list)
        n = len(dormant_list)
        dormant_days = config.dormant_threshold_months * 30
        insights.append(
            UsageInsightCard(
                insight_type="dormant_alert",
                severity="danger",
                title=f"Dormant subscriptions costing {_fmt_currency(total_waste, currency)}/yr",
                body=(
                    f"{n} subscription{'s' if n != 1 else ''} with no logins in the past "
                    f"{dormant_days} days. Consolidating or cancelling these could recover this spend."
                ),
                action_label="Review dormant list",
                action_url="/usage?tab=dormant",
            )
        )

    # ── Card 2: Most notable subscription approaching under-utilisation ──────
    # Fires at INSIGHT_CALLOUT_THRESHOLD_PCT (60%) — deliberately looser than the
    # formal under_utilised_threshold_pct (50%) to provide early warning.
    # Waste is computed using the spec formula: (ls − au) × (annual_cost / ls)
    # so the dollar figure reflects the live contract position.
    def _callout_waste(u: UtilisationSummaryRead) -> Decimal:
        # GAP 2: waste is undefined without a known fee — callers filter these out
        # of callout_candidates already; this guard also satisfies the type checker.
        if u.annual_cost is None:
            return Decimal("0")
        ls, au = u.licensed_seats, u.actual_users
        if ls and ls > 0 and au is not None:
            return max(Decimal("0"), (Decimal(ls) - Decimal(au)) * (u.annual_cost / Decimal(ls)))
        return max(
            Decimal("0"),
            u.annual_cost * (Decimal("1") - (u.utilisation_pct or Decimal("0")) / Decimal("100")),
        )

    callout_candidates = [
        u for u in util_list
        if u.utilisation_pct is not None
        and u.utilisation_pct < INSIGHT_CALLOUT_THRESHOLD_PCT
        and u.licensed_seats  # seat data required to make the dollar argument concrete
        and u.confidence_level != ConfidenceLevel.NONE
        # GAP 2: waste is undefined without a known fee.
        and u.annual_cost is not None
    ]
    if callout_candidates:
        top = max(callout_candidates, key=_callout_waste)
        top_waste = _callout_waste(top)

        if top.actual_users is not None and top.licensed_seats:
            seats_text = f"Only {top.actual_users} of {top.licensed_seats} licensed seats are active."
        else:
            seats_text = f"Usage is at {top.utilisation_pct:.0f}% of licensed capacity."
        pm = top.pricing_model
        if pm in ("PER_SEAT", "MODULE_BASED"):
            action_text = "Consider reducing seat count at next renewal"
        elif pm == "TIERED":
            action_text = "Consider negotiating a lower tier"
        elif pm in ("PER_DATASET", "DATA_FEED_LICENSING"):
            action_text = "Consider reducing dataset entitlements"
        else:
            action_text = "Consider renegotiating contract scope"
        insights.append(
            UsageInsightCard(
                insight_type="under_utilised_opportunity",
                severity="warning",
                title=f"{top.product_name} at {top.utilisation_pct:.0f}%",
                body=(
                    f"{seats_text} {action_text} "
                    f"to save ~{_fmt_currency(top_waste, currency)}."
                ),
                action_label="View seat breakdown",
                action_url=f"/usage/{top.subscription_id}",
                subscription_id=str(top.subscription_id),
            )
        )

    # ── Card 3: Well-utilised positive callout ────────────────────────────
    good = [
        u for u in util_list
        if u.utilisation_pct is not None
        and u.utilisation_pct >= 70
        and u.confidence_level == ConfidenceLevel.HIGH
    ]
    if good:
        top_good = max(good, key=lambda u: u.utilisation_pct or Decimal("0"))
        seats_text = (
            f"{top_good.utilisation_pct:.1f}% utilisation across {top_good.licensed_seats} seats"
            if top_good.licensed_seats
            else f"{top_good.utilisation_pct:.1f}% utilisation"
        )
        insights.append(
            UsageInsightCard(
                insight_type="well_utilised",
                severity="success",
                title=f"{top_good.product_name} well utilised",
                body=(
                    f"{seats_text}. Strong adoption with high confidence data — "
                    f"low renegotiation risk from this angle."
                ),
                action_label="View usage trend",
                action_url=f"/usage/{top_good.subscription_id}",
                subscription_id=str(top_good.subscription_id),
            )
        )

    return insights


# ─── UsageMetric ────────────────────────────────────────────────────────────


async def _usage_metric_to_read(
    session: AsyncSession, metric: UsageMetric
) -> UsageMetricRead:
    """Build UsageMetricRead from ORM metric with cross-domain JOIN data."""
    cross = await repo.get_usage_metric_cross_domain_names(session, metric.metric_id)
    return UsageMetricRead.model_validate(
        {**metric.__dict__, "product_name": cross["product_name"], "user_name": cross["user_name"]}
    )


async def create_usage_metric(
    session: AsyncSession,
    data: UsageMetricCreate,
    current_user: CurrentUser,
) -> UsageMetric:
    """Create a new usage metric."""
    # Validate subscription exists
    sub = await contract_repo.get_subscription_by_id(session, data.subscription_id)
    if not sub:
        raise EntityNotFound("Subscription", data.subscription_id)

    # Validate user assignment if provided
    if data.user_assignment_id:
        from app.domains.contracts import repository as contract_repo_full

        assignment = await contract_repo_full.get_user_assignment(
            session, data.user_assignment_id
        )
        if not assignment:
            raise EntityNotFound("SubscriptionUserAssignment", data.user_assignment_id)

        # Validate that user assignment belongs to the same subscription
        if assignment.subscription_id != data.subscription_id:
            raise HTTPException(
                status_code=400,
                detail=f"User assignment {data.user_assignment_id} does not belong to subscription {data.subscription_id}"
            )

    metric_data = data.model_dump()
    metric_data["tenant_id"] = current_user.tenant_id

    metric = UsageMetric(**metric_data)
    metric = await repo.create_usage_metric(session, metric)

    await invalidate_dashboard(current_user.tenant_id)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="usage_metric.create",
        entity_type="USAGE_METRIC",
        entity_id=metric.metric_id,
        new_values=model_to_dict(metric),
    )
    return metric


async def get_usage_metric(
    session: AsyncSession, metric_id: UUID
) -> UsageMetric:
    """Get a single usage metric."""
    metric = await repo.get_usage_metric(session, metric_id)
    if not metric:
        raise EntityNotFound("UsageMetric", metric_id)
    return metric


async def update_usage_metric(
    session: AsyncSession,
    metric_id: UUID,
    data: UsageMetricUpdate,
    current_user: CurrentUser,
) -> UsageMetric:
    """Update a usage metric."""
    metric = await get_usage_metric(session, metric_id)
    old = model_to_dict(metric)

    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return metric

    for key, value in updates.items():
        setattr(metric, key, value)

    metric = await repo.update_usage_metric(session, metric)
    await invalidate_dashboard(current_user.tenant_id)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="usage_metric.update",
        entity_type="USAGE_METRIC",
        entity_id=metric.metric_id,
        old_values=old,
        new_values=model_to_dict(metric),
    )
    return metric


async def list_usage_metrics(
    session: AsyncSession,
    *,
    subscription_id: UUID | None = None,
    user_assignment_id: UUID | None = None,
    period_type: str | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[UsageMetric], int]:
    """List usage metrics with optional filters."""
    return await repo.list_usage_metrics(
        session,
        subscription_id=subscription_id,
        user_assignment_id=user_assignment_id,
        period_type=period_type,
        from_date=from_date,
        to_date=to_date,
        limit=limit,
        offset=offset,
    )
