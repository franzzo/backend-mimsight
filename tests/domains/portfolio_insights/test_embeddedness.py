"""Tests for Component 3 — Embeddedness CRUD and resolution logic.

Session 2b test coverage:
  - Unit tests: _resolve_dimensions (4 resolution cases — no DB required)
  - Integration tests: platform profile CRUD (PLATFORM_ADMIN token)
  - Integration tests: subscription embeddedness CRUD (PROCUREMENT_MANAGER token)
  - Integration test: vendor embeddedness rollup

Prerequisites (integration tests only):
  - alembic upgrade heads applied (all p64-p68 tables present)
  - python scripts/seed_test_data.py run (GETC tenant + subscriptions seeded)
"""

import pytest
import pytest_asyncio
from decimal import Decimal
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from types import SimpleNamespace
from uuid import UUID

from app.core.security import create_access_token
from app.domains.portfolio_insights.service import _resolve_dimensions
from app.main import create_app
from tests.domains.portfolio_insights.conftest import (
    GETC_TENANT_ID,
    GETC_ADMIN_ID,
    _DATABASE_URL,
    _uid,
)

# ─── Resolution unit test helpers (no DB) ─────────────────────────────────────

def _make_baseline(
    api: str = "HIGH",
    model: str = "MEDIUM",
    bench: str = "LOW",
    report: str = "MEDIUM",
) -> SimpleNamespace:
    """Build a plain namespace that duck-types as a ProductEmbeddednessProfile for unit testing.

    _resolve_dimensions only accesses .api_integrated / .used_in_model /
    .benchmark_dependency / .reporting_dependency — no ORM machinery needed.
    """
    return SimpleNamespace(
        api_integrated=api,
        used_in_model=model,
        benchmark_dependency=bench,
        reporting_dependency=report,
    )


# ─── §7 Resolution logic — 4 required test cases ─────────────────────────────

class TestResolveDimensions:
    """Unit tests for _resolve_dimensions — pure function, zero DB access."""

    def test_baseline_only_no_overrides(self):
        """Case 1: platform baseline present, no tenant overrides → resolved = baseline."""
        baseline = _make_baseline(api="HIGH", model="MEDIUM", bench="LOW", report="MEDIUM")
        resolved = _resolve_dimensions(baseline, None, None, None, None)

        assert resolved["api_integrated"] == "HIGH"
        assert resolved["used_in_model"] == "MEDIUM"
        assert resolved["benchmark_dependency"] == "LOW"
        assert resolved["reporting_dependency"] == "MEDIUM"

    def test_all_overrides_take_precedence_over_baseline(self):
        """Case 2: all 4 overrides present → resolved = override values, baseline ignored."""
        baseline = _make_baseline(api="LOW", model="LOW", bench="LOW", report="LOW")
        resolved = _resolve_dimensions(baseline, "HIGH", "HIGH", "MEDIUM", "HIGH")

        assert resolved["api_integrated"] == "HIGH"
        assert resolved["used_in_model"] == "HIGH"
        assert resolved["benchmark_dependency"] == "MEDIUM"
        assert resolved["reporting_dependency"] == "HIGH"

    def test_partial_overrides_fallback_to_baseline(self):
        """Case 3: some overrides present → override wins for those dims; baseline for rest."""
        baseline = _make_baseline(api="MEDIUM", model="HIGH", bench="LOW", report="HIGH")
        # Override only api_integrated and benchmark_dependency
        resolved = _resolve_dimensions(
            baseline,
            api_integrated_override="HIGH",
            used_in_model_override=None,
            benchmark_dependency_override="MEDIUM",
            reporting_dependency_override=None,
        )

        assert resolved["api_integrated"] == "HIGH"       # override wins
        assert resolved["used_in_model"] == "HIGH"         # falls back to baseline
        assert resolved["benchmark_dependency"] == "MEDIUM"  # override wins
        assert resolved["reporting_dependency"] == "HIGH"   # falls back to baseline

    def test_missing_baseline_uses_low_fallback(self):
        """Case 4: no platform baseline + no overrides → all dims resolve to 'LOW'."""
        resolved = _resolve_dimensions(None, None, None, None, None)

        assert resolved["api_integrated"] == "LOW"
        assert resolved["used_in_model"] == "LOW"
        assert resolved["benchmark_dependency"] == "LOW"
        assert resolved["reporting_dependency"] == "LOW"

    def test_override_with_no_baseline_uses_override(self):
        """Boundary: override present but no baseline → override is used (not LOW fallback)."""
        resolved = _resolve_dimensions(
            None,
            api_integrated_override="HIGH",
            used_in_model_override=None,
            benchmark_dependency_override=None,
            reporting_dependency_override="MEDIUM",
        )

        assert resolved["api_integrated"] == "HIGH"    # override wins
        assert resolved["used_in_model"] == "LOW"       # no override, no baseline → LOW
        assert resolved["benchmark_dependency"] == "LOW"
        assert resolved["reporting_dependency"] == "MEDIUM"  # override wins


