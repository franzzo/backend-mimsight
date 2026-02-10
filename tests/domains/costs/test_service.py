"""Tests for the cost engine service — FX normalisation, benchmarks, optimisation."""

from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

from app.domains.costs.service import (
    SYSTEM_FX_RATES_TO_USD,
    normalise_cost,
)
from app.shared.enums import FxRateSource


# ═══════════════════════════════════════════════════════════════════════════
# SYSTEM_FX_RATES_TO_USD verification
# ═══════════════════════════════════════════════════════════════════════════


def test_system_fx_rates_contains_usd():
    assert SYSTEM_FX_RATES_TO_USD["USD"] == Decimal("1.000000")


def test_system_fx_rates_known_currencies():
    expected_currencies = {"USD", "EUR", "GBP", "JPY", "CHF", "CAD", "AUD", "SGD"}
    assert set(SYSTEM_FX_RATES_TO_USD.keys()) == expected_currencies
    for val in SYSTEM_FX_RATES_TO_USD.values():
        assert isinstance(val, Decimal)


# ═══════════════════════════════════════════════════════════════════════════
# normalise_cost
# ═══════════════════════════════════════════════════════════════════════════


async def test_normalise_cost_same_currency(mock_session, make_config):
    config = make_config()
    amount = Decimal("1000.00")
    normalised, rate, source = await normalise_cost(
        mock_session, amount, "EUR", "EUR", config
    )
    assert normalised == amount
    assert rate == Decimal("1.000000")
    assert source == "SYSTEM"


async def test_normalise_cost_system_eur_to_usd(mock_session, make_config):
    config = make_config()
    amount = Decimal("920.00")
    normalised, rate, source = await normalise_cost(
        mock_session, amount, "EUR", "USD", config
    )
    # EUR rate=0.92 → 920 / 0.92 = 1000 USD, then * 1.0 = 1000.00
    assert normalised == Decimal("1000.00")
    assert source == "SYSTEM"


async def test_normalise_cost_system_unsupported_currency(mock_session, make_config):
    config = make_config()
    normalised, rate, source = await normalise_cost(
        mock_session, Decimal("1000"), "ZAR", "USD", config
    )
    assert normalised is None
    assert rate is None
    assert source == "SYSTEM"


@patch("app.domains.costs.service.repo")
async def test_normalise_cost_custom_direct_rate(
    mock_repo, mock_session, make_config
):
    config = make_config(fx_rate_source=FxRateSource.CUSTOM)

    direct_rate = MagicMock()
    direct_rate.rate = Decimal("0.860000")
    mock_repo.get_fx_rate = AsyncMock(return_value=direct_rate)

    amount = Decimal("100.00")
    normalised, rate, source = await normalise_cost(
        mock_session, amount, "EUR", "GBP", config
    )
    assert normalised == Decimal("86.00")  # 100 * 0.86
    assert rate == Decimal("0.860000")
    assert source == "CUSTOM"


@patch("app.domains.costs.service.repo")
async def test_normalise_cost_custom_pivot_through_usd(
    mock_repo, mock_session, make_config
):
    config = make_config(fx_rate_source=FxRateSource.CUSTOM)

    eur_to_usd_rate = MagicMock()
    eur_to_usd_rate.rate = Decimal("1.090000")
    usd_to_gbp_rate = MagicMock()
    usd_to_gbp_rate.rate = Decimal("0.790000")

    # First call (direct EUR→GBP) returns None, then EUR→USD, then USD→GBP
    mock_repo.get_fx_rate = AsyncMock(
        side_effect=[None, eur_to_usd_rate, usd_to_gbp_rate]
    )

    amount = Decimal("100.00")
    normalised, rate, source = await normalise_cost(
        mock_session, amount, "EUR", "GBP", config
    )
    # composite = 1.09 * 0.79 = 0.8611, normalised = 100 * 0.8611 = 86.11
    expected_composite = (Decimal("1.090000") * Decimal("0.790000")).quantize(
        Decimal("0.000001")
    )
    expected_normalised = (amount * expected_composite).quantize(Decimal("0.01"))
    assert normalised == expected_normalised
    assert rate == expected_composite
    assert source == "CUSTOM"


@patch("app.domains.costs.service.repo")
async def test_normalise_cost_custom_incomplete_rates(
    mock_repo, mock_session, make_config
):
    config = make_config(fx_rate_source=FxRateSource.CUSTOM)
    mock_repo.get_fx_rate = AsyncMock(return_value=None)

    normalised, rate, source = await normalise_cost(
        mock_session, Decimal("1000"), "EUR", "GBP", config
    )
    assert normalised is None
    assert rate is None
    assert source == "CUSTOM"


# ═══════════════════════════════════════════════════════════════════════════
# Benchmark categorisation (inline in get_optimisation_opportunity)
# ═══════════════════════════════════════════════════════════════════════════


def _categorise_benchmark(pct: Decimal) -> str:
    """Replicate the benchmark logic from get_optimisation_opportunity."""
    if pct < 5:
        return "Well-managed"
    elif pct < 10:
        return "Typical for well-managed"
    elif pct < 20:
        return "Needs rationalisation"
    else:
        return "Significant opportunity"


def test_benchmark_well_managed():
    assert _categorise_benchmark(Decimal("4.99")) == "Well-managed"


def test_benchmark_typical():
    assert _categorise_benchmark(Decimal("5.00")) == "Typical for well-managed"


def test_benchmark_needs_rationalisation():
    assert _categorise_benchmark(Decimal("10.00")) == "Needs rationalisation"


def test_benchmark_significant_opportunity():
    assert _categorise_benchmark(Decimal("20.00")) == "Significant opportunity"


# ═══════════════════════════════════════════════════════════════════════════
# get_optimisation_opportunity — seat reduction with volume discount
# ═══════════════════════════════════════════════════════════════════════════


@patch("app.domains.costs.service.repo")
async def test_get_optimisation_opportunity_seat_savings(
    mock_repo, mock_session, make_current_user, make_config, make_subscription
):
    from app.domains.costs.service import get_optimisation_opportunity

    config = make_config()

    sub = make_subscription(
        licensed_seats=50,
        actual_users=30,
        per_seat_cost=Decimal("100.00"),
        annual_cost=Decimal("5000.00"),
    )

    # Mock tenant with reporting_currency
    tenant_mock = MagicMock()
    tenant_mock.reporting_currency = "USD"

    with (
        patch(
            "app.domains.tenants.service.get_tenant",
            new_callable=AsyncMock,
            return_value=tenant_mock,
        ),
        patch(
            "app.domains.tenants.service.get_configuration",
            new_callable=AsyncMock,
            return_value=config,
        ),
        patch(
            "app.domains.usage.repository.get_dormant_subscriptions",
            new_callable=AsyncMock,
            return_value=[],
        ),
        patch(
            "app.domains.overlaps.repository.get_non_excluded_overlaps_with_savings",
            new_callable=AsyncMock,
            return_value=[],
        ),
    ):
        mock_repo.get_subscriptions_with_seat_data = AsyncMock(return_value=[sub])
        mock_repo.get_all_active_subscriptions = AsyncMock(return_value=[sub])

        result = await get_optimisation_opportunity(
            mock_session, make_current_user()
        )

    # seat_reduction = (50 - 30) * 100 * 0.85 = 1700.00
    assert result.seat_reduction_savings == Decimal("1700.00")
    assert result.consolidation_savings == Decimal("0")
    assert result.dormant_subscription_costs == Decimal("0")
    assert result.reporting_currency == "USD"
    assert result.unconverted_count == 0
