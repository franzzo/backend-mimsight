"""Service layer for dashboards, executive summary, and report export.

Assembles dashboard data from repository SQL aggregations.

BUG-1 fix: every dashboard method now resolves the caller's business-unit
scope and forwards it to all repository queries so that
BUSINESS_UNIT_VIEWER users only see data for their assigned BUs.
"""

import asyncio
import csv
import io
import os
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import aiofiles
from jinja2 import Environment, FileSystemLoader
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import EntityNotFound
from app.core.logging_config import get_logger
from app.core.permissions import get_user_business_unit_filter
from app.core.security import CurrentUser
from app.domains.reporting import repository as repo
from app.domains.reporting.models import ReportExport
from app.domains.reporting.schemas import (
    DashboardFilters,
    CostEscalationItem,
    DashboardCostsRead,
    DashboardOptimisationRead,
    DashboardOverviewRead,
    DashboardRenewalsRead,
    DashboardUsageRead,
    DataTypeBreakdownItem,
    ExpiryByMonthItem,
    ExecutiveSummaryRead,
    FxImpactSummary,
    JobHealthResponse,
    JobRunRead,
    JobTaskSummary,
    MonthlySpendItem,
    QuarterlySpendItem,
    ReportExportRead,
    ReportExportRequest,
    ReportTypeOption,
    RiskCategoryCount,
    SavingsByTypeItem,
    SpendByCategoryItem,
    SpendByBUItem,
    SpendByVendorItem,
    SubscriptionCountByStatus,
    UtilisationByBUItem,
    UtilisationByVendorItem,
    VendorAvgSeatCostItem,
    VendorSpendTrendItem,
)
from app.domains.tenants.service import get_configuration, get_tenant
from app.shared.audit import write_audit_log
from app.shared.enums import ReportFormat, ReportStatus, ReportType

logger = get_logger(__name__)


# ─── Template engine ─────────────────────────────────────────────────────────

_templates_dir = Path(__file__).parent / "templates"
_jinja_env = Environment(
    loader=FileSystemLoader(str(_templates_dir)),
    autoescape=True,
)


# ─── BU scoping helpers ─────────────────────────────────────────────────────


async def _resolve_bu_ids(
    session: AsyncSession, current_user: CurrentUser,
) -> list[UUID] | None:
    """Resolve the user's BU scope from their assigned_business_units (R-ACC-02)."""
    from app.domains.tenants import repository as tenant_repo

    user = await tenant_repo.get_user_by_id(session, current_user.user_id)
    if user:
        return get_user_business_unit_filter(
            current_user, user.assigned_business_units,
        )
    return None


async def _resolve_effective_bu_ids(
    session: AsyncSession,
    current_user: CurrentUser,
    filters: DashboardFilters,
) -> list[UUID] | None:
    """Resolve the effective BU scope combining user access + dashboard filters.

    The user's assigned-BU scope (R-ACC-02) is always the outer boundary.
    Dashboard filter params can only narrow it further — never widen.

    Priority / intersection logic
    ─────────────────────────────
    1. ``filters.business_unit_id`` → single-BU restriction.
    2. ``filters.office_location``  → resolved to BU IDs of users at that
       office, then intersected with the result of step 1 (if set).
    3. Both narrowing sets are intersected with the user's own BU scope.

    Returns
    -------
    None        – user is unrestricted AND no BU filter was applied.
    list[UUID]  – the effective set of BU IDs to filter on (may be empty
                  when the user's scope and the filter have no overlap, which
                  correctly produces zero results in all repo queries).
    """
    user_bu_ids = await _resolve_bu_ids(session, current_user)

    # Collect any filter-driven narrowing IDs
    narrowing: list[UUID] | None = None

    if filters.business_unit_id is not None:
        narrowing = [filters.business_unit_id]

    if filters.office_location is not None:
        from sqlalchemy import select as sa_select
        from app.domains.tenants.models import UserAccount

        rows = await session.execute(
            sa_select(UserAccount.assigned_business_units).where(
                UserAccount.office_location == filters.office_location,
                UserAccount.tenant_id == current_user.tenant_id,
                UserAccount.deleted_at.is_(None),
                UserAccount.assigned_business_units.isnot(None),
            )
        )
        office_bu_ids: list[UUID] = []
        for row in rows.scalars().all():
            if row:
                office_bu_ids.extend(row)
        # Deduplicate while preserving order
        seen: set[UUID] = set()
        unique_office_bu_ids = [
            bid for bid in office_bu_ids
            if not (bid in seen or seen.add(bid))  # type: ignore[func-returns-value]
        ]

        if narrowing is not None:
            narrowing_set = set(narrowing)
            narrowing = [bid for bid in unique_office_bu_ids if bid in narrowing_set]
        else:
            narrowing = unique_office_bu_ids

    # No filter narrowing — return user's own scope unchanged
    if narrowing is None:
        return user_bu_ids

    # User is unrestricted; apply filter narrowing directly
    if user_bu_ids is None:
        return narrowing or None

    # Intersection: only IDs present in both the user's scope and the filter
    user_scope = set(user_bu_ids)
    return [bid for bid in narrowing if bid in user_scope] or []


# ─── Overview Dashboard ──────────────────────────────────────────────────────