# ─── Integration test fixtures ────────────────────────────────────────────────

PLATFORM_ADMIN_ID = UUID(_uid(1, 100))
PLATFORM_ADMIN_TENANT_ID = UUID("00000000-0000-0000-0000-000000000001")  # platform tenant


@pytest.fixture(scope="module")
def app():
    return create_app()


@pytest_asyncio.fixture
async def db_session() -> AsyncSession:
    engine = create_async_engine(_DATABASE_URL)
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as session:
        yield session
    await engine.dispose()


@pytest.fixture
def platform_admin_token() -> str:
    """JWT with PLATFORM_ADMIN role (uses platform tenant from p32 seed)."""
    return create_access_token(
        user_id=GETC_ADMIN_ID,
        tenant_id=GETC_TENANT_ID,
        role_name="PLATFORM_ADMIN",
        email="admin@getc.internal",
    )


@pytest.fixture
def procurement_manager_token() -> str:
    """JWT with PROCUREMENT_MANAGER role in GETC tenant."""
    return create_access_token(
        user_id=GETC_ADMIN_ID,
        tenant_id=GETC_TENANT_ID,
        role_name="PROCUREMENT_MANAGER",
        email="pm@getc.internal",
    )


@pytest.fixture
def getc_viewer_token() -> str:
    """JWT with EXECUTIVE_VIEWER role — should be denied writes."""
    return create_access_token(
        user_id=GETC_ADMIN_ID,
        tenant_id=GETC_TENANT_ID,
        role_name="EXECUTIVE_VIEWER",
        email="viewer@getc.internal",
    )


@pytest_asyncio.fixture
async def platform_admin_client(app, platform_admin_token):
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": f"Bearer {platform_admin_token}"},
    ) as client:
        yield client


@pytest_asyncio.fixture
async def pm_client(app, procurement_manager_token):
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": f"Bearer {procurement_manager_token}"},
    ) as client:
        yield client


@pytest_asyncio.fixture
async def viewer_client(app, getc_viewer_token):
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": f"Bearer {getc_viewer_token}"},
    ) as client:
        yield client


@pytest_asyncio.fixture
async def seeded_product_id(db_session: AsyncSession) -> UUID:
    """Return the product_id of a vendor product from the GETC seed data."""
    row = await db_session.execute(
        text("SELECT product_id FROM vendor_products LIMIT 1")
    )
    r = row.first()
    assert r is not None, "No vendor_products found — run seed_test_data.py first"
    return UUID(str(r[0]))


@pytest_asyncio.fixture
async def seeded_subscription_id(db_session: AsyncSession) -> UUID:
    """Return a subscription_id from the GETC seed tenant."""
    row = await db_session.execute(
        text("""
            SELECT s.subscription_id
            FROM subscriptions s
            JOIN contracts c ON c.contract_id = s.contract_id
            WHERE c.tenant_id = CAST(:tid AS uuid)
              AND s.deleted_at IS NULL
              AND c.deleted_at IS NULL
              AND c.contract_status NOT IN ('EXPIRED', 'TERMINATED')
            LIMIT 1
        """).bindparams(tid=str(GETC_TENANT_ID))
    )
    r = row.first()
    assert r is not None, "No active subscriptions found for GETC — run seed_test_data.py first"
    return UUID(str(r[0]))


@pytest_asyncio.fixture(autouse=True)
async def cleanup_embeddedness(db_session: AsyncSession):
    """Remove any test embeddedness rows written by this module after each test."""
    yield
    await db_session.execute(
        text("""
            DELETE FROM tenant_subscription_embeddedness
            WHERE tenant_id = CAST(:tid AS uuid)
        """).bindparams(tid=str(GETC_TENANT_ID))
    )
    await db_session.execute(
        text("""
            DELETE FROM product_embeddedness_profiles
            WHERE deleted_at IS NOT NULL
               OR TRUE
        """)
    )
    await db_session.commit()


# ─── Platform profile CRUD integration tests ─────────────────────────────────

