"""Database queries for BudgetAllocation and SpendForecast."""

import uuid
from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.budget.models import BudgetAllocation, SpendForecast
from app.domains.budget.schemas import (
    BudgetAllocationCreate,
    BudgetAllocationRead,
    BudgetAllocationUpdate,
    BudgetByLicenseStructureRead,
    BudgetByPricingModelRead,
    ChargebackByLicenseRead,
    SpendForecastRead,
)
from app.domains.contracts.models import Subscription  # cross-domain JOIN dependency
from app.domains.costs.models import TenantFxRate  # cross-domain JOIN dependency
from app.domains.reporting.repository import _latest_fx_rate_subquery, _normalised_cost_expr
from app.domains.tenants.models import BusinessUnit, UserAccount  # cross-domain JOIN dependency
from app.domains.vendors.models import Vendor, VendorProduct  # cross-domain JOIN dependency


# ─── BudgetAllocation helpers ────────────────────────────────────────────────


def _budget_allocation_join_query():
    """Build a SELECT that JOINs BusinessUnit and UserAccount onto BudgetAllocation."""
    return (
        select(
            BudgetAllocation,
            BusinessUnit.unit_name.label("business_unit_name"),
            UserAccount.full_name.label("approved_by_name"),
        )
        .outerjoin(BusinessUnit, BudgetAllocation.business_unit_id == BusinessUnit.business_unit_id)
        .outerjoin(UserAccount, BudgetAllocation.approved_by == UserAccount.user_id)
    )


def _row_to_budget_allocation_read(row) -> BudgetAllocationRead:
    ba = row.BudgetAllocation
    return BudgetAllocationRead(
        budget_id=ba.budget_id,
        tenant_id=ba.tenant_id,
        fiscal_year=ba.fiscal_year,
        business_unit_id=ba.business_unit_id,
        business_unit_name=row.business_unit_name,
        pricing_model=ba.pricing_model,
        license_structure=ba.license_structure,
        budget_amount=ba.budget_amount,
        currency_code=ba.currency_code,
        budget_status=ba.budget_status,
        approved_by=ba.approved_by,
        approved_by_name=row.approved_by_name,
        approved_at=ba.approved_at,
        notes=ba.notes,
        created_at=ba.created_at,
        updated_at=ba.updated_at,
    )


# ─── BudgetAllocation CRUD ───────────────────────────────────────────────────


async def list_budget_allocations(
    session: AsyncSession,
    fiscal_year: int | None = None,
) -> list[BudgetAllocationRead]:
    """List all budget allocations for the session tenant, with BU and approver names via JOIN."""
    q = _budget_allocation_join_query().where(BudgetAllocation.deleted_at.is_(None))
    if fiscal_year is not None:
        q = q.where(BudgetAllocation.fiscal_year == fiscal_year)
    q = q.order_by(BudgetAllocation.fiscal_year.desc(), BudgetAllocation.created_at)
    rows = (await session.execute(q)).all()
    return [_row_to_budget_allocation_read(row) for row in rows]


async def get_budget_allocation(
    session: AsyncSession, budget_id: uuid.UUID
) -> BudgetAllocation | None:
    q = select(BudgetAllocation).where(
        BudgetAllocation.budget_id == budget_id,
        BudgetAllocation.deleted_at.is_(None),
    )
    result = await session.execute(q)
    return result.scalar_one_or_none()


async def create_budget_allocation(
    session: AsyncSession, body: BudgetAllocationCreate
) -> BudgetAllocationRead:
    allocation = BudgetAllocation(**body.model_dump())
    session.add(allocation)
    await session.flush()
    q = _budget_allocation_join_query().where(BudgetAllocation.budget_id == allocation.budget_id)
    row = (await session.execute(q)).one()
    return _row_to_budget_allocation_read(row)


async def update_budget_allocation(
    session: AsyncSession,
    allocation: BudgetAllocation,
    body: BudgetAllocationUpdate,
) -> BudgetAllocationRead:
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(allocation, field, value)
    allocation.updated_at = datetime.now(timezone.utc)
    await session.flush()
    q = _budget_allocation_join_query().where(BudgetAllocation.budget_id == allocation.budget_id)
    row = (await session.execute(q)).one()
    return _row_to_budget_allocation_read(row)


async def delete_budget_allocation(
    session: AsyncSession, allocation: BudgetAllocation
) -> None:
    allocation.deleted_at = datetime.now(timezone.utc)
    await session.flush()


