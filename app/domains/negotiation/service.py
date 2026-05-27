"""Service layer for NegotiationPlaybook, NegotiationEvent, NegotiationOutcome."""

from decimal import Decimal
from uuid import UUID

from sqlalchemy import distinct, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import EntityNotFound
from app.core.security import CurrentUser
from app.domains.negotiation import repository as repo
from app.domains.tenants.service import get_configuration
from app.domains.negotiation.models import (
    InstantiatedPlaybook,
    InstantiatedPlaybookStep,
    NegotiationEvent,
    NegotiationOutcome,
    NegotiationPlaybook,
)
from app.domains.negotiation.schemas import (
    BatnaScoreRead,
    InstantiatedPlaybookRead,
    InstantiatedPlaybookStepUpdate,
    LeverageEffectivenessRead,
    LeverageTacticStat,
    NegotiationEventCreate,
    NegotiationEventRead,
    NegotiationEventUpdate,
    NegotiationOutcomeCreate,
    NegotiationOutcomeRead,
    NegotiationPlaybookCreate,
    NegotiationPlaybookDetailRead,
    NegotiationPlaybookRead,
    NegotiationPlaybookUpdate,
    RenewalDecisionPackRead,
    VendorNegotiationSummary,
)
from app.shared.audit import model_to_dict, write_audit_log
from app.shared.enums import BatnaStrength, ClauseType, OutcomeAssessment, PlaybookInstanceStatus


# ─── System Playbook Template Definitions ────────────────────────────────────
# Authoritative source for the 3 built-in templates. The standalone
# seed_negotiation_templates.py script imports-equivalent data for backfilling
# existing environments; new tenants are seeded automatically via
# seed_system_playbooks_for_tenant() called from create_tenant_admin.

SYSTEM_PLAYBOOK_TEMPLATES: list[dict] = [
    {
        "scenario_type": "VENDOR_CONSOLIDATION",
        "playbook_name": "Vendor Consolidation Playbook",
        "description": (
            "Systematic approach for consolidating overlapping vendor subscriptions. "
            "Use when overlap analysis reveals >60% coverage duplication."
        ),
        "steps": [
            {
                "milestone_offset_days": -270,
                "action": "Run overlap analysis and identify consolidation candidates",
                "responsible_role": "PROCUREMENT_ANALYST",
                "deliverable": "Overlap analysis report with consolidation shortlist",
                "notes": "Use the platform overlap dashboard to pull current scores",
            },
            {
                "milestone_offset_days": -240,
                "action": "Assess subscription dependencies and switching costs",
                "responsible_role": "PROCUREMENT_ANALYST",
                "deliverable": "Dependency impact assessment per subscription",
                "notes": "Focus on MISSION_CRITICAL and IMPORTANT dependencies",
            },
            {
                "milestone_offset_days": -210,
                "action": "Issue RFI to 2–3 alternative vendors",
                "responsible_role": "PROCUREMENT_MANAGER",
                "deliverable": "RFI document and vendor responses",
                "notes": "Use product comparison data to frame RFI questions",
            },
            {
                "milestone_offset_days": -180,
                "action": "Present consolidation scenario to business units",
                "responsible_role": "PROCUREMENT_MANAGER",
                "deliverable": "Stakeholder sign-off document",
                "notes": "Address coverage gaps and transition timelines",
            },
            {
                "milestone_offset_days": -150,
                "action": "Issue formal RFP to shortlisted vendors",
                "responsible_role": "PROCUREMENT_MANAGER",
                "deliverable": "RFP responses and scoring matrix",
                "notes": None,
            },
            {
                "milestone_offset_days": -120,
                "action": "Open negotiations with preferred vendor using volume commitment leverage",
                "responsible_role": "PROCUREMENT_MANAGER",
                "deliverable": "Initial negotiation position paper",
                "notes": "Leverage consolidated volume; target 15–25% discount vs. current split spend",
            },
            {
                "milestone_offset_days": -90,
                "action": "Finalise contract terms and SLA commitments",
                "responsible_role": "LEGAL",
                "deliverable": "Redlined contract draft",
                "notes": "Ensure MFN, termination-for-convenience, and audit rights clauses",
            },
            {
                "milestone_offset_days": -60,
                "action": "Plan parallel run period and transition timeline",
                "responsible_role": "PROCUREMENT_ANALYST",
                "deliverable": "Transition plan with cutover dates",
                "notes": None,
            },
            {
                "milestone_offset_days": -30,
                "action": "Serve notice on cancelled subscriptions",
                "responsible_role": "PROCUREMENT_MANAGER",
                "deliverable": "Notice letters to discontinued vendors",
                "notes": "Verify notice period obligations per contract clauses",
            },
            {
                "milestone_offset_days": 0,
                "action": "Execute new consolidated contract and document lessons learned",
                "responsible_role": "PROCUREMENT_MANAGER",
                "deliverable": "Signed contract; negotiation outcome record",
                "notes": None,
            },
        ],
    },
    {
        "scenario_type": "STANDARD_RENEWAL",
        "playbook_name": "Standard Renewal Playbook",
        "description": (
            "Standard 6-month renewal process for existing vendor contracts. "
            "Suitable for STANDARD and IMPORTANT strategic importance vendors."
        ),
        "steps": [
            {
                "milestone_offset_days": -180,
                "action": "Review current contract terms and usage data",
                "responsible_role": "PROCUREMENT_ANALYST",
                "deliverable": "Contract review summary",
                "notes": "Check usage trends for underutilised seats",
            },
            {
                "milestone_offset_days": -150,
                "action": "Assess relationship score and vendor satisfaction",
                "responsible_role": "PROCUREMENT_ANALYST",
                "deliverable": "Relationship score update",
                "notes": "Log latest vendor relationship score in the platform",
            },
            {
                "milestone_offset_days": -120,
                "action": "Benchmark vendor pricing against market alternatives",
                "responsible_role": "PROCUREMENT_ANALYST",
                "deliverable": "Pricing benchmark report",
                "notes": "Use MARKET_BENCHMARK leverage tactic in negotiations",
            },
            {
                "milestone_offset_days": -90,
                "action": "Open renewal discussions with vendor account manager",
                "responsible_role": "PROCUREMENT_MANAGER",
                "deliverable": "Initial renewal proposal from vendor",
                "notes": None,
            },
            {
                "milestone_offset_days": -60,
                "action": "Counter-propose pricing using usage data and benchmark evidence",
                "responsible_role": "PROCUREMENT_MANAGER",
                "deliverable": "Counter-proposal document",
                "notes": "Use USAGE_DATA and BUDGET_CONSTRAINT leverage tactics",
            },
            {
                "milestone_offset_days": -30,
                "action": "Finalise renewal terms and legal review",
                "responsible_role": "LEGAL",
                "deliverable": "Approved renewal amendment",
                "notes": None,
            },
            {
                "milestone_offset_days": 0,
                "action": "Sign renewal; record outcome and lessons learned",
                "responsible_role": "PROCUREMENT_MANAGER",
                "deliverable": "Signed renewal; negotiation outcome record",
                "notes": None,
            },
        ],
    },
    {
        "scenario_type": "COMPETITIVE_BID",
        "playbook_name": "Competitive Bid Playbook",
        "description": (
            "Full competitive bid process when incumbent vendor is not delivering value "
            "or when BATNA strength is STRONG. Targets 20–35% cost reduction."
        ),
        "steps": [
            {
                "milestone_offset_days": -270,
                "action": "Confirm BATNA: validate alternative products can meet requirements",
                "responsible_role": "PROCUREMENT_ANALYST",
                "deliverable": "BATNA assessment report",
                "notes": "Use the platform BATNA score endpoint to confirm strength",
            },
            {
                "milestone_offset_days": -240,
                "action": "Notify incumbent of intent to run competitive process",
                "responsible_role": "PROCUREMENT_MANAGER",
                "deliverable": "Intent-to-bid letter",
                "notes": "Use INTENT_TO_NOT_RENEW leverage tactic",
            },
            {
                "milestone_offset_days": -210,
                "action": "Issue RFP to 3–4 alternative vendors",
                "responsible_role": "PROCUREMENT_MANAGER",
                "deliverable": "RFP with detailed scoring criteria",
                "notes": "Include coverage, SLA, pricing, and support criteria",
            },
            {
                "milestone_offset_days": -180,
                "action": "Evaluate RFP responses and shortlist to 2 finalists",
                "responsible_role": "PROCUREMENT_ANALYST",
                "deliverable": "Vendor evaluation scorecard",
                "notes": None,
            },
            {
                "milestone_offset_days": -150,
                "action": "Present competitive alternatives to incumbent; request best offer",
                "responsible_role": "PROCUREMENT_MANAGER",
                "deliverable": "Incumbent best-and-final offer",
                "notes": "Use COMPETITIVE_ALTERNATIVE leverage tactic",
            },
            {
                "milestone_offset_days": -120,
                "action": "Run finalist negotiations in parallel",
                "responsible_role": "PROCUREMENT_MANAGER",
                "deliverable": "Final bid comparison matrix",
                "notes": None,
            },
            {
                "milestone_offset_days": -90,
                "action": "Select preferred vendor; notify unsuccessful bidders",
                "responsible_role": "PROCUREMENT_MANAGER",
                "deliverable": "Award decision memo",
                "notes": None,
            },
            {
                "milestone_offset_days": -60,
                "action": "Legal contract negotiation with preferred vendor",
                "responsible_role": "LEGAL",
                "deliverable": "Executed contract draft",
                "notes": "Insist on MFN, termination-for-convenience, and price-protection clauses",
            },
            {
                "milestone_offset_days": -30,
                "action": "Plan parallel run and transition; serve notice on incumbent if switching",
                "responsible_role": "PROCUREMENT_ANALYST",
                "deliverable": "Transition plan",
                "notes": None,
            },
            {
                "milestone_offset_days": 0,
                "action": "Execute new contract; document outcome and lessons learned",
                "responsible_role": "PROCUREMENT_MANAGER",
                "deliverable": "Signed contract; negotiation outcome record",
                "notes": None,
            },
        ],
    },
]


