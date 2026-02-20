"""Tests for the benchmark pricing network service layer.

Covers:
  - compute_aggregates: p25/median/p75 computation, contributor_count,
    pct_with_multi_year_discount, in-place update of existing aggregate
  - update_profile (BUG-10A fix): cascading opt-out, consent timestamp
  - get_subscription_benchmark_summary: not_contributor vs insufficient_data
  - batch_contribute: early exit when not contributor

All tests mock the repository layer; no live database is needed.
"""

import uuid
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.domains.benchmarks.schemas import TenantBenchmarkProfileUpdate

# ---------------------------------------------------------------------------
# Shared deterministic IDs
# ---------------------------------------------------------------------------

TENANT_ID = uuid.UUID(int=1)
PRODUCT_ID = uuid.UUID(int=40)
PRODUCT_ID_2 = uuid.UUID(int=41)
SUBSCRIPTION_ID = uuid.UUID(int=30)
TIME_PERIOD = "2025-Q4"


# ---------------------------------------------------------------------------
# Contribution factory
# ---------------------------------------------------------------------------


def _make_contribution(
    *,
    per_seat: str | None,
    annual: str,
    escalation: str | None = None,
    per_commodity: str | None = None,
    per_geography: str | None = None,
    duration: int | None = None,
    multi_year: bool | None = None,
    is_opted_in: bool = True,
    product_id: uuid.UUID = PRODUCT_ID,
) -> MagicMock:
    c = MagicMock()
    c.per_seat_cost = Decimal(per_seat) if per_seat is not None else None
    c.annual_cost_normalised = Decimal(annual)
    c.escalation_rate = Decimal(escalation) if escalation is not None else None
    c.discount_from_list = None
    c.per_commodity_cost = Decimal(per_commodity) if per_commodity is not None else None
    c.per_geography_cost = Decimal(per_geography) if per_geography is not None else None
    c.contract_duration_months = duration
    c.has_multi_year_discount = multi_year
    c.is_opted_in = is_opted_in
    c.product_id = product_id
    return c


# ═══════════════════════════════════════════════════════════════════════════
# compute_aggregates
# ═══════════════════════════════════════════════════════════════════════════


@patch("app.domains.benchmarks.service.repo")
async def test_compute_aggregates_no_contributions_returns_none(
    mock_repo, mock_session
):
    """Zero active contributions → returns None without touching save_aggregate."""
    from app.domains.benchmarks.service import compute_aggregates

    mock_repo.list_active_contributions_by_product = AsyncMock(return_value=[])

    result = await compute_aggregates(mock_session, PRODUCT_ID, TIME_PERIOD)

    assert result is None
    mock_repo.save_aggregate.assert_not_called()


@patch("app.domains.benchmarks.service.repo")
async def test_compute_aggregates_below_threshold_still_stored(
    mock_repo, mock_session
):
    """3 contributions (< MIN_CONTRIBUTORS=5) → aggregate IS created and stored.

    Privacy filtering (contributor_count >= 5) happens at read time in the
    repository, not at write time. The aggregate must be persisted so that it
    can be returned once the threshold is crossed later.
    """
    from app.domains.benchmarks.service import compute_aggregates

    contributions = [
        _make_contribution(per_seat="100", annual="1000"),
        _make_contribution(per_seat="200", annual="2000"),
        _make_contribution(per_seat="300", annual="3000"),
    ]
    mock_repo.list_active_contributions_by_product = AsyncMock(return_value=contributions)
    mock_repo.get_aggregate_by_period = AsyncMock(return_value=None)

    saved: list = []

    async def capture_save(session, agg):
        saved.append(agg)
        return agg

    mock_repo.save_aggregate = capture_save

    result = await compute_aggregates(mock_session, PRODUCT_ID, TIME_PERIOD)

    assert result is not None
    assert result.contributor_count == 3
    # median of [100, 200, 300]: idx=1.0 → 200
    assert result.median_per_seat_cost == Decimal("200.00")
    assert len(saved) == 1  # was persisted despite being below threshold


