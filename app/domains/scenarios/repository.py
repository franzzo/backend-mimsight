"""Repository layer for OptimisationScenario and ScenarioAction.

All SQL lives here.
"""

from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.domains.contracts.models import Contract, Subscription  # cross-domain JOIN dependency
from app.domains.costs.models import TenantFxRate  # cross-domain JOIN dependency
from app.domains.scenarios.models import OptimisationScenario, ScenarioAction
from app.domains.scenarios.schemas import ScenarioActionRead
from app.domains.tenants.models import UserAccount  # cross-domain JOIN dependency
from app.domains.vendors.models import Vendor, VendorProduct  # cross-domain JOIN dependency
from app.shared.enums import ScenarioStatus

SCENARIO_SORT_COLUMNS = {
    "scenario_name": OptimisationScenario.scenario_name,
    "scenario_status": OptimisationScenario.scenario_status,
    "scenario_type": OptimisationScenario.scenario_type,
    "estimated_annual_savings": OptimisationScenario.estimated_annual_savings,
    "current_annual_cost": OptimisationScenario.current_annual_cost,
    "created_at": OptimisationScenario.created_at,
    "updated_at": OptimisationScenario.updated_at,
}


# ─── FX Rate Helpers (R-CST-01 — same pattern as reporting/repository.py) ──


def _latest_fx_rate_subquery(reporting_currency: str, tenant_id: "UUID | None" = None):
    """Build a subquery returning the latest FX rate per from_currency -> reporting_currency.

    Returns a subquery with columns: (from_currency, rate).
    Used to normalise scenario action costs to reporting_currency before summing.
    Canonical reference: reporting/repository.py::_latest_fx_rate_subquery
    """
    latest_date_q = (
        select(
            TenantFxRate.from_currency,
            func.max(TenantFxRate.effective_date).label("max_date"),
        )
        .where(TenantFxRate.to_currency == reporting_currency)
    )
    if tenant_id is not None:
        latest_date_q = latest_date_q.where(TenantFxRate.tenant_id == tenant_id)
    latest_date = latest_date_q.group_by(TenantFxRate.from_currency).subquery("latest_fx_date")

    fx_rates_q = (
        select(
            TenantFxRate.from_currency,
            TenantFxRate.rate,
        )
        .join(
            latest_date,
            and_(
                TenantFxRate.from_currency == latest_date.c.from_currency,
                TenantFxRate.effective_date == latest_date.c.max_date,
            ),
        )
        .where(TenantFxRate.to_currency == reporting_currency)
    )
    if tenant_id is not None:
        fx_rates_q = fx_rates_q.where(TenantFxRate.tenant_id == tenant_id)
    return fx_rates_q.subquery("fx_rates")


async def get_scenario_normalised_totals(
    session: AsyncSession,
    scenario_id: UUID,
    reporting_currency: str,
    tenant_id: UUID,
    *,
    bu_ids: list[UUID] | None = None,
) -> tuple[Decimal, Decimal]:
    """Return (current_annual_cost, projected_annual_cost) normalised to reporting_currency.

    Follows Rule 2 of Monetary Values invariant: every sum() over monetary fields
    must normalise to reporting_currency first via FX rate join.
    COALESCE(rate, 1) handles the identity case where currency == reporting_currency.
    """
    fx_rates = _latest_fx_rate_subquery(reporting_currency, tenant_id)

    normalised_current = (
        ScenarioAction.current_cost * func.coalesce(fx_rates.c.rate, 1)
    )
    normalised_proposed = (
        ScenarioAction.proposed_cost * func.coalesce(fx_rates.c.rate, 1)
    )

    q = (
        select(
            func.coalesce(func.sum(normalised_current), 0).label("current_annual_cost"),
            func.coalesce(func.sum(normalised_proposed), 0).label("projected_annual_cost"),
        )
        .outerjoin(fx_rates, ScenarioAction.currency_code == fx_rates.c.from_currency)
        .where(
            ScenarioAction.scenario_id == scenario_id,
            ScenarioAction.deleted_at.is_(None),
        )
    )

    if bu_ids is not None:
        q = q.where(
            or_(
                ScenarioAction.affected_business_unit_id.in_(bu_ids),
                ScenarioAction.affected_business_unit_id.is_(None),
            )
        )

    result = await session.execute(q)
    row = result.one()
    return Decimal(str(row.current_annual_cost)), Decimal(str(row.projected_annual_cost))


# ─── KPI Aggregation ───────────────────────────────────────────────────────