# ─── NegotiationPlaybookService ──────────────────────────────────────────────


async def list_playbooks(
    session: AsyncSession,
    current_user: CurrentUser,
    *,
    limit: int = 50,
    offset: int = 0,
    search: str | None = None,
    scenario_type: str | None = None,
    is_template: bool | None = None,
    vendor_id: UUID | None = None,
):
    return await repo.list_playbooks_read(
        session, current_user.tenant_id,
        limit=limit, offset=offset,
        search=search, scenario_type=scenario_type, is_template=is_template, vendor_id=vendor_id,
    )


async def get_playbook(
    session: AsyncSession, playbook_id: UUID, current_user: CurrentUser
) -> NegotiationPlaybook:
    playbook = await repo.get_playbook_by_id(session, playbook_id, current_user.tenant_id)
    if not playbook:
        raise EntityNotFound("NegotiationPlaybook", playbook_id)
    return playbook


async def get_playbook_detail(
    session: AsyncSession, playbook_id: UUID, current_user: CurrentUser
) -> NegotiationPlaybookDetailRead:
    """Return a playbook enriched with vendor procurement and market intelligence."""
    from app.domains.vendors import service as vendor_service

    playbook_read = await repo.get_playbook_read(session, playbook_id, current_user.tenant_id)
    if not playbook_read:
        raise EntityNotFound("NegotiationPlaybook", playbook_id)
    playbook = await get_playbook(session, playbook_id, current_user)  # ORM for FK checks

    # Start with base playbook fields (vendor_name comes from JOIN in playbook_read)
    detail_data: dict = {
        "playbook_id": playbook_read.playbook_id,
        "tenant_id": playbook_read.tenant_id,
        "vendor_id": playbook_read.vendor_id,
        "vendor_name": playbook_read.vendor_name,
        "scenario_type": playbook_read.scenario_type,
        "playbook_name": playbook_read.playbook_name,
        "description": playbook_read.description,
        "is_template": playbook_read.is_template,
        "steps": playbook_read.steps,
        "is_active": playbook_read.is_active,
        "created_at": playbook_read.created_at,
        "updated_at": playbook_read.updated_at,
    }

    # Enrich with vendor intelligence when vendor_id is present
    if playbook.vendor_id:
        procurement_intel = await vendor_service.get_vendor_procurement_intel(
            session, playbook.vendor_id
        )
        if procurement_intel:
            detail_data["typical_discount_range_low"] = procurement_intel.typical_discount_range_low
            detail_data["typical_discount_range_high"] = procurement_intel.typical_discount_range_high
            detail_data["typical_annual_uplift_low"] = procurement_intel.typical_annual_uplift_low
            detail_data["typical_annual_uplift_high"] = procurement_intel.typical_annual_uplift_high
            detail_data["procurement_negotiation_leverage_notes"] = procurement_intel.procurement_negotiation_leverage_notes

        market_intel = await vendor_service.get_vendor_market_intel(
            session, playbook.vendor_id
        )
        if market_intel:
            detail_data["key_strengths"] = market_intel.key_strengths
            detail_data["key_limitations"] = market_intel.key_limitations
            detail_data["market_positioning"] = market_intel.market_positioning

        from app.domains.portfolio_insights import repository as pi_repo
        vendor_risk = await pi_repo.get_vendor_risk_score_by_vendor(
            session, current_user.tenant_id, playbook.vendor_id
        )
        if vendor_risk:
            detail_data["vendor_quadrant"] = vendor_risk.quadrant
            detail_data["vendor_switching_difficulty"] = vendor_risk.switching_difficulty
            detail_data["vendor_business_criticality"] = vendor_risk.business_criticality
            detail_data["vendor_final_risk_score"] = vendor_risk.final_score

            sd = vendor_risk.switching_difficulty
            if sd >= 70:
                detail_data["adjusted_batna_strength"] = "WEAK"
            elif sd >= 40:
                detail_data["adjusted_batna_strength"] = "MODERATE"
            else:
                detail_data["adjusted_batna_strength"] = "STRONG"

            discount_high = detail_data.get("typical_discount_range_high")
            if discount_high is not None:
                if sd >= 70:
                    detail_data["realistic_discount_target_pct"] = (
                        discount_high * Decimal("0.50")
                    ).quantize(Decimal("0.01"))
                elif sd >= 40:
                    detail_data["realistic_discount_target_pct"] = (
                        discount_high * Decimal("0.75")
                    ).quantize(Decimal("0.01"))
                else:
                    detail_data["realistic_discount_target_pct"] = discount_high

        # 5f: Post-cap rule — override realistic discount based on vendor pricing model mix.
        # Query vendor_products.pricing_model for the vendor; follow cross-domain boundary
        # rules by querying via repository layer rather than ORM traversal.
        from app.domains.vendors.models import VendorProduct
        vp_pm_result = await session.execute(
            select(VendorProduct.pricing_model)
            .where(
                VendorProduct.vendor_id == playbook.vendor_id,
                VendorProduct.deleted_at.is_(None),
                VendorProduct.pricing_model.is_not(None),
            )
        )
        vendor_pm_values = [row[0] for row in vp_pm_result.all()]

        if vendor_pm_values:
            if "EXCHANGE_REDISTRIBUTOR_FEE" in vendor_pm_values:
                # Exchange redistributor fees are non-negotiable: override to zero.
                detail_data["realistic_discount_target_pct"] = Decimal("0.00")
                existing_notes = detail_data.get("procurement_negotiation_leverage_notes") or ""
                suffix = (
                    " Note: exchange redistributor fees are non-negotiable with this vendor; "
                    "realistic discount target has been set to 0%."
                )
                detail_data["procurement_negotiation_leverage_notes"] = (
                    existing_notes.rstrip() + suffix if existing_notes else suffix.strip()
                )
            elif vendor_pm_values:
                # Determine dominant pricing model (most frequent across vendor's products).
                from collections import Counter
                dominant_pm = Counter(vendor_pm_values).most_common(1)[0][0]
                if dominant_pm == "HYBRID":
                    current_target = detail_data.get("realistic_discount_target_pct")
                    if current_target is not None:
                        detail_data["realistic_discount_target_pct"] = (
                            current_target * Decimal("0.40")
                        ).quantize(Decimal("0.01"))

    return NegotiationPlaybookDetailRead(**detail_data)


