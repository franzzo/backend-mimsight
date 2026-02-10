"""Service layer for dashboards, executive summary, and report export.

Assembles dashboard data from repository SQL aggregations.
"""

import csv
import io
import logging
import os
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID

from jinja2 import Environment, FileSystemLoader
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import EntityNotFound
from app.core.security import CurrentUser
from app.domains.reporting import repository as repo
from app.domains.reporting.models import ReportExport
from app.domains.reporting.schemas import (
    CostEscalationItem,
    DashboardCostsRead,
    DashboardOptimisationRead,
    DashboardOverviewRead,
    DashboardRenewalsRead,
    DashboardUsageRead,
    ExpiryByMonthItem,
    ExecutiveSummaryRead,
    FxImpactSummary,
    QuarterlySpendItem,
    ReportExportRead,
    ReportExportRequest,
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

logger = logging.getLogger(__name__)


# ─── Template engine ─────────────────────────────────────────────────────────

_templates_dir = Path(__file__).parent / "templates"
_jinja_env = Environment(
    loader=FileSystemLoader(str(_templates_dir)),
    autoescape=True,
)


# ─── Overview Dashboard ──────────────────────────────────────────────────────


async def get_dashboard_overview(
    session: AsyncSession, current_user: CurrentUser
) -> DashboardOverviewRead:
    tenant = await get_tenant(session, current_user.tenant_id)

    total_active = await repo.get_total_active_subscriptions(session)
    total_spend = await repo.get_total_annual_spend(session)
    vendor_count = await repo.get_vendor_count(session)
    avg_cost = await repo.get_average_cost_per_subscription(session)

    # Spend by vendor — top 10 + "other"
    vendor_rows = await repo.get_spend_by_vendor(session)
    spend_by_vendor: list[SpendByVendorItem] = []
    other_cost = Decimal("0")
    other_count = 0
    for i, row in enumerate(vendor_rows):
        if i < 10:
            spend_by_vendor.append(SpendByVendorItem(
                vendor_id=row[0],
                vendor_name=row[1],
                total_annual_cost=row[2],
                subscription_count=row[3],
            ))
        else:
            other_cost += row[2]
            other_count += row[3]
    if other_cost > 0:
        spend_by_vendor.append(SpendByVendorItem(
            vendor_id=None,
            vendor_name="Other",
            total_annual_cost=other_cost,
            subscription_count=other_count,
        ))

    # Spend by BU
    bu_rows = await repo.get_spend_by_business_unit(session)
    spend_by_bu = [
        SpendByBUItem(
            business_unit_id=r[0], unit_name=r[1], total_annual_cost=r[2]
        )
        for r in bu_rows
    ]

    # Spend by commodity category
    cat_rows = await repo.get_spend_by_commodity_category(session)
    spend_by_cat = [
        SpendByCategoryItem(
            category_name=r[0], total_annual_cost=r[1], subscription_count=r[2]
        )
        for r in cat_rows
    ]

    # Count by status
    status_rows = await repo.get_subscription_count_by_status(session)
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
    session: AsyncSession, current_user: CurrentUser
) -> DashboardRenewalsRead:
    expiry_rows = await repo.get_contracts_expiring_by_month(session, months=12)
    expiring_by_month = [
        ExpiryByMonthItem(
            month=r[0], contract_count=r[1], total_value_at_risk=r[2]
        )
        for r in expiry_rows
    ]

    risk_rows = await repo.get_contracts_by_risk_category(session)
    risk_counts = [
        RiskCategoryCount(risk_level=r[0], count=r[1])
        for r in risk_rows
    ]

    nd_30, nd_60, nd_90 = await repo.get_notice_deadline_counts(session)
    auto_action = await repo.get_auto_renewing_requiring_action(session)

    return DashboardRenewalsRead(
        expiring_by_month=expiring_by_month,
        risk_category_counts=risk_counts,
        notice_deadlines_30d=nd_30,
        notice_deadlines_60d=nd_60,
        notice_deadlines_90d=nd_90,
        auto_renewing_requiring_action=auto_action,
    )


