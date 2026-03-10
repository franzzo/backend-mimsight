"""Seed test tenant + users for Phase 2 auth verification.

Creates:
- Tenant A ("Acme Energy Corp") with a TENANT_ADMIN user and a BUSINESS_UNIT_VIEWER user
- Tenant B ("Globex Mining") with a TENANT_ADMIN user
- Both tenants get a business unit

This lets you verify:
1. Login and JWT issuance
2. Tenant isolation (Tenant A user cannot see Tenant B data)
3. RLS enforcement at the DB level
"""

import asyncio
import uuid
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import settings
from app.core.logging_config import get_logger, setup_logging
from app.core.security import hash_password

logger = get_logger(__name__)
from app.domains.tenants.models import (
    BusinessUnit,
    Role,
    Tenant,
    TenantConfiguration,
    UserAccount,
)
from app.shared.enums import (
    BusinessUnitType,
    OnboardingStatus,
    SubscriptionTier,
)

# Fixed UUIDs for reproducibility (so the script is idempotent)
TENANT_A_ID = uuid.UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
TENANT_B_ID = uuid.UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb")
BU_A_ID = uuid.UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaab")
BU_B_ID = uuid.UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbb2")
USER_A_ADMIN_ID = uuid.UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaac")
USER_A_VIEWER_ID = uuid.UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaad")
USER_B_ADMIN_ID = uuid.UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbb3")

DEFAULT_PASSWORD = "TestPass123!"

PLATFORM_TENANT_ID = uuid.UUID("cccccccc-cccc-cccc-cccc-cccccccccccc")
USER_PLATFORM_ADMIN_ID = uuid.UUID("cccccccc-cccc-cccc-cccc-cccccccccccd")


async def seed_platform_admin() -> None:
    """Seed a PLATFORM_ADMIN user for local development and testing.

    Creates a dedicated 'platform' tenant (tenant_id is NOT NULL on user_accounts)
    and a PLATFORM_ADMIN user. Idempotent — safe to run multiple times.

    Login: platform-admin@mktintel.internal / TestPass123!
    """
    setup_logging()
    engine = create_async_engine(settings.async_database_url)
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with factory() as session:
        async with session.begin():
            existing = (
                await session.execute(
                    select(UserAccount).where(UserAccount.user_id == USER_PLATFORM_ADMIN_ID)
                )
            ).scalar_one_or_none()
            if existing:
                logger.info("Platform admin already seeded, skipping")
                await engine.dispose()
                return

            roles_result = await session.execute(select(Role))
            roles = {r.role_name: r.role_id for r in roles_result.scalars().all()}

            if "PLATFORM_ADMIN" not in roles:
                logger.error("System roles not seeded yet. Run reference_data seed first.")
                await engine.dispose()
                return

            platform_tenant = Tenant(
                tenant_id=PLATFORM_TENANT_ID,
                tenant_name="MktIntel Platform",
                display_name="Platform",
                subscription_tier=SubscriptionTier.ENTERPRISE,
                max_users=999,
                onboarding_status=OnboardingStatus.ACTIVE,
                contract_start_date=date(2026, 1, 1),
                contract_end_date=date(2099, 12, 31),
            )
            session.add(platform_tenant)

            platform_config = TenantConfiguration(tenant_id=PLATFORM_TENANT_ID)
            session.add(platform_config)

            platform_admin = UserAccount(
                user_id=USER_PLATFORM_ADMIN_ID,
                tenant_id=PLATFORM_TENANT_ID,
                email="platform-admin@mktintel.internal",
                full_name="Platform Admin",
                job_title="Platform Administrator",
                role_id=roles["PLATFORM_ADMIN"],
                password_hash=hash_password(DEFAULT_PASSWORD),
            )
            session.add(platform_admin)

    await engine.dispose()
    logger.info("Platform admin seeded successfully")
    logger.info("  Login: platform-admin@mktintel.internal / %s", DEFAULT_PASSWORD)