async def get_system_templates(
    session: AsyncSession, current_user: CurrentUser
):
    return await repo.get_system_templates_read(session, current_user.tenant_id)


async def create_playbook(
    session: AsyncSession,
    data: NegotiationPlaybookCreate,
    current_user: CurrentUser,
) -> NegotiationPlaybookRead | None:
    steps_raw = [s.model_dump() for s in data.steps]
    playbook = NegotiationPlaybook(
        tenant_id=current_user.tenant_id,
        vendor_id=data.vendor_id,
        scenario_type=data.scenario_type,
        playbook_name=data.playbook_name,
        description=data.description,
        is_template=data.is_template,
        steps=steps_raw,
    )
    playbook = await repo.create_playbook(session, playbook)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="negotiation_playbook.create",
        entity_type="NEGOTIATION_PLAYBOOK",
        entity_id=playbook.playbook_id,
        new_values=model_to_dict(playbook),
    )
    return await repo.get_playbook_read(session, playbook.playbook_id, current_user.tenant_id)


async def update_playbook(
    session: AsyncSession,
    playbook_id: UUID,
    data: NegotiationPlaybookUpdate,
    current_user: CurrentUser,
) -> NegotiationPlaybookRead | None:
    playbook = await get_playbook(session, playbook_id, current_user)
    old = model_to_dict(playbook)
    updates = data.model_dump(exclude_unset=True)
    if "steps" in updates and updates["steps"] is not None:
        updates["steps"] = [s.model_dump() if hasattr(s, "model_dump") else s for s in (data.steps or [])]
    if not updates:
        return await repo.get_playbook_read(session, playbook.playbook_id, current_user.tenant_id)
    playbook = await repo.update_playbook(session, playbook, updates)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="negotiation_playbook.update",
        entity_type="NEGOTIATION_PLAYBOOK",
        entity_id=playbook.playbook_id,
        old_values=old,
        new_values=model_to_dict(playbook),
    )
    return await repo.get_playbook_read(session, playbook.playbook_id, current_user.tenant_id)


async def delete_playbook(
    session: AsyncSession, playbook_id: UUID, current_user: CurrentUser
) -> None:
    playbook = await get_playbook(session, playbook_id, current_user)
    await repo.delete_playbook(session, playbook)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="negotiation_playbook.delete",
        entity_type="NEGOTIATION_PLAYBOOK",
        entity_id=playbook_id,
    )


async def instantiate_playbook(
    session: AsyncSession,
    playbook_id: UUID,
    contract_id: UUID,
    current_user: CurrentUser,
) -> InstantiatedPlaybookRead | None:
    """Persist a playbook instance applied to a contract.

    Snapshots all steps with computed action dates. The resulting record is a
    first-class entity that tracks execution progress over time.
    """
    from datetime import timedelta
    from app.domains.contracts.models import Contract
    from app.domains.negotiation.schemas import PlaybookStepSchema

    playbook = await get_playbook(session, playbook_id, current_user)

    contract_result = await session.execute(
        select(Contract).where(
            Contract.contract_id == contract_id,
            Contract.tenant_id == current_user.tenant_id,
            Contract.deleted_at.is_(None),
        )
    )
    contract = contract_result.scalar_one_or_none()
    if not contract:
        raise EntityNotFound("Contract", contract_id)

    end_date = contract.contract_end_date

    instance = InstantiatedPlaybook(
        tenant_id=current_user.tenant_id,
        playbook_id=playbook.playbook_id,
        contract_id=contract_id,
        playbook_name=playbook.playbook_name,
        scenario_type=playbook.scenario_type,
        contract_reference=contract.contract_reference,
        contract_end_date=end_date,
        status=PlaybookInstanceStatus.NOT_STARTED,
        created_by=current_user.user_id,
        updated_by=current_user.user_id,
    )

    for idx, raw_step in enumerate(playbook.steps or []):
        step = PlaybookStepSchema.model_validate(raw_step)
        instance.steps.append(
            InstantiatedPlaybookStep(
                tenant_id=current_user.tenant_id,
                step_order=idx,
                milestone_offset_days=step.milestone_offset_days,
                action_date=(
                    end_date + timedelta(days=step.milestone_offset_days)
                    if end_date else None
                ),
                action=step.action,
                responsible_role=step.responsible_role,
                deliverable=step.deliverable,
                notes=step.notes,
            )
        )

    saved = await repo.create_instantiated_playbook(session, instance)

    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="instantiated_playbook.create",
        entity_type="INSTANTIATED_PLAYBOOK",
        entity_id=saved.instantiated_playbook_id,
    )

    return await repo.get_instantiated_playbook_read(
        session, saved.instantiated_playbook_id, current_user.tenant_id
    )


