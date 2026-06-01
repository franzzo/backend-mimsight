"""Repository layer for dashboard aggregation queries.

All dashboard metrics use SQL GROUP BY / SUM / COUNT / AVG —
no Python-side computation for aggregates.

Every query accepts an optional ``bu_ids`` parameter (list of business-unit
UUIDs) to enforce R-ACC-02 business-unit scoping.  When ``bu_ids`` is
``None`` the user is unrestricted; otherwise results are filtered to only
subscriptions belonging to the listed business units.

BUG-2 fix: spend aggregation functions now accept a ``reporting_currency``
parameter and convert each subscription's annual_cost to the tenant's
reporting currency via TenantFxRate (R-CST-01).
"""

from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, TypedDict
from uuid import UUID

from sqlalchemy import and_, case, func, literal_column, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.job_utils import KNOWN_TASK_NAMES

from app.domains.budget.models import BudgetAllocation  # cross-domain JOIN dependency
from app.domains.contracts.models import Contract, Subscription, SubscriptionCostHistory
from app.domains.costs.models import TenantFxRate
from app.domains.overlaps.models import OverlapAnalysis
from app.domains.renewals.models import RenewalMilestone
from app.domains.reporting.models import ReportExport
from app.domains.scenarios.models import OptimisationScenario, ScenarioAction
from app.domains.tenants.models import BusinessUnit, Tenant
from app.domains.usage.models import UsageRecord
from app.domains.vendors.models import Vendor, VendorProduct, ProductCommodityCoverage, ProductDatatypeCoverage  # cross-domain JOIN dependency
from app.shared.enums import AlertStatus, ScenarioActionType


# ─── Filter Helpers ──────────────────────────────────────────────────────────

_QUARTER_TO_INT: dict[str, int] = {"Q1": 1, "Q2": 2, "Q3": 3, "Q4": 4}


def _apply_vendor_search(
    q,
    *,
    vendor_id: "UUID | None",
    search: "str | None",
    contract_joined: bool = False,
    vendor_joined: bool = False,
):
    """Append vendor_id / search filters to a Subscription-anchored SELECT.

    ``contract_joined`` / ``vendor_joined`` — set True when the query already
    carries a JOIN to Contract / Vendor so the helper doesn't emit a duplicate.
    """
    if vendor_id is None and search is None:
        return q
    if not contract_joined:
        q = q.join(Contract, Subscription.contract_id == Contract.contract_id)
    if vendor_id is not None:
        q = q.where(Contract.vendor_id == vendor_id)
    if search is not None:
        if not vendor_joined:
            q = q.join(Vendor, Contract.vendor_id == Vendor.vendor_id)
        q = q.where(Vendor.vendor_name.ilike(f"%{search}%"))
    return q


def _apply_market_sector(q, *, market_sector: "str | None"):
    """Filter a Subscription-anchored SELECT by market sector.

    IMPORTANT: market_sector is a column on Vendor, NOT VendorProduct.
    Path: Subscription.product_id → VendorProduct → Vendor.market_sector.
    """
    if market_sector is None:
        return q
    return q.where(
        Subscription.product_id.in_(
            select(VendorProduct.product_id)
            .join(Vendor, VendorProduct.vendor_id == Vendor.vendor_id)
            .where(Vendor.market_sector == market_sector)
        )
    )


def _apply_year_quarter(q, date_col, *, year: "int | None", quarter: "str | None"):
    """Append year / quarter extract-conditions to any date column."""
    if year is not None:
        q = q.where(func.extract("year", date_col) == year)
    if quarter is not None:
        q = q.where(func.extract("quarter", date_col) == _QUARTER_TO_INT[quarter])
    return q


# ─── FX Rate Helper ──────────────────────────────────────────────────────────


def _latest_fx_rate_subquery(reporting_currency: str, tenant_id: "UUID | None" = None):
    """Build a subquery returning the latest FX rate per from_currency -> reporting_currency.

    Returns a subquery with columns: (from_currency, rate).
    Used by spend aggregation queries to normalise costs (R-CST-01).

    NEW-1 fix: accepts ``tenant_id`` to scope FX rates to the current tenant,
    preventing cross-tenant FX rate contamination.
    """
    # Step 1: latest effective_date per from_currency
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

    # Step 2: join back to get the actual rate at that date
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


def _normalised_cost_expr(fx_rates_subquery, cost_column=None):
    """Return a SQL expression: cost * COALESCE(fx_rate, 1.0).

    For subscriptions whose currency == reporting_currency, no FX row
    will exist and COALESCE falls back to 1.0 (correct identity).
    """
    col = cost_column if cost_column is not None else Subscription.annual_cost
    return col * func.coalesce(fx_rates_subquery.c.rate, 1)


# ─── Overview Dashboard ──────────────────────────────────────────────────────


async def get_total_active_subscriptions(
    session: AsyncSession,
    *,
    bu_ids: list[UUID] | None = None,
    vendor_id: UUID | None = None,
    search: str | None = None,
    market_sector: str | None = None,
) -> int:
    q = select(func.count()).select_from(Subscription).where(
        Subscription.deleted_at.is_(None),
        Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
    )
    if bu_ids is not None:
        q = q.where(Subscription.business_unit_id.in_(bu_ids))
    q = _apply_vendor_search(q, vendor_id=vendor_id, search=search)
    q = _apply_market_sector(q, market_sector=market_sector)
    result = await session.execute(q)
    return result.scalar_one()


async def get_total_annual_spend(
    session: AsyncSession,
    *,
    bu_ids: list[UUID] | None = None,
    reporting_currency: str | None = None,
    tenant_id: UUID | None = None,
    vendor_id: UUID | None = None,
    search: str | None = None,
    market_sector: str | None = None,
) -> Decimal:
    """Return total annual spend, optionally FX-normalised to reporting_currency.

    BUG-2 fix: when reporting_currency is provided, costs are converted using
    the latest TenantFxRate per currency pair (R-CST-01).
    """
    if reporting_currency:
        fx = _latest_fx_rate_subquery(reporting_currency, tenant_id=tenant_id)
        q = (
            select(
                func.coalesce(func.sum(_normalised_cost_expr(fx)), 0),
            )
            .outerjoin(fx, Subscription.currency_code == fx.c.from_currency)
            .where(
                Subscription.deleted_at.is_(None),
                Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
            )
        )
    else:
        q = select(func.coalesce(func.sum(Subscription.annual_cost), 0)).where(
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
        )
    if bu_ids is not None:
        q = q.where(Subscription.business_unit_id.in_(bu_ids))
    q = _apply_vendor_search(q, vendor_id=vendor_id, search=search)
    q = _apply_market_sector(q, market_sector=market_sector)
    result = await session.execute(q)
    return result.scalar_one()


async def get_vendor_count(
    session: AsyncSession,
    *,
    bu_ids: list[UUID] | None = None,
    vendor_id: UUID | None = None,
    search: str | None = None,
) -> int:
    """Count distinct vendors with active subscriptions.

    BUG-8 fix: use Subscription table (consistent with other overview metrics)
    instead of Contract table which has different status semantics.
    """
    q = (
        select(func.count(Contract.vendor_id.distinct()))
        .select_from(Subscription)
        .join(Contract, Subscription.contract_id == Contract.contract_id)
        .where(
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
            Contract.deleted_at.is_(None),
        )
    )
    if bu_ids is not None:
        q = q.where(Subscription.business_unit_id.in_(bu_ids))
    # Contract already joined above; only Vendor join needed for search.
    q = _apply_vendor_search(
        q, vendor_id=vendor_id, search=search, contract_joined=True,
    )
    result = await session.execute(q)
    return result.scalar_one()


async def get_spend_by_vendor(
    session: AsyncSession,
    *,
    bu_ids: list[UUID] | None = None,
    reporting_currency: str,
    tenant_id: UUID | None = None,
    vendor_id: UUID | None = None,
    search: str | None = None,
) -> list[tuple]:
    """Return (vendor_id, vendor_name, logo_url, total_annual_cost, subscription_count)
    ordered by total desc. Returns all vendors; caller truncates to top 10 + other.

    Costs are always FX-normalised to reporting_currency (R-CST-01).
    """
    fx = _latest_fx_rate_subquery(reporting_currency, tenant_id=tenant_id)
    cost_expr = func.coalesce(func.sum(_normalised_cost_expr(fx)), 0)
    q = (
        select(
            Contract.vendor_id,
            Vendor.vendor_name,
            Vendor.logo_url,
            cost_expr.label("total_cost"),
            func.count(Subscription.subscription_id).label("sub_count"),
        )
        .outerjoin(fx, Subscription.currency_code == fx.c.from_currency)
        .join(Contract, Subscription.contract_id == Contract.contract_id)
        .join(Vendor, Contract.vendor_id == Vendor.vendor_id)
        .where(
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
            Contract.deleted_at.is_(None),
        )
        .group_by(Contract.vendor_id, Vendor.vendor_name, Vendor.logo_url)
        .order_by(cost_expr.desc())
    )
    if bu_ids is not None:
        q = q.where(Subscription.business_unit_id.in_(bu_ids))
    # Contract and Vendor already joined above.
    q = _apply_vendor_search(
        q, vendor_id=vendor_id, search=search,
        contract_joined=True, vendor_joined=True,
    )
    result = await session.execute(q)
    return list(result.all())