async def seed_auth_test_data() -> None:
    setup_logging()
    engine = create_async_engine(settings.async_database_url)
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with factory() as session:
        async with session.begin():
            # Check if already seeded
            existing = (
                await session.execute(
                    select(Tenant).where(Tenant.tenant_id == TENANT_A_ID)
                )
            ).scalar_one_or_none()
            if existing:
                logger.info("Auth test data already seeded, skipping")
                await engine.dispose()
                return

            # Look up roles
            roles_result = await session.execute(select(Role))
            roles = {r.role_name: r.role_id for r in roles_result.scalars().all()}

            if "TENANT_ADMIN" not in roles:
                logger.error("System roles not seeded yet. Run reference_data seed first")
                await engine.dispose()
                return

            # --- Tenant A ---
            tenant_a = Tenant(
                tenant_id=TENANT_A_ID,
                tenant_name="Acme Energy Corp",
                display_name="Acme Energy",
                industry_sector="Oil & Gas",
                reporting_currency="USD",
                timezone="America/New_York",
                subscription_tier=SubscriptionTier.PILOT,
                max_users=20,
                onboarding_status=OnboardingStatus.ACTIVE,
                contract_start_date=date(2026, 1, 1),
                contract_end_date=date(2027, 1, 1),
            )
            session.add(tenant_a)

            config_a = TenantConfiguration(tenant_id=TENANT_A_ID)
            session.add(config_a)

            bu_a = BusinessUnit(
                business_unit_id=BU_A_ID,
                tenant_id=TENANT_A_ID,
                unit_name="Energy Trading",
                unit_code="ET",
                unit_type=BusinessUnitType.DIVISION,
            )
            session.add(bu_a)

            user_a_admin = UserAccount(
                user_id=USER_A_ADMIN_ID,
                tenant_id=TENANT_A_ID,
                email="admin@acme-energy.com",
                full_name="Sarah Chen",
                job_title="Head of Procurement",
                role_id=roles["TENANT_ADMIN"],
                password_hash=hash_password(DEFAULT_PASSWORD),
            )
            session.add(user_a_admin)

            user_a_viewer = UserAccount(
                user_id=USER_A_VIEWER_ID,
                tenant_id=TENANT_A_ID,
                email="james@acme-energy.com",
                full_name="James Thompson",
                job_title="Head of Metals Desk",
                role_id=roles["BUSINESS_UNIT_VIEWER"],
                assigned_business_units=[BU_A_ID],
                password_hash=hash_password(DEFAULT_PASSWORD),
            )
            session.add(user_a_viewer)

            # --- Tenant B ---
            tenant_b = Tenant(
                tenant_id=TENANT_B_ID,
                tenant_name="Globex Mining Ltd",
                display_name="Globex Mining",
                industry_sector="Mining",
                reporting_currency="EUR",
                timezone="Europe/London",
                subscription_tier=SubscriptionTier.PILOT,
                max_users=10,
                onboarding_status=OnboardingStatus.ACTIVE,
                contract_start_date=date(2026, 2, 1),
                contract_end_date=date(2027, 2, 1),
            )
            session.add(tenant_b)

            config_b = TenantConfiguration(tenant_id=TENANT_B_ID)
            session.add(config_b)

            bu_b = BusinessUnit(
                business_unit_id=BU_B_ID,
                tenant_id=TENANT_B_ID,
                unit_name="Mining Operations",
                unit_code="MO",
                unit_type=BusinessUnitType.DIVISION,
            )
            session.add(bu_b)

            user_b_admin = UserAccount(
                user_id=USER_B_ADMIN_ID,
                tenant_id=TENANT_B_ID,
                email="admin@globex-mining.com",
                full_name="David Kim",
                job_title="Category Manager",
                role_id=roles["TENANT_ADMIN"],
                password_hash=hash_password(DEFAULT_PASSWORD),
            )
            session.add(user_b_admin)

    await engine.dispose()
    logger.info("Auth test data seeded successfully")
    logger.info("Tenant A: %s (Acme Energy Corp)", TENANT_A_ID)
    logger.info("  Admin:  admin@acme-energy.com / %s", DEFAULT_PASSWORD)
    logger.info("  Viewer: james@acme-energy.com / %s", DEFAULT_PASSWORD)
    logger.info("Tenant B: %s (Globex Mining Ltd)", TENANT_B_ID)
    logger.info("  Admin:  admin@globex-mining.com / %s", DEFAULT_PASSWORD)


if __name__ == "__main__":
    asyncio.run(seed_auth_test_data())
    asyncio.run(seed_platform_admin())
