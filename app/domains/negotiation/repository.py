"""Repository layer for NegotiationPlaybook, NegotiationEvent, NegotiationOutcome.

All SQL lives here.
"""

from decimal import Decimal
from uuid import UUID

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.domains.contracts.models import Contract  # cross-domain JOIN dependency
from app.domains.negotiation.models import (
    InstantiatedPlaybook,
    InstantiatedPlaybookStep,
    NegotiationEvent,
    NegotiationOutcome,
    NegotiationPlaybook,
)
from app.domains.negotiation.schemas import (
    InstantiatedPlaybookRead,
    InstantiatedPlaybookStepRead,
    InstantiatedPlaybookSummaryRead,
    NegotiationEventRead,
    NegotiationOutcomeRead,
    NegotiationPlaybookRead,
)
from app.domains.tenants.models import UserAccount  # cross-domain JOIN dependency
from app.domains.vendors.models import Vendor, VendorContact, VendorProduct  # cross-domain JOIN dependency


# ─── NegotiationPlaybook ─────────────────────────────────────────────────────


async def list_playbooks(
    session: AsyncSession,
    tenant_id: UUID,
    *,
    limit: int = 50,
    offset: int = 0,
    search: str | None = None,
    scenario_type: str | None = None,
    is_template: bool | None = None,
    vendor_id: UUID | None = None,
) -> tuple[list[NegotiationPlaybook], int]:
    base = select(NegotiationPlaybook).where(
        NegotiationPlaybook.tenant_id == tenant_id,
        NegotiationPlaybook.is_active.is_(True),
    )
    count_q = select(func.count()).select_from(NegotiationPlaybook).where(
        NegotiationPlaybook.tenant_id == tenant_id,
        NegotiationPlaybook.is_active.is_(True),
    )

    if search:
        pattern = f"%{search}%"
        base = base.where(NegotiationPlaybook.playbook_name.ilike(pattern))
        count_q = count_q.where(NegotiationPlaybook.playbook_name.ilike(pattern))

    if scenario_type:
        base = base.where(NegotiationPlaybook.scenario_type == scenario_type)
        count_q = count_q.where(NegotiationPlaybook.scenario_type == scenario_type)

    if is_template is not None:
        base = base.where(NegotiationPlaybook.is_template == is_template)
        count_q = count_q.where(NegotiationPlaybook.is_template == is_template)

    if vendor_id is not None:
        base = base.where(NegotiationPlaybook.vendor_id == vendor_id)
        count_q = count_q.where(NegotiationPlaybook.vendor_id == vendor_id)

    total = (await session.execute(count_q)).scalar_one()
    items = (
        await session.execute(
            base.order_by(NegotiationPlaybook.playbook_name).offset(offset).limit(limit)
        )
    ).scalars().all()
    return list(items), total


async def get_playbook_by_id(
    session: AsyncSession, playbook_id: UUID, tenant_id: UUID
) -> NegotiationPlaybook | None:
    result = await session.execute(
        select(NegotiationPlaybook).where(
            NegotiationPlaybook.playbook_id == playbook_id,
            NegotiationPlaybook.tenant_id == tenant_id,
            NegotiationPlaybook.is_active.is_(True),
        )
    )
    return result.scalar_one_or_none()


async def get_system_templates(
    session: AsyncSession, tenant_id: UUID
) -> list[NegotiationPlaybook]:
    result = await session.execute(
        select(NegotiationPlaybook).where(
            NegotiationPlaybook.tenant_id == tenant_id,
            NegotiationPlaybook.is_template.is_(True),
            NegotiationPlaybook.is_active.is_(True),
        ).order_by(NegotiationPlaybook.playbook_name)
    )
    return list(result.scalars().all())


async def create_playbook(
    session: AsyncSession, playbook: NegotiationPlaybook
) -> NegotiationPlaybook:
    session.add(playbook)
    await session.flush()
    result = await session.execute(select(NegotiationPlaybook).where(NegotiationPlaybook.playbook_id == playbook.playbook_id))
    return result.scalar_one()


