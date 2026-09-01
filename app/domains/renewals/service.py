"""Service layer for the Renewal Engine.

Business rules implemented:
  R-REN-01  Renewal window alerting (configurable intervals)
  R-REN-02  Notice deadline alerting (auto-renewal contracts)
  R-REN-03  Renewal risk score (5-factor weighted composite)
  R-REN-04  Historical escalation tracking
"""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import EntityNotFound
from app.core.logging_config import get_logger

logger = get_logger(__name__)
from app.core.security import CurrentUser
from app.domains.renewals import repository as repo
from app.domains.renewals.models import RenewalMilestone
from app.domains.renewals.repository import SPECIALTY_LICENSE_STRUCTURES
from app.domains.renewals.schemas import (
    CalendarContractRead,
    ComputeResponse,
    EscalationTrackingRead,
    MilestoneUpdate,
    RiskScoreRead,
    UpcomingContractRead,
)
from app.domains.reporting.schemas import DashboardFilters
from app.domains.reporting.service import _resolve_effective_bu_ids
from app.domains.tenants.service import get_configuration
from app.domains.vendors import service as vendor_service
from app.shared.audit import model_to_dict, write_audit_log
from app.shared.enums import (
    AlertStatus,
    EscalationFlag,
    MilestoneType,
    RenewalRiskLevel,
)


# ─── Milestone CRUD ─────────────────────────────────────────────────────────


async def list_milestones(
    session: AsyncSession,
    *,
    limit: int = 50,
    offset: int = 0,
    contract_id: UUID | None = None,
    milestone_type: str | None = None,
    alert_status: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    assigned_to: UUID | None = None,
    sort_by: str | None = None,
    sort_dir: str = "asc",
) -> tuple[list[RenewalMilestone], int]:
    # Auto-reactivate snoozed milestones whose snooze_until has passed
    await repo.reactivate_expired_snoozed_milestones(session)

    return await repo.list_milestones(
        session,
        limit=limit,
        offset=offset,
        contract_id=contract_id,
        milestone_type=milestone_type,
        alert_status=alert_status,
        date_from=date_from,
        date_to=date_to,
        assigned_to=assigned_to,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )


async def get_milestone(
    session: AsyncSession, milestone_id: UUID
) -> RenewalMilestone:
    milestone = await repo.get_milestone_by_id(session, milestone_id)
    if not milestone:
        raise EntityNotFound("RenewalMilestone", milestone_id)
    return milestone


async def update_milestone(
    session: AsyncSession,
    milestone_id: UUID,
    data: MilestoneUpdate,
    current_user: CurrentUser,
) -> RenewalMilestone:
    milestone = await get_milestone(session, milestone_id)
    old = model_to_dict(milestone)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return milestone

    # If transitioning to ACKNOWLEDGED, record who and when
    if (
        data.alert_status == AlertStatus.ACKNOWLEDGED
        and milestone.alert_status != AlertStatus.ACKNOWLEDGED
    ):
        updates["acknowledged_at"] = datetime.now(timezone.utc)
        updates["acknowledged_by"] = current_user.user_id

    # If transitioning to ACTIONED, also set acknowledged fields if not yet set
    if (
        data.alert_status == AlertStatus.ACTIONED
        and milestone.acknowledged_at is None
    ):
        updates["acknowledged_at"] = datetime.now(timezone.utc)
        updates["acknowledged_by"] = current_user.user_id

    # R-NOT-02: Snooze duration tracking (snooze_days validated by schema)
    if data.alert_status == AlertStatus.SNOOZED:
        updates["snooze_until"] = date.today() + timedelta(days=data.snooze_days)

    # snooze_days is a schema-only field, not a DB column — remove before repo update
    updates.pop("snooze_days", None)

    milestone = await repo.update_milestone(session, milestone, updates)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="renewal_milestone.update",
        entity_type="RENEWAL_MILESTONE",
        entity_id=milestone.milestone_id,
        old_values=old,
        new_values=model_to_dict(milestone),
    )
    return milestone


# ─── R-REN-01 & R-REN-02: Compute Milestones ────────────────────────────────