async def get_spend_by_business_unit(
    session: AsyncSession,
    *,
    bu_ids: list[UUID] | None = None,
    reporting_currency: str,
    tenant_id: UUID | None = None,
    vendor_id: UUID | None = None,
    search: str | None = None,
) -> list[tuple]:
    """Return (business_unit_id, unit_name, total_annual_cost).

    Costs are always FX-normalised to reporting_currency (R-CST-01).
    """
    fx = _latest_fx_rate_subquery(reporting_currency, tenant_id=tenant_id)
    cost_expr = func.coalesce(func.sum(_normalised_cost_expr(fx)), 0)
    q = (
        select(
            Subscription.business_unit_id,
            BusinessUnit.unit_name,
            cost_expr.label("total_cost"),
        )
        .outerjoin(fx, Subscription.currency_code == fx.c.from_currency)
        .join(BusinessUnit, Subscription.business_unit_id == BusinessUnit.business_unit_id)
        .where(
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
        )
        .group_by(Subscription.business_unit_id, BusinessUnit.unit_name)
        .order_by(cost_expr.desc())
    )
    if bu_ids is not None:
        q = q.where(Subscription.business_unit_id.in_(bu_ids))
    q = _apply_vendor_search(q, vendor_id=vendor_id, search=search)
    result = await session.execute(q)
    return list(result.all())


async def get_spend_by_commodity_category(
    session: AsyncSession,
    *,
    bu_ids: list[UUID] | None = None,
    reporting_currency: str,
    tenant_id: UUID | None = None,
    vendor_id: UUID | None = None,
    search: str | None = None,
    market_sector: str | None = None,
) -> list[tuple]:
    """Return (category_name, total_annual_cost, subscription_count).

    Joins: subscription -> product -> commodity_coverage -> commodity -> category.

    BUG-3 fix: a product may cover multiple commodities within the same
    category (e.g. WTI Crude & Brent Crude both under "Energy").  The raw
    join would duplicate subscription.annual_cost once per coverage row.
    We first deduplicate to one row per (subscription, category) using a
    subquery, then aggregate.

    Costs are always FX-normalised to reporting_currency (R-CST-01).
    """
    from app.shared.reference_data import Commodity, CommodityCategory

    # Subquery: distinct (subscription_id, category_name, normalised_cost) pairs.
    # _normalised_cost_expr uses COALESCE(rate, 1) so same-currency rows are
    # passed through unchanged without requiring a TenantFxRate row.
    fx = _latest_fx_rate_subquery(reporting_currency, tenant_id=tenant_id)
    sub_cat = (
        select(
            Subscription.subscription_id,
            CommodityCategory.category_name,
            _normalised_cost_expr(fx).label("annual_cost"),
        )
        .outerjoin(fx, Subscription.currency_code == fx.c.from_currency)
        .join(VendorProduct, Subscription.product_id == VendorProduct.product_id)
        .join(
            ProductCommodityCoverage,
            VendorProduct.product_id == ProductCommodityCoverage.product_id,
        )
        .join(Commodity, ProductCommodityCoverage.commodity_id == Commodity.commodity_id)
        .join(
            CommodityCategory,
            Commodity.category_id == CommodityCategory.category_id,
        )
        .where(
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
        )
    )
    if bu_ids is not None:
        sub_cat = sub_cat.where(Subscription.business_unit_id.in_(bu_ids))
    sub_cat = _apply_market_sector(sub_cat, market_sector=market_sector)
    # VendorProduct already joined above; Contract/Vendor not yet.
    sub_cat = _apply_vendor_search(sub_cat, vendor_id=vendor_id, search=search)
    sub_cat = sub_cat.distinct().subquery()

    # NEW-18 fix: use explicit count(subscription_id) instead of ambiguous count(*)
    q = (
        select(
            sub_cat.c.category_name,
            func.coalesce(func.sum(sub_cat.c.annual_cost), 0).label("total_cost"),
            func.count(sub_cat.c.subscription_id).label("sub_count"),
        )
        .group_by(sub_cat.c.category_name)
        .order_by(func.sum(sub_cat.c.annual_cost).desc())
    )
    result = await session.execute(q)
    return list(result.all())


async def get_spend_by_commodity_category_with_datatype(
    session: AsyncSession,
    *,
    bu_ids: list[UUID] | None = None,
    reporting_currency: str,
    tenant_id: UUID | None = None,
    vendor_id: UUID | None = None,
    search: str | None = None,
    market_sector: str | None = None,
) -> list[tuple]:
    """Return (category_name, data_type_label, total_annual_cost, subscription_count).

    Joins commodity and datatype coverage paths from the same product.
    Deduplicates to one (subscription_id, category_name, data_type_label) row before
    aggregating so that multiple commodity rows within the same category and multiple
    datatype rows for the same type do not inflate costs.
    """
    from app.shared.reference_data import Commodity, CommodityCategory, DataType

    fx = _latest_fx_rate_subquery(reporting_currency, tenant_id=tenant_id)
    sub_cat_dt = (
        select(
            Subscription.subscription_id,
            CommodityCategory.category_name,
            DataType.label.label("data_type_label"),
            _normalised_cost_expr(fx).label("annual_cost"),
        )
        .outerjoin(fx, Subscription.currency_code == fx.c.from_currency)
        .join(VendorProduct, Subscription.product_id == VendorProduct.product_id)
        .join(ProductCommodityCoverage, VendorProduct.product_id == ProductCommodityCoverage.product_id)
        .join(Commodity, ProductCommodityCoverage.commodity_id == Commodity.commodity_id)
        .join(CommodityCategory, Commodity.category_id == CommodityCategory.category_id)
        .join(ProductDatatypeCoverage, VendorProduct.product_id == ProductDatatypeCoverage.product_id)
        .join(DataType, ProductDatatypeCoverage.data_type_id == DataType.data_type_id)
        .where(
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
            ProductDatatypeCoverage.deleted_at.is_(None),
        )
    )
    if bu_ids is not None:
        sub_cat_dt = sub_cat_dt.where(Subscription.business_unit_id.in_(bu_ids))
    sub_cat_dt = _apply_market_sector(sub_cat_dt, market_sector=market_sector)
    sub_cat_dt = _apply_vendor_search(sub_cat_dt, vendor_id=vendor_id, search=search)
    sub_cat_dt = sub_cat_dt.distinct().subquery()

    q = (
        select(
            sub_cat_dt.c.category_name,
            sub_cat_dt.c.data_type_label,
            func.coalesce(func.sum(sub_cat_dt.c.annual_cost), 0).label("total_cost"),
            func.count(sub_cat_dt.c.subscription_id).label("sub_count"),
        )
        .group_by(sub_cat_dt.c.category_name, sub_cat_dt.c.data_type_label)
        .order_by(sub_cat_dt.c.category_name, func.sum(sub_cat_dt.c.annual_cost).desc())
    )
    result = await session.execute(q)
    return list(result.all())


async def get_spend_by_bu_with_datatype(
    session: AsyncSession,
    *,
    bu_ids: list[UUID] | None = None,
    reporting_currency: str,
    tenant_id: UUID | None = None,
    vendor_id: UUID | None = None,
    search: str | None = None,
) -> list[tuple]:
    """Return (business_unit_id, unit_name, data_type_label, total_annual_cost).

    Deduplicates to one (subscription_id, business_unit_id, data_type_label) row
    before aggregating to prevent double-counting from multiple datatype coverages
    on the same product.
    """
    from app.shared.reference_data import DataType

    fx = _latest_fx_rate_subquery(reporting_currency, tenant_id=tenant_id)
    sub_bu_dt = (
        select(
            Subscription.subscription_id,
            Subscription.business_unit_id,
            BusinessUnit.unit_name,
            DataType.label.label("data_type_label"),
            _normalised_cost_expr(fx).label("annual_cost"),
        )
        .outerjoin(fx, Subscription.currency_code == fx.c.from_currency)
        .join(BusinessUnit, Subscription.business_unit_id == BusinessUnit.business_unit_id)
        .join(VendorProduct, Subscription.product_id == VendorProduct.product_id)
        .join(ProductDatatypeCoverage, VendorProduct.product_id == ProductDatatypeCoverage.product_id)
        .join(DataType, ProductDatatypeCoverage.data_type_id == DataType.data_type_id)
        .where(
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
            ProductDatatypeCoverage.deleted_at.is_(None),
        )
    )
    if bu_ids is not None:
        sub_bu_dt = sub_bu_dt.where(Subscription.business_unit_id.in_(bu_ids))
    sub_bu_dt = _apply_vendor_search(sub_bu_dt, vendor_id=vendor_id, search=search)
    sub_bu_dt = sub_bu_dt.distinct().subquery()

    q = (
        select(
            sub_bu_dt.c.business_unit_id,
            sub_bu_dt.c.unit_name,
            sub_bu_dt.c.data_type_label,
            func.coalesce(func.sum(sub_bu_dt.c.annual_cost), 0).label("total_cost"),
        )
        .group_by(sub_bu_dt.c.business_unit_id, sub_bu_dt.c.unit_name, sub_bu_dt.c.data_type_label)
        .order_by(sub_bu_dt.c.unit_name, func.sum(sub_bu_dt.c.annual_cost).desc())
    )
    result = await session.execute(q)
    return list(result.all())


async def get_subscription_count_by_status(
    session: AsyncSession,
    *,
    bu_ids: list[UUID] | None = None,
    vendor_id: UUID | None = None,
    search: str | None = None,
) -> list[tuple]:
    """Return (status, count)."""
    q = (
        select(
            Subscription.subscription_status,
            func.count().label("cnt"),
        )
        .where(Subscription.deleted_at.is_(None))
        .group_by(Subscription.subscription_status)
        .order_by(func.count().desc())
    )
    if bu_ids is not None:
        q = q.where(Subscription.business_unit_id.in_(bu_ids))
    q = _apply_vendor_search(q, vendor_id=vendor_id, search=search)
    result = await session.execute(q)
    return list(result.all())