@patch("app.domains.benchmarks.service.repo")
async def test_compute_aggregates_five_contributions_correct_percentiles(
    mock_repo, mock_session
):
    """5 contributions → p25, median, p75 match numpy-style linear interpolation.

    per_seat costs [100, 200, 300, 400, 500]:
      p25  → idx = 0.25×4 = 1.0  → sorted[1] = 200
      p50  → idx = 0.5 ×4 = 2.0  → sorted[2] = 300
      p75  → idx = 0.75×4 = 3.0  → sorted[3] = 400
    """
    from app.domains.benchmarks.service import compute_aggregates

    contributions = [
        _make_contribution(per_seat="100", annual="1000"),
        _make_contribution(per_seat="200", annual="2000"),
        _make_contribution(per_seat="300", annual="3000"),
        _make_contribution(per_seat="400", annual="4000"),
        _make_contribution(per_seat="500", annual="5000"),
    ]
    mock_repo.list_active_contributions_by_product = AsyncMock(return_value=contributions)
    mock_repo.get_aggregate_by_period = AsyncMock(return_value=None)

    async def noop_save(session, agg):
        return agg

    mock_repo.save_aggregate = noop_save

    result = await compute_aggregates(mock_session, PRODUCT_ID, TIME_PERIOD)

    assert result.contributor_count == 5
    assert result.p25_per_seat_cost == Decimal("200.00")
    assert result.median_per_seat_cost == Decimal("300.00")
    assert result.p75_per_seat_cost == Decimal("400.00")
    assert result.median_annual_cost == Decimal("3000.00")


@patch("app.domains.benchmarks.service.repo")
async def test_compute_aggregates_multi_year_discount_pct(
    mock_repo, mock_session
):
    """pct_with_multi_year_discount = (True count / total) × 100.

    3 True + 2 False over 5 contributions → 60.0 %; modal duration → 24 months.
    """
    from app.domains.benchmarks.service import compute_aggregates

    contributions = [
        _make_contribution(per_seat="100", annual="1000", multi_year=True, duration=24),
        _make_contribution(per_seat="200", annual="2000", multi_year=True, duration=24),
        _make_contribution(per_seat="300", annual="3000", multi_year=True, duration=24),
        _make_contribution(per_seat="400", annual="4000", multi_year=False, duration=12),
        _make_contribution(per_seat="500", annual="5000", multi_year=False, duration=12),
    ]
    mock_repo.list_active_contributions_by_product = AsyncMock(return_value=contributions)
    mock_repo.get_aggregate_by_period = AsyncMock(return_value=None)

    async def noop_save(session, agg):
        return agg

    mock_repo.save_aggregate = noop_save

    result = await compute_aggregates(mock_session, PRODUCT_ID, TIME_PERIOD)

    terms = result.common_contract_terms
    assert terms is not None
    assert terms["pct_with_multi_year_discount"] == 60.0
    # 24 months appears 3 times vs 12 months 2 times → modal = 24
    assert terms["modal_contract_duration_months"] == 24


@patch("app.domains.benchmarks.service.repo")
async def test_compute_aggregates_updates_existing_aggregate_in_place(
    mock_repo, mock_session
):
    """When an aggregate already exists for the period it is mutated, not replaced."""
    from app.domains.benchmarks.service import compute_aggregates

    existing = MagicMock()
    contributions = [
        _make_contribution(per_seat="150", annual="1500"),
        _make_contribution(per_seat="250", annual="2500"),
        _make_contribution(per_seat="350", annual="3500"),
        _make_contribution(per_seat="450", annual="4500"),
        _make_contribution(per_seat="550", annual="5500"),
    ]
    mock_repo.list_active_contributions_by_product = AsyncMock(return_value=contributions)
    mock_repo.get_aggregate_by_period = AsyncMock(return_value=existing)

    result = await compute_aggregates(mock_session, PRODUCT_ID, TIME_PERIOD)

    # Returns the same existing object (mutated in-place)
    assert result is existing
    assert existing.contributor_count == 5
    # median of [150, 250, 350, 450, 550]: idx=2.0 → 350
    assert existing.median_per_seat_cost == Decimal("350.00")
    # save_aggregate must NOT be called for an in-place update
    mock_repo.save_aggregate.assert_not_called()
    mock_session.flush.assert_called_once()


@patch("app.domains.benchmarks.service.repo")
async def test_compute_aggregates_skips_none_per_seat_in_percentiles(
    mock_repo, mock_session
):
    """Contributions without per_seat_cost are excluded from per-seat percentiles."""
    from app.domains.benchmarks.service import compute_aggregates

    contributions = [
        _make_contribution(per_seat=None, annual="1000"),   # no per-seat data
        _make_contribution(per_seat="100", annual="2000"),
        _make_contribution(per_seat="200", annual="3000"),
    ]
    mock_repo.list_active_contributions_by_product = AsyncMock(return_value=contributions)
    mock_repo.get_aggregate_by_period = AsyncMock(return_value=None)

    async def noop_save(session, agg):
        return agg

    mock_repo.save_aggregate = noop_save

    result = await compute_aggregates(mock_session, PRODUCT_ID, TIME_PERIOD)

    # contributor_count = 3 (includes the no-per-seat one)
    assert result.contributor_count == 3
    # per-seat median uses only [100, 200]: p50 = 150
    assert result.median_per_seat_cost == Decimal("150.00")