def _resolve_assignee(
    contract,
    config,
) -> UUID | None:
    """Determine the assignee for a milestone based on tenant config strategy."""
    strategy = config.alert_assignee_strategy
    if strategy.value == "CONTRACT_OWNER":
        return contract.internal_owner_id
    if strategy.value == "TENANT_ADMIN":
        # Caller must resolve this externally; return None here
        return None
    if strategy.value == "SPECIFIC_USER":
        # Would require a config field for specific_user_id; return None as fallback
        return None
    return contract.internal_owner_id


async def _try_create_milestone(
    session: AsyncSession, milestone: RenewalMilestone
) -> bool:
    """Attempt to create a milestone, returning False if a duplicate already exists.

    Uses a savepoint (nested transaction) so that an IntegrityError from a
    duplicate only rolls back this single insert — previously created milestones
    in the same request are preserved.
    """
    try:
        async with session.begin_nested():
            await repo.create_milestone(session, milestone)
        return True
    except IntegrityError:
        logger.debug("Duplicate milestone skipped: %s on %s", milestone.milestone_type, milestone.milestone_date)
        return False


async def _create_notice_deadline_milestones(
    session: AsyncSession,
    contract,
    config,
    tenant_id: UUID,
    assignee: UUID | None,
    today: date,
) -> int:
    """Generate R-REN-02 notice deadline milestones for a single contract.

    Returns the number of milestones created.
    """
    if not contract.auto_renewal or not contract.notice_period_days:
        return 0

    created = 0
    notice_deadline = contract.contract_end_date - timedelta(
        days=contract.notice_period_days
    )
    for alert_offset in config.notice_deadline_alert_days:
        alert_date = notice_deadline - timedelta(days=alert_offset)
        # Create milestones for dates that are today or in the future,
        # as well as recently past dates (within 7 days) that may not have been created yet
        if alert_date < today - timedelta(days=7):
            continue
        existing_notice = await repo.find_existing_milestone(
            session,
            contract.contract_id,
            MilestoneType.NOTICE_DEADLINE,
            alert_date,
        )
        if not existing_notice:
            m = RenewalMilestone(
                tenant_id=tenant_id,
                contract_id=contract.contract_id,
                milestone_type=MilestoneType.NOTICE_DEADLINE,
                milestone_date=alert_date,
                alert_status=AlertStatus.PENDING,
                assigned_to=assignee,
            )
            if await _try_create_milestone(session, m):
                created += 1
    return created


async def compute_milestones(
    session: AsyncSession,
    current_user: CurrentUser,
) -> ComputeResponse:
    """Recompute renewal milestones for all approaching contracts.

    R-REN-01: Renewal window milestones at configurable intervals.
    R-REN-02: Notice deadline milestones for auto-renewal contracts.

    Uses unique constraint + IntegrityError handling to prevent duplicate
    milestones from concurrent requests (race condition safe).
    """
    config = await get_configuration(session, current_user.tenant_id)
    today = date.today()
    max_window = max(config.renewal_window_days) if config.renewal_window_days else 90
    contracts = await repo.get_contracts_approaching_expiry(
        session, within_days=max_window,
    )

    milestones_created = 0

    for contract in contracts:
        assignee = _resolve_assignee(contract, config)

        # R-REN-01: Renewal window milestones
        for window in config.renewal_window_days:
            milestone_date = contract.contract_end_date - timedelta(days=window)
            if milestone_date < today:
                continue
            existing = await repo.find_existing_milestone(
                session,
                contract.contract_id,
                MilestoneType.RENEWAL_WINDOW,
                milestone_date,
                window_days=window,
            )
            if not existing:
                m = RenewalMilestone(
                    tenant_id=current_user.tenant_id,
                    contract_id=contract.contract_id,
                    milestone_type=MilestoneType.RENEWAL_WINDOW,
                    milestone_date=milestone_date,
                    window_days=window,
                    alert_status=AlertStatus.PENDING,
                    assigned_to=assignee,
                )
                if await _try_create_milestone(session, m):
                    milestones_created += 1

        # CONTRACT_EXPIRY milestone at contract_end_date
        existing_expiry = await repo.find_existing_milestone(
            session,
            contract.contract_id,
            MilestoneType.CONTRACT_EXPIRY,
            contract.contract_end_date,
        )
        if not existing_expiry:
            m = RenewalMilestone(
                tenant_id=current_user.tenant_id,
                contract_id=contract.contract_id,
                milestone_type=MilestoneType.CONTRACT_EXPIRY,
                milestone_date=contract.contract_end_date,
                alert_status=AlertStatus.PENDING,
                assigned_to=assignee,
            )
            if await _try_create_milestone(session, m):
                milestones_created += 1

        # R-REN-02: Notice deadline milestones for auto-renewal contracts
        # (within the renewal window horizon)
        milestones_created += await _create_notice_deadline_milestones(
            session, contract, config, current_user.tenant_id, assignee, today,
        )

    # R-REN-02 (continued): Fetch auto-renewal contracts whose notice deadlines
    # fall BEYOND the renewal_window horizon. These contracts are not caught by
    # the initial query but still need notice deadline alerts.
    already_fetched_ids = {c.contract_id for c in contracts}
    max_notice_alert_offset = (
        max(config.notice_deadline_alert_days)
        if config.notice_deadline_alert_days
        else 30
    )
    notice_contracts = await repo.get_auto_renewal_contracts_needing_notice_alerts(
        session,
        max_notice_alert_offset=max_notice_alert_offset,
        already_fetched_ids=already_fetched_ids,
    )

    for contract in notice_contracts:
        assignee = _resolve_assignee(contract, config)
        milestones_created += await _create_notice_deadline_milestones(
            session, contract, config, current_user.tenant_id, assignee, today,
        )

    total_contracts = len(contracts) + len(notice_contracts)

    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="renewal_milestones.compute",
        entity_type="RENEWAL_MILESTONE",
        entity_id=current_user.tenant_id,  # tenant-level operation
        new_values={
            "contracts_processed": total_contracts,
            "milestones_created": milestones_created,
        },
    )

    return ComputeResponse(
        milestones_created=milestones_created,
        contracts_processed=total_contracts,
    )