async def get_average_cost_per_subscription(
    session: AsyncSession,
    *,
    bu_ids: list[UUID] | None = None,
    reporting_currency: str | None = None,
    tenant_id: UUID | None = None,
    vendor_id: UUID | None = None,
    search: str | None = None,
    market_sector: str | None = None,
) -> Decimal:
    """BUG-2 fix: when reporting_currency is provided, costs are FX-normalised."""
    if reporting_currency:
        fx = _latest_fx_rate_subquery(reporting_currency, tenant_id=tenant_id)
        q = (
            select(func.coalesce(func.avg(_normalised_cost_expr(fx)), 0))
            .outerjoin(fx, Subscription.currency_code == fx.c.from_currency)
            .where(
                Subscription.deleted_at.is_(None),
                Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
            )
        )
    else:
        q = select(func.coalesce(func.avg(Subscription.annual_cost), 0)).where(
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
        )
    if bu_ids is not None:
        q = q.where(Subscription.business_unit_id.in_(bu_ids))
    q = _apply_vendor_search(q, vendor_id=vendor_id, search=search)
    q = _apply_market_sector(q, market_sector=market_sector)
    result = await session.execute(q)
    return result.scalar_one()


# ─── Renewals Dashboard ─────────────────────────────────────────────────────


async def get_contracts_expiring_by_month(
    session: AsyncSession,
    months: int = 12,
    *,
    bu_ids: list[UUID] | None = None,
    reporting_currency: str | None = None,
    tenant_id: UUID | None = None,
    vendor_id: UUID | None = None,
    year: int | None = None,
    quarter: str | None = None,
) -> list[tuple]:
    """Return (month_str, contract_count, total_value_at_risk) for the next N months.

    ISSUE-11 fix: use dateutil-style month offset via INTERVAL instead of
    months * 31 approximation.
    FX fix: when reporting_currency is provided, contract values are FX-normalised.
    """
    from dateutil.relativedelta import relativedelta

    today = date.today()
    horizon = today + relativedelta(months=months)

    # Build date-range conditions.  When a specific year is requested we scope
    # to that calendar year (ignoring the rolling-window default) so the user
    # can navigate to any historical or future renewal year.
    if year is not None:
        date_conditions: list = [
            Contract.deleted_at.is_(None),
            Contract.contract_status.in_(["ACTIVE", "EXPIRING"]),
            func.extract("year", Contract.contract_end_date) == year,
        ]
    else:
        date_conditions = [
            Contract.deleted_at.is_(None),
            Contract.contract_status.in_(["ACTIVE", "EXPIRING"]),
            Contract.contract_end_date >= today,
            Contract.contract_end_date <= horizon,
        ]
    if quarter is not None:
        date_conditions.append(
            func.extract("quarter", Contract.contract_end_date) == _QUARTER_TO_INT[quarter]
        )

    # Use a SQL literal for the date format so that SELECT, GROUP BY, and
    # ORDER BY reference the same expression (avoids asyncpg bind-parameter
    # mismatch where $1 != $10 at prepare time).
    date_fmt = text("'YYYY-MM'")
    month_expr = func.to_char(Contract.contract_end_date, date_fmt)

    if reporting_currency:
        fx = _latest_fx_rate_subquery(reporting_currency, tenant_id=tenant_id)
        value_expr = func.coalesce(
            func.sum(_normalised_cost_expr(fx, Contract.annual_contract_value)), 0
        )
        q = (
            select(
                month_expr.label("month"),
                func.count(Contract.contract_id.distinct()).label("cnt"),
                value_expr.label("value"),
            )
            .outerjoin(fx, Contract.currency_code == fx.c.from_currency)
            .where(*date_conditions)
        )
    else:
        q = (
            select(
                month_expr.label("month"),
                func.count(Contract.contract_id.distinct()).label("cnt"),
                func.coalesce(func.sum(Contract.annual_contract_value), 0).label("value"),
            )
            .where(*date_conditions)
        )
    if bu_ids is not None:
        # BUG-1 fix: use IN subquery instead of JOIN to avoid duplicating
        # contract rows (and inflating SUM) when a contract has multiple
        # subscriptions in the user's BU scope.
        q = q.where(Contract.contract_id.in_(
            select(Subscription.contract_id).where(
                Subscription.business_unit_id.in_(bu_ids),
                Subscription.deleted_at.is_(None),
            )
        ))
    if vendor_id is not None:
        q = q.where(Contract.vendor_id == vendor_id)
    q = q.group_by(month_expr).order_by(month_expr)
    result = await session.execute(q)
    return list(result.all())


async def get_notice_deadline_counts(
    session: AsyncSession,
    *,
    bu_ids: list[UUID] | None = None,
    vendor_id: UUID | None = None,
) -> tuple[int, int, int]:
    """Return (count_30d, count_60d, count_90d) for notice deadlines."""
    today = date.today()

    async def _count_within(days: int) -> int:
        horizon = today + timedelta(days=days)
        q = (
            select(func.count(Contract.contract_id.distinct()))
            .select_from(Contract)
            .where(
                Contract.deleted_at.is_(None),
                Contract.contract_status.in_(["ACTIVE", "EXPIRING"]),
                Contract.notice_deadline_date.isnot(None),
                Contract.notice_deadline_date >= today,
                Contract.notice_deadline_date <= horizon,
            )
        )
        if bu_ids is not None:
            q = q.join(
                Subscription, Contract.contract_id == Subscription.contract_id,
            ).where(
                Subscription.business_unit_id.in_(bu_ids),
                Subscription.deleted_at.is_(None),
            )
        if vendor_id is not None:
            q = q.where(Contract.vendor_id == vendor_id)
        result = await session.execute(q)
        return result.scalar_one()

    return await _count_within(30), await _count_within(60), await _count_within(90)


async def get_auto_renewing_requiring_action(
    session: AsyncSession,
    *,
    bu_ids: list[UUID] | None = None,
    vendor_id: UUID | None = None,
) -> int:
    """Count auto-renewal contracts with notice deadline within 30 days
    and no ACTIONED milestone.

    ISSUE-10 fix: removed spurious .correlate(Contract) from subquery.
    """
    today = date.today()
    horizon = today + timedelta(days=30)

    actioned_contracts = (
        select(RenewalMilestone.contract_id)
        .where(RenewalMilestone.alert_status == AlertStatus.ACTIONED)
        .distinct()
    )

    q = (
        select(func.count(Contract.contract_id.distinct()))
        .select_from(Contract)
        .where(
            Contract.deleted_at.is_(None),
            Contract.contract_status.in_(["ACTIVE", "EXPIRING"]),
            Contract.auto_renewal.is_(True),
            Contract.notice_deadline_date.isnot(None),
            Contract.notice_deadline_date >= today,
            Contract.notice_deadline_date <= horizon,
            Contract.contract_id.notin_(actioned_contracts),
        )
    )
    if bu_ids is not None:
        q = q.join(
            Subscription, Contract.contract_id == Subscription.contract_id,
        ).where(
            Subscription.business_unit_id.in_(bu_ids),
            Subscription.deleted_at.is_(None),
        )
    if vendor_id is not None:
        q = q.where(Contract.vendor_id == vendor_id)
    result = await session.execute(q)
    return result.scalar_one()


async def get_contracts_by_risk_category(
    session: AsyncSession,
    *,
    bu_ids: list[UUID] | None = None,
    vendor_id: UUID | None = None,
) -> list[tuple]:
    """Return (risk_level, count).

    Risk is computed from days to expiry:
    CRITICAL: <=30 days, HIGH: <=60, MEDIUM: <=90, LOW: >90

    NOTE: This is a simplified bucketing using days-to-expiry only.
    The full spec R-REN-03 defines a 5-factor weighted composite score
    (contract value, notice period, auto-renewal, days remaining, vendor
    dependency). The composite risk engine is implemented in the renewals
    domain; this dashboard helper uses the simplified version for fast
    SQL-level aggregation suitable for the overview/renewals dashboards.
    """
    today = date.today()

    q = (
        select(
            case(
                (Contract.contract_end_date <= today + timedelta(days=30), "CRITICAL"),
                (Contract.contract_end_date <= today + timedelta(days=60), "HIGH"),
                (Contract.contract_end_date <= today + timedelta(days=90), "MEDIUM"),
                else_="LOW",
            ).label("risk_level"),
            func.count(Contract.contract_id.distinct()).label("cnt"),
        )
        .where(
            Contract.deleted_at.is_(None),
            Contract.contract_status.in_(["ACTIVE", "EXPIRING"]),
            Contract.contract_end_date >= today,
            Contract.contract_end_date <= today + timedelta(days=365),
        )
    )
    if bu_ids is not None:
        q = q.join(
            Subscription, Contract.contract_id == Subscription.contract_id,
        ).where(
            Subscription.business_unit_id.in_(bu_ids),
            Subscription.deleted_at.is_(None),
        )
    if vendor_id is not None:
        q = q.where(Contract.vendor_id == vendor_id)
    q = (
        q.group_by(literal_column("risk_level"))
        .order_by(literal_column("cnt").desc())
    )
    result = await session.execute(q)
    return list(result.all())


# ─── Usage Dashboard ─────────────────────────────────────────────────────────