async def update_playbook(
    session: AsyncSession,
    playbook: NegotiationPlaybook,
    updates: dict,
) -> NegotiationPlaybook:
    for key, val in updates.items():
        setattr(playbook, key, val)
    await session.flush()
    await session.refresh(playbook)
    return playbook


async def delete_playbook(
    session: AsyncSession, playbook: NegotiationPlaybook
) -> None:
    playbook.is_active = False
    await session.flush()


# ─── NegotiationEvent ────────────────────────────────────────────────────────


async def list_events(
    session: AsyncSession,
    tenant_id: UUID,
    contract_id: UUID,
    *,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[NegotiationEvent], int]:
    base = select(NegotiationEvent).where(
        NegotiationEvent.tenant_id == tenant_id,
        NegotiationEvent.contract_id == contract_id,
    )
    count_q = select(func.count()).select_from(NegotiationEvent).where(
        NegotiationEvent.tenant_id == tenant_id,
        NegotiationEvent.contract_id == contract_id,
    )
    total = (await session.execute(count_q)).scalar_one()
    items = (
        await session.execute(
            base.order_by(NegotiationEvent.event_date.desc()).offset(offset).limit(limit)
        )
    ).scalars().all()
    return list(items), total


async def get_event_by_id(
    session: AsyncSession, event_id: UUID, tenant_id: UUID
) -> NegotiationEvent | None:
    result = await session.execute(
        select(NegotiationEvent).where(
            NegotiationEvent.event_id == event_id,
            NegotiationEvent.tenant_id == tenant_id,
        )
    )
    return result.scalar_one_or_none()


async def create_event(
    session: AsyncSession, event: NegotiationEvent
) -> NegotiationEvent:
    session.add(event)
    await session.flush()
    result = await session.execute(select(NegotiationEvent).where(NegotiationEvent.event_id == event.event_id))
    return result.scalar_one()


async def update_event(
    session: AsyncSession,
    event: NegotiationEvent,
    updates: dict,
) -> NegotiationEvent:
    for key, val in updates.items():
        setattr(event, key, val)
    await session.flush()
    await session.refresh(event)
    return event


async def get_recent_events(
    session: AsyncSession,
    tenant_id: UUID,
    contract_id: UUID,
    limit: int = 5,
) -> list[NegotiationEvent]:
    result = await session.execute(
        select(NegotiationEvent)
        .where(
            NegotiationEvent.tenant_id == tenant_id,
            NegotiationEvent.contract_id == contract_id,
        )
        .order_by(NegotiationEvent.event_date.desc())
        .limit(limit)
    )
    return list(result.scalars().all())


async def count_events_for_contract(
    session: AsyncSession, tenant_id: UUID, contract_id: UUID
) -> int:
    result = await session.execute(
        select(func.count()).select_from(NegotiationEvent).where(
            NegotiationEvent.tenant_id == tenant_id,
            NegotiationEvent.contract_id == contract_id,
        )
    )
    return result.scalar_one()


async def get_events_by_scenario_id(
    session: AsyncSession, tenant_id: UUID, scenario_id: UUID
) -> list[NegotiationEvent]:
    """Return all negotiation events linked to a specific scenario."""
    result = await session.execute(
        select(NegotiationEvent)
        .where(
            NegotiationEvent.tenant_id == tenant_id,
            NegotiationEvent.linked_scenario_id == scenario_id,
            NegotiationEvent.deleted_at.is_(None),
        )
        .order_by(NegotiationEvent.event_date.desc())
    )
    return list(result.scalars().all())


async def count_events_for_contracts_batch(
    session: AsyncSession, tenant_id: UUID, contract_ids: list[UUID]
) -> dict[UUID, int]:
    """Return {contract_id: event_count} for a batch of contracts in a single query."""
    if not contract_ids:
        return {}
    result = await session.execute(
        select(
            NegotiationEvent.contract_id,
            func.count().label("cnt"),
        )
        .where(
            NegotiationEvent.tenant_id == tenant_id,
            NegotiationEvent.contract_id.in_(contract_ids),
            NegotiationEvent.deleted_at.is_(None),
        )
        .group_by(NegotiationEvent.contract_id)
    )
    return {row.contract_id: row.cnt for row in result.all()}