class TestPlatformProfileCRUD:

    @pytest.mark.asyncio
    async def test_list_profiles_empty(self, platform_admin_client):
        resp = await platform_admin_client.get("/portfolio-insights/embeddedness/profiles")
        assert resp.status_code == 200
        assert isinstance(resp.json(), list)

    @pytest.mark.asyncio
    async def test_create_profile_and_list(self, platform_admin_client, seeded_product_id):
        body = {
            "product_id": str(seeded_product_id),
            "usage_context": None,
            "api_integrated": "HIGH",
            "used_in_model": "MEDIUM",
            "benchmark_dependency": "LOW",
            "reporting_dependency": "MEDIUM",
            "last_reviewed_at": "2026-04-23",
        }
        resp = await platform_admin_client.post("/portfolio-insights/embeddedness/profiles", json=body)
        assert resp.status_code == 201, resp.text
        data = resp.json()
        assert data["api_integrated"] == "HIGH"
        assert data["used_in_model"] == "MEDIUM"
        assert data["product_id"] == str(seeded_product_id)

        # List should contain the new row
        list_resp = await platform_admin_client.get("/portfolio-insights/embeddedness/profiles")
        assert any(p["profile_id"] == data["profile_id"] for p in list_resp.json())

    @pytest.mark.asyncio
    async def test_upsert_updates_existing(self, platform_admin_client, seeded_product_id):
        body = {
            "product_id": str(seeded_product_id),
            "usage_context": None,
            "api_integrated": "LOW",
            "used_in_model": "LOW",
            "benchmark_dependency": "LOW",
            "reporting_dependency": "LOW",
            "last_reviewed_at": "2026-04-23",
        }
        resp1 = await platform_admin_client.post("/portfolio-insights/embeddedness/profiles", json=body)
        assert resp1.status_code == 201, resp1.text

        # Upsert same (product_id, NULL context) with different values
        body["api_integrated"] = "HIGH"
        resp2 = await platform_admin_client.post("/portfolio-insights/embeddedness/profiles", json=body)
        assert resp2.status_code == 201, resp2.text
        assert resp2.json()["api_integrated"] == "HIGH"
        # Should not have created a second row
        list_resp = await platform_admin_client.get(
            "/portfolio-insights/embeddedness/profiles",
            params={"product_id": str(seeded_product_id)},
        )
        null_context_rows = [p for p in list_resp.json() if p["usage_context"] is None]
        assert len(null_context_rows) == 1

    @pytest.mark.asyncio
    async def test_delete_profile(self, platform_admin_client, seeded_product_id):
        body = {
            "product_id": str(seeded_product_id),
            "usage_context": None,
            "api_integrated": "MEDIUM",
            "used_in_model": "MEDIUM",
            "benchmark_dependency": "MEDIUM",
            "reporting_dependency": "MEDIUM",
            "last_reviewed_at": "2026-04-23",
        }
        create_resp = await platform_admin_client.post(
            "/portfolio-insights/embeddedness/profiles", json=body
        )
        assert create_resp.status_code == 201
        profile_id = create_resp.json()["profile_id"]

        del_resp = await platform_admin_client.delete(
            f"/portfolio-insights/embeddedness/profiles/{profile_id}"
        )
        assert del_resp.status_code == 200

        # Second delete → 404
        del_resp2 = await platform_admin_client.delete(
            f"/portfolio-insights/embeddedness/profiles/{profile_id}"
        )
        assert del_resp2.status_code == 404

    @pytest.mark.asyncio
    async def test_non_platform_admin_is_rejected(self, pm_client, seeded_product_id):
        body = {
            "product_id": str(seeded_product_id),
            "usage_context": None,
            "api_integrated": "HIGH",
            "used_in_model": "HIGH",
            "benchmark_dependency": "HIGH",
            "reporting_dependency": "HIGH",
            "last_reviewed_at": "2026-04-23",
        }
        resp = await pm_client.post("/portfolio-insights/embeddedness/profiles", json=body)
        assert resp.status_code == 403

    @pytest.mark.asyncio
    async def test_invalid_rating_code_rejected(self, platform_admin_client, seeded_product_id):
        body = {
            "product_id": str(seeded_product_id),
            "usage_context": None,
            "api_integrated": "INVALID_CODE",
            "used_in_model": "HIGH",
            "benchmark_dependency": "HIGH",
            "reporting_dependency": "HIGH",
            "last_reviewed_at": "2026-04-23",
        }
        resp = await platform_admin_client.post("/portfolio-insights/embeddedness/profiles", json=body)
        # L2 validation raises BusinessRuleViolation → 400 (not Pydantic 422)
        assert resp.status_code == 400