async def get_overall_utilisation_rate(
    session: AsyncSession,
    *,
    bu_ids: list[UUID] | None = None,
    vendor_id: UUID | None = None,
) -> Decimal:
    """Cost-weighted average utilisation: SUM(util_pct * annual_cost) / SUM(annual_cost).

    Uses the latest usage record per subscription.

    BUG-2 fix: group latest-usage by (subscription_id, usage_type) so we get
    one row per usage type, then average the utilisation_pct per subscription
    before weighting by cost — preventing double-counting of annual_cost when
    a subscription has multiple usage types.
    """
    latest_usage = (
        select(
            UsageRecord.subscription_id,
            UsageRecord.usage_type,
            func.max(UsageRecord.period_end).label("max_period"),
        )
        .group_by(UsageRecord.subscription_id, UsageRecord.usage_type)
        .subquery()
    )

    # Average utilisation per subscription across usage types
    sub_util = (
        select(
            UsageRecord.subscription_id,
            func.avg(UsageRecord.utilisation_pct).label("avg_util_pct"),
        )
        .join(latest_usage, and_(
            UsageRecord.subscription_id == latest_usage.c.subscription_id,
            UsageRecord.usage_type == latest_usage.c.usage_type,
            UsageRecord.period_end == latest_usage.c.max_period,
        ))
        .where(UsageRecord.utilisation_pct.isnot(None))
        .group_by(UsageRecord.subscription_id)
        .subquery()
    )

    q = (
        select(
            func.coalesce(
                func.sum(sub_util.c.avg_util_pct * Subscription.annual_cost)
                / func.nullif(func.sum(Subscription.annual_cost), 0),
                0,
            )
        )
        .join(sub_util, Subscription.subscription_id == sub_util.c.subscription_id)
        .where(
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
        )
    )
    if bu_ids is not None:
        q = q.where(Subscription.business_unit_id.in_(bu_ids))
    q = _apply_vendor_search(q, vendor_id=vendor_id, search=None)
    result = await session.execute(q)
    return result.scalar_one()


async def get_under_utilised_summary(
    session: AsyncSession,
    threshold_pct: int,
    *,
    bu_ids: list[UUID] | None = None,
    reporting_currency: str | None = None,
    tenant_id: UUID | None = None,
    vendor_id: UUID | None = None,
) -> tuple[int, Decimal]:
    """Return (count, total_waste_cost) for under-utilised subscriptions.

    BUG-2 fix: average utilisation across usage types per subscription first,
    then compare against threshold — prevents double-counting.

    NEW-4 fix: when reporting_currency is provided, waste costs are FX-normalised.
    """
    latest_usage = (
        select(
            UsageRecord.subscription_id,
            UsageRecord.usage_type,
            func.max(UsageRecord.period_end).label("max_period"),
        )
        .group_by(UsageRecord.subscription_id, UsageRecord.usage_type)
        .subquery()
    )

    sub_util = (
        select(
            UsageRecord.subscription_id,
            func.avg(UsageRecord.utilisation_pct).label("avg_util_pct"),
        )
        .join(latest_usage, and_(
            UsageRecord.subscription_id == latest_usage.c.subscription_id,
            UsageRecord.usage_type == latest_usage.c.usage_type,
            UsageRecord.period_end == latest_usage.c.max_period,
        ))
        .where(UsageRecord.utilisation_pct.isnot(None))
        .group_by(UsageRecord.subscription_id)
        .subquery()
    )

    if reporting_currency:
        fx = _latest_fx_rate_subquery(reporting_currency, tenant_id=tenant_id)
        cost_expr = _normalised_cost_expr(fx) * (1 - sub_util.c.avg_util_pct / 100)
        q = (
            select(
                func.count().label("cnt"),
                func.coalesce(func.sum(cost_expr), 0).label("waste"),
            )
            .join(sub_util, Subscription.subscription_id == sub_util.c.subscription_id)
            .outerjoin(fx, Subscription.currency_code == fx.c.from_currency)
            .where(
                Subscription.deleted_at.is_(None),
                Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
                sub_util.c.avg_util_pct < threshold_pct,
                sub_util.c.avg_util_pct > 0,
            )
        )
    else:
        q = (
            select(
                func.count().label("cnt"),
                func.coalesce(
                    func.sum(
                        Subscription.annual_cost * (1 - sub_util.c.avg_util_pct / 100)
                    ),
                    0,
                ).label("waste"),
            )
            .join(sub_util, Subscription.subscription_id == sub_util.c.subscription_id)
            .where(
                Subscription.deleted_at.is_(None),
                Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
                sub_util.c.avg_util_pct < threshold_pct,
                sub_util.c.avg_util_pct > 0,
            )
        )
    if bu_ids is not None:
        q = q.where(Subscription.business_unit_id.in_(bu_ids))
    q = _apply_vendor_search(q, vendor_id=vendor_id, search=None)
    result = await session.execute(q)
    row = result.one()
    return row[0], row[1]


async def get_dormant_summary(
    session: AsyncSession,
    dormant_months: int,
    *,
    bu_ids: list[UUID] | None = None,
    reporting_currency: str | None = None,
    tenant_id: UUID | None = None,
    vendor_id: UUID | None = None,
) -> tuple[int, Decimal]:
    """Return (count, total_cost) for dormant subscriptions (no usage in N months).

    ISSUE-11 fix: use dateutil relativedelta instead of months * 30 approximation.
    NEW-4 fix: when reporting_currency is provided, dormant costs are FX-normalised.
    """
    from dateutil.relativedelta import relativedelta

    cutoff = date.today() - relativedelta(months=dormant_months)

    # Subscriptions WITH recent usage
    has_recent_usage = (
        select(UsageRecord.subscription_id)
        .where(UsageRecord.period_end >= cutoff)
        .distinct()
    )

    if reporting_currency:
        fx = _latest_fx_rate_subquery(reporting_currency, tenant_id=tenant_id)
        q = (
            select(
                func.count().label("cnt"),
                func.coalesce(func.sum(_normalised_cost_expr(fx)), 0).label("total_cost"),
            )
            .outerjoin(fx, Subscription.currency_code == fx.c.from_currency)
            .where(
                Subscription.deleted_at.is_(None),
                Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
                Subscription.subscription_id.notin_(has_recent_usage),
                Subscription.start_date <= cutoff,
            )
        )
    else:
        q = (
            select(
                func.count().label("cnt"),
                func.coalesce(func.sum(Subscription.annual_cost), 0).label("total_cost"),
            )
            .select_from(Subscription)
            .where(
                Subscription.deleted_at.is_(None),
                Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
                Subscription.subscription_id.notin_(has_recent_usage),
                Subscription.start_date <= cutoff,
            )
        )
    if bu_ids is not None:
        q = q.where(Subscription.business_unit_id.in_(bu_ids))
    q = _apply_vendor_search(q, vendor_id=vendor_id, search=None)
    result = await session.execute(q)
    row = result.one()
    return row[0], row[1]


async def get_utilisation_by_vendor(
    session: AsyncSession,
    *,
    bu_ids: list[UUID] | None = None,
    vendor_id: UUID | None = None,
    search: str | None = None,
) -> list[tuple]:
    """Return (vendor_name, avg_utilisation_pct, subscription_count).

    BUG-2 fix: average utilisation across usage types per subscription first.
    """
    latest_usage = (
        select(
            UsageRecord.subscription_id,
            UsageRecord.usage_type,
            func.max(UsageRecord.period_end).label("max_period"),
        )
        .group_by(UsageRecord.subscription_id, UsageRecord.usage_type)
        .subquery()
    )

    sub_util = (
        select(
            UsageRecord.subscription_id,
            func.avg(UsageRecord.utilisation_pct).label("avg_util_pct"),
        )
        .join(latest_usage, and_(
            UsageRecord.subscription_id == latest_usage.c.subscription_id,
            UsageRecord.usage_type == latest_usage.c.usage_type,
            UsageRecord.period_end == latest_usage.c.max_period,
        ))
        .where(UsageRecord.utilisation_pct.isnot(None))
        .group_by(UsageRecord.subscription_id)
        .subquery()
    )

    q = (
        select(
            Vendor.vendor_name,
            func.coalesce(func.avg(sub_util.c.avg_util_pct), 0).label("avg_util"),
            func.count(Subscription.subscription_id.distinct()).label("sub_count"),
        )
        .join(sub_util, Subscription.subscription_id == sub_util.c.subscription_id)
        .join(Contract, Subscription.contract_id == Contract.contract_id)
        .join(Vendor, Contract.vendor_id == Vendor.vendor_id)
        .where(
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
        )
        .group_by(Vendor.vendor_name)
        .order_by(func.avg(sub_util.c.avg_util_pct).asc())
    )
    if bu_ids is not None:
        q = q.where(Subscription.business_unit_id.in_(bu_ids))
    # Contract and Vendor already joined above.
    q = _apply_vendor_search(
        q, vendor_id=vendor_id, search=search,
        contract_joined=True, vendor_joined=True,
    )
    result = await session.execute(q)
    return list(result.all())


async def get_utilisation_by_bu(
    session: AsyncSession,
    *,
    bu_ids: list[UUID] | None = None,
    vendor_id: UUID | None = None,
) -> list[tuple]:
    """Return (unit_name, avg_utilisation_pct, subscription_count).

    BUG-2 fix: average utilisation across usage types per subscription first.
    """
    latest_usage = (
        select(
            UsageRecord.subscription_id,
            UsageRecord.usage_type,
            func.max(UsageRecord.period_end).label("max_period"),
        )
        .group_by(UsageRecord.subscription_id, UsageRecord.usage_type)
        .subquery()
    )

    sub_util = (
        select(
            UsageRecord.subscription_id,
            func.avg(UsageRecord.utilisation_pct).label("avg_util_pct"),
        )
        .join(latest_usage, and_(
            UsageRecord.subscription_id == latest_usage.c.subscription_id,
            UsageRecord.usage_type == latest_usage.c.usage_type,
            UsageRecord.period_end == latest_usage.c.max_period,
        ))
        .where(UsageRecord.utilisation_pct.isnot(None))
        .group_by(UsageRecord.subscription_id)
        .subquery()
    )

    q = (
        select(
            BusinessUnit.unit_name,
            func.coalesce(func.avg(sub_util.c.avg_util_pct), 0).label("avg_util"),
            func.count(Subscription.subscription_id.distinct()).label("sub_count"),
        )
        .join(sub_util, Subscription.subscription_id == sub_util.c.subscription_id)
        .join(BusinessUnit, Subscription.business_unit_id == BusinessUnit.business_unit_id)
        .where(
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
        )
        .group_by(BusinessUnit.unit_name)
        .order_by(func.avg(sub_util.c.avg_util_pct).asc())
    )
    if bu_ids is not None:
        q = q.where(Subscription.business_unit_id.in_(bu_ids))
    q = _apply_vendor_search(q, vendor_id=vendor_id, search=None)
    result = await session.execute(q)
    return list(result.all())