async def recompute_contract_milestones(
    session: AsyncSession,
    contract_id: UUID,
    current_user: CurrentUser,
) -> int:
    """Recompute renewal milestones for a single contract after ingestion load.

    Called by the ingestion pipeline. Deletes existing PENDING/SENT milestones
    and recreates from contract dates using TenantConfiguration.renewal_window_days.

    Returns the number of milestones created.
    """
    from app.domains.contracts.models import Contract

    result = await session.execute(
        select(Contract).where(
            Contract.contract_id == contract_id,
            Contract.deleted_at.is_(None),
        )
    )
    contract = result.scalars().first()
    if not contract:
        return 0

    config = await get_configuration(session, current_user.tenant_id)
    today = date.today()

    # Delete existing pending/sent milestones (preserves acknowledged/actioned)
    await repo.delete_milestones_for_contract(session, contract_id)

    milestones_created = 0
    assignee = _resolve_assignee(contract, config)

    # R-REN-01: Renewal window milestones at tenant-configurable intervals
    for window in config.renewal_window_days:
        milestone_date = contract.contract_end_date - timedelta(days=window)
        if milestone_date < today:
            continue
        m = RenewalMilestone(
            tenant_id=current_user.tenant_id,
            contract_id=contract_id,
            milestone_type=MilestoneType.RENEWAL_WINDOW,
            milestone_date=milestone_date,
            window_days=window,
            alert_status=AlertStatus.PENDING,
            assigned_to=assignee,
        )
        await repo.create_milestone(session, m)
        milestones_created += 1

    # CONTRACT_EXPIRY milestone — only if the expiry date is today or in the future
    if contract.contract_end_date >= today:
        m = RenewalMilestone(
            tenant_id=current_user.tenant_id,
            contract_id=contract_id,
            milestone_type=MilestoneType.CONTRACT_EXPIRY,
            milestone_date=contract.contract_end_date,
            alert_status=AlertStatus.PENDING,
            assigned_to=assignee,
        )
        await repo.create_milestone(session, m)
        milestones_created += 1

    # R-REN-02: Notice deadline milestones for auto-renewal contracts
    if contract.auto_renewal and contract.notice_period_days:
        notice_deadline = contract.contract_end_date - timedelta(
            days=contract.notice_period_days
        )
        for alert_offset in config.notice_deadline_alert_days:
            alert_date = notice_deadline - timedelta(days=alert_offset)
            if alert_date < today - timedelta(days=7):
                continue
            m = RenewalMilestone(
                tenant_id=current_user.tenant_id,
                contract_id=contract_id,
                milestone_type=MilestoneType.NOTICE_DEADLINE,
                milestone_date=alert_date,
                alert_status=AlertStatus.PENDING,
                assigned_to=assignee,
            )
            await repo.create_milestone(session, m)
            milestones_created += 1

    return milestones_created