# ═══════════════════════════════════════════════════════════════════════════
# update_profile — BUG-10A cascade fix
# ═══════════════════════════════════════════════════════════════════════════


@patch("app.domains.benchmarks.service.TenantBenchmarkProfileRead")
@patch("app.domains.benchmarks.service.compute_aggregates", new_callable=AsyncMock)
@patch("app.domains.benchmarks.service.repo")
async def test_update_profile_opt_out_sets_is_opted_in_false_on_contributions(
    mock_repo, mock_compute, mock_profile_read, mock_session
):
    """BUG-10A: switching is_contributor → False cascades is_opted_in=False
    to every active BenchmarkContribution row for this tenant."""
    from app.domains.benchmarks.service import update_profile

    profile = MagicMock()
    profile.is_contributor = True
    profile.contribution_consent_at = None

    contrib_a = _make_contribution(per_seat="100", annual="1000", product_id=PRODUCT_ID, is_opted_in=True)
    contrib_b = _make_contribution(per_seat="200", annual="2000", product_id=PRODUCT_ID_2, is_opted_in=True)

    mock_repo.get_profile_by_tenant = AsyncMock(return_value=profile)
    mock_repo.list_tenant_contributions = AsyncMock(return_value=[contrib_a, contrib_b])
    mock_repo.update_profile = AsyncMock(return_value=profile)
    mock_profile_read.model_validate.return_value = MagicMock()

    await update_profile(
        mock_session, TENANT_ID, TenantBenchmarkProfileUpdate(is_contributor=False)
    )

    # Both contributions must be opted out
    assert contrib_a.is_opted_in is False
    assert contrib_b.is_opted_in is False


@patch("app.domains.benchmarks.service.TenantBenchmarkProfileRead")
@patch("app.domains.benchmarks.service.compute_aggregates", new_callable=AsyncMock)
@patch("app.domains.benchmarks.service.repo")
async def test_update_profile_opt_out_recomputes_affected_aggregates(
    mock_repo, mock_compute, mock_profile_read, mock_session
):
    """BUG-10A: aggregate recomputed for each product whose contribution was opted out."""
    from app.domains.benchmarks.service import update_profile

    profile = MagicMock()
    profile.is_contributor = True
    profile.contribution_consent_at = None

    contrib_a = _make_contribution(per_seat="100", annual="1000", product_id=PRODUCT_ID, is_opted_in=True)
    contrib_b = _make_contribution(per_seat="200", annual="2000", product_id=PRODUCT_ID_2, is_opted_in=True)

    mock_repo.get_profile_by_tenant = AsyncMock(return_value=profile)
    mock_repo.list_tenant_contributions = AsyncMock(return_value=[contrib_a, contrib_b])
    mock_repo.update_profile = AsyncMock(return_value=profile)
    mock_profile_read.model_validate.return_value = MagicMock()

    await update_profile(
        mock_session, TENANT_ID, TenantBenchmarkProfileUpdate(is_contributor=False)
    )

    # compute_aggregates called once per affected product
    assert mock_compute.call_count == 2
    called_product_ids = {call.args[1] for call in mock_compute.call_args_list}
    assert called_product_ids == {PRODUCT_ID, PRODUCT_ID_2}


@patch("app.domains.benchmarks.service.TenantBenchmarkProfileRead")
@patch("app.domains.benchmarks.service.compute_aggregates", new_callable=AsyncMock)
@patch("app.domains.benchmarks.service.repo")
async def test_update_profile_opt_out_clears_contributed_subscriptions(
    mock_repo, mock_compute, mock_profile_read, mock_session
):
    """BUG-10A: contributed_subscriptions list cleared on opt-out so future
    batch_contribute cannot silently restore withdrawn contributions."""
    from app.domains.benchmarks.service import update_profile

    profile = MagicMock()
    profile.is_contributor = True
    profile.contribution_consent_at = None

    contrib = _make_contribution(per_seat="100", annual="1000", product_id=PRODUCT_ID, is_opted_in=True)
    mock_repo.get_profile_by_tenant = AsyncMock(return_value=profile)
    mock_repo.list_tenant_contributions = AsyncMock(return_value=[contrib])
    mock_profile_read.model_validate.return_value = MagicMock()

    captured: dict = {}

    async def capture_update(session, prof, data):
        captured.update(data)
        return prof

    mock_repo.update_profile = capture_update

    await update_profile(
        mock_session, TENANT_ID, TenantBenchmarkProfileUpdate(is_contributor=False)
    )

    assert captured.get("contributed_subscriptions") == []