async def get_instantiated_playbook(
    session: AsyncSession,
    instance_id: UUID,
    current_user: CurrentUser,
):
    result = await repo.get_instantiated_playbook_read(
        session, instance_id, current_user.tenant_id
    )
    if not result:
        raise EntityNotFound("InstantiatedPlaybook", instance_id)
    return result


async def list_instantiated_playbooks(
    session: AsyncSession,
    current_user: CurrentUser,
    *,
    limit: int = 50,
    offset: int = 0,
    contract_id: UUID | None = None,
    playbook_id: UUID | None = None,
    status: str | None = None,
):
    return await repo.list_instantiated_playbooks_read(
        session,
        current_user.tenant_id,
        limit=limit,
        offset=offset,
        contract_id=contract_id,
        playbook_id=playbook_id,
        status=status,
    )


async def get_instantiated_playbooks_by_contract(
    session: AsyncSession,
    contract_id: UUID,
    current_user: CurrentUser,
):
    return await repo.get_instantiated_playbooks_by_contract_read(
        session, current_user.tenant_id, contract_id
    )


async def get_instantiated_playbooks_by_playbook(
    session: AsyncSession,
    playbook_id: UUID,
    current_user: CurrentUser,
):
    items, _ = await repo.list_instantiated_playbooks_read(
        session, current_user.tenant_id, playbook_id=playbook_id
    )
    return items


async def update_instantiated_step(
    session: AsyncSession,
    instance_id: UUID,
    step_index: int,
    body: InstantiatedPlaybookStepUpdate,
    current_user: CurrentUser,
) -> InstantiatedPlaybookRead | None:
    """Update a step's completion state and outcome.

    Auto-sets completed_at/completed_by when is_completed transitions to True.
    Auto-clears them when toggled back to False. Recomputes parent status.
    """
    from datetime import datetime, timezone

    instance = await get_instantiated_playbook(session, instance_id, current_user)

    step = await repo.get_instantiated_step(
        session, instance_id, step_index, current_user.tenant_id
    )
    if not step:
        raise EntityNotFound("InstantiatedPlaybookStep", f"{instance_id}/step/{step_index}")

    updates: dict = {}
    data = body.model_dump(exclude_unset=True)

    if "is_completed" in data:
        new_completed = data["is_completed"]
        if new_completed and not step.is_completed:
            updates["is_completed"] = True
            updates["completed_at"] = datetime.now(timezone.utc)
            updates["completed_by"] = current_user.user_id
        elif not new_completed and step.is_completed:
            updates["is_completed"] = False
            updates["completed_at"] = None
            updates["completed_by"] = None

    if "outcome" in data:
        updates["outcome"] = data["outcome"]
    if "outcome_rating" in data:
        updates["outcome_rating"] = data["outcome_rating"]

    if updates:
        await repo.update_instantiated_step(session, step, updates)

    # Recompute parent status
    await session.refresh(instance)
    completed_count = sum(1 for s in instance.steps if s.is_completed)
    total_count = len(instance.steps)

    if completed_count == 0:
        new_status = PlaybookInstanceStatus.NOT_STARTED
    elif completed_count >= total_count:
        new_status = PlaybookInstanceStatus.COMPLETED
    else:
        new_status = PlaybookInstanceStatus.IN_PROGRESS

    if instance.status != new_status:
        instance.status = new_status
        instance.updated_by = current_user.user_id
        await session.flush()

    await session.refresh(instance)
    return await repo.get_instantiated_playbook_read(
        session, instance_id, current_user.tenant_id
    )


# ─── NegotiationIntelligenceService ──────────────────────────────────────────


async def list_events_for_scenario(
    session: AsyncSession,
    current_user: CurrentUser,
    scenario_id: UUID,
):
    """Return negotiation events linked to a specific scenario via linked_scenario_id."""
    from sqlalchemy.orm import aliased
    from app.domains.contracts.models import Contract  # cross-domain JOIN dependency
    from app.domains.tenants.models import UserAccount  # cross-domain JOIN dependency
    from app.domains.vendors.models import Vendor, VendorContact  # cross-domain JOIN dependency
    Conductor = aliased(UserAccount, name="conductor")
    stmt = (
        select(
            NegotiationEvent,
            Contract.contract_reference.label("contract_reference"),
            Vendor.vendor_name.label("vendor_name"),
            Conductor.full_name.label("conducted_by_name"),
            VendorContact.contact_name.label("vendor_contact_name"),
        )
        .outerjoin(Contract, NegotiationEvent.contract_id == Contract.contract_id)
        .outerjoin(Vendor, Contract.vendor_id == Vendor.vendor_id)
        .outerjoin(Conductor, NegotiationEvent.conducted_by == Conductor.user_id)
        .outerjoin(VendorContact, NegotiationEvent.vendor_contact_id == VendorContact.contact_id)
        .where(
            NegotiationEvent.tenant_id == current_user.tenant_id,
            NegotiationEvent.linked_scenario_id == scenario_id,
            NegotiationEvent.deleted_at.is_(None),
        )
        .order_by(NegotiationEvent.event_date.desc())
    )
    from app.domains.negotiation.repository import _event_to_read
    rows = (await session.execute(stmt)).all()
    return [_event_to_read(row) for row in rows]


async def list_events(
    session: AsyncSession,
    current_user: CurrentUser,
    contract_id: UUID,
    *,
    limit: int = 50,
    offset: int = 0,
):
    return await repo.list_events_read(
        session, current_user.tenant_id, contract_id, limit=limit, offset=offset
    )


async def get_event(
    session: AsyncSession, event_id: UUID, current_user: CurrentUser
) -> NegotiationEvent:
    event = await repo.get_event_by_id(session, event_id, current_user.tenant_id)
    if not event:
        raise EntityNotFound("NegotiationEvent", event_id)
    return event