async def get_dashboard_overview(
    session: AsyncSession,
    current_user: CurrentUser,
    filters: DashboardFilters | None = None,
) -> DashboardOverviewRead:
    _f = filters or DashboardFilters()
    tenant = await get_tenant(session, current_user.tenant_id)
    bu_ids = await _resolve_effective_bu_ids(session, current_user, _f)

    rc = tenant.reporting_currency
    tid = current_user.tenant_id
    total_active = await repo.get_total_active_subscriptions(
        session, bu_ids=bu_ids,
        vendor_id=_f.vendor_id, search=_f.search, market_sector=_f.market_sector,
    )
    total_spend = await repo.get_total_annual_spend(
        session, bu_ids=bu_ids, reporting_currency=rc, tenant_id=tid,
        vendor_id=_f.vendor_id, search=_f.search, market_sector=_f.market_sector,
    )
    vendor_count = await repo.get_vendor_count(
        session, bu_ids=bu_ids, vendor_id=_f.vendor_id, search=_f.search,
    )
    avg_cost = await repo.get_average_cost_per_subscription(
        session, bu_ids=bu_ids, reporting_currency=rc, tenant_id=tid,
        vendor_id=_f.vendor_id, search=_f.search, market_sector=_f.market_sector,
    )

    # Spend by vendor — top 10 + "other"
    vendor_rows = await repo.get_spend_by_vendor(
        session, bu_ids=bu_ids, reporting_currency=rc, tenant_id=tid,
        vendor_id=_f.vendor_id, search=_f.search,
    )
    spend_by_vendor: list[SpendByVendorItem] = []
    other_cost = Decimal("0")
    other_count = 0
    for i, row in enumerate(vendor_rows):
        if i < 10:
            spend_by_vendor.append(SpendByVendorItem(
                vendor_id=row[0],
                vendor_name=row[1],
                logo_url=row[2],
                total_annual_cost=row[3],
                subscription_count=row[4],
            ))
        else:
            other_cost += row[3]
            other_count += row[4]
    if other_cost > 0:
        spend_by_vendor.append(SpendByVendorItem(
            vendor_id=None,
            vendor_name="Other",
            total_annual_cost=other_cost,
            subscription_count=other_count,
        ))

    # Spend by BU (totals + datatype breakdown in parallel)
    bu_rows, bu_dt_rows = await asyncio.gather(
        repo.get_spend_by_business_unit(
            session, bu_ids=bu_ids, reporting_currency=rc, tenant_id=tid,
            vendor_id=_f.vendor_id, search=_f.search,
        ),
        repo.get_spend_by_bu_with_datatype(
            session, bu_ids=bu_ids, reporting_currency=rc, tenant_id=tid,
            vendor_id=_f.vendor_id, search=_f.search,
        ),
    )
    bu_dt_map: dict[str, list[DataTypeBreakdownItem]] = defaultdict(list)
    for row in bu_dt_rows:
        bu_dt_map[str(row[0])].append(DataTypeBreakdownItem(data_type=row[2], annual_cost=row[3]))
    spend_by_bu = [
        SpendByBUItem(
            business_unit_id=r[0],
            unit_name=r[1],
            total_annual_cost=r[2],
            data_type_breakdown=bu_dt_map.get(str(r[0]), []),
        )
        for r in bu_rows
    ]

    # Spend by commodity category (totals + datatype breakdown in parallel)
    cat_rows, cat_dt_rows = await asyncio.gather(
        repo.get_spend_by_commodity_category(
            session, bu_ids=bu_ids, reporting_currency=rc, tenant_id=tid,
            vendor_id=_f.vendor_id, search=_f.search, market_sector=_f.market_sector,
        ),
        repo.get_spend_by_commodity_category_with_datatype(
            session, bu_ids=bu_ids, reporting_currency=rc, tenant_id=tid,
            vendor_id=_f.vendor_id, search=_f.search, market_sector=_f.market_sector,
        ),
    )
    cat_dt_map: dict[str, list[DataTypeBreakdownItem]] = defaultdict(list)
    for row in cat_dt_rows:
        cat_dt_map[row[0]].append(DataTypeBreakdownItem(data_type=row[1], annual_cost=row[2]))
    spend_by_cat = [
        SpendByCategoryItem(
            category_name=r[0],
            total_annual_cost=r[1],
            subscription_count=r[2],
            data_type_breakdown=cat_dt_map.get(r[0], []),
        )
        for r in cat_rows
    ]

    # Count by status
    status_rows = await repo.get_subscription_count_by_status(
        session, bu_ids=bu_ids, vendor_id=_f.vendor_id, search=_f.search,
    )
    count_by_status = [
        SubscriptionCountByStatus(
            status=r[0].value if hasattr(r[0], "value") else str(r[0]),
            count=r[1],
        )
        for r in status_rows
    ]

    return DashboardOverviewRead(
        total_active_subscriptions=total_active,
        total_annual_spend=total_spend,
        reporting_currency=tenant.reporting_currency,
        vendor_count=vendor_count,
        spend_by_vendor=spend_by_vendor,
        spend_by_business_unit=spend_by_bu,
        spend_by_commodity_category=spend_by_cat,
        subscription_count_by_status=count_by_status,
        average_cost_per_subscription=avg_cost,
    )


# ─── Renewals Dashboard ─────────────────────────────────────────────────────


async def get_dashboard_renewals(
    session: AsyncSession,
    current_user: CurrentUser,
    filters: DashboardFilters | None = None,
) -> DashboardRenewalsRead:
    _f = filters or DashboardFilters()
    tenant = await get_tenant(session, current_user.tenant_id)
    bu_ids = await _resolve_effective_bu_ids(session, current_user, _f)
    rc = tenant.reporting_currency
    tid = current_user.tenant_id

    expiry_rows = await repo.get_contracts_expiring_by_month(
        session, months=12, bu_ids=bu_ids,
        reporting_currency=rc, tenant_id=tid,
        vendor_id=_f.vendor_id, year=_f.renewal_year, quarter=_f.quarter,
    )
    expiring_by_month = [
        ExpiryByMonthItem(
            month=r[0], contract_count=r[1], total_value_at_risk=r[2]
        )
        for r in expiry_rows
    ]

    risk_rows = await repo.get_contracts_by_risk_category(
        session, bu_ids=bu_ids, vendor_id=_f.vendor_id,
    )
    risk_counts = [
        RiskCategoryCount(risk_level=r[0], count=r[1])
        for r in risk_rows
    ]

    nd_30, nd_60, nd_90 = await repo.get_notice_deadline_counts(
        session, bu_ids=bu_ids, vendor_id=_f.vendor_id,
    )
    auto_action = await repo.get_auto_renewing_requiring_action(
        session, bu_ids=bu_ids, vendor_id=_f.vendor_id,
    )

    return DashboardRenewalsRead(
        expiring_by_month=expiring_by_month,
        risk_category_counts=risk_counts,
        notice_deadlines_30d=nd_30,
        notice_deadlines_60d=nd_60,
        notice_deadlines_90d=nd_90,
        auto_renewing_requiring_action=auto_action,
        reporting_currency=tenant.reporting_currency,
    )


# ─── Usage Dashboard ─────────────────────────────────────────────────────────


async def get_dashboard_usage(
    session: AsyncSession,
    current_user: CurrentUser,
    filters: DashboardFilters | None = None,
) -> DashboardUsageRead:
    _f = filters or DashboardFilters()
    tenant = await get_tenant(session, current_user.tenant_id)
    config = await get_configuration(session, current_user.tenant_id)
    bu_ids = await _resolve_effective_bu_ids(session, current_user, _f)
    rc = tenant.reporting_currency
    tid = current_user.tenant_id

    overall_rate = await repo.get_overall_utilisation_rate(
        session, bu_ids=bu_ids, vendor_id=_f.vendor_id,
    )
    under_count, waste_cost = await repo.get_under_utilised_summary(
        session, config.under_utilised_threshold_pct, bu_ids=bu_ids,
        reporting_currency=rc, tenant_id=tid, vendor_id=_f.vendor_id,
    )
    dormant_count, dormant_cost = await repo.get_dormant_summary(
        session, config.dormant_threshold_months, bu_ids=bu_ids,
        reporting_currency=rc, tenant_id=tid, vendor_id=_f.vendor_id,
    )

    vendor_rows = await repo.get_utilisation_by_vendor(
        session, bu_ids=bu_ids, vendor_id=_f.vendor_id, search=_f.search,
    )
    util_by_vendor = [
        UtilisationByVendorItem(
            vendor_name=r[0], avg_utilisation_pct=r[1], subscription_count=r[2]
        )
        for r in vendor_rows
    ]

    bu_rows = await repo.get_utilisation_by_bu(
        session, bu_ids=bu_ids, vendor_id=_f.vendor_id,
    )
    util_by_bu = [
        UtilisationByBUItem(
            unit_name=r[0], avg_utilisation_pct=r[1], subscription_count=r[2]
        )
        for r in bu_rows
    ]

    return DashboardUsageRead(
        overall_utilisation_rate=overall_rate,
        under_utilised_count=under_count,
        under_utilised_waste_cost=waste_cost,
        dormant_count=dormant_count,
        dormant_cost=dormant_cost,
        utilisation_by_vendor=util_by_vendor,
        utilisation_by_bu=util_by_bu,
        reporting_currency=rc,
    )


# ─── Costs Dashboard ─────────────────────────────────────────────────────────


