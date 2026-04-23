"""Integration tests for portfolio_insights Components 1, 2, 4 endpoints.

Test strategy:
  1. Use the live DB seeded with GETC test data (scripts/seed_test_data.py must have run).
  2. Call recompute_all_vendor_risks_for_tenant via the service to populate vendor_risk_scores.
  3. Assert each endpoint returns valid, non-empty responses.
  4. Assert RLS isolation: a second tenant (no GETC data) sees empty responses on every endpoint.
     The rls_client fixture inserts a real tenant+user and makes authenticated requests through
     the app's get_current_tenant_session, which sets SET LOCAL app.current_tenant_id.

All tests use the real PostgreSQL instance — no mocks.
"""

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.portfolio_insights import service
from tests.domains.portfolio_insights.conftest import GETC_TENANT_ID


# ── Component 1: Concentration ────────────────────────────────────────────────


class TestConcentration:
    async def test_returns_200(self, getc_client):
        resp = await getc_client.get("/portfolio-insights/concentration")
        assert resp.status_code == 200

    async def test_response_structure(self, getc_client):
        resp = await getc_client.get("/portfolio-insights/concentration")
        data = resp.json()
        assert "items" in data
        assert "tenant_total_spend" in data
        assert "currency_code" in data
        assert "as_of" in data

    async def test_items_have_correct_fields(self, getc_client):
        resp = await getc_client.get("/portfolio-insights/concentration")
        data = resp.json()
        assert len(data["items"]) > 0, "Expected at least one concentration item after recompute"
        item = data["items"][0]
        required_fields = {
            "vendor_id", "vendor_name", "total_spend", "total_pct",
            "core_spend", "core_pct", "overlap_spend", "overlap_pct",
            "grey_spend", "grey_pct", "quadrant",
        }
        assert required_fields <= set(item.keys())

    async def test_only_strategic_lockin_vendors_returned(self, getc_client):
        """Per §7: concentration endpoint filters to top-right quadrant (STRATEGIC_LOCKIN) only."""
        resp = await getc_client.get("/portfolio-insights/concentration")
        for item in resp.json()["items"]:
            assert item["quadrant"] == "STRATEGIC_LOCKIN", (
                f"vendor {item['vendor_name']} has quadrant={item['quadrant']}; "
                "concentration endpoint must only return STRATEGIC_LOCKIN vendors"
            )

    async def test_tenant_total_spend_is_full_portfolio(self, getc_client):
        """tenant_total_spend is the full portfolio, not just STRATEGIC_LOCKIN vendors."""
        resp = await getc_client.get("/portfolio-insights/concentration")
        assert float(resp.json()["tenant_total_spend"]) > 0

    async def test_limit_param_respected(self, getc_client):
        resp = await getc_client.get("/portfolio-insights/concentration?limit=2")
        assert resp.status_code == 200
        assert len(resp.json()["items"]) <= 2

    async def test_items_sorted_by_spend_desc(self, getc_client):
        resp = await getc_client.get("/portfolio-insights/concentration")
        spends = [float(i["total_spend"]) for i in resp.json()["items"]]
        assert spends == sorted(spends, reverse=True)

    async def test_rls_isolation_second_tenant_sees_nothing(self, rls_client):
        """A second tenant with no data must receive an empty items list.

        This exercises the full app-layer isolation path:
          get_current_tenant_session → SET LOCAL app.current_tenant_id = rls_tenant
          → ORM explicit WHERE tenant_id = :tid → zero GETC rows returned.
        """
        resp = await rls_client.get("/portfolio-insights/concentration")
        assert resp.status_code == 200
        data = resp.json()
        assert data["items"] == [], (
            f"RLS ISOLATION FAILURE: second tenant saw {len(data['items'])} item(s) "
            "from the GETC tenant"
        )
        assert float(data["tenant_total_spend"]) == 0.0


# ── Component 2: Risk Distribution ───────────────────────────────────────────