# ─── R-REN-03: Renewal Risk Score ───────────────────────────────────────────


def _classify_risk(score: float) -> RenewalRiskLevel:
    if score >= 80:
        return RenewalRiskLevel.CRITICAL
    if score >= 60:
        return RenewalRiskLevel.HIGH
    if score >= 40:
        return RenewalRiskLevel.MEDIUM
    return RenewalRiskLevel.LOW


def _compute_value_score(
    annual_value: Decimal, max_value: Decimal
) -> float:
    """Normalize contract value against tenant's max contract value."""
    if max_value <= 0:
        return 0.0
    return min(float(annual_value / max_value) * 100, 100.0)


def _compute_urgency_score(days_remaining: int) -> float:
    """Score based on proximity to expiry: closer = higher score."""
    return max(0.0, min((1 - days_remaining / 365) * 100, 100.0))


def _compute_notice_score(
    auto_renewal: bool, notice_deadline_date: date | None
) -> float:
    """Auto-renewal notice proximity score."""
    if not auto_renewal or not notice_deadline_date:
        return 0.0
    days_to_notice = (notice_deadline_date - date.today()).days
    if days_to_notice < 30:
        return 100.0
    if days_to_notice < 60:
        return 75.0
    if days_to_notice < 90:
        return 50.0
    return 0.0


def _compute_dependency_score(total_users: int) -> float:
    """Score based on dependent user count."""
    return min(total_users / 50 * 100, 100.0)


# Switching difficulty score thresholds — stable product semantics, never tenant-configurable.
_SD_VERY_HIGH = Decimal("75")
_SD_HIGH      = Decimal("50")
_SD_MEDIUM    = Decimal("25")


def _compute_alternative_score(
    alt_count: int,
    switching_difficulty_score: Decimal | None = None,
    has_specialty_license: bool = False,
) -> float:
    """Score based on alternative product availability: fewer alts = higher risk.

    When switching_difficulty_score (0–100) is provided from vendor_risk_scores,
    the base score is raised for high-difficulty vendors (harder to replace = higher risk).
    When has_specialty_license is True, an additional +25 boost applies (stacks with the
    switching difficulty boost, capped at 100).
    """
    if alt_count == 0:
        base = 100.0
    elif alt_count == 1:
        base = 75.0
    elif alt_count <= 3:
        base = 40.0
    else:
        base = 10.0

    if switching_difficulty_score is not None:
        if switching_difficulty_score >= _SD_VERY_HIGH:
            base = min(base + 25.0, 100.0)
        elif switching_difficulty_score >= _SD_HIGH:
            base = min(base + 15.0, 100.0)
        elif switching_difficulty_score >= _SD_MEDIUM:
            base = min(base + 5.0, 100.0)

    if has_specialty_license:
        base = min(base + 25.0, 100.0)

    return base