# ─── Usage Dashboard ─────────────────────────────────────────────────────────


async def get_dashboard_usage(
    session: AsyncSession, current_user: CurrentUser
) -> DashboardUsageRead:
    config = await get_configuration(session, current_user.tenant_id)

    overall_rate = await repo.get_overall_utilisation_rate(session)
    under_count, waste_cost = await repo.get_under_utilised_summary(
        session, config.under_utilised_threshold_pct
    )
    dormant_count, dormant_cost = await repo.get_dormant_summary(
        session, config.dormant_threshold_months
    )

    vendor_rows = await repo.get_utilisation_by_vendor(session)
    util_by_vendor = [
        UtilisationByVendorItem(
            vendor_name=r[0], avg_utilisation_pct=r[1], subscription_count=r[2]
        )
        for r in vendor_rows
    ]

    bu_rows = await repo.get_utilisation_by_bu(session)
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
    )


# ─── Costs Dashboard ─────────────────────────────────────────────────────────


async def get_dashboard_costs(
    session: AsyncSession, current_user: CurrentUser
) -> DashboardCostsRead:
    tenant = await get_tenant(session, current_user.tenant_id)

    trend_rows = await repo.get_quarterly_spend_trend(session, quarters=4)
    spend_trend = [
        QuarterlySpendItem(quarter=r[0], total_spend=r[1])
        for r in trend_rows
    ]

    vendor_q_rows = await repo.get_vendor_spend_by_quarter(session, quarters=4)
    # Group by vendor
    vendor_map: dict[str, list[QuarterlySpendItem]] = defaultdict(list)
    for r in vendor_q_rows:
        vendor_map[r[0]].append(QuarterlySpendItem(quarter=r[1], total_spend=r[2]))
    vendor_trends = [
        VendorSpendTrendItem(vendor_name=name, quarterly_spend=items)
        for name, items in vendor_map.items()
    ]

    seat_rows = await repo.get_avg_seat_cost_by_vendor(session)
    seat_costs = [
        VendorAvgSeatCostItem(vendor_name=r[0], avg_cost_per_seat=r[1])
        for r in seat_rows
    ]

    # Cost escalation trends
    escalation_rows = await repo.get_cost_escalation_trend(session, quarters=4)
    escalation_trends = [
        CostEscalationItem(quarter=r[0], avg_change_pct=r[1])
        for r in escalation_rows
    ]

    # FX impact (original vs normalised)
    total_original, total_normalised = await repo.get_fx_impact_summary(
        session, tenant.reporting_currency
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
    session: AsyncSession, current_user: CurrentUser
) -> DashboardOptimisationRead:
    config = await get_configuration(session, current_user.tenant_id)

    overlap_low, overlap_high = await repo.get_total_overlap_savings(session)
    dormant_savings = await repo.get_dormant_savings(
        session, config.dormant_threshold_months
    )
    seat_reduction_savings = await repo.get_seat_reduction_savings(session)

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

    active_count = await repo.get_active_scenario_count(session)
    status_rows = await repo.get_scenarios_by_status(session)
    scenarios_by_status = {
        r[0].value if hasattr(r[0], "value") else str(r[0]): r[1]
        for r in status_rows
    }

    # Opportunity %
    total_spend = await repo.get_total_annual_spend(session)
    opportunity_pct = (
        (total_high / total_spend * 100) if total_spend > 0 else Decimal("0")
    )

    return DashboardOptimisationRead(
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

    total_spend = await repo.get_total_annual_spend(session)
    vendor_count = await repo.get_vendor_count(session)
    active_count = await repo.get_total_active_subscriptions(session)
    risk_value, contracts_90d = await repo.get_renewal_risk_value_90d(session)

    overlap_low, overlap_high = await repo.get_total_overlap_savings(session)
    dormant_savings = await repo.get_dormant_savings(
        session, config.dormant_threshold_months
    )
    seat_reduction_savings = await repo.get_seat_reduction_savings(session)
    total_savings_low = overlap_low + dormant_savings + seat_reduction_savings
    total_savings_high = overlap_high + dormant_savings + seat_reduction_savings

    opportunity_pct = (
        (total_savings_high / total_spend * 100) if total_spend > 0 else Decimal("0")
    )

    # Top 5 vendors
    vendor_rows = await repo.get_spend_by_vendor(session)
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


# ─── Report Export ────────────────────────────────────────────────────────────


async def request_report_export(
    session: AsyncSession,
    data: ReportExportRequest,
    current_user: CurrentUser,
) -> ReportExport:
    """Create a report export record with PENDING status.

    In production, this enqueues an arq task for async generation.
    For now, generates synchronously for simplicity.
    """
    export = ReportExport(
        tenant_id=current_user.tenant_id,
        requested_by=current_user.user_id,
        report_type=data.report_type,
        report_format=data.format,
        status=ReportStatus.PENDING,
        parameters={},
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
) -> None:
    """Generate the report file (CSV or PDF). Called by worker or synchronously.

    Updates the export record with file_path, download_url, and COMPLETED status.
    """
    export = await repo.get_report_export_by_id(session, export_id)
    if not export:
        logger.error("Report export not found: %s", export_id)
        return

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
            await _generate_csv(session, export.report_type, file_path, tenant_id)
        else:
            file_path = output_dir / f"{filename}.pdf"
            await _generate_pdf(session, export.report_type, tenant_id, file_path)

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
        logger.exception("Report generation failed for %s", export_id)
        await repo.update_report_export(session, export, {
            "status": ReportStatus.FAILED,
            "error_message": str(e),
        })


async def get_report_export(
    session: AsyncSession, export_id: UUID
) -> ReportExport:
    export = await repo.get_report_export_by_id(session, export_id)
    if not export:
        raise EntityNotFound("ReportExport", export_id)
    return export


# ─── CSV Generation ──────────────────────────────────────────────────────────


async def _generate_csv(
    session: AsyncSession,
    report_type: ReportType,
    file_path: Path,
    tenant_id: UUID,
) -> None:
    """Generate a CSV data dump for the given report type."""
    from app.domains.contracts.models import Contract, Subscription

    if report_type == ReportType.SUBSCRIPTION_LIST:
        await _csv_subscription_list(session, file_path)
    elif report_type == ReportType.RENEWAL_CALENDAR:
        await _csv_renewal_calendar(session, file_path)
    elif report_type == ReportType.OVERLAP_ANALYSIS:
        await _csv_overlap_analysis(session, file_path)
    elif report_type == ReportType.COST_BREAKDOWN:
        await _csv_cost_breakdown(session, file_path)
    elif report_type == ReportType.EXECUTIVE_SUMMARY:
        await _csv_executive_summary(session, file_path, tenant_id)


async def _csv_subscription_list(session: AsyncSession, file_path: Path) -> None:
    from sqlalchemy import select
    from app.domains.contracts.models import Contract, Subscription
    from app.domains.vendors.models import Vendor, VendorProduct
    from app.domains.tenants.models import BusinessUnit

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
    result = await session.execute(q)
    rows = result.all()

    with open(file_path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([
            "subscription_id", "vendor", "product", "business_unit",
            "status", "annual_cost", "currency", "licensed_seats",
            "actual_users", "start_date", "end_date",
        ])
        for row in rows:
            writer.writerow([str(v) if v is not None else "" for v in row])


async def _csv_renewal_calendar(session: AsyncSession, file_path: Path) -> None:
    from sqlalchemy import select
    from app.domains.contracts.models import Contract
    from app.domains.vendors.models import Vendor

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
    result = await session.execute(q)
    rows = result.all()

    with open(file_path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([
            "contract_id", "reference", "vendor", "status", "end_date",
            "annual_value", "currency", "auto_renewal", "notice_days",
            "notice_deadline",
        ])
        for row in rows:
            writer.writerow([str(v) if v is not None else "" for v in row])


async def _csv_overlap_analysis(session: AsyncSession, file_path: Path) -> None:
    from sqlalchemy import select
    from app.domains.overlaps.models import OverlapAnalysis
    from app.domains.vendors.models import VendorProduct

    product_a = VendorProduct.__table__.alias("product_a")
    product_b = VendorProduct.__table__.alias("product_b")

    q = (
        select(
            OverlapAnalysis.overlap_id,
            product_a.c.product_name.label("product_a_name"),
            product_b.c.product_name.label("product_b_name"),
            OverlapAnalysis.commodity_overlap_pct,
            OverlapAnalysis.geography_overlap_pct,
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
    rows = result.all()

    with open(file_path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([
            "overlap_id", "product_a", "product_b", "commodity_pct",
            "geography_pct", "datatype_pct", "composite_score", "severity",
            "combined_cost", "savings_low", "savings_high", "excluded",
        ])
        for row in rows:
            writer.writerow([str(v) if v is not None else "" for v in row])


async def _csv_cost_breakdown(session: AsyncSession, file_path: Path) -> None:
    bu_rows = await repo.get_spend_by_business_unit(session)
    vendor_rows = await repo.get_spend_by_vendor(session)

    with open(file_path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["section", "name", "total_annual_cost", "count"])
        for r in vendor_rows:
            writer.writerow(["vendor", r[1], str(r[2]), r[3]])
        for r in bu_rows:
            writer.writerow(["business_unit", r[1], str(r[2]), ""])


async def _csv_executive_summary(
    session: AsyncSession, file_path: Path, tenant_id: UUID,
) -> None:
    config = await get_configuration(session, tenant_id)

    total_spend = await repo.get_total_annual_spend(session)
    vendor_count = await repo.get_vendor_count(session)
    active_count = await repo.get_total_active_subscriptions(session)
    risk_value, contracts_90d = await repo.get_renewal_risk_value_90d(session)
    overlap_low, overlap_high = await repo.get_total_overlap_savings(session)
    dormant_savings = await repo.get_dormant_savings(
        session, config.dormant_threshold_months
    )
    seat_reduction_savings = await repo.get_seat_reduction_savings(session)
    total_savings_low = overlap_low + dormant_savings + seat_reduction_savings
    total_savings_high = overlap_high + dormant_savings + seat_reduction_savings

    with open(file_path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["metric", "value"])
        writer.writerow(["total_annual_spend", str(total_spend)])
        writer.writerow(["vendor_count", vendor_count])
        writer.writerow(["active_subscriptions", active_count])
        writer.writerow(["renewal_risk_value_90d", str(risk_value)])
        writer.writerow(["contracts_expiring_90d", contracts_90d])
        writer.writerow(["potential_savings_low", str(total_savings_low)])
        writer.writerow(["potential_savings_high", str(total_savings_high)])


# ─── PDF Generation ──────────────────────────────────────────────────────────


async def _generate_pdf(
    session: AsyncSession,
    report_type: ReportType,
    tenant_id: UUID,
    file_path: Path,
) -> None:
    """Render an HTML template with Jinja2 and convert to PDF with WeasyPrint."""
    from weasyprint import HTML

    tenant = await get_tenant(session, tenant_id)
    template_name = f"{report_type.value.lower()}.html"

    try:
        template = _jinja_env.get_template(template_name)
    except Exception:
        # Fallback: generate a simple HTML report
        template = None

    context = await _build_pdf_context(session, report_type, tenant_id)
    context["tenant_name"] = tenant.display_name
    context["reporting_currency"] = tenant.reporting_currency
    context["generated_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    if template:
        html_content = template.render(**context)
    else:
        html_content = _build_fallback_html(report_type, context)

    HTML(string=html_content).write_pdf(str(file_path))


async def _build_pdf_context(
    session: AsyncSession,
    report_type: ReportType,
    tenant_id: UUID,
) -> dict:
    """Build template context data for a PDF report."""
    if report_type == ReportType.EXECUTIVE_SUMMARY:
        config = await get_configuration(session, tenant_id)
        total_spend = await repo.get_total_annual_spend(session)
        vendor_count = await repo.get_vendor_count(session)
        active_count = await repo.get_total_active_subscriptions(session)
        risk_value, contracts_90d = await repo.get_renewal_risk_value_90d(session)
        overlap_low, overlap_high = await repo.get_total_overlap_savings(session)
        dormant_savings = await repo.get_dormant_savings(
            session, config.dormant_threshold_months
        )
        seat_reduction_savings = await repo.get_seat_reduction_savings(session)
        vendor_rows = await repo.get_spend_by_vendor(session)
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
        from sqlalchemy import select
        from app.domains.contracts.models import Contract, Subscription
        from app.domains.vendors.models import Vendor, VendorProduct
        from app.domains.tenants.models import BusinessUnit

        q = (
            select(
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
        result = await session.execute(q)
        rows = result.all()
        subscriptions = [
            {
                "vendor_name": r[0],
                "product_name": r[1],
                "business_unit": r[2],
                "status": r[3].value if hasattr(r[3], "value") else str(r[3]),
                "annual_cost": r[4],
                "currency": r[5],
                "licensed_seats": r[6],
                "actual_users": r[7],
                "start_date": str(r[8]) if r[8] else "",
                "end_date": str(r[9]) if r[9] else "",
            }
            for r in rows
        ]
        return {"subscriptions": subscriptions}

    if report_type == ReportType.RENEWAL_CALENDAR:
        from sqlalchemy import select
        from app.domains.contracts.models import Contract
        from app.domains.vendors.models import Vendor

        q = (
            select(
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
        result = await session.execute(q)
        rows = result.all()
        contracts = [
            {
                "reference": r[0] or "",
                "vendor_name": r[1],
                "status": r[2].value if hasattr(r[2], "value") else str(r[2]),
                "end_date": str(r[3]) if r[3] else "",
                "annual_value": r[4] or Decimal("0"),
                "currency": r[5] or "",
                "auto_renewal": bool(r[6]),
                "notice_days": r[7],
                "notice_deadline": str(r[8]) if r[8] else "",
            }
            for r in rows
        ]
        return {"contracts": contracts}

    if report_type == ReportType.OVERLAP_ANALYSIS:
        from sqlalchemy import select
        from app.domains.overlaps.models import OverlapAnalysis
        from app.domains.vendors.models import VendorProduct

        product_a = VendorProduct.__table__.alias("product_a")
        product_b = VendorProduct.__table__.alias("product_b")

        q = (
            select(
                product_a.c.product_name.label("product_a_name"),
                product_b.c.product_name.label("product_b_name"),
                OverlapAnalysis.commodity_overlap_pct,
                OverlapAnalysis.geography_overlap_pct,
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
        rows = result.all()
        overlaps = [
            {
                "product_a_name": r[0],
                "product_b_name": r[1],
                "commodity_pct": r[2],
                "geography_pct": r[3],
                "datatype_pct": r[4],
                "composite_score": r[5],
                "severity": r[6].value if hasattr(r[6], "value") else str(r[6]),
                "combined_cost": r[7] or Decimal("0"),
                "savings_low": r[8] or Decimal("0"),
                "savings_high": r[9] or Decimal("0"),
                "is_excluded": bool(r[10]),
            }
            for r in rows
        ]
        return {"overlaps": overlaps}

    if report_type == ReportType.COST_BREAKDOWN:
        total_spend = await repo.get_total_annual_spend(session)
        vendor_rows = await repo.get_spend_by_vendor(session)
        bu_rows = await repo.get_spend_by_business_unit(session)
        return {
            "total_spend": total_spend,
            "vendor_rows": vendor_rows,
            "bu_rows": bu_rows,
        }

    return {}


def _build_fallback_html(report_type: ReportType, context: dict) -> str:
    """Generate a simple HTML report when no template file exists."""
    rows = ""
    for key, value in context.items():
        if key in ("tenant_name", "reporting_currency", "generated_at"):
            continue
        rows += f"<tr><td>{key}</td><td>{value}</td></tr>"

    return f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <title>{report_type.value} Report</title>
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
        <h1>{report_type.value.replace('_', ' ').title()}</h1>
        <p>Tenant: {context.get('tenant_name', '')}</p>
        <p>Currency: {context.get('reporting_currency', '')}</p>
        <p>Generated: {context.get('generated_at', '')}</p>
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