async def create_event(
    session: AsyncSession,
    contract_id: UUID,
    data: NegotiationEventCreate,
    current_user: CurrentUser,
) -> NegotiationEventRead | None:
    from app.domains.contracts.models import Contract
    from app.domains.vendors import service as vendor_service

    # Guard: contract must belong to the current tenant.
    contract_result = await session.execute(
        select(Contract).where(
            Contract.contract_id == contract_id,
            Contract.tenant_id == current_user.tenant_id,
            Contract.deleted_at.is_(None),
        )
    )
    contract = contract_result.scalar_one_or_none()
    if not contract:
        raise EntityNotFound("Contract", contract_id)

    # Guard: vendor_contact_id must belong to the current tenant to prevent
    # cross-tenant data leakage via the selectin-loaded vendor_contact relationship.
    if data.vendor_contact_id is not None:
        # Raises EntityNotFound if contact doesn't exist or belongs to another tenant
        await vendor_service.get_vendor_contact(session, data.vendor_contact_id, current_user)

    # Auto-select primary contact when vendor_contact_id is not provided
    # and the contract has an associated vendor.
    event_data = data.model_dump()
    if data.vendor_contact_id is None and contract.vendor_id is not None:
        primary_contact = await vendor_service.get_primary_contact(
            session, contract.vendor_id, current_user
        )
        if primary_contact:
            event_data["vendor_contact_id"] = primary_contact.contact_id

    # 5a: Auto-inject pricing_model_code / license_structure_code from active subscriptions.
    # If ALL active subscriptions share exactly one distinct non-null value, silently default
    # the field. Multiple distinct values → leave as None (don't guess).
    from app.domains.contracts.models import Subscription
    subs_result = await session.execute(
        select(Subscription).where(
            Subscription.contract_id == contract_id,
            Subscription.tenant_id == current_user.tenant_id,
            Subscription.deleted_at.is_(None),
        )
    )
    active_subs = subs_result.scalars().all()

    if event_data.get("pricing_model_code") is None:
        distinct_pm = {s.pricing_model for s in active_subs if s.pricing_model is not None}
        if len(distinct_pm) == 1:
            event_data["pricing_model_code"] = next(iter(distinct_pm))

    if event_data.get("license_structure_code") is None:
        distinct_ls = {s.license_structure for s in active_subs if s.license_structure is not None}
        if len(distinct_ls) == 1:
            event_data["license_structure_code"] = next(iter(distinct_ls))

    event = NegotiationEvent(
        tenant_id=current_user.tenant_id,
        contract_id=contract_id,
        conducted_by=current_user.user_id,
        **event_data,
    )
    event = await repo.create_event(session, event)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="negotiation_event.create",
        entity_type="NEGOTIATION_EVENT",
        entity_id=event.event_id,
        new_values=model_to_dict(event),
    )
    return await repo.get_event_read(session, event.event_id, current_user.tenant_id)


async def delete_event(
    session: AsyncSession,
    event_id: UUID,
    contract_id: UUID,
    current_user: CurrentUser,
) -> None:
    event = await get_event(session, event_id, current_user)
    if event.contract_id != contract_id:
        raise EntityNotFound("NegotiationEvent", event_id)
    await repo.delete_event(session, event)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="negotiation_event.delete",
        entity_type="NEGOTIATION_EVENT",
        entity_id=event_id,
        old_values=model_to_dict(event),
    )


async def update_event(
    session: AsyncSession,
    event_id: UUID,
    contract_id: UUID,
    data: NegotiationEventUpdate,
    current_user: CurrentUser,
) -> NegotiationEventRead | None:
    event = await get_event(session, event_id, current_user)
    if event.contract_id != contract_id:
        raise EntityNotFound("NegotiationEvent", event_id)
    old = model_to_dict(event)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return await repo.get_event_read(session, event.event_id, current_user.tenant_id)
    event = await repo.update_event(session, event, updates)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="negotiation_event.update",
        entity_type="NEGOTIATION_EVENT",
        entity_id=event.event_id,
        old_values=old,
        new_values=model_to_dict(event),
    )
    return await repo.get_event_read(session, event.event_id, current_user.tenant_id)


async def list_outcomes(
    session: AsyncSession,
    current_user: CurrentUser,
    contract_id: UUID,
    *,
    limit: int = 50,
    offset: int = 0,
):
    return await repo.list_outcomes_read(
        session, current_user.tenant_id, contract_id, limit=limit, offset=offset
    )


async def get_outcome(
    session: AsyncSession, outcome_id: UUID, current_user: CurrentUser
) -> NegotiationOutcome:
    outcome = await repo.get_outcome_by_id(session, outcome_id, current_user.tenant_id)
    if not outcome:
        raise EntityNotFound("NegotiationOutcome", outcome_id)
    return outcome


async def create_outcome(
    session: AsyncSession,
    contract_id: UUID,
    data: NegotiationOutcomeCreate,
    current_user: CurrentUser,
) -> NegotiationOutcomeRead | None:
    from app.domains.contracts.models import Contract

    # Guard: contract must belong to the current tenant.
    contract_result = await session.execute(
        select(Contract).where(
            Contract.contract_id == contract_id,
            Contract.tenant_id == current_user.tenant_id,
            Contract.deleted_at.is_(None),
        )
    )
    if not contract_result.scalar_one_or_none():
        raise EntityNotFound("Contract", contract_id)

    outcome_data = data.model_dump()

    # §2.1: When pricing_model_at_start != pricing_model_agreed a structural
    # reprice occurred, making discount_from_ask_pct semantically meaningless.
    # Null it out so stale percentage values are never persisted against a
    # changed pricing model.
    pm_start = outcome_data.get("pricing_model_at_start")
    pm_agreed = outcome_data.get("pricing_model_agreed")
    if (
        pm_start is not None
        and pm_agreed is not None
        and pm_start != pm_agreed
        and outcome_data.get("discount_from_ask_pct") is not None
    ):
        outcome_data["discount_from_ask_pct"] = None

    outcome = NegotiationOutcome(
        tenant_id=current_user.tenant_id,
        contract_id=contract_id,
        conducted_by=current_user.user_id,
        **outcome_data,
    )
    outcome = await repo.create_outcome(session, outcome)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="negotiation_outcome.create",
        entity_type="NEGOTIATION_OUTCOME",
        entity_id=outcome.outcome_id,
        new_values=model_to_dict(outcome),
    )
    return await repo.get_outcome_read(session, outcome.outcome_id, current_user.tenant_id)



async def get_vendor_negotiation_summary(
    session: AsyncSession,
    vendor_id: UUID,
    current_user: CurrentUser,
) -> VendorNegotiationSummary:
    """Summarise all negotiation outcomes for a vendor."""
    from app.domains.vendors import service as vendor_service

    vendor_ref = await vendor_service.get_vendor_identity(session, vendor_id)
    if not vendor_ref:
        raise EntityNotFound("Vendor", vendor_id)

    outcomes_read = await repo.get_vendor_negotiation_outcomes_read(
        session, current_user.tenant_id, vendor_id
    )
    outcomes_orm = await repo.get_vendor_negotiation_outcomes(
        session, current_user.tenant_id, vendor_id
    )
    vendor_name = vendor_ref.vendor_name
    total = len(outcomes_read)
    discounts = [
        float(o.discount_from_ask_pct)
        for o in outcomes_orm
        if o.discount_from_ask_pct is not None
    ]
    avg_discount = sum(discounts) / len(discounts) if discounts else None
    best_discount = max(discounts) if discounts else None

    # Bug 24 fix: rank tactics by success rate (EXCELLENT/GOOD outcomes), not raw frequency
    tactic_total: dict[str, int] = {}
    tactic_wins: dict[str, int] = {}
    for o in outcomes_orm:
        rating = o.outcome_rating.value if hasattr(o.outcome_rating, "value") else o.outcome_rating
        is_win = rating in (OutcomeAssessment.EXCELLENT.value, OutcomeAssessment.GOOD.value)
        for t in (o.tactics_used or []):
            tactic_total[t] = tactic_total.get(t, 0) + 1
            if is_win:
                tactic_wins[t] = tactic_wins.get(t, 0) + 1
    # Success rate = wins / total; break ties by total count
    most_effective = sorted(
        tactic_total,
        key=lambda x: (tactic_wins.get(x, 0) / tactic_total[x], tactic_total[x]),
        reverse=True,
    )[:3]

    # 5d: avg_discount_by_pricing_model — group outcomes by pricing_model_at_start.
    # Skip outcomes where pricing_model_at_start is None.
    pm_discount_groups: dict[str, list[float]] = {}
    for o in outcomes_orm:
        if o.pricing_model_at_start is not None and o.discount_from_ask_pct is not None:
            pm_discount_groups.setdefault(o.pricing_model_at_start, []).append(
                float(o.discount_from_ask_pct)
            )
    avg_discount_by_pricing_model: dict[str, float] = {
        pm: round(sum(vals) / len(vals), 1)
        for pm, vals in pm_discount_groups.items()
    }

    return VendorNegotiationSummary(
        vendor_id=vendor_id,
        vendor_name=vendor_name,
        total_negotiations=total,
        avg_discount_from_ask_pct=avg_discount,
        best_discount_from_ask_pct=best_discount,
        most_effective_tactics=most_effective,
        outcomes=outcomes_read,
        avg_discount_by_pricing_model=avg_discount_by_pricing_model,
    )