async def get_dashboard_costs(
    session: AsyncSession,
    current_user: CurrentUser,
    filters: DashboardFilters | None = None,
) -> DashboardCostsRead:
    _f = filters or DashboardFilters()
    tenant = await get_tenant(session, current_user.tenant_id)
    bu_ids = await _resolve_effective_bu_ids(session, current_user, _f)
    tid = current_user.tenant_id

    rc = tenant.reporting_currency
    trend_rows = await repo.get_monthly_spend_trend(
        session, months=12, bu_ids=bu_ids,
        reporting_currency=rc, tenant_id=tid,
        vendor_id=_f.vendor_id,
    )
    spend_trend = [
        MonthlySpendItem(month=r[0], total_spend=r[1], budget=r[2])
        for r in trend_rows
    ]

    vendor_q_rows = await repo.get_vendor_spend_by_quarter(
        session, quarters=4, bu_ids=bu_ids,
        reporting_currency=rc, tenant_id=tid,
        vendor_id=_f.vendor_id, year=_f.renewal_year, quarter=_f.quarter,
    )
    # Group by vendor
    vendor_map: dict[str, list[QuarterlySpendItem]] = defaultdict(list)
    for r in vendor_q_rows:
        vendor_map[r[0]].append(QuarterlySpendItem(quarter=r[1], total_spend=r[2]))
    vendor_trends = [
        VendorSpendTrendItem(vendor_name=name, quarterly_spend=items)
        for name, items in vendor_map.items()
    ]

    seat_rows = await repo.get_avg_seat_cost_by_vendor(
        session, bu_ids=bu_ids, reporting_currency=rc, tenant_id=tid,
        vendor_id=_f.vendor_id,
    )
    seat_costs = [
        VendorAvgSeatCostItem(vendor_name=r[0], avg_cost_per_seat=r[1])
        for r in seat_rows
    ]

    # Cost escalation trends
    escalation_rows = await repo.get_cost_escalation_trend(
        session, quarters=4, bu_ids=bu_ids,
        vendor_id=_f.vendor_id, year=_f.renewal_year, quarter=_f.quarter,
    )
    escalation_trends = [
        CostEscalationItem(quarter=r[0], avg_change_pct=r[1])
        for r in escalation_rows
    ]

    # FX impact (original vs normalised)
    total_original, total_normalised = await repo.get_fx_impact_summary(
        session, tenant.reporting_currency, bu_ids=bu_ids, tenant_id=tid,
        vendor_id=_f.vendor_id,
    )

    return DashboardCostsRead(
        total_spend_trend=spend_trend,
        spend_by_vendor_trend=vendor_trends,
        avg_cost_per_seat_by_vendor=seat_costs,
        cost_escalation_trends=escalation_trends,
        fx_impact=FxImpactSummary(
            total_original_cost=total_original,
            total_normalised_cost=total_normalised,
            fx_impact_amount=total_normalised - total_original,
        ),
        reporting_currency=tenant.reporting_currency,
    )


# ─── Optimisation Dashboard ──────────────────────────────────────────────────


async def get_dashboard_optimisation(
    session: AsyncSession,
    current_user: CurrentUser,
    filters: DashboardFilters | None = None,
) -> DashboardOptimisationRead:
    _f = filters or DashboardFilters()
    tenant = await get_tenant(session, current_user.tenant_id)
    config = await get_configuration(session, current_user.tenant_id)
    bu_ids = await _resolve_effective_bu_ids(session, current_user, _f)
    rc = tenant.reporting_currency
    tid = current_user.tenant_id

    # NEW-11 fix: FX-normalise all savings components so they match the
    # FX-normalised total_spend, preventing mixed-currency % calculations.
    overlap_low, overlap_high = await repo.get_total_overlap_savings(
        session, bu_ids=bu_ids, reporting_currency=rc, tenant_id=tid,
    )
    dormant_savings = await repo.get_dormant_savings(
        session, config.dormant_threshold_months, bu_ids=bu_ids,
        reporting_currency=rc, tenant_id=tid, vendor_id=_f.vendor_id,
    )
    seat_reduction_savings = await repo.get_seat_reduction_savings(
        session, bu_ids=bu_ids, reporting_currency=rc, tenant_id=tid,
    )

    # Total savings: overlaps + dormant + seat reduction
    total_low = overlap_low + dormant_savings + seat_reduction_savings
    total_high = overlap_high + dormant_savings + seat_reduction_savings

    savings_by_type = [
        SavingsByTypeItem(
            saving_type="seat_reduction",
            amount_low=seat_reduction_savings,
            amount_high=seat_reduction_savings,
        ),
        SavingsByTypeItem(
            saving_type="consolidation",
            amount_low=overlap_low,
            amount_high=overlap_high,
        ),
        SavingsByTypeItem(
            saving_type="dormant_removal",
            amount_low=dormant_savings,
            amount_high=dormant_savings,
        ),
    ]

    active_count = await repo.get_active_scenario_count(session, bu_ids=bu_ids)
    status_rows = await repo.get_scenarios_by_status(session, bu_ids=bu_ids)
    scenarios_by_status = {
        r[0].value if hasattr(r[0], "value") else str(r[0]): r[1]
        for r in status_rows
    }

    # Opportunity %
    total_spend = await repo.get_total_annual_spend(
        session, bu_ids=bu_ids, reporting_currency=rc, tenant_id=tid,
        vendor_id=_f.vendor_id,
    )
    opportunity_pct = (
        (total_high / total_spend * 100) if total_spend > 0 else Decimal("0")
    )

    return DashboardOptimisationRead(
        reporting_currency=rc,
        total_identified_savings_low=total_low,
        total_identified_savings_high=total_high,
        savings_by_type=savings_by_type,
        active_scenario_count=active_count,
        scenarios_by_status=scenarios_by_status,
        optimisation_opportunity_pct=round(opportunity_pct, 2),
    )


# ─── Executive Summary (R-ACC-03) ────────────────────────────────────────────


async def get_executive_summary(
    session: AsyncSession, current_user: CurrentUser
) -> ExecutiveSummaryRead:
    """Aggregated summary only — no per-subscription detail.

    R-ACC-03: EXECUTIVE_VIEWER sees summary cost data only.
    This endpoint returns only aggregate metrics by design.
    """
    tenant = await get_tenant(session, current_user.tenant_id)
    config = await get_configuration(session, current_user.tenant_id)
    bu_ids = await _resolve_bu_ids(session, current_user)

    rc = tenant.reporting_currency
    tid = current_user.tenant_id
    total_spend = await repo.get_total_annual_spend(
        session, bu_ids=bu_ids, reporting_currency=rc, tenant_id=tid,
    )
    vendor_count = await repo.get_vendor_count(session, bu_ids=bu_ids)
    active_count = await repo.get_total_active_subscriptions(session, bu_ids=bu_ids)
    risk_value, contracts_90d = await repo.get_renewal_risk_value_90d(
        session, bu_ids=bu_ids, reporting_currency=rc, tenant_id=tid,
    )

    overlap_low, overlap_high = await repo.get_total_overlap_savings(
        session, bu_ids=bu_ids, reporting_currency=rc, tenant_id=tid,
    )
    dormant_savings = await repo.get_dormant_savings(
        session, config.dormant_threshold_months, bu_ids=bu_ids,
        reporting_currency=rc, tenant_id=tid,
    )
    seat_reduction_savings = await repo.get_seat_reduction_savings(
        session, bu_ids=bu_ids, reporting_currency=rc, tenant_id=tid,
    )
    total_savings_low = overlap_low + dormant_savings + seat_reduction_savings
    total_savings_high = overlap_high + dormant_savings + seat_reduction_savings

    opportunity_pct = (
        (total_savings_high / total_spend * 100) if total_spend > 0 else Decimal("0")
    )

    # Top 5 vendors
    vendor_rows = await repo.get_spend_by_vendor(
        session, bu_ids=bu_ids, reporting_currency=rc, tenant_id=tid,
    )
    top_vendors = [
        SpendByVendorItem(
            vendor_id=r[0], vendor_name=r[1],
            total_annual_cost=r[2], subscription_count=r[3],
        )
        for r in vendor_rows[:5]
    ]

    return ExecutiveSummaryRead(
        total_annual_spend=total_spend,
        reporting_currency=tenant.reporting_currency,
        vendor_count=vendor_count,
        active_subscription_count=active_count,
        renewal_risk_value=risk_value,
        contracts_expiring_90d=contracts_90d,
        optimisation_opportunity_pct=round(opportunity_pct, 2),
        total_potential_savings_low=total_savings_low,
        total_potential_savings_high=total_savings_high,
        top_vendor_spend=top_vendors,
    )