# ─── SpendForecast CRUD ───────────────────────────────────────────────────────


async def list_forecasts(
    session: AsyncSession,
    fiscal_year: int | None = None,
) -> list[SpendForecastRead]:
    """List all spend forecasts with product/vendor/BU names via JOIN.

    pricing_model and license_structure come from the snapshotted SpendForecast
    columns (populated by generate_forecasts).  The COALESCE fallback to
    Subscription / VendorProduct covers pre-p123 rows that were computed before
    the snapshot columns existed.
    """
    q = (
        select(
            SpendForecast,
            VendorProduct.product_name.label("product_name"),
            Vendor.vendor_name.label("vendor_name"),
            Vendor.vendor_id.label("vendor_id_joined"),
            BusinessUnit.unit_name.label("business_unit_name"),
            func.coalesce(
                SpendForecast.pricing_model,
                Subscription.pricing_model,
                VendorProduct.pricing_model,
            ).label("effective_pricing_model"),
            func.coalesce(
                SpendForecast.license_structure,
                Subscription.license_structure,
                VendorProduct.license_structure,
            ).label("effective_license_structure"),
        )
        .outerjoin(Subscription, SpendForecast.subscription_id == Subscription.subscription_id)
        .outerjoin(VendorProduct, Subscription.product_id == VendorProduct.product_id)
        .outerjoin(Vendor, VendorProduct.vendor_id == Vendor.vendor_id)
        .outerjoin(BusinessUnit, Subscription.business_unit_id == BusinessUnit.business_unit_id)
    )
    if fiscal_year is not None:
        q = q.where(SpendForecast.fiscal_year == fiscal_year)
    q = q.order_by(SpendForecast.fiscal_year.desc(), SpendForecast.computed_at.desc())
    rows = (await session.execute(q)).all()
    return [
        SpendForecastRead(
            forecast_id=row.SpendForecast.forecast_id,
            tenant_id=row.SpendForecast.tenant_id,
            subscription_id=row.SpendForecast.subscription_id,
            product_name=row.product_name,
            vendor_name=row.vendor_name,
            vendor_id=row.vendor_id_joined,
            business_unit_name=row.business_unit_name,
            fiscal_year=row.SpendForecast.fiscal_year,
            forecast_amount=row.SpendForecast.forecast_amount,
            currency_code=row.SpendForecast.currency_code,
            forecast_basis=row.SpendForecast.forecast_basis,
            confidence=row.SpendForecast.confidence,
            pricing_model=row.effective_pricing_model,
            license_structure=row.effective_license_structure,
            computed_at=row.SpendForecast.computed_at,
            created_at=row.SpendForecast.created_at,
            updated_at=row.SpendForecast.updated_at,
        )
        for row in rows
    ]


async def upsert_forecast(
    session: AsyncSession,
    subscription_id: uuid.UUID,
    fiscal_year: int,
    forecast_amount: Decimal,
    currency_code: str,
    forecast_basis,
    confidence,
    tenant_id: uuid.UUID,
    pricing_model: str | None = None,
    license_structure: str | None = None,
) -> SpendForecast:
    """Insert or update a forecast for a subscription/fiscal_year pair."""
    q = select(SpendForecast).where(
        SpendForecast.subscription_id == subscription_id,
        SpendForecast.fiscal_year == fiscal_year,
        SpendForecast.tenant_id == tenant_id,
    )
    result = await session.execute(q)
    forecast = result.scalar_one_or_none()

    now = datetime.now(timezone.utc)
    if forecast is None:
        forecast = SpendForecast(
            subscription_id=subscription_id,
            fiscal_year=fiscal_year,
            forecast_amount=forecast_amount,
            currency_code=currency_code,
            forecast_basis=forecast_basis,
            confidence=confidence,
            pricing_model=pricing_model,
            license_structure=license_structure,
            computed_at=now,
            tenant_id=tenant_id,
        )
        session.add(forecast)
    else:
        forecast.forecast_amount = forecast_amount
        forecast.currency_code = currency_code
        forecast.forecast_basis = forecast_basis
        forecast.confidence = confidence
        forecast.pricing_model = pricing_model
        forecast.license_structure = license_structure
        forecast.computed_at = now

    await session.flush()
    await session.refresh(forecast)
    return forecast


# ─── Aggregation Queries ─────────────────────────────────────────────────────