# ─── Costs Dashboard ─────────────────────────────────────────────────────────


async def get_quarterly_spend_trend(
    session: AsyncSession,
    quarters: int = 4,
    *,
    bu_ids: list[UUID] | None = None,
    reporting_currency: str | None = None,
    tenant_id: UUID | None = None,
    vendor_id: UUID | None = None,
    year: int | None = None,
    quarter: str | None = None,
) -> list[tuple]:
    """Return (quarter_str, total_spend) from cost history for the last N quarters.

    NEW-7 fix: filters out soft-deleted subscriptions.
    BUG-2 fix: when reporting_currency is provided, costs are FX-normalised
    using the subscription's currency_code and the latest TenantFxRate.
    """
    # Define date_trunc expression ONCE and reuse across SELECT / GROUP BY /
    # ORDER BY.  Using text() for the literal prevents asyncpg from creating
    # separate bind parameters ($1 vs $10) that PostgreSQL cannot prove equal
    # at prepare-time — the same pattern used in get_contracts_expiring_by_month.
    quarter_trunc = func.date_trunc(text("'quarter'"), SubscriptionCostHistory.period_start)
    quarter_label = func.to_char(quarter_trunc, text("'YYYY-\"Q\"Q'"))

    base_filters = [
        Subscription.deleted_at.is_(None),
        SubscriptionCostHistory.period_start >= func.date_trunc(
            text("'quarter'"),
            func.current_date() - text(f"INTERVAL '{quarters * 3} months'"),
        ),
    ]
    if reporting_currency:
        fx = _latest_fx_rate_subquery(reporting_currency, tenant_id=tenant_id)
        cost_expr = func.coalesce(
            func.sum(SubscriptionCostHistory.annual_cost * func.coalesce(fx.c.rate, 1)), 0
        )
        q = (
            select(
                quarter_label.label("quarter"),
                cost_expr.label("spend"),
            )
            .join(
                Subscription,
                SubscriptionCostHistory.subscription_id == Subscription.subscription_id,
            )
            .outerjoin(fx, Subscription.currency_code == fx.c.from_currency)
            .where(*base_filters)
        )
    else:
        q = (
            select(
                quarter_label.label("quarter"),
                func.coalesce(func.sum(SubscriptionCostHistory.annual_cost), 0).label("spend"),
            )
            .join(
                Subscription,
                SubscriptionCostHistory.subscription_id == Subscription.subscription_id,
            )
            .where(*base_filters)
        )
    if bu_ids is not None:
        q = q.where(Subscription.business_unit_id.in_(bu_ids))
    q = _apply_vendor_search(q, vendor_id=vendor_id, search=None)
    q = _apply_year_quarter(q, SubscriptionCostHistory.period_start, year=year, quarter=quarter)
    q = q.group_by(quarter_trunc).order_by(quarter_trunc)
    result = await session.execute(q)
    return list(result.all())


async def get_monthly_spend_trend(
    session: AsyncSession,
    months: int = 12,
    *,
    bu_ids: list[UUID] | None = None,
    reporting_currency: str | None = None,
    tenant_id: UUID | None = None,
    vendor_id: UUID | None = None,
) -> list[tuple]:
    """Return (month_label, total_spend, monthly_budget) for the last N months.

    Budget is derived from company-wide BudgetAllocation.budget_amount / 12
    for the fiscal year matching each month.  budget is NULL when no
    company-wide allocation exists for that year.
    """
    month_trunc = func.date_trunc(text("'month'"), SubscriptionCostHistory.period_start)
    month_label = func.to_char(month_trunc, text("'YYYY-Mon'"))

    base_filter = [
        Subscription.deleted_at.is_(None),
        SubscriptionCostHistory.period_start >= func.date_trunc(
            text("'month'"),
            func.current_date() - text(f"INTERVAL '{months} months'"),
        ),
    ]

    # Budget subquery: company-wide allocation prorated monthly
    budget_sq_q = (
        select(
            BudgetAllocation.fiscal_year,
            (BudgetAllocation.budget_amount / 12).label("monthly_budget"),
        )
        .where(
            BudgetAllocation.business_unit_id.is_(None),
            BudgetAllocation.deleted_at.is_(None),
        )
    )
    if tenant_id is not None:
        budget_sq_q = budget_sq_q.where(BudgetAllocation.tenant_id == tenant_id)
    budget_sq = budget_sq_q.subquery("budget_sq")

    if reporting_currency:
        fx = _latest_fx_rate_subquery(reporting_currency, tenant_id=tenant_id)
        cost_expr = func.coalesce(
            func.sum(SubscriptionCostHistory.annual_cost * func.coalesce(fx.c.rate, 1)), 0
        )
        q = (
            select(
                month_label.label("month"),
                cost_expr.label("spend"),
                func.max(budget_sq.c.monthly_budget).label("budget"),
            )
            .join(
                Subscription,
                SubscriptionCostHistory.subscription_id == Subscription.subscription_id,
            )
            .outerjoin(fx, Subscription.currency_code == fx.c.from_currency)
            .outerjoin(
                budget_sq,
                func.extract("year", month_trunc) == budget_sq.c.fiscal_year,
            )
            .where(*base_filter)
        )
    else:
        q = (
            select(
                month_label.label("month"),
                func.coalesce(func.sum(SubscriptionCostHistory.annual_cost), 0).label("spend"),
                func.max(budget_sq.c.monthly_budget).label("budget"),
            )
            .join(
                Subscription,
                SubscriptionCostHistory.subscription_id == Subscription.subscription_id,
            )
            .outerjoin(
                budget_sq,
                func.extract("year", month_trunc) == budget_sq.c.fiscal_year,
            )
            .where(*base_filter)
        )
    if bu_ids is not None:
        q = q.where(Subscription.business_unit_id.in_(bu_ids))
    q = _apply_vendor_search(q, vendor_id=vendor_id, search=None)
    q = q.group_by(month_trunc).order_by(month_trunc)
    result = await session.execute(q)
    return list(result.all())


async def get_vendor_spend_by_quarter(
    session: AsyncSession,
    quarters: int = 4,
    *,
    bu_ids: list[UUID] | None = None,
    reporting_currency: str | None = None,
    tenant_id: UUID | None = None,
    vendor_id: UUID | None = None,
    year: int | None = None,
    quarter: str | None = None,
) -> list[tuple]:
    """Return (vendor_name, quarter_str, total_spend).

    NEW-7/NEW-8 fix: filters out soft-deleted subscriptions and contracts.
    BUG-2 fix: when reporting_currency is provided, costs are FX-normalised.
    """
    # Single expression objects — see get_quarterly_spend_trend docstring.
    quarter_trunc = func.date_trunc(text("'quarter'"), SubscriptionCostHistory.period_start)
    quarter_label = func.to_char(quarter_trunc, text("'YYYY-\"Q\"Q'"))

    base_filters = [
        Subscription.deleted_at.is_(None),
        Contract.deleted_at.is_(None),
        SubscriptionCostHistory.period_start >= func.date_trunc(
            text("'quarter'"),
            func.current_date() - text(f"INTERVAL '{quarters * 3} months'"),
        ),
    ]
    if reporting_currency:
        fx = _latest_fx_rate_subquery(reporting_currency, tenant_id=tenant_id)
        cost_expr = func.coalesce(
            func.sum(SubscriptionCostHistory.annual_cost * func.coalesce(fx.c.rate, 1)), 0
        )
        q = (
            select(
                Vendor.vendor_name,
                quarter_label.label("quarter"),
                cost_expr.label("spend"),
            )
            .join(
                Subscription,
                SubscriptionCostHistory.subscription_id == Subscription.subscription_id,
            )
            .join(Contract, Subscription.contract_id == Contract.contract_id)
            .join(Vendor, Contract.vendor_id == Vendor.vendor_id)
            .outerjoin(fx, Subscription.currency_code == fx.c.from_currency)
            .where(*base_filters)
        )
    else:
        q = (
            select(
                Vendor.vendor_name,
                quarter_label.label("quarter"),
                func.coalesce(func.sum(SubscriptionCostHistory.annual_cost), 0).label("spend"),
            )
            .join(
                Subscription,
                SubscriptionCostHistory.subscription_id == Subscription.subscription_id,
            )
            .join(Contract, Subscription.contract_id == Contract.contract_id)
            .join(Vendor, Contract.vendor_id == Vendor.vendor_id)
            .where(*base_filters)
        )
    if bu_ids is not None:
        q = q.where(Subscription.business_unit_id.in_(bu_ids))
    # Contract and Vendor already joined above.
    q = _apply_vendor_search(
        q, vendor_id=vendor_id, search=None,
        contract_joined=True, vendor_joined=True,
    )
    q = _apply_year_quarter(q, SubscriptionCostHistory.period_start, year=year, quarter=quarter)
    q = (
        q.group_by(Vendor.vendor_name, quarter_trunc)
        .order_by(Vendor.vendor_name, quarter_trunc)
    )
    result = await session.execute(q)
    return list(result.all())