# ─── Report Types ────────────────────────────────────────────────────────────

_REPORT_TYPE_LABELS: dict[ReportType, str] = {
    ReportType.EXECUTIVE_SUMMARY: "Executive Summary",
    ReportType.SUBSCRIPTION_LIST: "Subscription List",
    ReportType.RENEWAL_CALENDAR: "Renewal Calendar",
    ReportType.OVERLAP_ANALYSIS: "Overlap Analysis",
    ReportType.COST_BREAKDOWN: "Cost Breakdown",
    ReportType.PORTFOLIO_INSIGHTS: "Portfolio Insights",
    ReportType.SCENARIOS_REPORT: "Optimisation Scenarios",
}


def get_report_types() -> list[ReportTypeOption]:
    return [ReportTypeOption(value=rt.value, label=_REPORT_TYPE_LABELS[rt]) for rt in ReportType]


# ─── Report Export ────────────────────────────────────────────────────────────


async def request_report_export(
    session: AsyncSession,
    data: ReportExportRequest,
    current_user: CurrentUser,
) -> ReportExport:
    """Create a report export record with PENDING status.

    In production, this enqueues an arq task for async generation.
    For now, generates synchronously for simplicity.

    BUG-4 fix: persists the requesting user's BU scope in the parameters
    JSONB field so the async worker can reconstruct it at generation time.
    """
    bu_ids = await _resolve_bu_ids(session, current_user)
    export = ReportExport(
        tenant_id=current_user.tenant_id,
        requested_by=current_user.user_id,
        report_type=data.report_type,
        report_format=data.format,
        status=ReportStatus.PENDING,
        parameters={
            "bu_ids": [str(uid) for uid in bu_ids] if bu_ids is not None else None,
        },
        expires_at=datetime.now(timezone.utc) + timedelta(hours=settings.report_expiry_hours),
    )
    export = await repo.create_report_export(session, export)

    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="report_export.create",
        entity_type="REPORT_EXPORT",
        entity_id=export.export_id,
        new_values={
            "report_type": data.report_type.value,
            "format": data.format.value,
        },
    )

    return export


async def generate_report(
    session: AsyncSession,
    export_id: UUID,
    tenant_id: UUID,
    *,
    current_user: CurrentUser | None = None,
) -> None:
    """Generate the report file (CSV or PDF). Called by worker or synchronously.

    BUG-4 fix: when ``current_user`` is available (synchronous V1 path),
    resolves BU scope from user. When unavailable (async worker path),
    reconstructs BU scope from the ``parameters.bu_ids`` JSONB field
    persisted at export request time (R-ACC-02).

    Updates the export record with file_path, download_url, and COMPLETED status.
    """
    export = await repo.get_report_export_by_id(session, export_id)
    if not export:
        logger.error("Report export not found: %s", export_id)
        return

    # Resolve BU scope for data filtering
    bu_ids: list[UUID] | None = None
    if current_user is not None:
        bu_ids = await _resolve_bu_ids(session, current_user)
    elif export.parameters and export.parameters.get("bu_ids") is not None:
        # BUG-4 fix: reconstruct BU scope from persisted parameters (worker path)
        bu_ids = [UUID(uid) for uid in export.parameters["bu_ids"]]

    try:
        await repo.update_report_export(
            session, export, {"status": ReportStatus.PROCESSING}
        )

        # Ensure output directory exists
        output_dir = Path(settings.report_storage_path) / str(tenant_id)
        output_dir.mkdir(parents=True, exist_ok=True)

        filename = f"{export.report_type.value.lower()}_{export_id}"

        if export.report_format == ReportFormat.CSV:
            file_path = output_dir / f"{filename}.csv"
            await _generate_csv(
                session, export.report_type, file_path, tenant_id, bu_ids=bu_ids,
            )
        elif export.report_format == ReportFormat.XLSX:
            file_path = output_dir / f"{filename}.xlsx"
            await _generate_xlsx(
                session, export.report_type, file_path, tenant_id, bu_ids=bu_ids,
            )
        else:
            file_path = output_dir / f"{filename}.pdf"
            await _generate_pdf(
                session, export.report_type, tenant_id, file_path, bu_ids=bu_ids,
            )

        file_size = file_path.stat().st_size
        download_url = f"/reports/download/{export_id}/{file_path.name}"

        await repo.update_report_export(session, export, {
            "status": ReportStatus.COMPLETED,
            "file_path": str(file_path),
            "download_url": download_url,
            "file_size_bytes": file_size,
            "completed_at": datetime.now(timezone.utc),
        })

    except Exception as e:
        logger.error("Report generation failed [%s]: %s", export_id, str(e))
        await repo.update_report_export(session, export, {
            "status": ReportStatus.FAILED,
            "error_message": str(e),
        })
        raise  # Re-raise to ensure caller is aware of failure


async def get_report_export(
    session: AsyncSession, export_id: UUID, *, tenant_id: UUID | None = None,
) -> ReportExport:
    """NEW-10 fix: accepts tenant_id for tenant-scoped retrieval."""
    export = await repo.get_report_export_by_id(session, export_id, tenant_id=tenant_id)
    if not export:
        raise EntityNotFound("ReportExport", export_id)
    return export


# ─── CSV Generation ──────────────────────────────────────────────────────────


async def _generate_csv(
    session: AsyncSession,
    report_type: ReportType,
    file_path: Path,
    tenant_id: UUID,
    *,
    bu_ids: list[UUID] | None = None,
) -> None:
    """Generate a CSV data dump for the given report type.

    BUG-3 fix: all CSV generators now accept and apply bu_ids for BU scoping.
    """
    if report_type == ReportType.SUBSCRIPTION_LIST:
        await _csv_subscription_list(session, file_path, bu_ids=bu_ids)
    elif report_type == ReportType.RENEWAL_CALENDAR:
        await _csv_renewal_calendar(session, file_path, bu_ids=bu_ids)
    elif report_type == ReportType.OVERLAP_ANALYSIS:
        await _csv_overlap_analysis(session, file_path)
    elif report_type == ReportType.COST_BREAKDOWN:
        await _csv_cost_breakdown(session, file_path, tenant_id, bu_ids=bu_ids)
    elif report_type == ReportType.EXECUTIVE_SUMMARY:
        await _csv_executive_summary(session, file_path, tenant_id, bu_ids=bu_ids)
    elif report_type == ReportType.PORTFOLIO_INSIGHTS:
        await _csv_portfolio_insights(session, file_path, tenant_id)
    elif report_type == ReportType.SCENARIOS_REPORT:
        await _csv_scenarios_report(session, file_path, tenant_id, bu_ids=bu_ids)