async def get_total_committed_spend(
    session: AsyncSession,
    *,
    reporting_currency: str,
    tenant_id: "UUID | None" = None,
) -> dict[str, Decimal]:
    """Get total committed spend per BU (current annual_cost of active subscriptions).

    Costs are FX-normalised to ``reporting_currency`` via TenantFxRate.

    Returns: {business_unit_id_str: total_annual_cost}
    """

    fx = _latest_fx_rate_subquery(reporting_currency, tenant_id=tenant_id)
    q = (
        select(
            Subscription.business_unit_id,
            func.sum(_normalised_cost_expr(fx)).label("total_cost"),
        )
        .outerjoin(fx, Subscription.currency_code == fx.c.from_currency)
        .where(Subscription.deleted_at.is_(None))
        .group_by(Subscription.business_unit_id)
    )
    result = await session.execute(q)
    return {
        str(row.business_unit_id): row.total_cost or Decimal("0")
        for row in result.all()
    }


async def get_forecast_totals_by_bu(
    session: AsyncSession,
    fiscal_year: int,
    *,
    reporting_currency: str,
    tenant_id: "UUID | None" = None,
) -> dict[str, Decimal]:
    """Get total forecast spend per BU for a fiscal year.

    Forecast amounts are FX-normalised to ``reporting_currency`` via TenantFxRate.
    """

    fx = _latest_fx_rate_subquery(reporting_currency, tenant_id=tenant_id)
    q = (
        select(
            Subscription.business_unit_id,
            func.sum(_normalised_cost_expr(fx, SpendForecast.forecast_amount)).label("total_forecast"),
        )
        .join(SpendForecast, SpendForecast.subscription_id == Subscription.subscription_id)
        .outerjoin(fx, SpendForecast.currency_code == fx.c.from_currency)
        .where(
            SpendForecast.fiscal_year == fiscal_year,
            Subscription.deleted_at.is_(None),
        )
        .group_by(Subscription.business_unit_id)
    )
    result = await session.execute(q)
    return {
        str(row.business_unit_id): row.total_forecast or Decimal("0")
        for row in result.all()
    }


# ─── Pricing Model / License Structure Aggregations ──────────────────────────


async def get_committed_spend_by_pricing_model(
    session: AsyncSession,
    fiscal_year: int,
    *,
    reporting_currency: str,
    tenant_id: "UUID | None" = None,
) -> list[BudgetByPricingModelRead]:
    """Committed annual spend and forecast grouped by effective pricing model.

    Effective pricing model = subscription override ?? product default.
    Costs FX-normalised to ``reporting_currency``.
    """
    fx = _latest_fx_rate_subquery(reporting_currency, tenant_id=tenant_id)
    effective_pm = func.coalesce(Subscription.pricing_model, VendorProduct.pricing_model).label("pricing_model")
    q = (
        select(
            effective_pm,
            func.count(Subscription.subscription_id).label("subscription_count"),
            func.sum(_normalised_cost_expr(fx)).label("total_committed"),
            func.coalesce(
                func.sum(_normalised_cost_expr(fx, SpendForecast.forecast_amount)), Decimal("0")
            ).label("total_forecast"),
        )
        .select_from(Subscription)
        .outerjoin(VendorProduct, Subscription.product_id == VendorProduct.product_id)
        .outerjoin(fx, Subscription.currency_code == fx.c.from_currency)
        .outerjoin(
            SpendForecast,
            and_(
                SpendForecast.subscription_id == Subscription.subscription_id,
                SpendForecast.fiscal_year == fiscal_year,
                SpendForecast.deleted_at.is_(None),
            ),
        )
        .where(Subscription.deleted_at.is_(None))
        .group_by(func.coalesce(Subscription.pricing_model, VendorProduct.pricing_model))
        .order_by(func.sum(_normalised_cost_expr(fx)).desc())
    )
    rows = (await session.execute(q)).all()
    total_committed = sum(float(r.total_committed or 0) for r in rows) or 1.0
    return [
        BudgetByPricingModelRead(
            pricing_model=row.pricing_model or "UNSPECIFIED",
            subscription_count=row.subscription_count,
            total_committed_spend=float(row.total_committed or 0),
            total_forecast_spend=float(row.total_forecast or 0),
            reporting_currency=reporting_currency,
            pct_of_total_committed=round(float(row.total_committed or 0) / total_committed * 100, 2),
        )
        for row in rows
    ]


