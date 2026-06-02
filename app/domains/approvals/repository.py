"""Repository layer for ApprovalChain, ApprovalRequest, ApprovalDecision (Phase 9A)."""

from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.approvals.models import ApprovalChain, ApprovalDecision, ApprovalRequest
from app.domains.vendors.models import Vendor  # cross-domain JOIN dependency
from app.shared.enums import ApprovalEntityType, ApprovalStatus


# ─── ApprovalChain ──────────────────────────────────────────────────────────


async def list_chains(
    session: AsyncSession,
    tenant_id: UUID,
    *,
    entity_type: ApprovalEntityType | None = None,
    active_only: bool = True,
) -> list[ApprovalChain]:
    stmt = select(ApprovalChain).where(
        ApprovalChain.tenant_id == tenant_id,
        ApprovalChain.deleted_at.is_(None),
    )
    if active_only:
        stmt = stmt.where(ApprovalChain.is_active.is_(True))
    if entity_type is not None:
        stmt = stmt.where(ApprovalChain.entity_type == entity_type)
    result = await session.execute(stmt.order_by(ApprovalChain.chain_name))
    return list(result.scalars().all())


async def get_chain_by_id(
    session: AsyncSession, chain_id: UUID
) -> ApprovalChain | None:
    result = await session.execute(
        select(ApprovalChain).where(
            ApprovalChain.chain_id == chain_id,
            ApprovalChain.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def find_matching_chain(
    session: AsyncSession,
    tenant_id: UUID,
    entity_type: ApprovalEntityType,
    entity_value: float | None = None,
) -> ApprovalChain | None:
    """Find the best-matching active chain for an entity type and value."""
    stmt = (
        select(ApprovalChain)
        .where(
            ApprovalChain.tenant_id == tenant_id,
            ApprovalChain.entity_type == entity_type,
            ApprovalChain.is_active.is_(True),
            ApprovalChain.deleted_at.is_(None),
        )
        .order_by(ApprovalChain.value_threshold_min.asc().nullsfirst())
    )
    result = await session.execute(stmt)
    chains = list(result.scalars().all())

    if not chains:
        return None

    if entity_value is None:
        return chains[0]

    # Pick the most specific chain whose thresholds contain entity_value
    for chain in chains:
        min_ok = chain.value_threshold_min is None or entity_value >= float(chain.value_threshold_min)
        max_ok = chain.value_threshold_max is None or entity_value < float(chain.value_threshold_max)
        if min_ok and max_ok:
            return chain

    return chains[0]


async def create_chain(
    session: AsyncSession, chain: ApprovalChain
) -> ApprovalChain:
    session.add(chain)
    await session.flush()
    result = await session.execute(select(ApprovalChain).where(ApprovalChain.chain_id == chain.chain_id))
    return result.scalar_one()


async def update_chain(
    session: AsyncSession, chain: ApprovalChain, data: dict
) -> ApprovalChain:
    for key, value in data.items():
        setattr(chain, key, value)
    await session.flush()
    await session.refresh(chain)
    return chain


async def delete_chain(session: AsyncSession, chain: ApprovalChain) -> None:
    chain.deleted_at = datetime.now(timezone.utc)
    await session.flush()


# ─── ApprovalRequest ────────────────────────────────────────────────────────


async def list_approval_requests(
    session: AsyncSession,
    tenant_id: UUID,
    *,
    status: ApprovalStatus | None = None,
    entity_type: ApprovalEntityType | None = None,
    entity_id: UUID | None = None,
    requested_by: UUID | None = None,
    completed_at_gte: "datetime | None" = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[ApprovalRequest], int]:
    """List approval requests for a tenant with optional filters."""
    from sqlalchemy import func
    from datetime import datetime

    stmt = select(ApprovalRequest).where(
        ApprovalRequest.tenant_id == tenant_id,
        ApprovalRequest.deleted_at.is_(None),
    )
    if status is not None:
        stmt = stmt.where(ApprovalRequest.overall_status == status)
    if entity_type is not None:
        stmt = stmt.where(ApprovalRequest.entity_type == entity_type)
    if entity_id is not None:
        stmt = stmt.where(ApprovalRequest.entity_id == entity_id)
    if requested_by is not None:
        stmt = stmt.where(ApprovalRequest.requested_by == requested_by)
    if completed_at_gte is not None:
        stmt = stmt.where(ApprovalRequest.completed_at >= completed_at_gte)

    count_result = await session.execute(
        select(func.count()).select_from(stmt.subquery())
    )
    total = count_result.scalar_one()

    result = await session.execute(
        stmt.order_by(ApprovalRequest.created_at.desc()).limit(limit).offset(offset)
    )
    return list(result.scalars().all()), total


async def get_request_by_id(
    session: AsyncSession, request_id: UUID
) -> ApprovalRequest | None:
    result = await session.execute(
        select(ApprovalRequest).where(ApprovalRequest.request_id == request_id)
    )
    return result.scalar_one_or_none()


async def get_active_request_for_entity(
    session: AsyncSession,
    tenant_id: UUID,
    entity_type: str,
    entity_id: UUID,
) -> ApprovalRequest | None:
    """Return the most recent non-completed request for an entity."""
    result = await session.execute(
        select(ApprovalRequest)
        .where(
            ApprovalRequest.tenant_id == tenant_id,
            ApprovalRequest.entity_type == entity_type,
            ApprovalRequest.entity_id == entity_id,
            ApprovalRequest.overall_status.in_([
                ApprovalStatus.PENDING,
                ApprovalStatus.IN_PROGRESS,
            ]),
        )
        .order_by(ApprovalRequest.submitted_at.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def list_pending_approvals_for_user(
    session: AsyncSession,
    tenant_id: UUID,
) -> list[ApprovalRequest]:
    """Return all PENDING/IN_PROGRESS requests for the tenant.

    BL-GAP-1 fix: removed dead approver_id param — it was never used in the
    query body. Role/user filtering is the service layer's responsibility.
    """
    result = await session.execute(
        select(ApprovalRequest)
        .where(
            ApprovalRequest.tenant_id == tenant_id,
            ApprovalRequest.overall_status.in_([
                ApprovalStatus.PENDING,
                ApprovalStatus.IN_PROGRESS,
            ]),
        )
        .order_by(ApprovalRequest.submitted_at.asc())
    )
    return list(result.scalars().all())


async def create_request(
    session: AsyncSession, request: ApprovalRequest
) -> ApprovalRequest:
    session.add(request)
    await session.flush()
    result = await session.execute(select(ApprovalRequest).where(ApprovalRequest.request_id == request.request_id))
    return result.scalar_one()


async def update_request(
    session: AsyncSession, request: ApprovalRequest, data: dict
) -> ApprovalRequest:
    for key, value in data.items():
        setattr(request, key, value)
    await session.flush()
    await session.refresh(request)
    return request


# ─── ApprovalDecision ───────────────────────────────────────────────────────


async def create_decision(
    session: AsyncSession, decision: ApprovalDecision
) -> ApprovalDecision:
    session.add(decision)
    await session.flush()
    result = await session.execute(select(ApprovalDecision).where(ApprovalDecision.decision_id == decision.decision_id))
    return result.scalar_one()


async def list_decisions_for_request(
    session: AsyncSession, request_id: UUID
) -> list[ApprovalDecision]:
    result = await session.execute(
        select(ApprovalDecision)
        .where(ApprovalDecision.request_id == request_id)
        .order_by(ApprovalDecision.step_order.asc(), ApprovalDecision.decided_at.asc())
    )
    return list(result.scalars().all())


# ─── Entity snapshot fetchers ────────────────────────────────────────────────
# Called by the dispatch table in service.submit_for_approval.
# Each returns a dict with at minimum {"entity_name": str} so the approval card
# always has a human-readable label.  entity_value (float | None) is used for
# value-threshold chain selection when a chain is configured with min/max bounds.


async def fetch_contract_approval_snapshot(session: AsyncSession, entity_id: UUID) -> dict:
    """Derive entity_name from vendor_name + contract_reference (Contract has no name field)."""
    from app.domains.contracts.models import Contract  # cross-domain inline import

    result = await session.execute(
        select(Contract.contract_reference, Contract.annual_contract_value, Vendor.vendor_name)
        .select_from(Contract)
        .join(Vendor, Vendor.vendor_id == Contract.vendor_id)
        .where(Contract.contract_id == entity_id, Contract.deleted_at.is_(None))
    )
    row = result.one_or_none()
    if row is None:
        return {}
    ref = row.contract_reference or ""
    name = f"{row.vendor_name} — {ref}" if ref else row.vendor_name
    return {
        "entity_name": name,
        "entity_value": float(row.annual_contract_value) if row.annual_contract_value is not None else None,
    }


async def fetch_budget_approval_snapshot(session: AsyncSession, entity_id: UUID) -> dict:
    """Derive entity_name from fiscal_year + business unit (or 'Company-Wide' when BU is null)."""
    from app.domains.budget.models import BudgetAllocation  # cross-domain inline import
    from app.domains.tenants.models import BusinessUnit  # cross-domain inline import

    result = await session.execute(
        select(BudgetAllocation.fiscal_year, BudgetAllocation.budget_amount, BusinessUnit.unit_name)
        .select_from(BudgetAllocation)
        .outerjoin(BusinessUnit, BusinessUnit.business_unit_id == BudgetAllocation.business_unit_id)
        .where(BudgetAllocation.budget_id == entity_id, BudgetAllocation.deleted_at.is_(None))
    )
    row = result.one_or_none()
    if row is None:
        return {}
    scope = row.unit_name if row.unit_name else "Company-Wide"
    return {
        "entity_name": f"FY{row.fiscal_year} — {scope}",
        "entity_value": float(row.budget_amount) if row.budget_amount is not None else None,
    }