async def compute_batna_score(
    session: AsyncSession,
    contract_id: UUID,
    current_user: CurrentUser,
) -> BatnaScoreRead:
    """Compute BATNA strength for a contract.

    Factors considered:
    - Number of viable alternatives (other subscriptions with overlap)
    - Highest overlap score with alternatives
    - Lock-in contract clauses (termination restrictions)
    - Switching cost estimates from SubscriptionDependency
    - High-criticality dependency flag
    """
    from app.domains.contracts.models import Contract, ContractClause, Subscription, SubscriptionDependency
    from app.domains.overlaps.models import OverlapAnalysis

    # Fetch contract
    contract_result = await session.execute(
        select(Contract).where(
            Contract.contract_id == contract_id,
            Contract.tenant_id == current_user.tenant_id,
            Contract.deleted_at.is_(None),
        )
    )
    contract = contract_result.scalar_one_or_none()
    if not contract:
        raise EntityNotFound("Contract", contract_id)

    # Collect product IDs under this contract
    product_ids = [sub.product_id for sub in (contract.subscriptions or [])]

    # Count viable alternatives via overlap analyses
    viable_count = 0
    max_overlap_score: float | None = None
    if product_ids:
        # or_ already imported at module level
        overlap_result = await session.execute(
            select(OverlapAnalysis).where(
                OverlapAnalysis.tenant_id == current_user.tenant_id,
                or_(
                    OverlapAnalysis.product_a_id.in_(product_ids),
                    OverlapAnalysis.product_b_id.in_(product_ids),
                ),
            )
        )
        overlaps = overlap_result.scalars().all()
        viable_count = len(overlaps)
        if overlaps:
            max_overlap_score = float(max(o.composite_overlap_score for o in overlaps))

    # Check for lock-in clauses (AUTO_RENEWAL, VOLUME_COMMITMENT, EXCLUSIVITY)
    lock_in_types = {
        ClauseType.AUTO_RENEWAL,
        ClauseType.VOLUME_COMMITMENT,
        ClauseType.EXCLUSIVITY,
    }
    clause_result = await session.execute(
        select(ContractClause).where(
            ContractClause.contract_id == contract_id,
            ContractClause.tenant_id == current_user.tenant_id,
            ContractClause.deleted_at.is_(None),
            ContractClause.clause_type.in_([c.value for c in lock_in_types]),
        )
    )
    lock_in_clauses = clause_result.scalars().all()
    has_lock_in = len(lock_in_clauses) > 0

    # Switching cost from dependencies + usage dependency level
    total_switching_cost: Decimal | None = None
    has_high_dependency = False
    avg_utilisation_pct: float | None = None
    sub_ids: list = []  # initialised here; populated below if product_ids is non-empty
    if product_ids:
        sub_result = await session.execute(
            select(Subscription).where(
                Subscription.contract_id == contract_id,
                Subscription.tenant_id == current_user.tenant_id,
                Subscription.deleted_at.is_(None),
            )
        )
        subscriptions = sub_result.scalars().all()
        sub_ids = [s.subscription_id for s in subscriptions]
        if sub_ids:
            dep_result = await session.execute(
                select(SubscriptionDependency).where(
                    SubscriptionDependency.subscription_id.in_(sub_ids),
                    SubscriptionDependency.tenant_id == current_user.tenant_id,
                )
            )
            dependencies = dep_result.scalars().all()
            costs = [
                d.switchover_cost_estimate
                for d in dependencies
                if d.switchover_cost_estimate is not None
            ]
            if costs:
                total_switching_cost = sum(costs)
            has_high_dependency = any(
                d.criticality == "MISSION_CRITICAL" for d in dependencies
            )

            # Usage dependency level: query avg utilisation_pct across subscriptions.
            # Low utilisation = easy to walk away (stronger BATNA).
            # High utilisation = users rely on the product (weaker BATNA).
            from app.domains.usage.models import UsageRecord
            util_result = await session.execute(
                select(func.avg(UsageRecord.utilisation_pct)).where(
                    UsageRecord.subscription_id.in_(sub_ids),
                    UsageRecord.tenant_id == current_user.tenant_id,
                    UsageRecord.utilisation_pct.is_not(None),
                )
            )
            raw_avg = util_result.scalar_one_or_none()
            if raw_avg is not None:
                avg_utilisation_pct = float(raw_avg)

    # Load tenant config for thresholds (getattr fallback until columns exist)
    config = await get_configuration(session, current_user.tenant_id)
    switching_cost_cap = float(getattr(config, 'batna_switching_cost_cap', None) or 500_000)
    utilisation_low_threshold = float(getattr(config, 'batna_utilisation_low_pct', None) or 30.0)
    utilisation_high_threshold = float(getattr(config, 'batna_utilisation_high_pct', None) or 70.0)
    strength_strong_threshold = float(getattr(config, 'batna_strength_strong', None) or 55)
    strength_moderate_threshold = float(getattr(config, 'batna_strength_moderate', None) or 25)

    # Phase 4: Load vendor risk score for quadrant-aware BATNA adjustment
    vendor_risk = None
    from app.domains.portfolio_insights import repository as pi_repo
    # Get vendor_id from contract
    from sqlalchemy import text as _text
    vendor_row = await session.execute(
        _text("SELECT vendor_id FROM contracts WHERE contract_id = CAST(:cid AS uuid)")
        .bindparams(cid=str(contract_id))
    )
    vr = vendor_row.mappings().first()
    if vr is not None:
        vendor_risk = await pi_repo.get_vendor_risk_score_by_vendor(
            session, current_user.tenant_id, vr["vendor_id"]
        )

    # Score computation (0–100, higher = stronger BATNA)
    score = 0.0

    # Alternatives factor (0–40 points): more alternatives = stronger
    alt_points = min(viable_count * 10.0, 40.0)
    score += alt_points

    # Overlap score factor (0–20 points): high overlap with alternative = stronger
    # composite_overlap_score is stored as 0–100 (percentage), so divide by 100 first
    if max_overlap_score is not None:
        score += (max_overlap_score / 100.0) * 20.0

    # Lock-in penalty (−20 points)
    if has_lock_in:
        score -= 20.0

    # Switching cost penalty (0 to −20 points, capped)
    if total_switching_cost is not None and total_switching_cost > 0:
        penalty = min(float(total_switching_cost) / switching_cost_cap * 20.0, 20.0)
        score -= penalty

    # High dependency penalty (−10 points)
    if has_high_dependency:
        score -= 10.0

    # Usage dependency factor (−10 to +10 points):
    #   <30% utilisation → underused, low switching cost → +10
    #   >70% utilisation → heavily used, risky to exit   → −10
    #   No data         → neutral (0)
    if avg_utilisation_pct is not None:
        if avg_utilisation_pct < utilisation_low_threshold:
            score += 10.0
        elif avg_utilisation_pct > utilisation_high_threshold:
            score -= 10.0

    # Initialise rationale list here so the pricing-model block (5b) below can
    # append to it before the main narrative section builds further entries.
    rationale_parts: list[str] = [
        f"{viable_count} viable alternative(s) identified via overlap analysis.",
    ]

    # 5b: Pricing Model Complexity Factor (range: -8 to +5 points)
    # Load distinct pricing_model values from the contract's subscriptions.
    pricing_model_codes: list[str] = []
    pricing_model_complexity_modifier = 0.0
    pricing_model_rationale: str | None = None
    if sub_ids:
        pm_result = await session.execute(
            select(Subscription.pricing_model)
            .where(
                Subscription.subscription_id.in_(sub_ids),
                Subscription.tenant_id == current_user.tenant_id,
                Subscription.pricing_model.is_not(None),
            )
            .distinct()
        )
        pricing_model_codes = sorted([row[0] for row in pm_result.all()])
        pm_set = set(pricing_model_codes)

        if pm_set & {"HYBRID", "EXCHANGE_REDISTRIBUTOR_FEE"}:
            pricing_model_complexity_modifier = -8.0
            pricing_model_rationale = (
                "Pricing model complexity penalty (-8 pts): HYBRID or exchange redistributor "
                "fee structure makes alternative comparison and negotiation significantly harder."
            )
        elif "BUNDLED" in pm_set:
            pricing_model_complexity_modifier = -5.0
            pricing_model_rationale = (
                "Pricing model complexity penalty (-5 pts): bundled pricing obscures per-component "
                "cost, reducing negotiation leverage."
            )
        elif pm_set and pm_set <= {"USAGE_BASED", "PER_API_CALL"}:
            pricing_model_complexity_modifier = 5.0
            pricing_model_rationale = (
                "Pricing model complexity bonus (+5 pts): usage-based / per-API-call structure "
                "enables precise cost benchmarking and strengthens BATNA."
            )

    score += pricing_model_complexity_modifier
    if pricing_model_rationale:
        rationale_parts.append(pricing_model_rationale)

    # Phase 4: Quadrant-aware BATNA adjustments
    vendor_quadrant = vendor_risk.quadrant if vendor_risk else None
    if vendor_quadrant == "STRATEGIC_LOCKIN":
        # Hardest to exit — maximum penalty
        score -= 15.0
    elif vendor_quadrant == "REPLACEABLE_CRITICAL":
        # Critical but has alternatives — moderate penalty
        score -= 5.0
    elif vendor_quadrant == "LOW_PRIORITY":
        # Low criticality, high switching cost — easier walk-away on value grounds
        score += 10.0
    # NON_CRITICAL: neutral, no adjustment

    # Normalize to 0–100
    score = max(0.0, min(score, 100.0))

    # Map to BatnaStrength
    if score >= strength_strong_threshold:
        strength = BatnaStrength.STRONG
    elif score >= strength_moderate_threshold:
        strength = BatnaStrength.MODERATE
    else:
        strength = BatnaStrength.WEAK

    if max_overlap_score is not None:
        rationale_parts.append(f"Highest overlap score: {max_overlap_score:.0f}%.")
    if has_lock_in:
        rationale_parts.append("Lock-in clause detected (auto-renewal/volume/exclusivity).")
    if total_switching_cost:
        rationale_parts.append(f"Estimated switching cost: {total_switching_cost:,.0f}.")
    if has_high_dependency:
        rationale_parts.append("Mission-critical dependency detected.")
    if avg_utilisation_pct is not None:
        util_label = (
            "low – easy to exit"
            if avg_utilisation_pct < 30.0
            else "high – dependency risk"
            if avg_utilisation_pct > 70.0
            else "moderate"
        )
        rationale_parts.append(
            f"Average utilisation: {avg_utilisation_pct:.0f}% ({util_label})."
        )
    if vendor_quadrant == "STRATEGIC_LOCKIN":
        rationale_parts.append("Vendor classified as Strategic Lock-in — walk-away leverage is minimal.")
    elif vendor_quadrant == "REPLACEABLE_CRITICAL":
        rationale_parts.append("Vendor is critical but alternatives exist — negotiate from position of informed pressure.")
    elif vendor_quadrant == "LOW_PRIORITY":
        rationale_parts.append("Vendor is low priority — exit is feasible if terms are unfavourable.")

    return BatnaScoreRead(
        contract_id=contract_id,
        batna_score=round(score, 1),
        batna_strength=strength,
        viable_alternatives_count=viable_count,
        overlap_score=max_overlap_score,
        has_lock_in_clause=has_lock_in,
        switching_cost_estimate=total_switching_cost,
        has_high_dependency=has_high_dependency,
        avg_utilisation_pct=avg_utilisation_pct,
        rationale=" ".join(rationale_parts),
        vendor_quadrant=vendor_quadrant,
        vendor_business_criticality=vendor_risk.business_criticality if vendor_risk else None,
        vendor_final_risk_score=vendor_risk.final_score if vendor_risk else None,
        pricing_model_codes=pricing_model_codes,
    )