async def _csv_subscription_list(
    session: AsyncSession, file_path: Path, *, bu_ids: list[UUID] | None = None,
) -> None:
    rows = await repo.get_subscription_list_rows(session, bu_ids=bu_ids)

    # Use StringIO to build CSV in memory, then write async
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "subscription_id", "vendor", "product", "business_unit",
        "status", "annual_cost", "currency", "licensed_seats",
        "actual_users", "start_date", "end_date",
    ])
    for row in rows:
        writer.writerow([str(v) if v is not None else "" for v in row])

    # Write async to prevent blocking event loop
    async with aiofiles.open(file_path, "w", newline="") as f:
        await f.write(output.getvalue())


async def _csv_renewal_calendar(
    session: AsyncSession, file_path: Path, *, bu_ids: list[UUID] | None = None,
) -> None:
    rows = await repo.get_renewal_calendar_rows(session, bu_ids=bu_ids)

    # Use StringIO to build CSV in memory, then write async
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "contract_id", "reference", "vendor", "status", "end_date",
        "annual_value", "currency", "auto_renewal", "notice_days",
        "notice_deadline",
    ])
    for row in rows:
        writer.writerow([str(v) if v is not None else "" for v in row])

    # Write async to prevent blocking event loop
    async with aiofiles.open(file_path, "w", newline="") as f:
        await f.write(output.getvalue())


async def _csv_overlap_analysis(session: AsyncSession, file_path: Path) -> None:
    """Overlap analysis is cross-BU by design — no BU filtering applied."""
    rows = await repo.get_overlap_analysis_rows(session)

    # Use StringIO to build CSV in memory, then write async
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "overlap_id", "product_a", "product_b", "commodity_pct",
        "market_pct", "datatype_pct", "composite_score", "severity",
        "combined_cost", "savings_low", "savings_high", "excluded",
    ])
    for row in rows:
        writer.writerow([str(v) if v is not None else "" for v in row])

    # Write async to prevent blocking event loop
    async with aiofiles.open(file_path, "w", newline="") as f:
        await f.write(output.getvalue())


async def _csv_cost_breakdown(
    session: AsyncSession, file_path: Path, tenant_id: UUID,
    *, bu_ids: list[UUID] | None = None,
) -> None:
    # NEW-6 fix: pass reporting_currency and tenant_id for FX normalization
    tenant = await get_tenant(session, tenant_id)
    rc = tenant.reporting_currency
    bu_rows = await repo.get_spend_by_business_unit(
        session, bu_ids=bu_ids, reporting_currency=rc, tenant_id=tenant_id,
    )
    vendor_rows = await repo.get_spend_by_vendor(
        session, bu_ids=bu_ids, reporting_currency=rc, tenant_id=tenant_id,
    )

    # Use StringIO to build CSV in memory, then write async
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["section", "name", "total_annual_cost", "count"])
    for r in vendor_rows:
        writer.writerow(["vendor", r[1], str(r[2]), r[3]])
    for r in bu_rows:
        writer.writerow(["business_unit", r[1], str(r[2]), ""])

    # Write async to prevent blocking event loop
    async with aiofiles.open(file_path, "w", newline="") as f:
        await f.write(output.getvalue())


async def _csv_executive_summary(
    session: AsyncSession, file_path: Path, tenant_id: UUID,
    *, bu_ids: list[UUID] | None = None,
) -> None:
    tenant = await get_tenant(session, tenant_id)
    config = await get_configuration(session, tenant_id)
    rc = tenant.reporting_currency

    # NEW-5 fix: pass reporting_currency and tenant_id for FX normalization
    total_spend = await repo.get_total_annual_spend(
        session, bu_ids=bu_ids, reporting_currency=rc, tenant_id=tenant_id,
    )
    vendor_count = await repo.get_vendor_count(session, bu_ids=bu_ids)
    active_count = await repo.get_total_active_subscriptions(session, bu_ids=bu_ids)
    risk_value, contracts_90d = await repo.get_renewal_risk_value_90d(
        session, bu_ids=bu_ids, reporting_currency=rc, tenant_id=tenant_id,
    )
    overlap_low, overlap_high = await repo.get_total_overlap_savings(
        session, bu_ids=bu_ids, reporting_currency=rc, tenant_id=tenant_id,
    )
    dormant_savings = await repo.get_dormant_savings(
        session, config.dormant_threshold_months, bu_ids=bu_ids,
        reporting_currency=rc, tenant_id=tenant_id,
    )
    seat_reduction_savings = await repo.get_seat_reduction_savings(
        session, bu_ids=bu_ids, reporting_currency=rc, tenant_id=tenant_id,
    )
    total_savings_low = overlap_low + dormant_savings + seat_reduction_savings
    total_savings_high = overlap_high + dormant_savings + seat_reduction_savings

    # Use StringIO to build CSV in memory, then write async
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["metric", "value"])
    writer.writerow(["reporting_currency", rc])
    writer.writerow(["total_annual_spend", str(total_spend)])
    writer.writerow(["vendor_count", vendor_count])
    writer.writerow(["active_subscriptions", active_count])
    writer.writerow(["renewal_risk_value_90d", str(risk_value)])
    writer.writerow(["contracts_expiring_90d", contracts_90d])
    writer.writerow(["potential_savings_low", str(total_savings_low)])
    writer.writerow(["potential_savings_high", str(total_savings_high)])

    # Write async to prevent blocking event loop
    async with aiofiles.open(file_path, "w", newline="") as f:
        await f.write(output.getvalue())


async def _csv_portfolio_insights(
    session: AsyncSession, file_path: Path, tenant_id: UUID,
) -> None:
    """Export active actionable insights (severity, type, message, action, score, status)."""
    from app.domains.portfolio_insights.repository import get_active_insights

    insights = await get_active_insights(session, tenant_id)
    insights.sort(key=lambda i: ({"HIGH": 0, "MEDIUM": 1, "LOW": 2}.get(i.severity, 3), -float(i.confidence_score)))

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "Severity", "Type", "Message", "Suggested Action",
        "Confidence Score", "Status", "Generated At",
    ])
    for insight in insights:
        status = "Acknowledged" if insight.acknowledged_at else "Active"
        insight_type = insight.insight_type.replace("_", " ").title()
        writer.writerow([
            insight.severity,
            insight_type,
            insight.message,
            insight.suggested_action or "",
            f"{float(insight.confidence_score):.0f}",
            status,
            insight.generated_at.strftime("%Y-%m-%d %H:%M UTC"),
        ])

    async with aiofiles.open(file_path, "w", newline="") as f:
        await f.write(output.getvalue())