async def compute_risk_scores(
    session: AsyncSession,
    current_user: CurrentUser,
    *,
    within_days: int | None = None,
    limit: int = 50,
    offset: int = 0,
    filters: DashboardFilters | None = None,
) -> tuple[list[RiskScoreRead], int]:
    """Compute renewal risk scores for contracts approaching expiry.

    R-REN-03: 5 weighted factors, all 0-100:
      - Contract value (default 25%): normalized against tenant max
      - Days to expiry (default 25%): closer = higher score
      - Auto-renewal notice proximity (default 20%): 100/<30d, 75/<60d, 50/<90d
      - Dependent users (default 15%): min(users/50*100, 100)
      - Alternative availability (default 15%): 0 alts=100, 1=75, 2-3=40, 4+=10

    All weights are read from TenantConfiguration at runtime.
    """
    _f = filters or DashboardFilters()
    config = await get_configuration(session, current_user.tenant_id)

    # Resolve effective BU scope (R-ACC-02: user scope ∩ filter narrowing)
    bu_ids = await _resolve_effective_bu_ids(session, current_user, _f)

    contracts, total = await repo.get_contracts_expiring_within(
        session,
        days=within_days,
        limit=limit,
        offset=offset,
        vendor_id=_f.vendor_id,
        bu_ids=bu_ids,
        market_sector=_f.market_sector,
        search=_f.search,
        renewal_year=_f.renewal_year,
        quarter=_f.quarter,
        pricing_model=_f.pricing_model,
        license_structure=_f.license_structure,
    )
    if not contracts:
        return [], 0

    # Read weights from TenantConfiguration (R-REN-03: MUST NOT be hardcoded)
    _wv = getattr(config, "risk_weight_value", None)
    _wu = getattr(config, "risk_weight_urgency", None)
    _wn = getattr(config, "risk_weight_notice", None)
    _wd = getattr(config, "risk_weight_dependency", None)
    _wa = getattr(config, "risk_weight_alternative", None)
    w_value = float(_wv) if _wv is not None else 0.25
    w_urgency = float(_wu) if _wu is not None else 0.25
    w_notice = float(_wn) if _wn is not None else 0.20
    w_dependency = float(_wd) if _wd is not None else 0.15
    w_alternative = float(_wa) if _wa is not None else 0.15

    max_value = await repo.get_max_contract_value(session)
    today = date.today()
    results: list[RiskScoreRead] = []

    # Batch-load all per-contract/per-vendor data to avoid N+1
    from app.domains.negotiation import repository as neg_repo
    from app.domains.negotiation import service as neg_service
    from app.domains.portfolio_insights import repository as pi_repo
    contract_ids = [c.contract_id for c in contracts]
    vendor_ids = [c.vendor_id for c in contracts]

    product_labels = await repo.get_product_labels_batch(session, contract_ids)
    pricing_and_license = await repo.get_pricing_and_license_by_contracts_batch(session, contract_ids)
    neg_event_counts = await neg_repo.count_events_for_contracts_batch(
        session, current_user.tenant_id, contract_ids
    )
    vendor_risk_map = await pi_repo.get_vendor_risk_scores_batch(
        session, current_user.tenant_id, vendor_ids
    )
    # Compute BATNA strength per contract (lightweight — catch errors to avoid breaking risk scores)
    # TODO: Refactor compute_batna_score to accept a batch of contract_ids
    # to avoid N+1 query pattern (each call runs 4-5 queries).
    batna_strengths: dict[UUID, str] = {}
    for cid in contract_ids:
        try:
            batna = await neg_service.compute_batna_score(session, cid, current_user)
            batna_strengths[cid] = batna.batna_strength.value if hasattr(batna.batna_strength, 'value') else str(batna.batna_strength)
        except (EntityNotFound, ValueError, LookupError) as exc:
            logger.debug("BATNA computation skipped for contract %s: %s", cid, exc)

    for contract in contracts:
        days_remaining = (contract.contract_end_date - today).days
        total_users = await repo.get_total_users_for_contract(
            session, contract.contract_id
        )
        contract_lic_structs = await repo.get_license_structures_for_contract(
            session, contract.contract_id
        )
        alt_count, has_specialty_license = await repo.count_alternative_products(
            session, contract.contract_id, contract_lic_structs
        )
        pl_data = pricing_and_license.get(contract.contract_id, {
            "pricing_models": [], "license_structures": [], "has_specialty_license": False,
        })

        # Fetch vendor procurement intel via cross-domain service API
        procurement_intel = await vendor_service.get_vendor_procurement_intel(
            session, contract.vendor_id
        )
        vendor_risk = vendor_risk_map.get(contract.vendor_id)
        switching_difficulty_score = vendor_risk.switching_difficulty if vendor_risk else None

        value_score = _compute_value_score(contract.annual_contract_value, max_value)
        urgency_score = _compute_urgency_score(days_remaining)
        notice_score = _compute_notice_score(
            contract.auto_renewal, contract.notice_deadline_date
        )
        dependency_score = _compute_dependency_score(total_users)
        alternative_score = _compute_alternative_score(
            alt_count, switching_difficulty_score, has_specialty_license
        )

        # R-REN-03 enhancement: if contract's historical escalation exceeds
        # vendor's known uplift band, boost urgency score
        if procurement_intel and procurement_intel.typical_annual_uplift_high is not None:
            _, avg_escalation_pct, _, _ = await repo.get_escalation_data_for_contract(
                session, contract.contract_id
            )
            if (
                avg_escalation_pct is not None
                and avg_escalation_pct > procurement_intel.typical_annual_uplift_high
            ):
                urgency_score = min(urgency_score + 10.0, 100.0)

        composite = (
            value_score * w_value
            + urgency_score * w_urgency
            + notice_score * w_notice
            + dependency_score * w_dependency
            + alternative_score * w_alternative
        )
        composite = round(composite, 2)

        vi = await vendor_service.get_vendor_identity(session, contract.vendor_id)
        vendor_name = vi.vendor_name if vi else "Unknown"
        vendor_logo_url = vi.logo_url if vi else None

        # Discount optimisation flag: true when current contract discount
        # is below the vendor's typical low-end discount range
        discount_optimisation_flag = False
        if procurement_intel and procurement_intel.typical_discount_range_low is not None:
            # Check subscriptions under this contract for discount_pct
            contract_discount = await repo.get_max_discount_for_contract(
                session, contract.contract_id
            )
            if (
                contract_discount is not None
                and contract_discount < procurement_intel.typical_discount_range_low
            ):
                discount_optimisation_flag = True

        results.append(
            RiskScoreRead(
                contract_id=contract.contract_id,
                contract_reference=contract.contract_reference,
                vendor_id=contract.vendor_id,
                vendor_name=vendor_name,
                vendor_logo_url=vendor_logo_url,
                contract_end_date=contract.contract_end_date,
                annual_contract_value=contract.annual_contract_value,
                currency_code=contract.currency_code,
                days_remaining=days_remaining,
                auto_renewal=contract.auto_renewal,
                notice_period_days=contract.notice_period_days,
                notice_deadline_date=contract.notice_deadline_date,
                value_score=round(value_score, 2),
                urgency_score=round(urgency_score, 2),
                notice_score=round(notice_score, 2),
                dependency_score=round(dependency_score, 2),
                alternative_score=round(alternative_score, 2),
                composite_score=composite,
                risk_level=_classify_risk(composite),
                typical_discount_range_low=procurement_intel.typical_discount_range_low if procurement_intel else None,
                typical_discount_range_high=procurement_intel.typical_discount_range_high if procurement_intel else None,
                typical_annual_uplift_low=procurement_intel.typical_annual_uplift_low if procurement_intel else None,
                typical_annual_uplift_high=procurement_intel.typical_annual_uplift_high if procurement_intel else None,
                procurement_negotiation_leverage_notes=procurement_intel.procurement_negotiation_leverage_notes if procurement_intel else None,
                discount_optimisation_flag=discount_optimisation_flag,
                has_negotiation_events=neg_event_counts.get(contract.contract_id, 0) > 0,
                batna_strength=batna_strengths.get(contract.contract_id),
                product_label=product_labels.get(contract.contract_id),
                vendor_quadrant=vendor_risk.quadrant if vendor_risk else None,
                vendor_business_criticality=vendor_risk.business_criticality if vendor_risk else None,
                vendor_embeddedness_rollup=vendor_risk.embeddedness_rollup if vendor_risk else None,
                vendor_final_risk_score=vendor_risk.final_score if vendor_risk else None,
                vendor_switching_difficulty=vendor_risk.switching_difficulty if vendor_risk else None,
                no_easy_exit=(
                    (
                        vendor_risk is not None
                        and vendor_risk.switching_difficulty_max >= Decimal("75")
                        and contract.auto_renewal
                        and days_remaining <= 60
                    )
                    or (
                        has_specialty_license
                        and contract.auto_renewal
                        and days_remaining <= 60
                    )
                ),
                pricing_models=pl_data["pricing_models"],
                license_structures=pl_data["license_structures"],
                has_specialty_license=has_specialty_license,
            )
        )

    # Sort: STRATEGIC_LOCKIN vendors first, then by composite score descending
    _quadrant_priority = {
        "STRATEGIC_LOCKIN": 0,
        "REPLACEABLE_CRITICAL": 1,
        "LOW_PRIORITY": 2,
        "NON_CRITICAL": 3,
        None: 4,
    }
    results.sort(
        key=lambda r: (_quadrant_priority.get(r.vendor_quadrant, 4), -r.composite_score)
    )
    return results, total