async def get_leverage_tactic_effectiveness(
    session: AsyncSession,
    current_user: CurrentUser,
    pricing_model: str | None = None,
) -> LeverageEffectivenessRead:
    """Compute success rate of each leverage tactic across all outcomes.

    When pricing_model is provided, only outcomes whose pricing_model_at_start
    matches that value are included, enabling per-pricing-model benchmarking.
    """
    outcomes = await repo.get_all_outcomes_for_tenant(session, current_user.tenant_id)

    if pricing_model is not None:
        outcomes = [o for o in outcomes if o.pricing_model_at_start == pricing_model]

    tactic_uses: dict[str, int] = {}
    tactic_wins: dict[str, int] = {}

    for outcome in outcomes:
        is_win = outcome.outcome_rating in (
            OutcomeAssessment.EXCELLENT, OutcomeAssessment.GOOD
        )
        for tactic in (outcome.tactics_used or []):
            tactic_uses[tactic] = tactic_uses.get(tactic, 0) + 1
            if is_win:
                tactic_wins[tactic] = tactic_wins.get(tactic, 0) + 1

    tactic_stats = [
        LeverageTacticStat(
            tactic=tactic,
            times_used=uses,
            excellent_or_good_count=tactic_wins.get(tactic, 0),
            success_rate_pct=round(tactic_wins.get(tactic, 0) / uses * 100, 1),
        )
        for tactic, uses in sorted(tactic_uses.items(), key=lambda x: -x[1])
    ]

    discounts = [
        float(o.discount_from_ask_pct)
        for o in outcomes
        if o.discount_from_ask_pct is not None
    ]
    avg_discount = round(sum(discounts) / len(discounts), 1) if discounts else None

    return LeverageEffectivenessRead(
        tenant_id=current_user.tenant_id,
        avg_discount_pct=avg_discount,
        tactics=tactic_stats,
    )