async def get_kpi_summary(
    session: AsyncSession,
    *,
    contract_id: UUID | None = None,
    bu_ids: list[UUID] | None = None,
    current_user_id: UUID | None = None,
) -> dict:
    """Single SQL aggregation for the scenarios dashboard KPI cards.

    Uses FILTER (WHERE ...) aggregate clauses — one round-trip, no pagination,
    no row transfer. Mirrors the BU and contract scoping of list_scenarios so
    the KPI totals always reflect exactly what the user can see in the table.
    """
    base_where = []

    if bu_ids is not None and current_user_id is not None:
        action_bu_subq = (
            select(ScenarioAction.scenario_id)
            .where(ScenarioAction.affected_business_unit_id.in_(bu_ids))
            .distinct()
        )
        base_where.append(or_(
            OptimisationScenario.scenario_id.in_(action_bu_subq),
            OptimisationScenario.created_by == current_user_id,
        ))

    if contract_id is not None:
        sub_ids = (
            select(Subscription.subscription_id)
            .where(
                Subscription.contract_id == contract_id,
                Subscription.deleted_at.is_(None),
            )
        )
        base_where.append(
            OptimisationScenario.scenario_id.in_(
                select(ScenarioAction.scenario_id)
                .where(ScenarioAction.subscription_id.in_(sub_ids))
                .distinct()
            )
        )

    not_archived = OptimisationScenario.scenario_status != ScenarioStatus.ARCHIVED
    savings = OptimisationScenario.estimated_annual_savings

    agg_q = select(
        func.count(1).filter(
            and_(
                not_archived,
                OptimisationScenario.scenario_status != ScenarioStatus.IMPLEMENTED,
            )
        ).label("active_count"),
        func.coalesce(
            func.sum(savings).filter(not_archived), Decimal("0")
        ).label("total_savings"),
        func.coalesce(
            func.sum(savings).filter(
                OptimisationScenario.scenario_status == ScenarioStatus.APPROVED
            ), Decimal("0")
        ).label("approved_savings"),
        func.coalesce(
            func.sum(savings).filter(
                OptimisationScenario.scenario_status == ScenarioStatus.IMPLEMENTED
            ), Decimal("0")
        ).label("implemented_savings"),
        func.coalesce(
            func.sum(savings).filter(
                OptimisationScenario.scenario_status == ScenarioStatus.UNDER_REVIEW
            ), Decimal("0")
        ).label("under_review_savings"),
    ).select_from(OptimisationScenario)

    if base_where:
        agg_q = agg_q.where(*base_where)

    row = (await session.execute(agg_q)).one()

    # Separate minimal query for currency detection.
    # COUNT(DISTINCT col) with FILTER has fragile SQLAlchemy rendering;
    # a plain filtered subquery is explicit and portable.
    currency_where = [
        not_archived,
        OptimisationScenario.currency_code.isnot(None),
        *base_where,
    ]
    currency_count: int = (
        await session.execute(
            select(func.count(func.distinct(OptimisationScenario.currency_code)))
            .select_from(OptimisationScenario)
            .where(*currency_where)
        )
    ).scalar_one()

    return {
        "active_count": int(row.active_count),
        "total_savings": Decimal(str(row.total_savings)),
        "approved_savings": Decimal(str(row.approved_savings)),
        "implemented_savings": Decimal(str(row.implemented_savings)),
        "under_review_savings": Decimal(str(row.under_review_savings)),
        "is_mixed_currency": currency_count > 1,
    }


# ─── Scenario CRUD ─────────────────────────────────────────────────────────