# ─── Calendar Contracts ──────────────────────────────────────────────────────


async def get_calendar_contracts(
    session: AsyncSession,
    current_user: CurrentUser,
    *,
    start_date: date | None = None,
) -> list[CalendarContractRead]:
    """Return contracts expiring within a 12-month window for the calendar view.

    `start_date` (defaults to today) anchors the window — the frontend pages
    the calendar a year at a time by shifting this forward/backward.

    Embeds risk_level so the frontend needs only one request — no secondary
    risk-scores call, no pagination, no limit parameter.
    """
    contracts = await repo.get_calendar_contracts(session, start_date=start_date, days=365)
    if not contracts:
        return []

    config = await get_configuration(session, current_user.tenant_id)
    _wv = getattr(config, "risk_weight_value", None)
    _wu = getattr(config, "risk_weight_urgency", None)
    _wn = getattr(config, "risk_weight_notice", None)
    _wd = getattr(config, "risk_weight_dependency", None)
    _wa = getattr(config, "risk_weight_alternative", None)
    w_value = float(_wv) if _wv is not None else 0.25
    w_urgency = float(_wu) if _wu is not None else 0.25
    w_notice = float(_wn) if _wn is not None else 0.20
    w_dependency = float(_wd) if _wd is not None else 0.15
    w_alternative = float(_wa) if _wa is not None else 0.15

    max_value = await repo.get_max_contract_value(session)
    today = date.today()
    from app.domains.portfolio_insights import repository as pi_repo
    cal_contract_ids = [c.contract_id for c in contracts]
    cal_vendor_ids = [c.vendor_id for c in contracts]
    cal_pricing_and_license = await repo.get_pricing_and_license_by_contracts_batch(
        session, cal_contract_ids
    )
    cal_vendor_risk_map = await pi_repo.get_vendor_risk_scores_batch(
        session, current_user.tenant_id, cal_vendor_ids
    )
    results: list[CalendarContractRead] = []

    for contract in contracts:
        days_remaining = (contract.contract_end_date - today).days
        total_users = await repo.get_total_users_for_contract(
            session, contract.contract_id
        )
        sub_count = await repo.get_subscription_count_for_contract(
            session, contract.contract_id
        )
        cal_lic_structs = await repo.get_license_structures_for_contract(
            session, contract.contract_id
        )
        alt_count, cal_has_specialty = await repo.count_alternative_products(
            session, contract.contract_id, cal_lic_structs
        )
        cal_pl_data = cal_pricing_and_license.get(contract.contract_id, {
            "pricing_models": [], "license_structures": [], "has_specialty_license": False,
        })
        procurement_intel = await vendor_service.get_vendor_procurement_intel(
            session, contract.vendor_id
        )
        cal_vendor_risk = cal_vendor_risk_map.get(contract.vendor_id)
        cal_switching_difficulty = cal_vendor_risk.switching_difficulty if cal_vendor_risk else None
        value_score = _compute_value_score(contract.annual_contract_value, max_value)
        urgency_score = _compute_urgency_score(days_remaining)
        notice_score = _compute_notice_score(contract.auto_renewal, contract.notice_deadline_date)
        dependency_score = _compute_dependency_score(total_users)
        alternative_score = _compute_alternative_score(
            alt_count, cal_switching_difficulty, cal_has_specialty
        )

        if procurement_intel and procurement_intel.typical_annual_uplift_high is not None:
            _, avg_escalation_pct, _, _ = await repo.get_escalation_data_for_contract(
                session, contract.contract_id
            )
            if avg_escalation_pct is not None and avg_escalation_pct > procurement_intel.typical_annual_uplift_high:
                urgency_score = min(urgency_score + 10.0, 100.0)

        composite = round(
            value_score * w_value
            + urgency_score * w_urgency
            + notice_score * w_notice
            + dependency_score * w_dependency
            + alternative_score * w_alternative,
            2,
        )
        vi = await vendor_service.get_vendor_identity(session, contract.vendor_id)
        vendor_name = vi.vendor_name if vi else "Unknown"

        results.append(
            CalendarContractRead(
                contract_id=contract.contract_id,
                contract_reference=contract.contract_reference,
                vendor_id=contract.vendor_id,
                vendor_name=vendor_name,
                contract_status=contract.contract_status,
                contract_end_date=contract.contract_end_date,
                days_remaining=days_remaining,
                annual_contract_value=contract.annual_contract_value,
                currency_code=contract.currency_code,
                auto_renewal=contract.auto_renewal,
                notice_period_days=contract.notice_period_days,
                notice_deadline_date=contract.notice_deadline_date,
                total_subscriptions=sub_count,
                total_users=total_users,
                risk_level=_classify_risk(composite),
                pricing_models=cal_pl_data["pricing_models"],
                license_structures=cal_pl_data["license_structures"],
            )
        )

    return results