@patch("app.domains.benchmarks.service.TenantBenchmarkProfileRead")
@patch("app.domains.benchmarks.service.compute_aggregates", new_callable=AsyncMock)
@patch("app.domains.benchmarks.service.repo")
async def test_update_profile_opt_out_skips_already_opted_out_contributions(
    mock_repo, mock_compute, mock_profile_read, mock_session
):
    """BUG-10A: contributions already opted out (is_opted_in=False) are not
    included in affected_product_ids so aggregate is not needlessly recomputed."""
    from app.domains.benchmarks.service import update_profile

    profile = MagicMock()
    profile.is_contributor = True
    profile.contribution_consent_at = None

    already_out = _make_contribution(
        per_seat="100", annual="1000", product_id=PRODUCT_ID, is_opted_in=False
    )
    mock_repo.get_profile_by_tenant = AsyncMock(return_value=profile)
    mock_repo.list_tenant_contributions = AsyncMock(return_value=[already_out])
    mock_repo.update_profile = AsyncMock(return_value=profile)
    mock_profile_read.model_validate.return_value = MagicMock()

    await update_profile(
        mock_session, TENANT_ID, TenantBenchmarkProfileUpdate(is_contributor=False)
    )

    # No active contributions → no aggregate recompute needed
    mock_compute.assert_not_called()
    # Flush should also not be called (no mutations)
    mock_session.flush.assert_not_called()


@patch("app.domains.benchmarks.service.TenantBenchmarkProfileRead")
@patch("app.domains.benchmarks.service.compute_aggregates", new_callable=AsyncMock)
@patch("app.domains.benchmarks.service.repo")
async def test_update_profile_no_cascade_when_already_not_contributor(
    mock_repo, mock_compute, mock_profile_read, mock_session
):
    """No cascade when profile.is_contributor is already False (idempotent)."""
    from app.domains.benchmarks.service import update_profile

    profile = MagicMock()
    profile.is_contributor = False  # already opted out
    profile.contribution_consent_at = None

    mock_repo.get_profile_by_tenant = AsyncMock(return_value=profile)
    mock_repo.update_profile = AsyncMock(return_value=profile)
    mock_profile_read.model_validate.return_value = MagicMock()

    await update_profile(
        mock_session, TENANT_ID, TenantBenchmarkProfileUpdate(is_contributor=False)
    )

    # Guard: list_tenant_contributions must not be called (avoids unnecessary query)
    mock_repo.list_tenant_contributions.assert_not_called()
    mock_compute.assert_not_called()


@patch("app.domains.benchmarks.service.TenantBenchmarkProfileRead")
@patch("app.domains.benchmarks.service.repo")
async def test_update_profile_opt_in_stamps_consent_on_first_opt_in(
    mock_repo, mock_profile_read, mock_session
):
    """Opting in for the first time stamps contribution_consent_at."""
    from app.domains.benchmarks.service import update_profile

    profile = MagicMock()
    profile.is_contributor = False
    profile.contribution_consent_at = None  # first time

    mock_repo.get_profile_by_tenant = AsyncMock(return_value=profile)
    mock_profile_read.model_validate.return_value = MagicMock()

    captured: dict = {}

    async def capture_update(session, prof, data):
        captured.update(data)
        return prof

    mock_repo.update_profile = capture_update

    await update_profile(
        mock_session, TENANT_ID, TenantBenchmarkProfileUpdate(is_contributor=True)
    )

    assert "contribution_consent_at" in captured
    assert captured["contribution_consent_at"] is not None
    assert captured["is_contributor"] is True


@patch("app.domains.benchmarks.service.TenantBenchmarkProfileRead")
@patch("app.domains.benchmarks.service.repo")
async def test_update_profile_opt_in_does_not_restamp_existing_consent(
    mock_repo, mock_profile_read, mock_session
):
    """Consent timestamp is NOT overwritten on subsequent saves after opt-in."""
    from app.domains.benchmarks.service import update_profile
    from datetime import datetime, timezone

    original_consent = datetime(2025, 1, 1, tzinfo=timezone.utc)
    profile = MagicMock()
    profile.is_contributor = True
    profile.contribution_consent_at = original_consent  # already stamped

    mock_repo.get_profile_by_tenant = AsyncMock(return_value=profile)
    mock_profile_read.model_validate.return_value = MagicMock()

    captured: dict = {}

    async def capture_update(session, prof, data):
        captured.update(data)
        return prof

    mock_repo.update_profile = capture_update

    await update_profile(
        mock_session, TENANT_ID, TenantBenchmarkProfileUpdate(is_contributor=True)
    )

    # contribution_consent_at must NOT appear in the update payload
    assert "contribution_consent_at" not in captured