async def list_scenarios(
    session: AsyncSession,
    *,
    limit: int = 50,
    offset: int = 0,
    search: str | None = None,
    status: str | None = None,
    scenario_type: str | None = None,
    creator_id: UUID | None = None,
    contract_id: UUID | None = None,
    include_archived: bool = False,
    bu_ids: list[UUID] | None = None,
    current_user_id: UUID | None = None,
    sort_by: str | None = None,
    sort_dir: str = "desc",
) -> tuple[list[OptimisationScenario], int]:
    base = select(OptimisationScenario)
    count_q = select(func.count()).select_from(OptimisationScenario)

    # By default, exclude archived scenarios (soft-delete equivalent)
    if not include_archived:
        base = base.where(
            OptimisationScenario.scenario_status != ScenarioStatus.ARCHIVED,
        )
        count_q = count_q.where(
            OptimisationScenario.scenario_status != ScenarioStatus.ARCHIVED,
        )

    # BU scoping: show scenarios the user created OR that have actions in their BU scope
    if bu_ids is not None:
        action_bu_subquery = (
            select(ScenarioAction.scenario_id)
            .where(ScenarioAction.affected_business_unit_id.in_(bu_ids))
            .distinct()
        )
        bu_or_creator = or_(
            OptimisationScenario.scenario_id.in_(action_bu_subquery),
            OptimisationScenario.created_by == current_user_id,
        )
        base = base.where(bu_or_creator)
        count_q = count_q.where(bu_or_creator)

    if status:
        base = base.where(OptimisationScenario.scenario_status == status)
        count_q = count_q.where(OptimisationScenario.scenario_status == status)

    if scenario_type:
        base = base.where(OptimisationScenario.scenario_type == scenario_type)
        count_q = count_q.where(OptimisationScenario.scenario_type == scenario_type)

    if creator_id:
        base = base.where(OptimisationScenario.created_by == creator_id)
        count_q = count_q.where(OptimisationScenario.created_by == creator_id)

    if search:
        pattern = f"%{search}%"
        filt = or_(
            OptimisationScenario.scenario_name.ilike(pattern),
            OptimisationScenario.scenario_description.ilike(pattern),
        )
        base = base.where(filt)
        count_q = count_q.where(filt)

    if contract_id is not None:
        sub_ids = (
            select(Subscription.subscription_id)
            .where(
                Subscription.contract_id == contract_id,
                Subscription.deleted_at.is_(None),
            )
        )
        contract_filter = OptimisationScenario.scenario_id.in_(
            select(ScenarioAction.scenario_id)
            .where(ScenarioAction.subscription_id.in_(sub_ids))
            .distinct()
        )
        base = base.where(contract_filter)
        count_q = count_q.where(contract_filter)

    sort_col = SCENARIO_SORT_COLUMNS.get(sort_by) if sort_by else None
    if sort_col is not None:
        order = sort_col.desc() if sort_dir == "desc" else sort_col.asc()
    else:
        order = OptimisationScenario.updated_at.desc()

    total = (await session.execute(count_q)).scalar_one()
    result = await session.execute(
        base.order_by(order).limit(limit).offset(offset)
    )
    return list(result.scalars().all()), total


async def get_scenario_by_id(
    session: AsyncSession, scenario_id: UUID
) -> OptimisationScenario | None:
    result = await session.execute(
        select(OptimisationScenario).where(
            OptimisationScenario.scenario_id == scenario_id,
        )
    )
    return result.scalar_one_or_none()


async def create_scenario(
    session: AsyncSession, scenario: OptimisationScenario
) -> OptimisationScenario:
    session.add(scenario)
    await session.flush()
    result = await session.execute(select(OptimisationScenario).where(OptimisationScenario.scenario_id == scenario.scenario_id))
    return result.scalar_one()


async def update_scenario(
    session: AsyncSession, scenario: OptimisationScenario, data: dict
) -> OptimisationScenario:
    for key, value in data.items():
        setattr(scenario, key, value)
    await session.flush()
    await session.refresh(scenario)
    return scenario


# ─── ScenarioAction CRUD ──────────────────────────────────────────────────