# ─── Upcoming Contracts ──────────────────────────────────────────────────────


async def get_upcoming_contracts(
    session: AsyncSession,
    *,
    days: int | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[UpcomingContractRead], int]:
    """Return contracts with summary data, optionally bounded to N days from expiry."""
    contracts, total = await repo.get_contracts_expiring_within(
        session, days=days, limit=limit, offset=offset,
    )
    today = date.today()
    upcoming_contract_ids = [c.contract_id for c in contracts]
    upcoming_pricing_and_license = await repo.get_pricing_and_license_by_contracts_batch(
        session, upcoming_contract_ids
    )
    results: list[UpcomingContractRead] = []

    for contract in contracts:
        total_users = await repo.get_total_users_for_contract(
            session, contract.contract_id
        )
        sub_count = await repo.get_subscription_count_for_contract(
            session, contract.contract_id
        )
        vi = await vendor_service.get_vendor_identity(session, contract.vendor_id)
        vendor_name = vi.vendor_name if vi else "Unknown"
        upl_data = upcoming_pricing_and_license.get(contract.contract_id, {
            "pricing_models": [], "license_structures": [], "has_specialty_license": False,
        })

        results.append(
            UpcomingContractRead(
                contract_id=contract.contract_id,
                contract_reference=contract.contract_reference,
                vendor_id=contract.vendor_id,
                vendor_name=vendor_name,
                contract_status=contract.contract_status,
                contract_end_date=contract.contract_end_date,
                days_remaining=(contract.contract_end_date - today).days,
                annual_contract_value=contract.annual_contract_value,
                currency_code=contract.currency_code,
                auto_renewal=contract.auto_renewal,
                notice_period_days=contract.notice_period_days,
                notice_deadline_date=contract.notice_deadline_date,
                internal_owner_id=contract.internal_owner_id,
                total_subscriptions=sub_count,
                total_users=total_users,
                pricing_models=upl_data["pricing_models"],
                license_structures=upl_data["license_structures"],
            )
        )

    return results, total


