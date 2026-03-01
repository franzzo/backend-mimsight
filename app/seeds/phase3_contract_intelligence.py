"""
Phase 3 Seed Data: Escalation Terms, Contract Clauses, Cost Components, and FX Rates

Seeds sample data for the Phase 3 contract intelligence features.
Must be run AFTER comprehensive_market_data.py since it depends on existing
contracts, subscriptions, and the tenant being seeded.

Usage:
    uv run python -m app.seeds.phase3_contract_intelligence
"""
import asyncio
import uuid
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import settings
from app.core.logging_config import get_logger, setup_logging

logger = get_logger(__name__)

# Import ALL models so SQLAlchemy can resolve every relationship()
# (mirrors migrations/env.py imports)
from app.shared.reference_data import (  # noqa: F401
    Commodity, CommodityCategory, DataType, Geography, GeographyRegion,
)
from app.domains.tenants.models import (  # noqa: F401
    BusinessUnit, Role, Tenant, TenantConfiguration, UserAccount,
)
from app.domains.vendors.models import (  # noqa: F401
    ProductCommodityCoverage, ProductDatatypeCoverage,
    ProductGeographyCoverage, TenantVendorNote, Vendor, VendorProduct,
)
from app.domains.contracts.models import (
    Contract,
    ContractClause,
    ContractEscalationTerm,
    Subscription,
    SubscriptionCostComponent,
    SubscriptionCostHistory,  # noqa: F401
)
from app.domains.costs.models import TenantFxRate
from app.domains.usage.models import UsageRecord  # noqa: F401
from app.domains.overlaps.models import OverlapAnalysis  # noqa: F401
from app.domains.scenarios.models import OptimisationScenario, ScenarioAction  # noqa: F401
from app.domains.renewals.models import RenewalMilestone  # noqa: F401
from app.domains.ingestion.models import AuditLog, DataIngestionBatch  # noqa: F401
from app.domains.notifications.models import Notification  # noqa: F401
from app.domains.reporting.models import ReportExport  # noqa: F401
from app.shared.enums import (
    ClauseType,
    CostComponentType,
    EscalationType,
    FxRateProviderSource,
    RenewalRelevance,
)