async def get_renewal_decision_pack(
    session: AsyncSession,
    contract_id: UUID,
    current_user: CurrentUser,
) -> RenewalDecisionPackRead:
    """Aggregate all relevant data for a contract renewal decision."""
    from app.domains.contracts.models import Contract
    from app.domains.vendors import service as vendor_service
    from app.domains.overlaps.models import OverlapAnalysis
    from app.domains.scenarios.models import OptimisationScenario, ScenarioAction

    # Fetch contract
    contract_result = await session.execute(
        select(Contract).where(
            Contract.contract_id == contract_id,
            Contract.tenant_id == current_user.tenant_id,
            Contract.deleted_at.is_(None),
        )
    )
    contract = contract_result.scalar_one_or_none()
    if not contract:
        raise EntityNotFound("Contract", contract_id)

    product_ids = [sub.product_id for sub in (contract.subscriptions or [])]
    sub_ids = [sub.subscription_id for sub in (contract.subscriptions or [])]

    # 5c: Collect distinct pricing_model and license_structure values from subscriptions.
    subscription_pricing_models: list[str] = []
    subscription_license_structures: list[str] = []
    if sub_ids:
        from app.domains.contracts.models import Subscription as _Subscription
        pm_ls_result = await session.execute(
            select(_Subscription.pricing_model, _Subscription.license_structure)
            .where(
                _Subscription.subscription_id.in_(sub_ids),
                _Subscription.tenant_id == current_user.tenant_id,
                _Subscription.deleted_at.is_(None),
            )
        )
        pm_ls_rows = pm_ls_result.all()
        subscription_pricing_models = sorted({
            row[0] for row in pm_ls_rows if row[0] is not None
        })
        subscription_license_structures = sorted({
            row[1] for row in pm_ls_rows if row[1] is not None
        })

    # Fetch vendor name via cross-domain service (vendor_name was removed from Contract in prior session)
    vendor_identity = await vendor_service.get_vendor_identity(session, contract.vendor_id)
    contract_vendor_name: str | None = vendor_identity.vendor_name if vendor_identity else None

    # Latest relationship score for vendor (cross-domain service call)
    latest_score = await vendor_service.get_latest_vendor_relationship_score(
        session, contract.vendor_id, current_user.tenant_id
    )

    # Count overlaps involving this contract's products
    overlap_count = 0
    if product_ids:
        overlap_count_result = await session.execute(
            select(func.count()).select_from(OverlapAnalysis).where(
                OverlapAnalysis.tenant_id == current_user.tenant_id,
                or_(
                    OverlapAnalysis.product_a_id.in_(product_ids),
                    OverlapAnalysis.product_b_id.in_(product_ids),
                ),
            )
        )
        overlap_count = overlap_count_result.scalar_one()

    # Count distinct scenarios that have at least one action targeting this contract's subscriptions
    scenario_count = 0
    if sub_ids:
        scenario_count_result = await session.execute(
            select(func.count(distinct(OptimisationScenario.scenario_id)))
            .select_from(OptimisationScenario)
            .join(ScenarioAction, ScenarioAction.scenario_id == OptimisationScenario.scenario_id)
            .where(
                OptimisationScenario.tenant_id == current_user.tenant_id,
                ScenarioAction.subscription_id.in_(sub_ids),
            )
        )
        scenario_count = scenario_count_result.scalar_one()

    # Negotiation events count + recent events
    event_count = await repo.count_events_for_contract(
        session, current_user.tenant_id, contract_id
    )
    recent_events = await repo.get_recent_events_read(
        session, current_user.tenant_id, contract_id, limit=5
    )

    # Latest outcome
    latest_outcome_orm = await repo.get_latest_outcome_for_contract(
        session, current_user.tenant_id, contract_id
    )
    latest_outcome = (
        await repo.get_outcome_read(session, latest_outcome_orm.outcome_id, current_user.tenant_id)
        if latest_outcome_orm else None
    )

    # BATNA score
    try:
        batna = await compute_batna_score(session, contract_id, current_user)
    except Exception:
        batna = None

    return RenewalDecisionPackRead(
        contract_id=contract_id,
        vendor_id=contract.vendor_id,
        vendor_name=contract_vendor_name,
        contract_reference=contract.contract_reference,
        annual_contract_value=contract.annual_contract_value,
        contract_end_date=contract.contract_end_date,
        notice_deadline_date=contract.notice_deadline_date,
        latest_relationship_score=latest_score.overall_score if latest_score else None,
        strategic_importance=latest_score.strategic_importance if latest_score else None,
        overlap_count=overlap_count,
        scenario_count=scenario_count,
        negotiation_event_count=event_count,
        latest_outcome=latest_outcome,
        batna=batna,
        recent_events=recent_events,
        subscription_pricing_models=subscription_pricing_models,
        subscription_license_structures=subscription_license_structures,
    )


# ─── System Template Seeding ─────────────────────────────────────────────────


async def seed_system_playbooks_for_tenant(
    session: AsyncSession,
    tenant_id: UUID,
) -> None:
    """Create the 3 built-in negotiation playbook templates for a new tenant.

    Called automatically inside create_tenant_admin so every tenant starts
    with Vendor Consolidation, Standard Renewal, and Competitive Bid playbooks
    available without requiring a manual seed script run.

    Idempotent: skips any template that already exists for the tenant
    (identified by playbook_name + is_template=True).
    """
    for template_data in SYSTEM_PLAYBOOK_TEMPLATES:
        existing_result = await session.execute(
            select(NegotiationPlaybook).where(
                NegotiationPlaybook.tenant_id == tenant_id,
                NegotiationPlaybook.playbook_name == template_data["playbook_name"],
                NegotiationPlaybook.is_template.is_(True),
            )
        )
        if existing_result.scalar_one_or_none():
            continue  # already seeded for this tenant

        playbook = NegotiationPlaybook(
            tenant_id=tenant_id,
            vendor_id=None,
            scenario_type=template_data["scenario_type"],
            playbook_name=template_data["playbook_name"],
            description=template_data["description"],
            is_template=True,
            steps=template_data["steps"],
            is_active=True,
        )
        await repo.create_playbook(session, playbook)