# ─── Subscription embeddedness CRUD integration tests ────────────────────────

class TestSubscriptionEmbeddednessCRUD:

    @pytest.mark.asyncio
    async def test_get_not_found_returns_404(self, pm_client, seeded_subscription_id):
        resp = await pm_client.get(
            f"/portfolio-insights/embeddedness/subscription/{seeded_subscription_id}"
        )
        assert resp.status_code == 404

    @pytest_asyncio.fixture
    async def seeded_subscription_product_id(
        self, db_session: AsyncSession, seeded_subscription_id: UUID,
    ) -> UUID:
        """Return the product_id for the seeded subscription (for accurate baseline creation)."""
        row = await db_session.execute(
            text("SELECT product_id FROM subscriptions WHERE subscription_id = CAST(:sid AS uuid)")
            .bindparams(sid=str(seeded_subscription_id))
        )
        r = row.first()
        assert r is not None
        return UUID(str(r[0]))

    @pytest.mark.asyncio
    async def test_create_with_baseline_resolution(
        self,
        platform_admin_client,
        pm_client,
        seeded_subscription_id,
        seeded_subscription_product_id,
    ):
        """Create platform baseline, then create subscription rating → resolved from baseline."""
        # Seed a platform baseline keyed to the subscription's actual product_id
        baseline_body = {
            "product_id": str(seeded_subscription_product_id),
            "usage_context": None,
            "api_integrated": "HIGH",
            "used_in_model": "MEDIUM",
            "benchmark_dependency": "LOW",
            "reporting_dependency": "MEDIUM",
            "last_reviewed_at": "2026-04-23",
        }
        await platform_admin_client.post("/portfolio-insights/embeddedness/profiles", json=baseline_body)

        body = {
            "subscription_id": str(seeded_subscription_id),
            "usage_context": "TRADING_MODEL_INPUT",
            "last_reviewed_at": "2026-04-23",
        }
        resp = await pm_client.post("/portfolio-insights/embeddedness/subscription", json=body)
        assert resp.status_code == 201, resp.text
        data = resp.json()
        # Resolved from baseline (no overrides) — exact match on (product_id, TRADING_MODEL_INPUT)
        # misses, falls back to (product_id, NULL) which we seeded above
        assert data["resolved_api_integrated"] == "HIGH"
        assert data["resolved_used_in_model"] == "MEDIUM"
        assert data["resolved_benchmark_dependency"] == "LOW"
        assert data["resolved_reporting_dependency"] == "MEDIUM"
        assert Decimal(str(data["embeddedness_score"])) > 0
        assert data["embeddedness_label"] in ("HIGH", "MEDIUM", "LOW")

    @pytest.mark.asyncio
    async def test_create_with_overrides(self, pm_client, seeded_subscription_id):
        """Create subscription rating with overrides → resolved = overrides (no baseline needed)."""
        body = {
            "subscription_id": str(seeded_subscription_id),
            "usage_context": "TRADING_MODEL_INPUT",
            "api_integrated_override": "HIGH",
            "used_in_model_override": "HIGH",
            "benchmark_dependency_override": "MEDIUM",
            "reporting_dependency_override": "HIGH",
            "last_reviewed_at": "2026-04-23",
        }
        resp = await pm_client.post("/portfolio-insights/embeddedness/subscription", json=body)
        assert resp.status_code == 201, resp.text
        data = resp.json()
        assert data["resolved_api_integrated"] == "HIGH"
        assert data["resolved_used_in_model"] == "HIGH"
        assert data["resolved_benchmark_dependency"] == "MEDIUM"
        assert data["resolved_reporting_dependency"] == "HIGH"

    @pytest.mark.asyncio
    async def test_create_missing_baseline_falls_back_to_low(self, pm_client, seeded_subscription_id):
        """No platform baseline + no overrides → all dims resolve to LOW."""
        body = {
            "subscription_id": str(seeded_subscription_id),
            "usage_context": "TRADING_MODEL_INPUT",
            "last_reviewed_at": "2026-04-23",
        }
        resp = await pm_client.post("/portfolio-insights/embeddedness/subscription", json=body)
        assert resp.status_code == 201, resp.text
        data = resp.json()
        assert data["resolved_api_integrated"] == "LOW"
        assert data["resolved_used_in_model"] == "LOW"
        assert data["resolved_benchmark_dependency"] == "LOW"
        assert data["resolved_reporting_dependency"] == "LOW"
        # Score = 1+1+1+1 = 4 → LOW label
        assert Decimal(str(data["embeddedness_score"])) == Decimal("4")
        assert data["embeddedness_label"] == "LOW"

    @pytest.mark.asyncio
    async def test_duplicate_create_rejected(self, pm_client, seeded_subscription_id):
        """Creating a second embeddedness rating for the same subscription → 400 (BusinessRuleViolation)."""
        body = {
            "subscription_id": str(seeded_subscription_id),
            "usage_context": "TRADING_MODEL_INPUT",
            "last_reviewed_at": "2026-04-23",
        }
        resp1 = await pm_client.post("/portfolio-insights/embeddedness/subscription", json=body)
        assert resp1.status_code == 201

        resp2 = await pm_client.post("/portfolio-insights/embeddedness/subscription", json=body)
        assert resp2.status_code == 400

    @pytest.mark.asyncio
    async def test_update_embeddedness(self, pm_client, seeded_subscription_id):
        """Update an existing embeddedness rating — dimensions re-resolved."""
        body = {
            "subscription_id": str(seeded_subscription_id),
            "usage_context": "TRADING_MODEL_INPUT",
            "last_reviewed_at": "2026-04-23",
        }
        create_resp = await pm_client.post(
            "/portfolio-insights/embeddedness/subscription", json=body
        )
        assert create_resp.status_code == 201
        embeddedness_id = create_resp.json()["embeddedness_id"]

        update_resp = await pm_client.put(
            f"/portfolio-insights/embeddedness/subscription/{embeddedness_id}",
            json={"api_integrated_override": "HIGH"},
        )
        assert update_resp.status_code == 200, update_resp.text
        assert update_resp.json()["resolved_api_integrated"] == "HIGH"

    @pytest.mark.asyncio
    async def test_get_after_create(self, pm_client, seeded_subscription_id):
        """GET subscription/{id} returns the created rating."""
        body = {
            "subscription_id": str(seeded_subscription_id),
            "usage_context": "TRADING_MODEL_INPUT",
            "last_reviewed_at": "2026-04-23",
        }
        await pm_client.post("/portfolio-insights/embeddedness/subscription", json=body)

        get_resp = await pm_client.get(
            f"/portfolio-insights/embeddedness/subscription/{seeded_subscription_id}"
        )
        assert get_resp.status_code == 200
        assert get_resp.json()["subscription_id"] == str(seeded_subscription_id)

    @pytest.mark.asyncio
    async def test_non_pm_role_rejected(self, viewer_client, seeded_subscription_id):
        body = {
            "subscription_id": str(seeded_subscription_id),
            "usage_context": "TRADING_MODEL_INPUT",
            "last_reviewed_at": "2026-04-23",
        }
        resp = await viewer_client.post("/portfolio-insights/embeddedness/subscription", json=body)
        assert resp.status_code == 403