async def get_avg_seat_cost_by_vendor(
    session: AsyncSession,
    *,
    bu_ids: list[UUID] | None = None,
    reporting_currency: str | None = None,
    tenant_id: UUID | None = None,
    vendor_id: UUID | None = None,
) -> list[tuple]:
    """Return (vendor_name, avg_cost_per_seat).

    BUG-2 fix: when reporting_currency is provided, costs are FX-normalised
    before computing per-seat averages.
    """
    base_filters = [
        Subscription.deleted_at.is_(None),
        Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
        Subscription.licensed_seats.isnot(None),
        Subscription.licensed_seats > 0,
    ]
    if reporting_currency:
        fx = _latest_fx_rate_subquery(reporting_currency, tenant_id=tenant_id)
        normalised_cost = _normalised_cost_expr(fx)
        avg_expr = func.coalesce(
            func.avg(normalised_cost / func.nullif(Subscription.licensed_seats, 0)),
            0,
        )
        q = (
            select(
                Vendor.vendor_name,
                avg_expr.label("avg_seat_cost"),
            )
            .join(Contract, Subscription.contract_id == Contract.contract_id)
            .join(Vendor, Contract.vendor_id == Vendor.vendor_id)
            .outerjoin(fx, Subscription.currency_code == fx.c.from_currency)
            .where(*base_filters)
        )
    else:
        avg_expr = func.coalesce(
            func.avg(Subscription.annual_cost / func.nullif(Subscription.licensed_seats, 0)),
            0,
        )
        q = (
            select(
                Vendor.vendor_name,
                avg_expr.label("avg_seat_cost"),
            )
            .join(Contract, Subscription.contract_id == Contract.contract_id)
            .join(Vendor, Contract.vendor_id == Vendor.vendor_id)
            .where(*base_filters)
        )
    if bu_ids is not None:
        q = q.where(Subscription.business_unit_id.in_(bu_ids))
    # Contract and Vendor already joined above.
    q = _apply_vendor_search(
        q, vendor_id=vendor_id, search=None,
        contract_joined=True, vendor_joined=True,
    )
    q = q.group_by(Vendor.vendor_name).order_by(text("avg_seat_cost DESC"))
    result = await session.execute(q)
    return list(result.all())


async def get_cost_escalation_trend(
    session: AsyncSession,
    quarters: int = 4,
    *,
    bu_ids: list[UUID] | None = None,
    vendor_id: UUID | None = None,
    year: int | None = None,
    quarter: str | None = None,
) -> list[tuple]:
    """Return (quarter_str, avg_change_pct) from cost history for the last N quarters.

    Aggregates SubscriptionCostHistory.change_percentage per quarter.

    NEW-7 fix: filters out soft-deleted subscriptions.
    """
    # Single expression objects — see get_quarterly_spend_trend docstring.
    quarter_trunc = func.date_trunc(text("'quarter'"), SubscriptionCostHistory.period_start)
    quarter_label = func.to_char(quarter_trunc, text("'YYYY-\"Q\"Q'"))

    q = (
        select(
            quarter_label.label("quarter"),
            func.coalesce(func.avg(SubscriptionCostHistory.change_percentage), 0).label("avg_pct"),
        )
        .join(
            Subscription,
            SubscriptionCostHistory.subscription_id == Subscription.subscription_id,
        )
        .where(
            Subscription.deleted_at.is_(None),
            SubscriptionCostHistory.change_percentage.isnot(None),
            SubscriptionCostHistory.period_start >= func.date_trunc(
                text("'quarter'"),
                func.current_date() - text(f"INTERVAL '{quarters * 3} months'"),
            ),
        )
    )
    if bu_ids is not None:
        q = q.where(Subscription.business_unit_id.in_(bu_ids))
    q = _apply_vendor_search(q, vendor_id=vendor_id, search=None)
    q = _apply_year_quarter(q, SubscriptionCostHistory.period_start, year=year, quarter=quarter)
    q = q.group_by(quarter_trunc).order_by(quarter_trunc)
    result = await session.execute(q)
    return list(result.all())


async def get_fx_impact_summary(
    session: AsyncSession,
    reporting_currency: str,
    *,
    bu_ids: list[UUID] | None = None,
    tenant_id: UUID | None = None,
    vendor_id: UUID | None = None,
) -> tuple[Decimal, Decimal]:
    """Return (total_original_cost, total_normalised_cost).

    BUG-5 fix: ``total_original_cost`` is the raw sum of annual_cost values
    without any FX conversion — representing the nominal face-value total
    across all currencies. ``total_normalised_cost`` converts each currency's
    costs to the tenant's reporting_currency using the latest FX rate.

    For single-currency tenants both values will be equal (fx_impact = 0).
    For multi-currency tenants the difference reveals the FX impact:
    a positive fx_impact_amount means FX conversion increases total spend;
    negative means it decreases it.
    """
    q = (
        select(
            Subscription.currency_code,
            func.coalesce(func.sum(Subscription.annual_cost), 0).label("total"),
        )
        .where(
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
        )
        .group_by(Subscription.currency_code)
    )
    if bu_ids is not None:
        q = q.where(Subscription.business_unit_id.in_(bu_ids))
    q = _apply_vendor_search(q, vendor_id=vendor_id, search=None)
    result = await session.execute(q)
    currency_totals = list(result.all())

    total_original = Decimal("0")  # raw sum without FX conversion
    normalised = Decimal("0")      # converted to reporting_currency
    for currency_code, total in currency_totals:
        # Original is always the raw amount (face value)
        total_original += total

        if currency_code == reporting_currency:
            normalised += total
            continue

        # Fetch the latest FX rate for this currency pair
        # NEW-2 fix: scope to current tenant to prevent cross-tenant FX rate contamination
        rate_q = (
            select(TenantFxRate.rate)
            .where(
                TenantFxRate.from_currency == currency_code,
                TenantFxRate.to_currency == reporting_currency,
            )
            .order_by(TenantFxRate.effective_date.desc())
            .limit(1)
        )
        if tenant_id is not None:
            rate_q = rate_q.where(TenantFxRate.tenant_id == tenant_id)
        rate_result = await session.execute(rate_q)
        rate = rate_result.scalar_one_or_none()
        if rate is not None:
            normalised += total * rate
        else:
            # No FX rate available — use 1:1 as fallback
            normalised += total

    return total_original, normalised


# ─── Optimisation Dashboard ──────────────────────────────────────────────────


async def get_total_overlap_savings(
    session: AsyncSession, *, bu_ids: list[UUID] | None = None,
    reporting_currency: str | None = None,
    tenant_id: UUID | None = None,
) -> tuple[Decimal, Decimal]:
    """Return (savings_low, savings_high) from non-excluded overlaps.

    FX fix: when reporting_currency is provided, savings are FX-normalised.
    Overlap savings derive from min(cost_a, cost_b), so the savings currency
    is the currency of whichever subscription had the lower annual cost.
    We join to both subscriptions, use a CASE to pick the savings currency,
    then apply the FX rate.
    """
    if reporting_currency:
        fx = _latest_fx_rate_subquery(reporting_currency, tenant_id=tenant_id)
        sub_a = Subscription.__table__.alias("sub_a")
        sub_b = Subscription.__table__.alias("sub_b")
        # Savings currency = currency of the lower-cost subscription
        savings_currency = case(
            (sub_a.c.annual_cost <= sub_b.c.annual_cost, sub_a.c.currency_code),
            else_=sub_b.c.currency_code,
        )
        q = (
            select(
                func.coalesce(func.sum(
                    OverlapAnalysis.potential_savings_low
                    * func.coalesce(fx.c.rate, 1)
                ), 0),
                func.coalesce(func.sum(
                    OverlapAnalysis.potential_savings_high
                    * func.coalesce(fx.c.rate, 1)
                ), 0),
            )
            .join(sub_a, OverlapAnalysis.subscription_a_id == sub_a.c.subscription_id)
            .join(sub_b, OverlapAnalysis.subscription_b_id == sub_b.c.subscription_id)
            .outerjoin(fx, savings_currency == fx.c.from_currency)
            .where(
                OverlapAnalysis.is_excluded.is_(False),
                OverlapAnalysis.potential_savings_low.isnot(None),
            )
        )
    else:
        q = (
            select(
                func.coalesce(func.sum(OverlapAnalysis.potential_savings_low), 0),
                func.coalesce(func.sum(OverlapAnalysis.potential_savings_high), 0),
            ).where(
                OverlapAnalysis.is_excluded.is_(False),
                OverlapAnalysis.potential_savings_low.isnot(None),
            )
        )
    # Note: BU filtering on overlaps is not directly applicable (overlaps are cross-BU by design).
    result = await session.execute(q)
    row = result.one()
    return row[0], row[1]