class TestRiskDistribution:
    async def test_returns_200(self, getc_client):
        resp = await getc_client.get("/portfolio-insights/risk-distribution")
        assert resp.status_code == 200

    async def test_response_structure(self, getc_client):
        resp = await getc_client.get("/portfolio-insights/risk-distribution")
        data = resp.json()
        assert "bands" in data
        assert "total_vendors" in data
        assert "as_of" in data

    async def test_bands_cover_all_levels(self, getc_client):
        resp = await getc_client.get("/portfolio-insights/risk-distribution")
        data = resp.json()
        levels = {b["risk_level"] for b in data["bands"]}
        assert levels == {"HIGH", "MODERATE", "LOW"}

    async def test_total_vendors_matches_bands(self, getc_client):
        resp = await getc_client.get("/portfolio-insights/risk-distribution")
        data = resp.json()
        total_from_bands = sum(b["vendor_count"] for b in data["bands"])
        assert total_from_bands == data["total_vendors"]

    async def test_total_vendors_positive(self, getc_client):
        resp = await getc_client.get("/portfolio-insights/risk-distribution")
        assert resp.json()["total_vendors"] > 0

    async def test_rls_isolation_second_tenant_sees_nothing(self, rls_client):
        """Second tenant must see zero vendors and zero-count bands."""
        resp = await rls_client.get("/portfolio-insights/risk-distribution")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total_vendors"] == 0, (
            f"RLS ISOLATION FAILURE: second tenant saw {data['total_vendors']} vendor(s)"
        )
        for band in data["bands"]:
            assert band["vendor_count"] == 0


# ── Component 2 Detail: Risk Distribution Detail ──────────────────────────────


class TestRiskDistributionDetail:
    async def test_returns_200(self, getc_client):
        resp = await getc_client.get("/portfolio-insights/risk-distribution/detail")
        assert resp.status_code == 200

    async def test_response_structure(self, getc_client):
        resp = await getc_client.get("/portfolio-insights/risk-distribution/detail")
        data = resp.json()
        assert "weights" in data
        assert "thresholds" in data
        assert "vendor_breakdowns" in data

    async def test_weights_sum_to_one(self, getc_client):
        resp = await getc_client.get("/portfolio-insights/risk-distribution/detail")
        w = resp.json()["weights"]
        weight_sum = sum(
            w[k] for k in ["w_renewal", "w_concentration", "w_overlap", "w_pricing", "w_usage", "w_governance"]
        )
        assert abs(weight_sum - 1.0) < 0.01

    async def test_thresholds_present(self, getc_client):
        resp = await getc_client.get("/portfolio-insights/risk-distribution/detail")
        thresholds = resp.json()["thresholds"]
        assert "threshold_high" in thresholds
        assert "threshold_moderate" in thresholds
        assert thresholds["threshold_high"] > thresholds["threshold_moderate"]

    async def test_vendor_breakdowns_have_correct_fields(self, getc_client):
        resp = await getc_client.get("/portfolio-insights/risk-distribution/detail")
        breakdowns = resp.json()["vendor_breakdowns"]
        assert len(breakdowns) > 0
        bd = breakdowns[0]
        required = {
            "vendor_id", "vendor_name", "renewal_factor", "concentration_factor",
            "overlap_factor", "pricing_factor", "usage_factor", "governance_factor",
            "final_score", "risk_level", "rationale",
        }
        assert required <= set(bd.keys())

    async def test_risk_levels_valid(self, getc_client):
        resp = await getc_client.get("/portfolio-insights/risk-distribution/detail")
        valid = {"HIGH", "MODERATE", "LOW"}
        for bd in resp.json()["vendor_breakdowns"]:
            assert bd["risk_level"] in valid

    async def test_rls_isolation_second_tenant_sees_nothing(self, rls_client):
        """Second tenant must see an empty vendor_breakdowns list."""
        resp = await rls_client.get("/portfolio-insights/risk-distribution/detail")
        assert resp.status_code == 200
        data = resp.json()
        assert data["vendor_breakdowns"] == [], (
            f"RLS ISOLATION FAILURE: second tenant saw {len(data['vendor_breakdowns'])} breakdown(s)"
        )


# ── Component 4: Dependency Matrix ───────────────────────────────────────────