# ─── Vendor embeddedness rollup integration test ──────────────────────────────

class TestVendorEmbeddednessRollup:

    @pytest_asyncio.fixture
    async def getc_client(self, app, platform_admin_token):
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
            headers={"Authorization": f"Bearer {platform_admin_token}"},
        ) as client:
            yield client

    @pytest.mark.asyncio
    async def test_rollup_empty_returns_zero(self, pm_client, db_session: AsyncSession):
        """Vendor with no embeddedness rows returns score=0, label=LOW."""
        row = await db_session.execute(
            text("""
                SELECT DISTINCT c.vendor_id
                FROM subscriptions s
                JOIN contracts c ON c.contract_id = s.contract_id
                WHERE c.tenant_id = CAST(:tid AS uuid)
                  AND s.deleted_at IS NULL
                  AND c.deleted_at IS NULL
                  AND c.contract_status NOT IN ('EXPIRED', 'TERMINATED')
                LIMIT 1
            """).bindparams(tid=str(GETC_TENANT_ID))
        )
        r = row.first()
        assert r is not None
        vendor_id = str(r[0])

        resp = await pm_client.get(f"/portfolio-insights/embeddedness/vendor/{vendor_id}")
        assert resp.status_code == 200
        data = resp.json()
        assert "rollup_score" in data
        assert "rollup_label" in data
        assert "drivers" in data
        # No embeddedness rows seeded → score = 0
        assert Decimal(str(data["rollup_score"])) == Decimal("0")
        assert data["rollup_label"] == "LOW"