async def get_dormant_savings(
    session: AsyncSession,
    dormant_months: int,
    *,
    bu_ids: list[UUID] | None = None,
    reporting_currency: str | None = None,
    tenant_id: UUID | None = None,
    vendor_id: UUID | None = None,
) -> Decimal:
    """Return total annual cost of dormant subscriptions (= potential savings).

    ISSUE-11 fix: use dateutil relativedelta instead of months * 30 approximation.
    NEW-11 fix: when reporting_currency is provided, savings are FX-normalised.
    """
    from dateutil.relativedelta import relativedelta

    cutoff = date.today() - relativedelta(months=dormant_months)
    has_recent_usage = (
        select(UsageRecord.subscription_id)
        .where(UsageRecord.period_end >= cutoff)
        .distinct()
    )
    if reporting_currency:
        fx = _latest_fx_rate_subquery(reporting_currency, tenant_id=tenant_id)
        q = (
            select(func.coalesce(func.sum(_normalised_cost_expr(fx)), 0))
            .outerjoin(fx, Subscription.currency_code == fx.c.from_currency)
            .where(
                Subscription.deleted_at.is_(None),
                Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
                Subscription.subscription_id.notin_(has_recent_usage),
                Subscription.start_date <= cutoff,
            )
        )
    else:
        q = (
            select(func.coalesce(func.sum(Subscription.annual_cost), 0)).where(
                Subscription.deleted_at.is_(None),
                Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
                Subscription.subscription_id.notin_(has_recent_usage),
                Subscription.start_date <= cutoff,
            )
        )
    if bu_ids is not None:
        q = q.where(Subscription.business_unit_id.in_(bu_ids))
    q = _apply_vendor_search(q, vendor_id=vendor_id, search=None)
    result = await session.execute(q)
    return result.scalar_one()


async def get_seat_reduction_savings(
    session: AsyncSession, *, bu_ids: list[UUID] | None = None,
    reporting_currency: str | None = None,
    tenant_id: UUID | None = None,
) -> Decimal:
    """Return total savings from REDUCE_SEATS scenario actions in non-archived scenarios.

    BUG-8 fix: accepts bu_ids and filters via ScenarioAction -> Subscription join
    so BU-restricted users only see savings for their business units.
    NEW-11 fix: when reporting_currency is provided, savings are FX-normalised via
    the subscription's currency_code.
    """
    if reporting_currency:
        fx = _latest_fx_rate_subquery(reporting_currency, tenant_id=tenant_id)
        savings_expr = ScenarioAction.savings_amount * func.coalesce(fx.c.rate, 1)
        q = (
            select(func.coalesce(func.sum(savings_expr), 0))
            .join(
                OptimisationScenario,
                ScenarioAction.scenario_id == OptimisationScenario.scenario_id,
            )
            .join(
                Subscription,
                ScenarioAction.subscription_id == Subscription.subscription_id,
            )
            .outerjoin(fx, Subscription.currency_code == fx.c.from_currency)
            .where(
                ScenarioAction.action_type == ScenarioActionType.REDUCE_SEATS,
                OptimisationScenario.scenario_status.notin_(["ARCHIVED"]),
            )
        )
        if bu_ids is not None:
            q = q.where(Subscription.business_unit_id.in_(bu_ids))
    else:
        q = (
            select(func.coalesce(func.sum(ScenarioAction.savings_amount), 0))
            .join(
                OptimisationScenario,
                ScenarioAction.scenario_id == OptimisationScenario.scenario_id,
            )
            .where(
                ScenarioAction.action_type == ScenarioActionType.REDUCE_SEATS,
                OptimisationScenario.scenario_status.notin_(["ARCHIVED"]),
            )
        )
        if bu_ids is not None:
            q = q.join(
                Subscription,
                ScenarioAction.subscription_id == Subscription.subscription_id,
            ).where(Subscription.business_unit_id.in_(bu_ids))
    result = await session.execute(q)
    return result.scalar_one()


async def get_active_scenario_count(
    session: AsyncSession, *, bu_ids: list[UUID] | None = None,
) -> int:
    """BUG-9 fix: accepts bu_ids to filter scenarios to those with at least
    one action targeting a subscription in the user's business units."""
    q = select(func.count(OptimisationScenario.scenario_id.distinct())).where(
        OptimisationScenario.scenario_status.notin_(["ARCHIVED"]),
    )
    if bu_ids is not None:
        q = (
            q.join(
                ScenarioAction,
                OptimisationScenario.scenario_id == ScenarioAction.scenario_id,
            )
            .join(
                Subscription,
                ScenarioAction.subscription_id == Subscription.subscription_id,
            )
            .where(Subscription.business_unit_id.in_(bu_ids))
        )
    result = await session.execute(q)
    return result.scalar_one()


async def get_scenarios_by_status(
    session: AsyncSession, *, bu_ids: list[UUID] | None = None,
) -> list[tuple]:
    """Return (status, count).

    BUG-9 fix: accepts bu_ids to filter scenarios to those with at least
    one action targeting a subscription in the user's business units.
    """
    q = (
        select(
            OptimisationScenario.scenario_status,
            func.count(OptimisationScenario.scenario_id.distinct()).label("cnt"),
        )
    )
    if bu_ids is not None:
        q = (
            q.join(
                ScenarioAction,
                OptimisationScenario.scenario_id == ScenarioAction.scenario_id,
            )
            .join(
                Subscription,
                ScenarioAction.subscription_id == Subscription.subscription_id,
            )
            .where(Subscription.business_unit_id.in_(bu_ids))
        )
    q = q.group_by(OptimisationScenario.scenario_status)
    result = await session.execute(q)
    return list(result.all())


async def get_scenarios_for_report(
    session: AsyncSession,
    *,
    bu_ids: list[UUID] | None = None,
) -> list:
    """Return all non-archived scenarios ordered by estimated savings desc.

    Used by SCENARIOS_REPORT CSV, XLSX, and PDF generators.
    BU scoping mirrors get_scenarios_by_status: filter to scenarios that have
    at least one action linked to a subscription in the user's BUs.
    """
    q = (
        select(
            OptimisationScenario.scenario_name,
            OptimisationScenario.scenario_type,
            OptimisationScenario.scenario_status,
            OptimisationScenario.estimated_annual_savings,
            OptimisationScenario.current_annual_cost,
            OptimisationScenario.projected_annual_cost,
            OptimisationScenario.currency_code,
            OptimisationScenario.savings_confidence,
            OptimisationScenario.implementation_risk,
        )
        .where(
            OptimisationScenario.deleted_at.is_(None),
            OptimisationScenario.scenario_status.notin_(["ARCHIVED"]),
        )
        .order_by(OptimisationScenario.estimated_annual_savings.desc())
    )
    if bu_ids is not None:
        q = (
            q.join(
                ScenarioAction,
                OptimisationScenario.scenario_id == ScenarioAction.scenario_id,
            )
            .join(
                Subscription,
                ScenarioAction.subscription_id == Subscription.subscription_id,
            )
            .where(Subscription.business_unit_id.in_(bu_ids))
            .distinct()
        )
    result = await session.execute(q)
    return list(result.all())


async def get_scenario_kpi_for_report(
    session: AsyncSession,
    *,
    bu_ids: list[UUID] | None = None,
) -> dict:
    """Single-query KPI aggregation for the SCENARIOS_REPORT.

    Returns active_count, total_savings, approved_savings,
    implemented_savings, under_review_savings.
    """
    savings = OptimisationScenario.estimated_annual_savings
    not_archived = OptimisationScenario.scenario_status.notin_(["ARCHIVED"])
    base_where = [OptimisationScenario.deleted_at.is_(None)]

    agg_q = (
        select(
            func.count(1).filter(
                and_(
                    not_archived,
                    OptimisationScenario.scenario_status.notin_(["ARCHIVED", "IMPLEMENTED"]),
                )
            ).label("active_count"),
            func.coalesce(func.sum(savings).filter(not_archived), Decimal("0")).label("total_savings"),
            func.coalesce(
                func.sum(savings).filter(OptimisationScenario.scenario_status == "APPROVED"),
                Decimal("0"),
            ).label("approved_savings"),
            func.coalesce(
                func.sum(savings).filter(OptimisationScenario.scenario_status == "IMPLEMENTED"),
                Decimal("0"),
            ).label("implemented_savings"),
            func.coalesce(
                func.sum(savings).filter(OptimisationScenario.scenario_status == "UNDER_REVIEW"),
                Decimal("0"),
            ).label("under_review_savings"),
        )
        .select_from(OptimisationScenario)
        .where(*base_where)
    )

    if bu_ids is not None:
        action_bu_subq = (
            select(ScenarioAction.scenario_id)
            .join(Subscription, ScenarioAction.subscription_id == Subscription.subscription_id)
            .where(Subscription.business_unit_id.in_(bu_ids))
            .distinct()
        )
        agg_q = agg_q.where(OptimisationScenario.scenario_id.in_(action_bu_subq))

    row = (await session.execute(agg_q)).one()
    return {
        "active_count": int(row.active_count),
        "total_savings": Decimal(str(row.total_savings)),
        "approved_savings": Decimal(str(row.approved_savings)),
        "implemented_savings": Decimal(str(row.implemented_savings)),
        "under_review_savings": Decimal(str(row.under_review_savings)),
    }


# ─── Executive Summary ───────────────────────────────────────────────────────


async def get_renewal_risk_value_90d(
    session: AsyncSession, *, bu_ids: list[UUID] | None = None,
    reporting_currency: str | None = None,
    tenant_id: UUID | None = None,
) -> tuple[Decimal, int]:
    """Return (total_value_at_risk, contract_count) for contracts expiring in 90 days.

    FX fix: when reporting_currency is provided, contract values are FX-normalised.
    """
    today = date.today()
    horizon = today + timedelta(days=90)
    if reporting_currency:
        fx = _latest_fx_rate_subquery(reporting_currency, tenant_id=tenant_id)
        q = (
            select(
                func.coalesce(
                    func.sum(_normalised_cost_expr(fx, Contract.annual_contract_value)), 0
                ),
                func.count(Contract.contract_id.distinct()),
            )
            .outerjoin(fx, Contract.currency_code == fx.c.from_currency)
            .where(
                Contract.deleted_at.is_(None),
                Contract.contract_status.in_(["ACTIVE", "EXPIRING"]),
                Contract.contract_end_date >= today,
                Contract.contract_end_date <= horizon,
            )
        )
    else:
        q = (
            select(
                func.coalesce(func.sum(Contract.annual_contract_value), 0),
                func.count(Contract.contract_id.distinct()),
            ).where(
                Contract.deleted_at.is_(None),
                Contract.contract_status.in_(["ACTIVE", "EXPIRING"]),
                Contract.contract_end_date >= today,
                Contract.contract_end_date <= horizon,
            )
        )
    if bu_ids is not None:
        # BUG-1 fix: use IN subquery instead of JOIN to avoid duplicating
        # contract rows (and inflating SUM) when a contract has multiple
        # subscriptions in the user's BU scope.
        q = q.where(Contract.contract_id.in_(
            select(Subscription.contract_id).where(
                Subscription.business_unit_id.in_(bu_ids),
                Subscription.deleted_at.is_(None),
            )
        ))
    result = await session.execute(q)
    row = result.one()
    return row[0], row[1]


