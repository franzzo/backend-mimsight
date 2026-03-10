"""Alembic env.py — async migration runner for PostgreSQL."""

import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.ext.asyncio import async_engine_from_config

from app.core.config import settings
from app.core.database import Base

# Import ALL models so they register with Base.metadata
from app.shared.reference_data import (  # noqa: F401
    Commodity,
    CommodityCategory,
    DataType,
    Geography,
    GeographyRegion,
)
from app.domains.tenants.models import (  # noqa: F401
    BusinessUnit,
    Role,
    Tenant,
    TenantConfiguration,
    UserAccount,
)
from app.domains.vendors.models import (  # noqa: F401
    ProductCommodityCoverage,
    ProductDatatypeCoverage,
    ProductGeographyCoverage,
    TenantVendorNote,
    Vendor,
    VendorProduct,
)
from app.domains.taxonomy.models import (  # noqa: F401
    TaxonomyCriticality,
    TaxonomyDeliveryMethod,
    TaxonomyEmbeddedness,
    TaxonomyPricingModel,
    TaxonomyProductCategory,
    TaxonomySegment,
    TaxonomySubsegment,
    TaxonomyUsageContext,
    TaxonomyVendorType,
)
from app.domains.contracts.models import (  # noqa: F401
    Contract,
    ContractClause,
    ContractEscalationTerm,
    Subscription,
    SubscriptionCostComponent,
    SubscriptionCostHistory,
)
from app.domains.costs.models import TenantFxRate  # noqa: F401
from app.domains.usage.models import UsageRecord  # noqa: F401
from app.domains.overlaps.models import OverlapAnalysis  # noqa: F401
from app.domains.scenarios.models import (  # noqa: F401
    OptimisationScenario,
    ScenarioAction,
)
from app.domains.renewals.models import RenewalMilestone  # noqa: F401
from app.domains.ingestion.models import (  # noqa: F401
    AuditLog,
    DataIngestionBatch,
)
from app.domains.notifications.models import Notification  # noqa: F401
from app.domains.reporting.models import ReportExport  # noqa: F401
from app.domains.budget.models import BudgetAllocation, SpendForecast  # noqa: F401
from app.domains.benchmarks.models import (  # noqa: F401
    BenchmarkAggregate,
    BenchmarkContribution,
    TenantBenchmarkProfile,
)


config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode — emit SQL to stdout."""
    url = settings.async_database_url
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection):
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    """Run migrations in 'online' mode with async engine."""
    configuration = config.get_section(config.config_ini_section, {})
    configuration["sqlalchemy.url"] = settings.async_database_url
    connectable = async_engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


def run_migrations_online() -> None:
    """Entrypoint for online migration."""
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