# ═══════════════════════════════════════════════════════════════════════════
# batch_contribute — early exit guard
# ═══════════════════════════════════════════════════════════════════════════


@patch("app.domains.benchmarks.service.repo")
async def test_batch_contribute_returns_early_when_not_contributor(
    mock_repo, mock_session
):
    """batch_contribute must return immediately if profile.is_contributor=False."""
    from app.domains.benchmarks.service import batch_contribute

    profile = MagicMock()
    profile.is_contributor = False
    profile.contributed_subscriptions = [uuid.UUID(int=99)]

    mock_repo.get_profile_by_tenant = AsyncMock(return_value=profile)

    result = await batch_contribute(mock_session, TENANT_ID)

    assert result.contributed_count == 0
    assert result.skipped_count == 0
    assert "not opted in" in result.detail.lower()


# ═══════════════════════════════════════════════════════════════════════════
# get_subscription_benchmark_summary — reason codes
# ═══════════════════════════════════════════════════════════════════════════


@patch("app.domains.benchmarks.service.get_tenant_position", new_callable=AsyncMock)
async def test_summary_not_contributor_when_position_is_none(
    mock_get_position, mock_session
):
    """position=None (no active contribution) → has_benchmark=False,
    no_data_reason='not_contributor'."""
    from app.domains.benchmarks.service import get_subscription_benchmark_summary

    mock_get_position.return_value = None

    sub = MagicMock()
    sub.product_id = PRODUCT_ID
    result_mock = MagicMock()
    result_mock.scalar_one_or_none.return_value = sub
    mock_session.execute = AsyncMock(return_value=result_mock)

    result = await get_subscription_benchmark_summary(
        mock_session, TENANT_ID, SUBSCRIPTION_ID
    )

    assert result.has_benchmark is False
    assert result.no_data_reason == "not_contributor"
    assert result.percentile_position is None
    assert result.contributor_count == 0


@patch("app.domains.benchmarks.service.get_tenant_position", new_callable=AsyncMock)
async def test_summary_insufficient_data_when_has_benchmark_false(
    mock_get_position, mock_session
):
    """position returned but has_benchmark=False (< 5 peers) →
    no_data_reason='insufficient_data'."""
    from app.domains.benchmarks.service import get_subscription_benchmark_summary

    position = MagicMock()
    position.has_benchmark = False
    position.percentile_position = None
    position.position_label = None
    position.market_median_per_seat = None
    position.tenant_per_seat_cost = Decimal("1000.00")
    position.contributor_count = 3
    position.time_period = TIME_PERIOD
    mock_get_position.return_value = position

    sub = MagicMock()
    sub.product_id = PRODUCT_ID
    result_mock = MagicMock()
    result_mock.scalar_one_or_none.return_value = sub
    mock_session.execute = AsyncMock(return_value=result_mock)

    result = await get_subscription_benchmark_summary(
        mock_session, TENANT_ID, SUBSCRIPTION_ID
    )

    assert result.has_benchmark is False
    assert result.no_data_reason == "insufficient_data"
    assert result.contributor_count == 3


@patch("app.domains.benchmarks.service.get_tenant_position", new_callable=AsyncMock)
async def test_summary_has_benchmark_true_returns_percentile(
    mock_get_position, mock_session
):
    """Full benchmark available → has_benchmark=True, no_data_reason=None,
    percentile_position surfaced."""
    from app.domains.benchmarks.service import get_subscription_benchmark_summary

    position = MagicMock()
    position.has_benchmark = True
    position.percentile_position = 78
    position.position_label = "above market"
    position.market_median_per_seat = Decimal("11800.00")
    position.tenant_per_seat_cost = Decimal("14200.00")
    position.contributor_count = 12
    position.time_period = TIME_PERIOD
    mock_get_position.return_value = position

    sub = MagicMock()
    sub.product_id = PRODUCT_ID
    result_mock = MagicMock()
    result_mock.scalar_one_or_none.return_value = sub
    mock_session.execute = AsyncMock(return_value=result_mock)

    result = await get_subscription_benchmark_summary(
        mock_session, TENANT_ID, SUBSCRIPTION_ID
    )

    assert result.has_benchmark is True
    assert result.no_data_reason is None
    assert result.percentile_position == 78
    assert result.position_label == "above market"
    assert result.market_median_per_seat == Decimal("11800.00")
    assert result.contributor_count == 12