# ─── Report Export CRUD ──────────────────────────────────────────────────────


async def create_report_export(
    session: AsyncSession, export: ReportExport
) -> ReportExport:
    session.add(export)
    await session.flush()
    result = await session.execute(select(ReportExport).where(ReportExport.export_id == export.export_id))
    return result.scalar_one()


async def get_report_export_by_id(
    session: AsyncSession, export_id: UUID, *, tenant_id: UUID | None = None,
) -> ReportExport | None:
    """NEW-10 fix: accepts optional tenant_id to scope report retrieval
    and prevent cross-tenant report file access."""
    q = select(ReportExport).where(ReportExport.export_id == export_id)
    if tenant_id is not None:
        q = q.where(ReportExport.tenant_id == tenant_id)
    result = await session.execute(q)
    return result.scalar_one_or_none()


async def update_report_export(
    session: AsyncSession, export: ReportExport, data: dict
) -> ReportExport:
    for key, value in data.items():
        setattr(export, key, value)
    await session.flush()
    await session.refresh(export)
    return export


# ─── CSV / Report-context query functions ────────────────────────────────────
# These are repository-layer counterparts to the CSV export and report-context
# service functions.  Vendor model imports (Vendor, VendorProduct) are already
# declared top-level with the cross-domain JOIN dependency comment above.


async def get_subscription_list_rows(
    session: AsyncSession,
    *,
    bu_ids: list[UUID] | None = None,
):
    """Return subscription list rows for CSV export and report context.

    Columns (in order): subscription_id, vendor_name, product_name,
    unit_name, subscription_status, annual_cost, currency_code,
    licensed_seats, actual_users, start_date, end_date.
    """
    q = (
        select(
            Subscription.subscription_id,
            Vendor.vendor_name,
            VendorProduct.product_name,
            BusinessUnit.unit_name,
            Subscription.subscription_status,
            Subscription.annual_cost,
            Subscription.currency_code,
            Subscription.licensed_seats,
            Subscription.actual_users,
            Subscription.start_date,
            Subscription.end_date,
        )
        .join(Contract, Subscription.contract_id == Contract.contract_id)
        .join(Vendor, Contract.vendor_id == Vendor.vendor_id)
        .join(VendorProduct, Subscription.product_id == VendorProduct.product_id)
        .join(BusinessUnit, Subscription.business_unit_id == BusinessUnit.business_unit_id)
        .where(Subscription.deleted_at.is_(None))
        .order_by(Vendor.vendor_name, VendorProduct.product_name)
    )
    if bu_ids is not None:
        q = q.where(Subscription.business_unit_id.in_(bu_ids))
    result = await session.execute(q)
    return result.all()


async def get_renewal_calendar_rows(
    session: AsyncSession,
    *,
    bu_ids: list[UUID] | None = None,
):
    """Return renewal calendar rows for CSV export and report context.

    Columns (in order): contract_id, contract_reference, vendor_name,
    contract_status, contract_end_date, annual_contract_value, currency_code,
    auto_renewal, notice_period_days, notice_deadline_date.
    """
    q = (
        select(
            Contract.contract_id,
            Contract.contract_reference,
            Vendor.vendor_name,
            Contract.contract_status,
            Contract.contract_end_date,
            Contract.annual_contract_value,
            Contract.currency_code,
            Contract.auto_renewal,
            Contract.notice_period_days,
            Contract.notice_deadline_date,
        )
        .join(Vendor, Contract.vendor_id == Vendor.vendor_id)
        .where(
            Contract.deleted_at.is_(None),
            Contract.contract_status.in_(["ACTIVE", "EXPIRING"]),
        )
        .order_by(Contract.contract_end_date.asc())
    )
    if bu_ids is not None:
        q = q.where(Contract.contract_id.in_(
            select(Subscription.contract_id).where(
                Subscription.business_unit_id.in_(bu_ids),
                Subscription.deleted_at.is_(None),
            )
        ))
    result = await session.execute(q)
    return result.all()


async def get_overlap_analysis_rows(session: AsyncSession):
    """Return overlap analysis rows for CSV export and report context.

    Columns (in order): overlap_id, product_a_name, product_b_name,
    commodity_overlap_pct, market_overlap_pct, datatype_overlap_pct,
    composite_overlap_score, overlap_severity, combined_annual_cost,
    potential_savings_low, potential_savings_high, is_excluded.
    """
    product_a = VendorProduct.__table__.alias("product_a")
    product_b = VendorProduct.__table__.alias("product_b")
    q = (
        select(
            OverlapAnalysis.overlap_id,
            product_a.c.product_name.label("product_a_name"),
            product_b.c.product_name.label("product_b_name"),
            OverlapAnalysis.commodity_overlap_pct,
            OverlapAnalysis.market_overlap_pct,
            OverlapAnalysis.datatype_overlap_pct,
            OverlapAnalysis.composite_overlap_score,
            OverlapAnalysis.overlap_severity,
            OverlapAnalysis.combined_annual_cost,
            OverlapAnalysis.potential_savings_low,
            OverlapAnalysis.potential_savings_high,
            OverlapAnalysis.is_excluded,
        )
        .join(product_a, OverlapAnalysis.product_a_id == product_a.c.product_id)
        .join(product_b, OverlapAnalysis.product_b_id == product_b.c.product_id)
        .order_by(OverlapAnalysis.composite_overlap_score.desc())
    )
    result = await session.execute(q)
    return result.all()


# ─── Admin: Job Health ────────────────────────────────────────────────────────


class _TaskSummaryRow(TypedDict):
    task_name: str
    last_run_at: datetime | None
    last_status: str | None
    last_error_msg: str | None
    last_duration_seconds: Any  # Decimal from EXTRACT; None for RUNNING jobs
    total_runs_24h: int
    failed_runs_24h: int


class _RunRow(TypedDict):
    run_id: Any  # uuid.UUID from asyncpg
    job_key: str
    task_name: str
    tenant_id: Any | None  # uuid.UUID or None
    status: str
    attempt: int
    started_at: datetime | None
    finished_at: datetime | None
    error_msg: str | None
    duration_seconds: Any  # Decimal from EXTRACT; None for RUNNING jobs


class JobHealthRaw(TypedDict):
    task_summaries: list[_TaskSummaryRow]
    recent_runs: list[_RunRow]


async def get_job_health(session: AsyncSession) -> JobHealthRaw:
    """Return per-task summaries and recent 50 job runs for the health dashboard.

    All KNOWN_TASK_NAMES are always returned — tasks with no job_runs rows appear
    with null last_run_at/last_status so the UI can show them as NEVER RUN.
    Uses a VALUES clause (never user input) to build the known-tasks anchor.
    """
    # Build inline VALUES table from the hardcoded registry — safe, never user input.
    known_values = ", ".join(f"('{name}')" for name in KNOWN_TASK_NAMES)

    task_rows = await session.execute(
        text(f"""
            WITH known_tasks(task_name) AS (
                VALUES {known_values}
            ),
            latest AS (
                SELECT DISTINCT ON (task_name)
                       task_name,
                       status,
                       started_at,
                       finished_at,
                       error_msg,
                       EXTRACT(EPOCH FROM (finished_at - started_at)) AS duration_seconds
                FROM job_runs
                ORDER BY task_name, created_at DESC
            ),
            stats_24h AS (
                SELECT task_name,
                       COUNT(*)::int AS total_runs_24h,
                       COUNT(*) FILTER (WHERE status = 'ERROR')::int AS failed_runs_24h
                FROM job_runs
                WHERE created_at >= NOW() - INTERVAL '24 hours'
                GROUP BY task_name
            )
            SELECT
                k.task_name,
                l.started_at          AS last_run_at,
                l.status              AS last_status,
                l.error_msg           AS last_error_msg,
                l.duration_seconds    AS last_duration_seconds,
                COALESCE(s.total_runs_24h, 0)  AS total_runs_24h,
                COALESCE(s.failed_runs_24h, 0) AS failed_runs_24h
            FROM known_tasks k
            LEFT JOIN latest l ON l.task_name = k.task_name
            LEFT JOIN stats_24h s ON s.task_name = k.task_name
            ORDER BY k.task_name
        """)
    )

    run_rows = await session.execute(
        text("""
            SELECT run_id,
                   job_key,
                   task_name,
                   tenant_id,
                   status,
                   attempt,
                   started_at,
                   finished_at,
                   error_msg,
                   EXTRACT(EPOCH FROM (finished_at - started_at)) AS duration_seconds
            FROM job_runs
            ORDER BY created_at DESC
            LIMIT 50
        """)
    )

    return {
        "task_summaries": [dict(r._mapping) for r in task_rows.all()],
        "recent_runs": [dict(r._mapping) for r in run_rows.all()],
    }