async def seed_phase3_data():
    """Seed Phase 3 contract intelligence data for all existing tenants."""
    setup_logging()
    engine = create_async_engine(settings.async_database_url)
    async_session = async_sessionmaker(engine, expire_on_commit=False)

    async with async_session() as session:
        try:
            # Get all contracts with their tenant_ids
            contracts_result = await session.execute(
                select(Contract).where(Contract.deleted_at.is_(None))
            )
            contracts = list(contracts_result.scalars().all())

            if not contracts:
                logger.warning("No contracts found — run comprehensive_market_data first")
                return

            tenant_ids = set()

            # ── Seed Escalation Terms ────────────────────────────────────────

            escalation_count = 0
            for contract in contracts:
                tenant_ids.add(contract.tenant_id)

                # Check if already seeded
                existing = await session.execute(
                    select(ContractEscalationTerm).where(
                        ContractEscalationTerm.contract_id == contract.contract_id
                    ).limit(1)
                )
                if existing.scalar_one_or_none():
                    continue

                # Vary escalation terms by contract
                idx = contracts.index(contract) % 4

                if idx == 0:
                    # Fixed percentage escalation
                    term = ContractEscalationTerm(
                        escalation_term_id=uuid.uuid4(),
                        tenant_id=contract.tenant_id,
                        contract_id=contract.contract_id,
                        escalation_type=EscalationType.FIXED_PERCENTAGE,
                        fixed_rate_pct=Decimal("3.50"),
                        cap_pct=Decimal("7.00"),
                        floor_pct=Decimal("0.00"),
                        applies_from_year=2,
                        notes="Standard 3.5% annual increase with 7% cap",
                    )
                elif idx == 1:
                    # CPI-linked escalation
                    term = ContractEscalationTerm(
                        escalation_term_id=uuid.uuid4(),
                        tenant_id=contract.tenant_id,
                        contract_id=contract.contract_id,
                        escalation_type=EscalationType.CPI_PLUS,
                        cpi_spread_pct=Decimal("2.00"),
                        cap_pct=Decimal("8.00"),
                        floor_pct=Decimal("1.00"),
                        applies_from_year=1,
                        notes="CPI + 2% with 8% cap and 1% floor",
                    )
                elif idx == 2:
                    # No escalation cap (risk flag)
                    term = ContractEscalationTerm(
                        escalation_term_id=uuid.uuid4(),
                        tenant_id=contract.tenant_id,
                        contract_id=contract.contract_id,
                        escalation_type=EscalationType.FIXED_PERCENTAGE,
                        fixed_rate_pct=Decimal("5.00"),
                        applies_from_year=1,
                        notes="5% fixed increase — NO CAP (risk)",
                    )
                else:
                    # Negotiated/no escalation
                    term = ContractEscalationTerm(
                        escalation_term_id=uuid.uuid4(),
                        tenant_id=contract.tenant_id,
                        contract_id=contract.contract_id,
                        escalation_type=EscalationType.NONE,
                        applies_from_year=1,
                        notes="No escalation clause — flat rate for term",
                    )

                session.add(term)
                escalation_count += 1

            logger.info("Seeded %d escalation terms", escalation_count)

            # ── Seed Contract Clauses ────────────────────────────────────────

            clause_count = 0
            clause_templates = [
                {
                    "clause_type": ClauseType.TERMINATION_FOR_CONVENIENCE,
                    "clause_summary": "Either party may terminate with 90 days written notice without cause",
                    "is_favorable": True,
                    "renewal_relevance": RenewalRelevance.CRITICAL,
                    "source_reference": "Section 12.1",
                },
                {
                    "clause_type": ClauseType.MFN,
                    "clause_summary": "Vendor guarantees most favored nation pricing — will match any better price offered to similar clients",
                    "is_favorable": True,
                    "renewal_relevance": RenewalRelevance.CRITICAL,
                    "source_reference": "Section 8.4",
                },
                {
                    "clause_type": ClauseType.AUDIT_RIGHTS,
                    "clause_summary": "Customer has right to audit vendor billing and usage data annually",
                    "is_favorable": True,
                    "renewal_relevance": RenewalRelevance.IMPORTANT,
                    "source_reference": "Section 15.2",
                },
                {
                    "clause_type": ClauseType.AUTO_RENEWAL,
                    "clause_summary": "Contract auto-renews for successive 12-month periods unless terminated with 90 days notice",
                    "is_favorable": None,
                    "renewal_relevance": RenewalRelevance.CRITICAL,
                    "source_reference": "Section 3.2",
                },
                {
                    "clause_type": ClauseType.DATA_RIGHTS,
                    "clause_summary": "Customer retains all rights to derived analytics and reports generated using the platform",
                    "is_favorable": True,
                    "renewal_relevance": RenewalRelevance.IMPORTANT,
                    "source_reference": "Section 9.1",
                },
                {
                    "clause_type": ClauseType.SLA,
                    "clause_summary": "99.5% uptime SLA with service credits for downtime exceeding threshold",
                    "is_favorable": True,
                    "renewal_relevance": RenewalRelevance.INFORMATIONAL,
                    "source_reference": "Schedule B",
                },
                {
                    "clause_type": ClauseType.PRICE_PROTECTION,
                    "clause_summary": "Price increases capped at 5% annually for multi-year agreements",
                    "is_favorable": True,
                    "renewal_relevance": RenewalRelevance.CRITICAL,
                    "source_reference": "Section 7.3",
                },
                {
                    "clause_type": ClauseType.VOLUME_COMMITMENT,
                    "clause_summary": "Minimum annual commitment of 15 seats; volume discounts at 25+ and 50+ seat tiers",
                    "is_favorable": False,
                    "renewal_relevance": RenewalRelevance.IMPORTANT,
                    "source_reference": "Schedule A, Section 2",
                },
            ]

            for i, contract in enumerate(contracts):
                existing = await session.execute(
                    select(ContractClause).where(
                        ContractClause.contract_id == contract.contract_id
                    ).limit(1)
                )
                if existing.scalar_one_or_none():
                    continue

                # Assign 2-4 clauses per contract, varying which ones
                num_clauses = 2 + (i % 3)
                start_idx = i % len(clause_templates)
                for j in range(num_clauses):
                    template = clause_templates[(start_idx + j) % len(clause_templates)]
                    clause = ContractClause(
                        clause_id=uuid.uuid4(),
                        tenant_id=contract.tenant_id,
                        contract_id=contract.contract_id,
                        **template,
                    )
                    session.add(clause)
                    clause_count += 1

            logger.info("Seeded %d contract clauses", clause_count)

            # ── Seed Subscription Cost Components ────────────────────────────

            subs_result = await session.execute(
                select(Subscription).where(Subscription.deleted_at.is_(None))
            )
            subscriptions = list(subs_result.scalars().all())

            component_count = 0
            for sub in subscriptions:
                existing = await session.execute(
                    select(SubscriptionCostComponent).where(
                        SubscriptionCostComponent.subscription_id == sub.subscription_id
                    ).limit(1)
                )
                if existing.scalar_one_or_none():
                    continue

                # Base license component (always present, ~70% of annual cost)
                base_amount = (sub.annual_cost * Decimal("0.70")).quantize(Decimal("0.01"))
                session.add(SubscriptionCostComponent(
                    component_id=uuid.uuid4(),
                    tenant_id=sub.tenant_id,
                    subscription_id=sub.subscription_id,
                    component_type=CostComponentType.BASE_LICENSE,
                    description="Annual platform license fee",
                    amount=base_amount,
                    currency_code=sub.currency_code,
                    is_recurring=True,
                    list_price=(base_amount * Decimal("1.15")).quantize(Decimal("0.01")),
                    discount_pct=Decimal("13.04"),
                    effective_from=sub.start_date,
                    notes="Enterprise license agreement pricing",
                ))
                component_count += 1

                # Support component (~15% of annual cost)
                support_amount = (sub.annual_cost * Decimal("0.15")).quantize(Decimal("0.01"))
                session.add(SubscriptionCostComponent(
                    component_id=uuid.uuid4(),
                    tenant_id=sub.tenant_id,
                    subscription_id=sub.subscription_id,
                    component_type=CostComponentType.SUPPORT,
                    description="Premium support and maintenance",
                    amount=support_amount,
                    currency_code=sub.currency_code,
                    is_recurring=True,
                    effective_from=sub.start_date,
                    notes="Includes 24/7 support and quarterly reviews",
                ))
                component_count += 1

                # Per-seat or data feed component (~15% of annual cost)
                remaining = (sub.annual_cost * Decimal("0.15")).quantize(Decimal("0.01"))
                if sub.licensed_seats and sub.licensed_seats > 0:
                    session.add(SubscriptionCostComponent(
                        component_id=uuid.uuid4(),
                        tenant_id=sub.tenant_id,
                        subscription_id=sub.subscription_id,
                        component_type=CostComponentType.PER_SEAT,
                        description=f"Per-seat license ({sub.licensed_seats} seats)",
                        amount=remaining,
                        currency_code=sub.currency_code,
                        is_recurring=True,
                        effective_from=sub.start_date,
                    ))
                else:
                    session.add(SubscriptionCostComponent(
                        component_id=uuid.uuid4(),
                        tenant_id=sub.tenant_id,
                        subscription_id=sub.subscription_id,
                        component_type=CostComponentType.DATA_FEED,
                        description="Real-time data feed access",
                        amount=remaining,
                        currency_code=sub.currency_code,
                        is_recurring=True,
                        effective_from=sub.start_date,
                    ))
                component_count += 1

            logger.info("Seeded %d cost components", component_count)

            # ── Seed FX Rates (replaces hardcoded system rates) ──────────────

            fx_count = 0
            for tenant_id in tenant_ids:
                existing = await session.execute(
                    select(TenantFxRate).where(
                        TenantFxRate.tenant_id == tenant_id,
                    ).limit(1)
                )
                if existing.scalar_one_or_none():
                    continue

                # Seed standard FX rates for common currency pairs
                today = date.today()
                fx_rates = [
                    ("EUR", "USD", Decimal("1.086957")),  # 1 EUR = 1/0.92 USD
                    ("GBP", "USD", Decimal("1.265823")),  # 1 GBP = 1/0.79 USD
                    ("JPY", "USD", Decimal("0.006689")),  # 1 JPY = 1/149.5 USD
                    ("CHF", "USD", Decimal("1.136364")),  # 1 CHF = 1/0.88 USD
                    ("CAD", "USD", Decimal("0.735294")),  # 1 CAD = 1/1.36 USD
                    ("AUD", "USD", Decimal("0.653595")),  # 1 AUD = 1/1.53 USD
                    ("SGD", "USD", Decimal("0.746269")),  # 1 SGD = 1/1.34 USD
                    ("USD", "EUR", Decimal("0.920000")),
                    ("USD", "GBP", Decimal("0.790000")),
                ]

                for from_ccy, to_ccy, rate in fx_rates:
                    session.add(TenantFxRate(
                        fx_rate_id=uuid.uuid4(),
                        tenant_id=tenant_id,
                        from_currency=from_ccy,
                        to_currency=to_ccy,
                        rate=rate,
                        effective_date=today - timedelta(days=30),
                        source=FxRateProviderSource.BUDGET,
                        is_locked=False,
                    ))
                    fx_count += 1

            logger.info("Seeded %d FX rates", fx_count)

            await session.commit()

            logger.info("=" * 70)
            logger.info("PHASE 3 SEED DATA COMPLETED SUCCESSFULLY")
            logger.info("=" * 70)
            logger.info("  Escalation Terms: %d", escalation_count)
            logger.info("  Contract Clauses: %d", clause_count)
            logger.info("  Cost Components: %d", component_count)
            logger.info("  FX Rates: %d", fx_count)

        except Exception:
            await session.rollback()
            logger.exception("Phase 3 seeding failed")
            raise
        finally:
            await engine.dispose()


if __name__ == "__main__":
    asyncio.run(seed_phase3_data())