async def list_actions_for_scenario(
    session: AsyncSession,
    scenario_id: UUID,
    *,
    bu_ids: list[UUID] | None = None,
) -> list[ScenarioAction]:
    stmt = (
        select(ScenarioAction)
        .where(
            ScenarioAction.scenario_id == scenario_id,
            ScenarioAction.deleted_at.is_(None),
        )
        .order_by(ScenarioAction.created_at.asc())
    )
    if bu_ids is not None:
        stmt = stmt.where(
            or_(
                ScenarioAction.affected_business_unit_id.in_(bu_ids),
                ScenarioAction.affected_business_unit_id.is_(None),
            )
        )
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def get_action_by_id(
    session: AsyncSession,
    scenario_id: UUID,
    action_id: UUID,
) -> ScenarioAction | None:
    result = await session.execute(
        select(ScenarioAction).where(
            ScenarioAction.action_id == action_id,
            ScenarioAction.scenario_id == scenario_id,
            ScenarioAction.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def create_action(
    session: AsyncSession, action: ScenarioAction
) -> ScenarioAction:
    session.add(action)
    await session.flush()
    result = await session.execute(select(ScenarioAction).where(ScenarioAction.action_id == action.action_id))
    return result.scalar_one()


async def update_action(
    session: AsyncSession, action: ScenarioAction, data: dict
) -> ScenarioAction:
    for key, value in data.items():
        setattr(action, key, value)
    await session.flush()
    await session.refresh(action)
    return action


async def delete_action(
    session: AsyncSession, action: ScenarioAction
) -> None:
    action.deleted_at = datetime.now(timezone.utc)
    await session.flush()


# ─── ScenarioAction read helpers (JOIN-based) ──────────────────────────────


def _make_action_join_query():
    """Build a SELECT with all JOINs needed to construct ScenarioActionRead objects."""
    TargetVendor = aliased(Vendor, name="target_vendor")
    Implementer = aliased(UserAccount, name="implementer")
    return (
        select(
            ScenarioAction,
            Subscription.contract_id.label("contract_id"),
            VendorProduct.product_name.label("product_name"),
            Contract.vendor_id.label("vendor_id"),
            Vendor.vendor_name.label("vendor_name"),
            TargetVendor.vendor_name.label("target_vendor_name"),
            Implementer.full_name.label("implementer_name"),
        )
        .outerjoin(Subscription, ScenarioAction.subscription_id == Subscription.subscription_id)
        .outerjoin(VendorProduct, Subscription.product_id == VendorProduct.product_id)
        .outerjoin(Contract, Subscription.contract_id == Contract.contract_id)
        .outerjoin(Vendor, Contract.vendor_id == Vendor.vendor_id)
        .outerjoin(TargetVendor, ScenarioAction.target_vendor_id == TargetVendor.vendor_id)
        .outerjoin(Implementer, ScenarioAction.implemented_by == Implementer.user_id)
    ), TargetVendor, Implementer


def _row_to_action_read(row) -> ScenarioActionRead:
    a = row.ScenarioAction
    return ScenarioActionRead(
        action_id=a.action_id,
        scenario_id=a.scenario_id,
        tenant_id=a.tenant_id,
        action_type=a.action_type,
        subscription_id=a.subscription_id,
        contract_id=row.contract_id,
        product_name=row.product_name or "",
        vendor_name=row.vendor_name or "",
        vendor_id=row.vendor_id,
        current_cost=a.current_cost,
        proposed_cost=a.proposed_cost,
        savings_amount=a.savings_amount,
        current_seats=a.current_seats,
        proposed_seats=a.proposed_seats,
        substitute_product_id=a.substitute_product_id,
        coverage_gap_notes=a.coverage_gap_notes,
        affected_users_count=a.affected_users_count,
        affected_business_unit_id=a.affected_business_unit_id,
        action_notes=a.action_notes,
        created_at=a.created_at,
        updated_at=a.updated_at,
        target_vendor_id=a.target_vendor_id,
        target_vendor_name=row.target_vendor_name,
        target_subscription_id=a.target_subscription_id,
        action_status=a.action_status,
        implemented_date=a.implemented_date,
        implemented_by=a.implemented_by,
        implementer_name=row.implementer_name,
        actual_savings=a.actual_savings,
        variance_notes=a.variance_notes,
        pricing_model=a.pricing_model,
        license_structure=a.license_structure,
        proposed_pricing_model=a.proposed_pricing_model,
        proposed_license_structure=a.proposed_license_structure,
    )


async def list_actions_read(
    session: AsyncSession,
    scenario_id: UUID,
    *,
    bu_ids: list[UUID] | None = None,
) -> list[ScenarioActionRead]:
    """List scenario actions with all cross-domain names via JOIN."""
    stmt, _, _ = _make_action_join_query()
    stmt = stmt.where(
        ScenarioAction.scenario_id == scenario_id,
        ScenarioAction.deleted_at.is_(None),
    ).order_by(ScenarioAction.created_at.asc())
    if bu_ids is not None:
        stmt = stmt.where(
            or_(
                ScenarioAction.affected_business_unit_id.in_(bu_ids),
                ScenarioAction.affected_business_unit_id.is_(None),
            )
        )
    rows = (await session.execute(stmt)).all()
    return [_row_to_action_read(row) for row in rows]


async def get_action_read(
    session: AsyncSession,
    scenario_id: UUID,
    action_id: UUID,
) -> ScenarioActionRead | None:
    """Fetch a single action with all cross-domain names via JOIN."""
    stmt, _, _ = _make_action_join_query()
    stmt = stmt.where(
        ScenarioAction.action_id == action_id,
        ScenarioAction.scenario_id == scenario_id,
        ScenarioAction.deleted_at.is_(None),
    )
    row = (await session.execute(stmt)).one_or_none()
    return _row_to_action_read(row) if row else None