async def get_committed_spend_by_license_structure(
    session: AsyncSession,
    fiscal_year: int,
    *,
    reporting_currency: str,
    tenant_id: "UUID | None" = None,
) -> list[BudgetByLicenseStructureRead]:
    """Committed annual spend and forecast grouped by effective license structure.

    Effective license structure = subscription override ?? product default.
    Costs FX-normalised to ``reporting_currency``.
    """
    fx = _latest_fx_rate_subquery(reporting_currency, tenant_id=tenant_id)
    effective_ls = func.coalesce(Subscription.license_structure, VendorProduct.license_structure).label("license_structure")
    q = (
        select(
            effective_ls,
            func.count(Subscription.subscription_id).label("subscription_count"),
            func.sum(_normalised_cost_expr(fx)).label("total_committed"),
            func.coalesce(
                func.sum(_normalised_cost_expr(fx, SpendForecast.forecast_amount)), Decimal("0")
            ).label("total_forecast"),
        )
        .select_from(Subscription)
        .outerjoin(VendorProduct, Subscription.product_id == VendorProduct.product_id)
        .outerjoin(fx, Subscription.currency_code == fx.c.from_currency)
        .outerjoin(
            SpendForecast,
            and_(
                SpendForecast.subscription_id == Subscription.subscription_id,
                SpendForecast.fiscal_year == fiscal_year,
                SpendForecast.deleted_at.is_(None),
            ),
        )
        .where(Subscription.deleted_at.is_(None))
        .group_by(func.coalesce(Subscription.license_structure, VendorProduct.license_structure))
        .order_by(func.sum(_normalised_cost_expr(fx)).desc())
    )
    rows = (await session.execute(q)).all()
    total_committed = sum(float(r.total_committed or 0) for r in rows) or 1.0
    return [
        BudgetByLicenseStructureRead(
            license_structure=row.license_structure or "UNSPECIFIED",
            subscription_count=row.subscription_count,
            total_committed_spend=float(row.total_committed or 0),
            total_forecast_spend=float(row.total_forecast or 0),
            reporting_currency=reporting_currency,
            pct_of_total_committed=round(float(row.total_committed or 0) / total_committed * 100, 2),
        )
        for row in rows
    ]


async def get_chargeback_by_license_structure(
    session: AsyncSession,
    *,
    reporting_currency: str,
    tenant_id: "UUID | None" = None,
) -> list[ChargebackByLicenseRead]:
    """Committed annual spend per business unit grouped by effective license structure.

    Effective license structure = subscription override ?? product default.
    Costs FX-normalised to ``reporting_currency``.

    Finance teams use this to distinguish ENTERPRISE_WIDE costs (often pro-rated
    across all BUs) from NAMED_USER / INTERNAL_USE_ONLY costs (charged to the
    owning BU directly).
    """
    fx = _latest_fx_rate_subquery(reporting_currency, tenant_id=tenant_id)
    effective_ls = func.coalesce(Subscription.license_structure, VendorProduct.license_structure)
    q = (
        select(
            effective_ls.label("license_structure"),
            Subscription.business_unit_id,
            BusinessUnit.unit_name.label("business_unit_name"),
            func.count(Subscription.subscription_id).label("sub_count"),
            func.sum(_normalised_cost_expr(fx)).label("total_cost"),
        )
        .select_from(Subscription)
        .outerjoin(VendorProduct, Subscription.product_id == VendorProduct.product_id)
        .outerjoin(BusinessUnit, Subscription.business_unit_id == BusinessUnit.business_unit_id)
        .outerjoin(fx, Subscription.currency_code == fx.c.from_currency)
        .where(Subscription.deleted_at.is_(None))
        .group_by(effective_ls, Subscription.business_unit_id, BusinessUnit.unit_name)
        .order_by(effective_ls, func.sum(_normalised_cost_expr(fx)).desc())
    )
    rows = (await session.execute(q)).all()
    total_all = sum(float(r.total_cost or 0) for r in rows) or 1.0
    return [
        ChargebackByLicenseRead(
            license_structure=row.license_structure or "UNSPECIFIED",
            business_unit_id=str(row.business_unit_id) if row.business_unit_id else None,
            business_unit_name=row.business_unit_name or "Unassigned",
            subscription_count=row.sub_count or 0,
            total_annual_spend=float(row.total_cost or 0),
            reporting_currency=reporting_currency,
            pct_of_total=round(float(row.total_cost or 0) / total_all * 100, 2),
        )
        for row in rows
    ]
