"""Integration test fixtures for portfolio_insights endpoints.

Prerequisites:
  - `alembic upgrade heads` has been applied (all p64-p68 tables exist)
  - `python scripts/seed_test_data.py` has been run (GETC tenant + subscriptions seeded)

These are real-database integration tests — they require a running PostgreSQL instance.
The DATABASE_URL env var must point to the dev DB.
"""

import os
from uuid import UUID

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.security import create_access_token
from app.main import create_app

# ── Deterministic seed UUIDs (mirror scripts/seed_test_data.py) ──────────────

def _uid(domain: int, seq: int) -> str:
    return f"ce{domain:06d}-0000-0000-0000-{seq:012d}"


GETC_TENANT_ID = UUID(_uid(0, 1))
GETC_ADMIN_ID = UUID(_uid(1, 1))

# Second tenant — seeded by fixture below, used for RLS isolation tests.
# Uses a distinct prefix ("bb") that cannot collide with GETC ("ce") or ingestion UUIDs.
RLS_TENANT_ID = UUID("bb000000-0000-0000-0000-000000000001")
RLS_USER_ID   = UUID("bb000000-0000-0000-0000-000000000002")

_DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql+asyncpg://mktintel:mktintel_dev@localhost:5434/market_intelligence",
)


# ── App + async client ────────────────────────────────────────────────────────

@pytest.fixture(scope="session")
def app():
    return create_app()


@pytest.fixture
def getc_token() -> str:
    """JWT for Alice Tan (TENANT_ADMIN) in the GETC tenant."""
    return create_access_token(
        user_id=GETC_ADMIN_ID,
        tenant_id=GETC_TENANT_ID,
        role_name="TENANT_ADMIN",
        email="admin@getc.internal",
    )


@pytest.fixture
def rls_tenant_token() -> str:
    """JWT for the RLS isolation test user in the second tenant."""
    return create_access_token(
        user_id=RLS_USER_ID,
        tenant_id=RLS_TENANT_ID,
        role_name="TENANT_ADMIN",
        email="rls-test@rls-tenant.internal",
    )


@pytest_asyncio.fixture
async def getc_client(app, getc_token):
    """Async HTTP client authenticated as GETC TENANT_ADMIN."""
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": f"Bearer {getc_token}"},
    ) as client:
        yield client


@pytest_asyncio.fixture
async def rls_client(app, rls_tenant_token, rls_tenant_seed):
    """Async HTTP client for the RLS isolation test tenant.

    Depends on rls_tenant_seed to ensure the tenant + user rows exist before
    the app validates the JWT against user_accounts.
    """
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": f"Bearer {rls_tenant_token}"},
    ) as client:
        yield client


# ── DB session fixture for direct seeding ────────────────────────────────────

@pytest_asyncio.fixture
async def db_session() -> AsyncSession:
    """Async session (superuser — bypasses RLS via mktintel role policy)."""
    engine = create_async_engine(_DATABASE_URL)
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as session:
        yield session
    await engine.dispose()


# ── RLS isolation tenant seed ─────────────────────────────────────────────────

@pytest_asyncio.fixture
async def rls_tenant_seed(db_session: AsyncSession):
    """Seed a minimal second tenant + user for RLS isolation tests; tear down after.

    The RLS test tenant has NO portfolio data, so any endpoint call by its user
    must return empty results. This proves the app-level tenant isolation works:
    the app sets SET LOCAL app.current_tenant_id = <rls_tenant> and all ORM
    queries include an explicit tenant_id = :tid filter.

    Note on DB-level RLS policy verification: the mktintel DB role has
    superuser_bypass_policy FOR ALL TO mktintel USING (true), so the DB-level
    policy cannot be tested from this connection.  The app-layer isolation test
    (via rls_client) is the authoritative isolation check within this test suite.
    """
    await db_session.execute(text(f"""
        INSERT INTO tenants (
            tenant_id, tenant_name, display_name,
            reporting_currency, timezone,
            subscription_tier, max_users,
            onboarding_status,
            contract_start_date, contract_end_date,
            data_retention_months,
            created_at, updated_at
        ) VALUES (
            '{RLS_TENANT_ID}', 'RLS_TEST_TENANT', 'RLS Test Tenant',
            'USD', 'UTC',
            'STANDARD', 10,
            'ACTIVE',
            '2026-01-01', '2027-01-01',
            36,
            NOW(), NOW()
        ) ON CONFLICT (tenant_id) DO NOTHING
    """))
    # Look up TENANT_ADMIN role_id dynamically — p31 uses gen_random_uuid() so it
    # differs across database instances and cannot be hardcoded.
    role_row = await db_session.execute(
        text("SELECT role_id FROM roles WHERE role_name = 'TENANT_ADMIN' LIMIT 1")
    )
    tenant_admin_role_id = role_row.scalar_one()

    await db_session.execute(text(f"""
        INSERT INTO user_accounts (
            user_id, tenant_id, email, full_name,
            role_id, is_active,
            created_at, updated_at
        ) VALUES (
            '{RLS_USER_ID}', '{RLS_TENANT_ID}',
            'rls-test@rls-tenant.internal', 'RLS Test User',
            CAST(:role_id AS uuid), true,
            NOW(), NOW()
        ) ON CONFLICT (user_id) DO NOTHING
    """).bindparams(role_id=str(tenant_admin_role_id)))
    await db_session.commit()

    yield

    # Teardown: remove in FK-safe order
    await db_session.execute(
        text(f"DELETE FROM user_accounts WHERE user_id = '{RLS_USER_ID}'")
    )
    await db_session.execute(
        text(f"DELETE FROM tenants WHERE tenant_id = '{RLS_TENANT_ID}'")
    )
    await db_session.commit()


# ── One-time recompute fixture ────────────────────────────────────────────────

@pytest_asyncio.fixture(autouse=True)
async def ensure_risk_scores_populated(db_session: AsyncSession):
    """Ensure vendor_risk_scores are populated for GETC before each test.

    Runs recompute only if vendor_risk_scores is empty; idempotent otherwise.
    recompute_all_vendor_risks_for_tenant commits internally per vendor.
    """
    from app.domains.portfolio_insights import service

    # Set tenant context for resolve_tenant_weights (reads tenant_scoring_configs)
    await db_session.execute(
        text(f"SET LOCAL app.current_tenant_id = '{GETC_TENANT_ID}'")
    )
    count_row = await db_session.execute(
        text(
            "SELECT COUNT(*) FROM vendor_risk_scores "
            "WHERE tenant_id = CAST(:tid AS uuid) AND deleted_at IS NULL"
        ).bindparams(tid=str(GETC_TENANT_ID))
    )
    existing = count_row.scalar_one()
    if existing == 0:
        count = await service.recompute_all_vendor_risks_for_tenant(db_session, GETC_TENANT_ID)
        assert count > 0, (
            "recompute_all_vendor_risks_for_tenant returned 0 — "
            "run scripts/seed_test_data.py first"
        )