# ─── R-REN-04: Escalation Tracking ──────────────────────────────────────────


def _classify_escalation(avg_pct: Decimal | None) -> EscalationFlag:
    """Determine escalation flag based on average escalation percentage."""
    if avg_pct is None:
        return EscalationFlag.NONE
    if avg_pct > Decimal("10"):
        return EscalationFlag.SIGNIFICANT
    if avg_pct > Decimal("5"):
        return EscalationFlag.ABOVE_MARKET
    return EscalationFlag.NONE


async def get_escalation_tracking(
    session: AsyncSession,
    *,
    within_days: int | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[EscalationTrackingRead], int]:
    """Compute escalation analysis for contracts approaching renewal.

    R-REN-04: Compute avg escalation % from SubscriptionCostHistory
    where change_reason IN (RENEWAL, ESCALATION).
    Flag: >5% ABOVE_MARKET, >10% SIGNIFICANT.
    """
    contracts, total = await repo.get_contracts_expiring_within(
        session, days=within_days, limit=limit, offset=offset,
    )
    results: list[EscalationTrackingRead] = []

    for contract in contracts:
        renewal_count, avg_pct, max_pct, dominant_pricing_model = await repo.get_escalation_data_for_contract(
            session, contract.contract_id
        )
        vi = await vendor_service.get_vendor_identity(session, contract.vendor_id)
        vendor_name = vi.vendor_name if vi else "Unknown"

        results.append(
            EscalationTrackingRead(
                contract_id=contract.contract_id,
                contract_reference=contract.contract_reference,
                vendor_id=contract.vendor_id,
                vendor_name=vendor_name,
                annual_contract_value=contract.annual_contract_value,
                currency_code=contract.currency_code,
                contract_end_date=contract.contract_end_date,
                renewal_count=renewal_count,
                avg_escalation_pct=avg_pct,
                max_escalation_pct=max_pct,
                escalation_flag=_classify_escalation(avg_pct),
                pricing_model=dominant_pricing_model,
            )
        )

    return results, total