# ─── NegotiationOutcome ──────────────────────────────────────────────────────


async def list_outcomes(
    session: AsyncSession,
    tenant_id: UUID,
    contract_id: UUID,
    *,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[NegotiationOutcome], int]:
    base = select(NegotiationOutcome).where(
        NegotiationOutcome.tenant_id == tenant_id,
        NegotiationOutcome.contract_id == contract_id,
    )
    count_q = select(func.count()).select_from(NegotiationOutcome).where(
        NegotiationOutcome.tenant_id == tenant_id,
        NegotiationOutcome.contract_id == contract_id,
    )
    total = (await session.execute(count_q)).scalar_one()
    items = (
        await session.execute(
            base.order_by(NegotiationOutcome.negotiation_year.desc()).offset(offset).limit(limit)
        )
    ).scalars().all()
    return list(items), total


async def get_outcome_by_id(
    session: AsyncSession, outcome_id: UUID, tenant_id: UUID
) -> NegotiationOutcome | None:
    result = await session.execute(
        select(NegotiationOutcome).where(
            NegotiationOutcome.outcome_id == outcome_id,
            NegotiationOutcome.tenant_id == tenant_id,
        )
    )
    return result.scalar_one_or_none()


async def get_latest_outcome_for_contract(
    session: AsyncSession, tenant_id: UUID, contract_id: UUID
) -> NegotiationOutcome | None:
    result = await session.execute(
        select(NegotiationOutcome)
        .where(
            NegotiationOutcome.tenant_id == tenant_id,
            NegotiationOutcome.contract_id == contract_id,
        )
        .order_by(NegotiationOutcome.negotiation_year.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def create_outcome(
    session: AsyncSession, outcome: NegotiationOutcome
) -> NegotiationOutcome:
    session.add(outcome)
    await session.flush()
    result = await session.execute(select(NegotiationOutcome).where(NegotiationOutcome.outcome_id == outcome.outcome_id))
    return result.scalar_one()



async def get_vendor_negotiation_outcomes(
    session: AsyncSession, tenant_id: UUID, vendor_id: UUID
) -> list[NegotiationOutcome]:
    result = await session.execute(
        select(NegotiationOutcome)
        .where(
            NegotiationOutcome.tenant_id == tenant_id,
            NegotiationOutcome.vendor_id == vendor_id,
        )
        .order_by(NegotiationOutcome.negotiation_year.desc())
    )
    return list(result.scalars().all())


async def get_all_outcomes_for_tenant(
    session: AsyncSession, tenant_id: UUID
) -> list[NegotiationOutcome]:
    """Retrieve all outcomes for leverage tactic effectiveness analysis."""
    result = await session.execute(
        select(NegotiationOutcome).where(
            NegotiationOutcome.tenant_id == tenant_id,
        )
    )
    return list(result.scalars().all())


# ─── InstantiatedPlaybook ──────────────────────────────────────────────────


async def create_instantiated_playbook(
    session: AsyncSession, instance: InstantiatedPlaybook
) -> InstantiatedPlaybook:
    session.add(instance)
    await session.flush()
    result = await session.execute(
        select(InstantiatedPlaybook).where(
            InstantiatedPlaybook.instantiated_playbook_id == instance.instantiated_playbook_id
        )
    )
    return result.scalar_one()


async def get_instantiated_playbook_by_id(
    session: AsyncSession, instance_id: UUID, tenant_id: UUID
) -> InstantiatedPlaybook | None:
    result = await session.execute(
        select(InstantiatedPlaybook).where(
            InstantiatedPlaybook.instantiated_playbook_id == instance_id,
            InstantiatedPlaybook.tenant_id == tenant_id,
            InstantiatedPlaybook.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def list_instantiated_playbooks(
    session: AsyncSession,
    tenant_id: UUID,
    *,
    limit: int = 50,
    offset: int = 0,
    contract_id: UUID | None = None,
    playbook_id: UUID | None = None,
    status: str | None = None,
) -> tuple[list[InstantiatedPlaybook], int]:
    base = select(InstantiatedPlaybook).where(
        InstantiatedPlaybook.tenant_id == tenant_id,
        InstantiatedPlaybook.deleted_at.is_(None),
    )
    count_q = select(func.count()).select_from(InstantiatedPlaybook).where(
        InstantiatedPlaybook.tenant_id == tenant_id,
        InstantiatedPlaybook.deleted_at.is_(None),
    )

    if contract_id is not None:
        base = base.where(InstantiatedPlaybook.contract_id == contract_id)
        count_q = count_q.where(InstantiatedPlaybook.contract_id == contract_id)

    if playbook_id is not None:
        base = base.where(InstantiatedPlaybook.playbook_id == playbook_id)
        count_q = count_q.where(InstantiatedPlaybook.playbook_id == playbook_id)

    if status:
        base = base.where(InstantiatedPlaybook.status == status)
        count_q = count_q.where(InstantiatedPlaybook.status == status)

    total = (await session.execute(count_q)).scalar_one()
    items = (
        await session.execute(
            base.order_by(InstantiatedPlaybook.created_at.desc()).offset(offset).limit(limit)
        )
    ).scalars().all()
    return list(items), total


async def get_instantiated_playbooks_by_contract(
    session: AsyncSession, tenant_id: UUID, contract_id: UUID
) -> list[InstantiatedPlaybook]:
    result = await session.execute(
        select(InstantiatedPlaybook).where(
            InstantiatedPlaybook.tenant_id == tenant_id,
            InstantiatedPlaybook.contract_id == contract_id,
            InstantiatedPlaybook.deleted_at.is_(None),
        ).order_by(InstantiatedPlaybook.created_at.desc())
    )
    return list(result.scalars().all())


async def get_instantiated_playbooks_by_playbook(
    session: AsyncSession, tenant_id: UUID, playbook_id: UUID
) -> list[InstantiatedPlaybook]:
    result = await session.execute(
        select(InstantiatedPlaybook).where(
            InstantiatedPlaybook.tenant_id == tenant_id,
            InstantiatedPlaybook.playbook_id == playbook_id,
            InstantiatedPlaybook.deleted_at.is_(None),
        ).order_by(InstantiatedPlaybook.created_at.desc())
    )
    return list(result.scalars().all())


async def get_instantiated_step(
    session: AsyncSession, instance_id: UUID, step_order: int, tenant_id: UUID
) -> InstantiatedPlaybookStep | None:
    result = await session.execute(
        select(InstantiatedPlaybookStep).where(
            InstantiatedPlaybookStep.instantiated_playbook_id == instance_id,
            InstantiatedPlaybookStep.step_order == step_order,
            InstantiatedPlaybookStep.tenant_id == tenant_id,
        )
    )
    return result.scalar_one_or_none()


async def update_instantiated_step(
    session: AsyncSession,
    step: InstantiatedPlaybookStep,
    updates: dict,
) -> InstantiatedPlaybookStep:
    for key, val in updates.items():
        setattr(step, key, val)
    await session.flush()
    await session.refresh(step)
    return step


# ─── JOIN-based read functions ─────────────────────────────────────────────


def _playbook_to_read(row) -> NegotiationPlaybookRead:
    p = row.NegotiationPlaybook
    return NegotiationPlaybookRead(
        playbook_id=p.playbook_id,
        tenant_id=p.tenant_id,
        vendor_id=p.vendor_id,
        vendor_name=row.vendor_name,
        scenario_type=p.scenario_type,
        playbook_name=p.playbook_name,
        description=p.description,
        is_template=p.is_template,
        steps=p.steps,
        is_active=p.is_active,
        created_at=p.created_at,
        updated_at=p.updated_at,
    )


async def list_playbooks_read(
    session: AsyncSession,
    tenant_id: UUID,
    *,
    limit: int = 50,
    offset: int = 0,
    search: str | None = None,
    scenario_type: str | None = None,
    is_template: bool | None = None,
    vendor_id: UUID | None = None,
) -> tuple[list[NegotiationPlaybookRead], int]:
    where = [NegotiationPlaybook.tenant_id == tenant_id, NegotiationPlaybook.is_active.is_(True)]
    if search:
        where.append(NegotiationPlaybook.playbook_name.ilike(f"%{search}%"))
    if scenario_type:
        where.append(NegotiationPlaybook.scenario_type == scenario_type)
    if is_template is not None:
        where.append(NegotiationPlaybook.is_template == is_template)
    if vendor_id is not None:
        where.append(NegotiationPlaybook.vendor_id == vendor_id)

    count_q = select(func.count()).select_from(NegotiationPlaybook).where(*where)
    total = (await session.execute(count_q)).scalar_one()

    stmt = (
        select(NegotiationPlaybook, Vendor.vendor_name.label("vendor_name"))
        .outerjoin(Vendor, NegotiationPlaybook.vendor_id == Vendor.vendor_id)
        .where(*where)
        .order_by(NegotiationPlaybook.playbook_name)
        .offset(offset).limit(limit)
    )
    rows = (await session.execute(stmt)).all()
    return [_playbook_to_read(row) for row in rows], total


async def get_playbook_read(
    session: AsyncSession, playbook_id: UUID, tenant_id: UUID
) -> NegotiationPlaybookRead | None:
    stmt = (
        select(NegotiationPlaybook, Vendor.vendor_name.label("vendor_name"))
        .outerjoin(Vendor, NegotiationPlaybook.vendor_id == Vendor.vendor_id)
        .where(
            NegotiationPlaybook.playbook_id == playbook_id,
            NegotiationPlaybook.tenant_id == tenant_id,
            NegotiationPlaybook.is_active.is_(True),
        )
    )
    row = (await session.execute(stmt)).one_or_none()
    return _playbook_to_read(row) if row else None


def _event_to_read(row) -> NegotiationEventRead:
    e = row.NegotiationEvent
    return NegotiationEventRead(
        event_id=e.event_id,
        tenant_id=e.tenant_id,
        contract_id=e.contract_id,
        contract_reference=row.contract_reference,
        vendor_name=row.vendor_name,
        event_type=e.event_type,
        event_date=e.event_date,
        currency_code=e.currency_code,
        conducted_by=e.conducted_by,
        conducted_by_name=row.conducted_by_name,
        vendor_contact_id=e.vendor_contact_id,
        vendor_contact_name=row.vendor_contact_name,
        vendor_initial_ask=e.vendor_initial_ask,
        our_target=e.our_target,
        agreed_amount=e.agreed_amount,
        discount_achieved_pct=e.discount_achieved_pct,
        leverage_used=e.leverage_used,
        outcome_assessment=e.outcome_assessment,
        notes=e.notes,
        lessons_learned=e.lessons_learned,
        linked_scenario_id=e.linked_scenario_id,
        pricing_model_code=e.pricing_model_code,
        license_structure_code=e.license_structure_code,
        created_at=e.created_at,
        updated_at=e.updated_at,
    )


def _make_event_join_query():
    Conductor = aliased(UserAccount, name="conductor")
    return (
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
    ), Conductor


async def delete_event(
    session: AsyncSession, event: NegotiationEvent
) -> None:
    from datetime import datetime, timezone
    event.deleted_at = datetime.now(timezone.utc)
    await session.flush()


async def list_events_read(
    session: AsyncSession,
    tenant_id: UUID,
    contract_id: UUID,
    *,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[NegotiationEventRead], int]:
    where = [
        NegotiationEvent.tenant_id == tenant_id,
        NegotiationEvent.contract_id == contract_id,
        NegotiationEvent.deleted_at.is_(None),
    ]
    count_q = select(func.count()).select_from(NegotiationEvent).where(*where)
    total = (await session.execute(count_q)).scalar_one()
    stmt, _ = _make_event_join_query()
    stmt = stmt.where(*where).order_by(NegotiationEvent.event_date.desc()).offset(offset).limit(limit)
    rows = (await session.execute(stmt)).all()
    return [_event_to_read(row) for row in rows], total


async def get_event_read(
    session: AsyncSession, event_id: UUID, tenant_id: UUID
) -> NegotiationEventRead | None:
    stmt, _ = _make_event_join_query()
    stmt = stmt.where(NegotiationEvent.event_id == event_id, NegotiationEvent.tenant_id == tenant_id)
    row = (await session.execute(stmt)).one_or_none()
    return _event_to_read(row) if row else None


def _outcome_to_read(row) -> NegotiationOutcomeRead:
    o = row.NegotiationOutcome
    return NegotiationOutcomeRead(
        outcome_id=o.outcome_id,
        tenant_id=o.tenant_id,
        contract_id=o.contract_id,
        contract_reference=row.contract_reference,
        vendor_id=o.vendor_id,
        vendor_name=row.vendor_name,
        negotiation_year=o.negotiation_year,
        currency_code=o.currency_code,
        starting_position=o.starting_position,
        target_position=o.target_position,
        final_outcome=o.final_outcome,
        discount_from_ask_pct=o.discount_from_ask_pct,
        discount_from_list_pct=o.discount_from_list_pct,
        tactics_used=o.tactics_used,
        vendor_concessions=o.vendor_concessions,
        duration_days=o.duration_days,
        batna_strength_at_start=o.batna_strength_at_start,
        outcome_rating=o.outcome_rating,
        conducted_by=o.conducted_by,
        conducted_by_name=row.conducted_by_name,
        playbook_id=o.playbook_id,
        playbook_name=o.playbook.playbook_name if o.playbook else None,
        lessons_learned=o.lessons_learned,
        pricing_model_at_start=o.pricing_model_at_start,
        pricing_model_agreed=o.pricing_model_agreed,
        license_structure_at_start=o.license_structure_at_start,
        license_structure_agreed=o.license_structure_agreed,
        created_at=o.created_at,
        updated_at=o.updated_at,
    )


def _make_outcome_join_query():
    Conductor = aliased(UserAccount, name="conductor")
    return (
        select(
            NegotiationOutcome,
            Contract.contract_reference.label("contract_reference"),
            Vendor.vendor_name.label("vendor_name"),
            Conductor.full_name.label("conducted_by_name"),
        )
        .outerjoin(Contract, NegotiationOutcome.contract_id == Contract.contract_id)
        .outerjoin(Vendor, NegotiationOutcome.vendor_id == Vendor.vendor_id)
        .outerjoin(Conductor, NegotiationOutcome.conducted_by == Conductor.user_id)
    ), Conductor


async def list_outcomes_read(
    session: AsyncSession,
    tenant_id: UUID,
    contract_id: UUID,
    *,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[NegotiationOutcomeRead], int]:
    where = [NegotiationOutcome.tenant_id == tenant_id, NegotiationOutcome.contract_id == contract_id]
    count_q = select(func.count()).select_from(NegotiationOutcome).where(*where)
    total = (await session.execute(count_q)).scalar_one()
    stmt, _ = _make_outcome_join_query()
    stmt = stmt.where(*where).order_by(NegotiationOutcome.negotiation_year.desc()).offset(offset).limit(limit)
    rows = (await session.execute(stmt)).all()
    return [_outcome_to_read(row) for row in rows], total


async def get_outcome_read(
    session: AsyncSession, outcome_id: UUID, tenant_id: UUID
) -> NegotiationOutcomeRead | None:
    stmt, _ = _make_outcome_join_query()
    stmt = stmt.where(NegotiationOutcome.outcome_id == outcome_id, NegotiationOutcome.tenant_id == tenant_id)
    row = (await session.execute(stmt)).one_or_none()
    return _outcome_to_read(row) if row else None


async def get_instantiated_playbook_read(
    session: AsyncSession, instance_id: UUID, tenant_id: UUID
) -> InstantiatedPlaybookRead | None:
    """Fetch an instantiated playbook as a typed schema with created_by_name and step completed_by_names."""
    Creator = aliased(UserAccount, name="creator")
    stmt = (
        select(InstantiatedPlaybook, Creator.full_name.label("created_by_name"))
        .outerjoin(Creator, InstantiatedPlaybook.created_by == Creator.user_id)
        .where(
            InstantiatedPlaybook.instantiated_playbook_id == instance_id,
            InstantiatedPlaybook.tenant_id == tenant_id,
            InstantiatedPlaybook.deleted_at.is_(None),
        )
    )
    row = (await session.execute(stmt)).one_or_none()
    if not row:
        return None
    ip = row.InstantiatedPlaybook
    created_by_name: str | None = row.created_by_name

    # Batch-fetch completer names for steps that have completed_by set
    step_completer_ids = [s.completed_by for s in ip.steps if s.completed_by]
    completer_map: dict[UUID, str | None] = {}
    if step_completer_ids:
        completer_rows = (await session.execute(
            select(UserAccount.user_id, UserAccount.full_name)
            .where(UserAccount.user_id.in_(step_completer_ids))
        )).all()
        completer_map = {r.user_id: r.full_name for r in completer_rows}

    steps_read = [
        InstantiatedPlaybookStepRead(
            step_id=s.step_id,
            step_order=s.step_order,
            milestone_offset_days=s.milestone_offset_days,
            action_date=s.action_date,
            action=s.action,
            responsible_role=s.responsible_role,
            deliverable=s.deliverable,
            notes=s.notes,
            is_completed=s.is_completed,
            completed_at=s.completed_at,
            completed_by=s.completed_by,
            completed_by_name=completer_map.get(s.completed_by) if s.completed_by else None,
            outcome=s.outcome,
            outcome_rating=s.outcome_rating,
        )
        for s in ip.steps
    ]

    return InstantiatedPlaybookRead(
        instantiated_playbook_id=ip.instantiated_playbook_id,
        tenant_id=ip.tenant_id,
        playbook_id=ip.playbook_id,
        playbook_name=ip.playbook_name,
        scenario_type=ip.scenario_type,
        contract_id=ip.contract_id,
        contract_reference=ip.contract_reference,
        contract_end_date=ip.contract_end_date,
        status=ip.status,
        total_steps=ip.total_steps,
        completed_steps=ip.completed_steps,
        created_by=ip.created_by,
        created_by_name=created_by_name,
        created_at=ip.created_at,
        updated_at=ip.updated_at,
        steps=steps_read,
    )


async def list_instantiated_playbooks_read(
    session: AsyncSession,
    tenant_id: UUID,
    *,
    limit: int = 50,
    offset: int = 0,
    contract_id: UUID | None = None,
    playbook_id: UUID | None = None,
    status: str | None = None,
) -> tuple[list[InstantiatedPlaybookSummaryRead], int]:
    """List instantiated playbooks with created_by_name via JOIN."""
    Creator = aliased(UserAccount, name="creator")
    where = [InstantiatedPlaybook.tenant_id == tenant_id, InstantiatedPlaybook.deleted_at.is_(None)]
    if contract_id is not None:
        where.append(InstantiatedPlaybook.contract_id == contract_id)
    if playbook_id is not None:
        where.append(InstantiatedPlaybook.playbook_id == playbook_id)
    if status:
        where.append(InstantiatedPlaybook.status == status)

    count_q = select(func.count()).select_from(InstantiatedPlaybook).where(*where)
    total = (await session.execute(count_q)).scalar_one()

    stmt = (
        select(InstantiatedPlaybook, Creator.full_name.label("created_by_name"))
        .outerjoin(Creator, InstantiatedPlaybook.created_by == Creator.user_id)
        .where(*where)
        .order_by(InstantiatedPlaybook.created_at.desc())
        .offset(offset).limit(limit)
    )
    rows = (await session.execute(stmt)).all()
    result = []
    for row in rows:
        ip = row.InstantiatedPlaybook
        result.append(InstantiatedPlaybookSummaryRead(
            instantiated_playbook_id=ip.instantiated_playbook_id,
            tenant_id=ip.tenant_id,
            playbook_id=ip.playbook_id,
            playbook_name=ip.playbook_name,
            scenario_type=ip.scenario_type,
            contract_id=ip.contract_id,
            contract_reference=ip.contract_reference,
            contract_end_date=ip.contract_end_date,
            status=ip.status,
            total_steps=ip.total_steps,
            completed_steps=ip.completed_steps,
            created_by=ip.created_by,
            created_by_name=row.created_by_name,
            created_at=ip.created_at,
            updated_at=ip.updated_at,
        ))
    return result, total


async def get_vendor_negotiation_outcomes_read(
    session: AsyncSession, tenant_id: UUID, vendor_id: UUID
) -> list[NegotiationOutcomeRead]:
    """Return all outcomes for a vendor with cross-domain names via JOIN."""
    stmt, _ = _make_outcome_join_query()
    stmt = stmt.where(
        NegotiationOutcome.tenant_id == tenant_id,
        NegotiationOutcome.vendor_id == vendor_id,
    ).order_by(NegotiationOutcome.negotiation_year.desc())
    rows = (await session.execute(stmt)).all()
    return [_outcome_to_read(row) for row in rows]


async def get_recent_events_read(
    session: AsyncSession, tenant_id: UUID, contract_id: UUID, limit: int = 5
) -> list[NegotiationEventRead]:
    """Return recent events for a contract with cross-domain names via JOIN."""
    stmt, _ = _make_event_join_query()
    stmt = stmt.where(
        NegotiationEvent.tenant_id == tenant_id,
        NegotiationEvent.contract_id == contract_id,
    ).order_by(NegotiationEvent.event_date.desc()).limit(limit)
    rows = (await session.execute(stmt)).all()
    return [_event_to_read(row) for row in rows]


async def get_system_templates_read(
    session: AsyncSession, tenant_id: UUID
) -> list[NegotiationPlaybookRead]:
    """Return system template playbooks with vendor_name via JOIN."""
    stmt = (
        select(NegotiationPlaybook, Vendor.vendor_name.label("vendor_name"))
        .outerjoin(Vendor, NegotiationPlaybook.vendor_id == Vendor.vendor_id)
        .where(
            NegotiationPlaybook.tenant_id == tenant_id,
            NegotiationPlaybook.is_template.is_(True),
            NegotiationPlaybook.is_active.is_(True),
        ).order_by(NegotiationPlaybook.playbook_name)
    )
    rows = (await session.execute(stmt)).all()
    return [_playbook_to_read(row) for row in rows]


async def get_instantiated_playbooks_by_contract_read(
    session: AsyncSession, tenant_id: UUID, contract_id: UUID
) -> list[InstantiatedPlaybookSummaryRead]:
    """Return instantiated playbooks for a contract with created_by_name via JOIN."""
    Creator = aliased(UserAccount, name="creator")
    stmt = (
        select(InstantiatedPlaybook, Creator.full_name.label("created_by_name"))
        .outerjoin(Creator, InstantiatedPlaybook.created_by == Creator.user_id)
        .where(
            InstantiatedPlaybook.tenant_id == tenant_id,
            InstantiatedPlaybook.contract_id == contract_id,
            InstantiatedPlaybook.deleted_at.is_(None),
        ).order_by(InstantiatedPlaybook.created_at.desc())
    )
    rows = (await session.execute(stmt)).all()
    return [
        InstantiatedPlaybookSummaryRead(
            instantiated_playbook_id=(ip := row.InstantiatedPlaybook).instantiated_playbook_id,
            tenant_id=ip.tenant_id,
            playbook_id=ip.playbook_id,
            playbook_name=ip.playbook_name,
            scenario_type=ip.scenario_type,
            contract_id=ip.contract_id,
            contract_reference=ip.contract_reference,
            contract_end_date=ip.contract_end_date,
            status=ip.status,
            total_steps=ip.total_steps,
            completed_steps=ip.completed_steps,
            created_by=ip.created_by,
            created_by_name=row.created_by_name,
            created_at=ip.created_at,
            updated_at=ip.updated_at,
        )
        for row in rows
    ]