async def _csv_scenarios_report(
    session: AsyncSession, file_path: Path, tenant_id: UUID,
    *, bu_ids: list[UUID] | None = None,
) -> None:
    """Export all non-archived scenarios with KPI header block."""
    tenant = await get_tenant(session, tenant_id)
    rc = tenant.reporting_currency
    kpi = await repo.get_scenario_kpi_for_report(session, bu_ids=bu_ids)
    rows = await repo.get_scenarios_for_report(session, bu_ids=bu_ids)

    output = io.StringIO()
    writer = csv.writer(output)

    # KPI summary block
    writer.writerow(["# Savings Pipeline Summary", f"Currency: {rc}"])
    writer.writerow(["Active Scenarios (pipeline)", kpi["active_count"]])
    writer.writerow(["Total Savings Pipeline", str(kpi["total_savings"])])
    writer.writerow(["Under Review Savings", str(kpi["under_review_savings"])])
    writer.writerow(["Approved Savings", str(kpi["approved_savings"])])
    writer.writerow(["Implemented Savings", str(kpi["implemented_savings"])])
    writer.writerow([])

    # Scenarios detail
    writer.writerow([
        "Scenario Name", "Type", "Status",
        f"Est. Annual Savings ({rc})", f"Current Cost ({rc})", f"Projected Cost ({rc})",
        "Native Currency", "Savings Confidence", "Implementation Risk",
    ])
    for r in rows:
        writer.writerow([
            r.scenario_name,
            (r.scenario_type.value if hasattr(r.scenario_type, "value") else str(r.scenario_type)).replace("_", " ").title(),
            r.scenario_status.value if hasattr(r.scenario_status, "value") else str(r.scenario_status),
            str(r.estimated_annual_savings),
            str(r.current_annual_cost),
            str(r.projected_annual_cost),
            r.currency_code or rc,
            (r.savings_confidence.value if r.savings_confidence and hasattr(r.savings_confidence, "value") else str(r.savings_confidence or "")).replace("_", " ").title(),
            (r.implementation_risk.value if r.implementation_risk and hasattr(r.implementation_risk, "value") else str(r.implementation_risk or "")).replace("_", " ").title(),
        ])

    async with aiofiles.open(file_path, "w", newline="") as f:
        await f.write(output.getvalue())


async def _generate_xlsx(
    session: AsyncSession,
    report_type: ReportType,
    file_path: Path,
    tenant_id: UUID,
    *,
    bu_ids: list[UUID] | None = None,
) -> None:
    if report_type == ReportType.PORTFOLIO_INSIGHTS:
        await _xlsx_portfolio_insights(session, file_path, tenant_id)
    elif report_type == ReportType.SCENARIOS_REPORT:
        await _xlsx_scenarios_report(session, file_path, tenant_id, bu_ids=bu_ids)
    else:
        raise ValueError(f"XLSX export not supported for report type: {report_type}")


async def _xlsx_portfolio_insights(
    session: AsyncSession, file_path: Path, tenant_id: UUID,
) -> None:
    """Export active actionable insights as a formatted XLSX workbook."""
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter
    from app.domains.portfolio_insights.repository import get_active_insights

    insights = await get_active_insights(session, tenant_id)
    insights.sort(key=lambda i: ({"HIGH": 0, "MEDIUM": 1, "LOW": 2}.get(i.severity, 3), -float(i.confidence_score)))

    SEVERITY_COLORS = {"HIGH": "FECACA", "MEDIUM": "FED7AA", "LOW": "BBF7D0"}

    def _build() -> openpyxl.Workbook:
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Actionable Insights"

        headers = ["Severity", "Type", "Message", "Suggested Action",
                   "Confidence Score", "Status", "Generated At"]
        header_fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
        header_font = Font(bold=True, color="FFFFFF", size=11)

        for col_idx, header in enumerate(headers, start=1):
            cell = ws.cell(row=1, column=col_idx, value=header)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = Alignment(horizontal="center", vertical="center")
        ws.row_dimensions[1].height = 20

        for row_idx, insight in enumerate(insights, start=2):
            severity = insight.severity
            row_fill = PatternFill(
                start_color=SEVERITY_COLORS.get(severity, "FFFFFF"),
                end_color=SEVERITY_COLORS.get(severity, "FFFFFF"),
                fill_type="solid",
            )
            status = "Acknowledged" if insight.acknowledged_at else "Active"
            insight_type = insight.insight_type.replace("_", " ").title()
            values = [
                severity,
                insight_type,
                insight.message,
                insight.suggested_action or "",
                float(insight.confidence_score),
                status,
                insight.generated_at.strftime("%Y-%m-%d %H:%M UTC"),
            ]
            for col_idx, value in enumerate(values, start=1):
                cell = ws.cell(row=row_idx, column=col_idx, value=value)
                cell.fill = row_fill
                cell.alignment = Alignment(wrap_text=True, vertical="top")

        col_widths = [12, 22, 60, 50, 16, 14, 22]
        for col_idx, width in enumerate(col_widths, start=1):
            ws.column_dimensions[get_column_letter(col_idx)].width = width

        ws.freeze_panes = "A2"
        return wb

    wb = await asyncio.get_event_loop().run_in_executor(None, _build)
    await asyncio.get_event_loop().run_in_executor(None, wb.save, str(file_path))


async def _xlsx_scenarios_report(
    session: AsyncSession, file_path: Path, tenant_id: UUID,
    *, bu_ids: list[UUID] | None = None,
) -> None:
    """Two-sheet XLSX: KPI Summary + Scenarios Detail."""
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter

    tenant = await get_tenant(session, tenant_id)
    rc = tenant.reporting_currency
    kpi = await repo.get_scenario_kpi_for_report(session, bu_ids=bu_ids)
    rows = await repo.get_scenarios_for_report(session, bu_ids=bu_ids)

    HDR_FILL = PatternFill(start_color="1E3A5F", end_color="1E3A5F", fill_type="solid")
    HDR_FONT = Font(bold=True, color="FFFFFF", size=11)
    KPI_LABEL_FONT = Font(bold=True, size=10)

    STATUS_COLORS = {
        "DRAFT": "E2E3E5",
        "UNDER_REVIEW": "FFF3CD",
        "APPROVED": "CCE5FF",
        "IMPLEMENTED": "D4EDDA",
        "ARCHIVED": "F8D7DA",
    }

    def _build() -> openpyxl.Workbook:
        wb = openpyxl.Workbook()

        # ── Sheet 1: KPI Summary ──────────────────────────────────────
        ws_kpi = wb.active
        ws_kpi.title = "KPI Summary"

        ws_kpi.merge_cells("A1:B1")
        title_cell = ws_kpi["A1"]
        title_cell.value = f"Savings Pipeline Summary — {rc}"
        title_cell.font = Font(bold=True, size=13, color="1E3A5F")
        title_cell.fill = PatternFill(start_color="EBF0F8", end_color="EBF0F8", fill_type="solid")
        ws_kpi.row_dimensions[1].height = 22

        kpi_rows = [
            ("Active Scenarios (pipeline)", kpi["active_count"]),
            ("Total Savings Pipeline", float(kpi["total_savings"])),
            ("Under Review Savings", float(kpi["under_review_savings"])),
            ("Approved Savings", float(kpi["approved_savings"])),
            ("Implemented Savings", float(kpi["implemented_savings"])),
        ]
        for row_data in kpi_rows:
            ws_kpi.append(list(row_data))

        for row in ws_kpi.iter_rows(min_row=2, max_row=ws_kpi.max_row):
            row[0].font = KPI_LABEL_FONT
            if isinstance(row[1].value, float):
                row[1].number_format = f'#,##0.00 "{rc}"'

        ws_kpi.column_dimensions["A"].width = 32
        ws_kpi.column_dimensions["B"].width = 22

        # ── Sheet 2: Scenarios Detail ─────────────────────────────────
        ws = wb.create_sheet("Scenarios")
        headers = [
            "Scenario Name", "Type", "Status",
            f"Est. Annual Savings ({rc})", f"Current Cost ({rc})", f"Projected Cost ({rc})",
            "Native Currency", "Confidence", "Implementation Risk",
        ]
        for col_idx, header in enumerate(headers, start=1):
            cell = ws.cell(row=1, column=col_idx, value=header)
            cell.font = HDR_FONT
            cell.fill = HDR_FILL
            cell.alignment = Alignment(horizontal="center", vertical="center")
        ws.row_dimensions[1].height = 20
        ws.freeze_panes = "A2"

        for r in rows:
            s_type = (r.scenario_type.value if hasattr(r.scenario_type, "value") else str(r.scenario_type)).replace("_", " ").title()
            s_status = r.scenario_status.value if hasattr(r.scenario_status, "value") else str(r.scenario_status)
            confidence = (r.savings_confidence.value if r.savings_confidence and hasattr(r.savings_confidence, "value") else str(r.savings_confidence or "")).replace("_", " ").title()
            risk = (r.implementation_risk.value if r.implementation_risk and hasattr(r.implementation_risk, "value") else str(r.implementation_risk or "")).replace("_", " ").title()

            row_values = [
                r.scenario_name, s_type, s_status,
                float(r.estimated_annual_savings),
                float(r.current_annual_cost),
                float(r.projected_annual_cost),
                r.currency_code or rc,
                confidence, risk,
            ]
            ws.append(row_values)
            current_row = ws.max_row
            status_color = STATUS_COLORS.get(s_status, "FFFFFF")
            row_fill = PatternFill(start_color=status_color, end_color=status_color, fill_type="solid")
            ws.cell(row=current_row, column=3).fill = row_fill
            for col_idx in [4, 5, 6]:
                ws.cell(row=current_row, column=col_idx).number_format = "#,##0.00"

        col_widths = [38, 24, 18, 24, 22, 22, 16, 18, 20]
        for col_idx, width in enumerate(col_widths, start=1):
            ws.column_dimensions[get_column_letter(col_idx)].width = width

        return wb

    wb = await asyncio.get_event_loop().run_in_executor(None, _build)
    await asyncio.get_event_loop().run_in_executor(None, wb.save, str(file_path))