class TestDependencyMatrix:
    async def test_returns_200(self, getc_client):
        resp = await getc_client.get("/portfolio-insights/dependency-matrix")
        assert resp.status_code == 200

    async def test_response_structure(self, getc_client):
        resp = await getc_client.get("/portfolio-insights/dependency-matrix")
        data = resp.json()
        assert "bubbles" in data
        assert "criticality_cutoff" in data
        assert "switching_cutoff" in data
        assert "currency_code" in data

    async def test_bubbles_have_correct_fields(self, getc_client):
        resp = await getc_client.get("/portfolio-insights/dependency-matrix")
        bubbles = resp.json()["bubbles"]
        assert len(bubbles) > 0
        bbl = bubbles[0]
        required = {
            "vendor_id", "vendor_name",
            "x_switching_difficulty", "y_business_criticality",
            "spend", "risk_score", "risk_level", "quadrant",
        }
        assert required <= set(bbl.keys())

    async def test_axes_in_valid_range(self, getc_client):
        resp = await getc_client.get("/portfolio-insights/dependency-matrix")
        for bbl in resp.json()["bubbles"]:
            assert 0 <= float(bbl["x_switching_difficulty"]) <= 100
            assert 0 <= float(bbl["y_business_criticality"]) <= 100
            assert 0 <= float(bbl["risk_score"]) <= 100

    async def test_cutoffs_from_scoring_config(self, getc_client):
        resp = await getc_client.get("/portfolio-insights/dependency-matrix")
        data = resp.json()
        # GENERIC preset cutoffs are 50.0
        assert float(data["criticality_cutoff"]) == 50.0
        assert float(data["switching_cutoff"]) == 50.0

    async def test_quadrant_consistent_with_axes(self, getc_client):
        """Verify quadrant label is consistent with x/y axes and cutoffs."""
        resp = await getc_client.get("/portfolio-insights/dependency-matrix")
        data = resp.json()
        crit_cut = float(data["criticality_cutoff"])
        sw_cut = float(data["switching_cutoff"])
        for bbl in data["bubbles"]:
            x = float(bbl["x_switching_difficulty"])
            y = float(bbl["y_business_criticality"])
            q = bbl["quadrant"]
            high_y = y >= crit_cut
            high_x = x >= sw_cut
            if high_y and high_x:
                assert q == "STRATEGIC_LOCKIN", f"Expected STRATEGIC_LOCKIN for ({x},{y}), got {q}"
            elif high_y and not high_x:
                assert q == "REPLACEABLE_CRITICAL"
            elif not high_y and high_x:
                assert q == "LOW_PRIORITY"
            else:
                assert q == "NON_CRITICAL"

    async def test_rls_isolation_second_tenant_sees_nothing(self, rls_client):
        """Second tenant must see an empty bubbles list."""
        resp = await rls_client.get("/portfolio-insights/dependency-matrix")
        assert resp.status_code == 200
        data = resp.json()
        assert data["bubbles"] == [], (
            f"RLS ISOLATION FAILURE: second tenant saw {len(data['bubbles'])} bubble(s)"
        )


# ── Recompute idempotency ──────────────────────────────────────────────────────


class TestRecomputeIdempotency:
    async def test_recompute_is_idempotent(self, db_session: AsyncSession):
        """Running recompute twice does not error and returns same vendor count."""
        await db_session.execute(
            text(f"SET LOCAL app.current_tenant_id = '{GETC_TENANT_ID}'")
        )
        count1 = await service.recompute_all_vendor_risks_for_tenant(db_session, GETC_TENANT_ID)
        count2 = await service.recompute_all_vendor_risks_for_tenant(db_session, GETC_TENANT_ID)
        assert count1 == count2
        assert count1 > 0

    async def test_risk_scores_count_equals_vendor_count(self, db_session: AsyncSession, getc_client):
        """vendor_risk_scores row count must equal the count in risk-distribution."""
        resp = await getc_client.get("/portfolio-insights/risk-distribution")
        total_via_api = resp.json()["total_vendors"]
        assert total_via_api > 0

        # Confirm directly in DB
        row = await db_session.execute(
            text(
                "SELECT COUNT(*) FROM vendor_risk_scores "
                "WHERE tenant_id = CAST(:tid AS uuid) AND deleted_at IS NULL"
            ).bindparams(tid=str(GETC_TENANT_ID))
        )
        total_in_db = row.scalar_one()
        assert total_via_api == total_in_db