# ─── PDF Generation ──────────────────────────────────────────────────────────


async def _generate_pdf(
    session: AsyncSession,
    report_type: ReportType,
    tenant_id: UUID,
    file_path: Path,
    *,
    bu_ids: list[UUID] | None = None,
) -> None:
    """Render an HTML template with Jinja2 and convert to PDF via Gotenberg.

    BUG-3 fix: accepts ``bu_ids`` for BU-scoped report data (R-ACC-02).
    """
    import httpx

    tenant = await get_tenant(session, tenant_id)
    template_name = f"{report_type.value.lower()}.html"

    try:
        template = _jinja_env.get_template(template_name)
    except Exception:
        # Fallback: generate a simple HTML report
        template = None

    context = await _build_pdf_context(session, report_type, tenant_id, bu_ids=bu_ids)
    context["tenant_name"] = tenant.display_name
    context["reporting_currency"] = tenant.reporting_currency
    context["generated_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    if template:
        html_content = template.render(**context)
    else:
        html_content = _build_fallback_html(report_type, context)

    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{settings.gotenberg_url}/forms/chromium/convert/html",
                files={"index.html": ("index.html", html_content.encode(), "text/html")},
                timeout=60.0,
            )
            response.raise_for_status()
    except httpx.RequestError as e:
        logger.error("Gotenberg unreachable at %s: %s", settings.gotenberg_url, str(e))
        raise RuntimeError(
            "PDF generation is temporarily unavailable. Please try CSV or XLSX "
            "export instead, or contact your administrator."
        ) from e
    except httpx.HTTPStatusError as e:
        logger.error("Gotenberg returned an error: %s", str(e))
        raise RuntimeError(
            "PDF generation failed while converting this report. Please try "
            "again, or use CSV or XLSX export instead."
        ) from e

    file_path.write_bytes(response.content)


async def _build_pdf_context(
    session: AsyncSession,
    report_type: ReportType,
    tenant_id: UUID,
    *,
    bu_ids: list[UUID] | None = None,
) -> dict:
    """Build template context data for a PDF report.

    BUG-3 fix: accepts ``bu_ids`` for BU-scoped report data (R-ACC-02).
    Overlap analysis is intentionally unscoped (cross-BU by design).
    """
    if report_type == ReportType.EXECUTIVE_SUMMARY:
        # NEW-5/NEW-6 fix: pass reporting_currency and tenant_id for FX normalization
        tenant = await get_tenant(session, tenant_id)
        rc = tenant.reporting_currency
        config = await get_configuration(session, tenant_id)
        total_spend = await repo.get_total_annual_spend(
            session, bu_ids=bu_ids, reporting_currency=rc, tenant_id=tenant_id,
        )
        vendor_count = await repo.get_vendor_count(session, bu_ids=bu_ids)
        active_count = await repo.get_total_active_subscriptions(session, bu_ids=bu_ids)
        risk_value, contracts_90d = await repo.get_renewal_risk_value_90d(
            session, bu_ids=bu_ids, reporting_currency=rc, tenant_id=tenant_id,
        )
        overlap_low, overlap_high = await repo.get_total_overlap_savings(
            session, bu_ids=bu_ids, reporting_currency=rc, tenant_id=tenant_id,
        )
        dormant_savings = await repo.get_dormant_savings(
            session, config.dormant_threshold_months, bu_ids=bu_ids,
            reporting_currency=rc, tenant_id=tenant_id,
        )
        seat_reduction_savings = await repo.get_seat_reduction_savings(
            session, bu_ids=bu_ids, reporting_currency=rc, tenant_id=tenant_id,
        )
        vendor_rows = await repo.get_spend_by_vendor(
            session, bu_ids=bu_ids, reporting_currency=rc, tenant_id=tenant_id,
        )
        return {
            "total_spend": total_spend,
            "vendor_count": vendor_count,
            "active_count": active_count,
            "risk_value": risk_value,
            "contracts_90d": contracts_90d,
            "savings_low": overlap_low + dormant_savings + seat_reduction_savings,
            "savings_high": overlap_high + dormant_savings + seat_reduction_savings,
            "top_vendors": vendor_rows[:5],
        }

    if report_type == ReportType.SUBSCRIPTION_LIST:
        rows = await repo.get_subscription_list_rows(session, bu_ids=bu_ids)
        subscriptions = [
            {
                "vendor_name": r.vendor_name,
                "product_name": r.product_name,
                "business_unit": r.unit_name,
                "status": r.subscription_status.value if hasattr(r.subscription_status, "value") else str(r.subscription_status),
                "annual_cost": r.annual_cost,
                "currency": r.currency_code,
                "licensed_seats": r.licensed_seats,
                "actual_users": r.actual_users,
                "start_date": str(r.start_date) if r.start_date else "",
                "end_date": str(r.end_date) if r.end_date else "",
            }
            for r in rows
        ]
        return {"subscriptions": subscriptions}

    if report_type == ReportType.RENEWAL_CALENDAR:
        rows = await repo.get_renewal_calendar_rows(session, bu_ids=bu_ids)
        contracts = [
            {
                "reference": r.contract_reference or "",
                "vendor_name": r.vendor_name,
                "status": r.contract_status.value if hasattr(r.contract_status, "value") else str(r.contract_status),
                "end_date": str(r.contract_end_date) if r.contract_end_date else "",
                "annual_value": r.annual_contract_value or Decimal("0"),
                "currency": r.currency_code or "",
                "auto_renewal": bool(r.auto_renewal),
                "notice_days": r.notice_period_days,
                "notice_deadline": str(r.notice_deadline_date) if r.notice_deadline_date else "",
            }
            for r in rows
        ]
        return {"contracts": contracts}

    if report_type == ReportType.OVERLAP_ANALYSIS:
        # Overlap analysis is intentionally unscoped (cross-BU by design)
        rows = await repo.get_overlap_analysis_rows(session)
        overlaps = [
            {
                "product_a_name": None,  # populated via explicit JOIN in reporting repo if needed
                "product_b_name": None,
                "commodity_pct": r.commodity_overlap_pct,
                "market_pct": r.market_overlap_pct,
                "datatype_pct": r.datatype_overlap_pct,
                "composite_score": r.composite_overlap_score,
                "severity": r.overlap_severity.value if hasattr(r.overlap_severity, "value") else str(r.overlap_severity),
                "combined_cost": r.combined_annual_cost or Decimal("0"),
                "savings_low": r.potential_savings_low or Decimal("0"),
                "savings_high": r.potential_savings_high or Decimal("0"),
                "is_excluded": bool(r.is_excluded),
            }
            for r in rows
        ]
        return {"overlaps": overlaps}

    if report_type == ReportType.COST_BREAKDOWN:
        # NEW-6 fix: pass reporting_currency and tenant_id for FX normalization
        tenant = await get_tenant(session, tenant_id)
        rc = tenant.reporting_currency
        total_spend = await repo.get_total_annual_spend(
            session, bu_ids=bu_ids, reporting_currency=rc, tenant_id=tenant_id,
        )
        vendor_rows = await repo.get_spend_by_vendor(
            session, bu_ids=bu_ids, reporting_currency=rc, tenant_id=tenant_id,
        )
        bu_rows = await repo.get_spend_by_business_unit(
            session, bu_ids=bu_ids, reporting_currency=rc, tenant_id=tenant_id,
        )
        return {
            "total_spend": total_spend,
            "vendor_rows": vendor_rows,
            "bu_rows": bu_rows,
        }

    if report_type == ReportType.PORTFOLIO_INSIGHTS:
        from app.domains.portfolio_insights.repository import get_active_insights
        insights = await get_active_insights(session, tenant_id)
        insights.sort(key=lambda i: ({"HIGH": 0, "MEDIUM": 1, "LOW": 2}.get(i.severity, 3), -float(i.confidence_score)))
        return {
            "title": "Actionable Insights Report",
            "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "rows": [
                {
                    "severity": i.severity,
                    "type": i.insight_type.replace("_", " ").title(),
                    "message": i.message,
                    "suggested_action": i.suggested_action or "",
                    "confidence": f"{float(i.confidence_score):.0f}",
                    "status": "Acknowledged" if i.acknowledged_at else "Active",
                    "generated_at": i.generated_at.strftime("%Y-%m-%d"),
                }
                for i in insights
            ],
        }

    if report_type == ReportType.SCENARIOS_REPORT:
        tenant = await get_tenant(session, tenant_id)
        kpi = await repo.get_scenario_kpi_for_report(session, bu_ids=bu_ids)
        rows = await repo.get_scenarios_for_report(session, bu_ids=bu_ids)
        scenarios = [
            {
                "name": r.scenario_name,
                "type": (r.scenario_type.value if hasattr(r.scenario_type, "value") else str(r.scenario_type)).replace("_", " ").title(),
                "status": r.scenario_status.value if hasattr(r.scenario_status, "value") else str(r.scenario_status),
                "estimated_savings": r.estimated_annual_savings,
                "current_cost": r.current_annual_cost,
                "projected_cost": r.projected_annual_cost,
                "currency": r.currency_code or tenant.reporting_currency,
                "confidence": (r.savings_confidence.value if r.savings_confidence and hasattr(r.savings_confidence, "value") else str(r.savings_confidence or "")).replace("_", " ").title(),
            }
            for r in rows
        ]
        return {"kpi": kpi, "scenarios": scenarios}

    return {}


def _build_fallback_html(report_type: ReportType, context: dict) -> str:
    """Generate a simple HTML report when no template file exists.

    BUG-7 fix: all values are HTML-escaped to prevent broken HTML/PDF output
    when data contains special characters (<, >, &, ").
    """
    from markupsafe import escape

    rows = ""
    for key, value in context.items():
        if key in ("tenant_name", "reporting_currency", "generated_at"):
            continue
        rows += f"<tr><td>{escape(str(key))}</td><td>{escape(str(value))}</td></tr>"

    tenant_name = escape(str(context.get("tenant_name", "")))
    currency = escape(str(context.get("reporting_currency", "")))
    generated_at = escape(str(context.get("generated_at", "")))
    title = escape(report_type.value.replace("_", " ").title())
    report_title = escape(report_type.value)

    return f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <title>{report_title} Report</title>
    <style>
        body {{ font-family: Arial, sans-serif; margin: 40px; }}
        h1 {{ color: #2c3e50; }}
        table {{ border-collapse: collapse; width: 100%; margin-top: 20px; }}
        th, td {{ border: 1px solid #ddd; padding: 8px; text-align: left; }}
        th {{ background-color: #3498db; color: white; }}
        .header {{ margin-bottom: 20px; }}
        .footer {{ margin-top: 30px; font-size: 12px; color: #666; }}
    </style>
</head>
<body>
    <div class="header">
        <h1>{title}</h1>
        <p>Tenant: {tenant_name}</p>
        <p>Currency: {currency}</p>
        <p>Generated: {generated_at}</p>
    </div>
    <table>
        <tr><th>Metric</th><th>Value</th></tr>
        {rows}
    </table>
    <div class="footer">
        <p>Market Intelligence Subscription Management Platform</p>
    </div>
</body>
</html>"""


# ─── Admin: Job Health ────────────────────────────────────────────────────────


async def get_job_health(session: AsyncSession) -> JobHealthResponse:
    """Assemble per-task summaries and recent runs for the health dashboard."""
    raw = await repo.get_job_health(session)

    task_summaries = [
        JobTaskSummary(
            task_name=row["task_name"],
            last_run_at=row["last_run_at"],
            last_status=row["last_status"],
            last_error_msg=row["last_error_msg"],
            last_duration_seconds=float(row["last_duration_seconds"]) if row["last_duration_seconds"] is not None else None,
            total_runs_24h=int(row["total_runs_24h"]),
            failed_runs_24h=int(row["failed_runs_24h"]),
        )
        for row in raw["task_summaries"]
    ]

    recent_runs = [
        JobRunRead(
            run_id=str(row["run_id"]),
            job_key=row["job_key"],
            task_name=row["task_name"],
            tenant_id=str(row["tenant_id"]) if row["tenant_id"] else None,
            status=row["status"],
            attempt=int(row["attempt"]),
            started_at=row["started_at"],
            finished_at=row["finished_at"],
            error_msg=row["error_msg"],
            duration_seconds=float(row["duration_seconds"]) if row["duration_seconds"] is not None else None,
        )
        for row in raw["recent_runs"]
    ]

    return JobHealthResponse(task_summaries=task_summaries, recent_runs=recent_runs)
