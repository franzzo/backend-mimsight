"""Tests for the usage engine service — MoM decline alerts and dormant detection."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID

from app.domains.usage.schemas import UsageDeclineAlertRead
from app.domains.usage.service import get_usage_decline_alerts


# ═══════════════════════════════════════════════════════════════════════════
# get_usage_decline_alerts
# ═══════════════════════════════════════════════════════════════════════════


def _make_usage_record(*, period_end: date, usage_value: Decimal):
    record = MagicMock()
    record.period_end = period_end
    record.usage_value = usage_value
    return record


def _make_subscription_for_alert(sub_id: UUID):
    """Build a mock subscription with nested product/vendor/BU for alert output."""
    sub = MagicMock()
    sub.subscription_id = sub_id
    sub.product.product_name = "TestProduct"
    sub.product.vendor.vendor_name = "TestVendor"
    sub.business_unit.unit_name = "Trading"
    return sub


@patch("app.domains.usage.service.contract_repo")
@patch("app.domains.usage.service.repo")
@patch("app.domains.usage.service.get_configuration", new_callable=AsyncMock)
async def test_decline_alert_triggers_when_above_threshold(
    mock_get_config, mock_repo, mock_contract_repo, mock_session, make_current_user, make_config
):
    """30% decline with 25% threshold should produce an alert."""
    config = make_config(usage_decline_alert_pct=25)
    mock_get_config.return_value = config

    sub_id = UUID(int=100)
    mock_repo.get_subscriptions_with_multiple_usage_records = AsyncMock(
        return_value=[sub_id]
    )

    current = _make_usage_record(
        period_end=date(2025, 2, 1), usage_value=Decimal("70")
    )
    prior = _make_usage_record(
        period_end=date(2025, 1, 1), usage_value=Decimal("100")
    )
    mock_repo.get_two_most_recent_usage_records = AsyncMock(
        return_value=[current, prior]
    )

    mock_contract_repo.get_subscription_by_id = AsyncMock(
        return_value=_make_subscription_for_alert(sub_id)
    )

    results = await get_usage_decline_alerts(
        mock_session, make_current_user()
    )
    assert len(results) == 1
    assert results[0].decline_pct == Decimal("30.00")
    assert results[0].threshold_pct == 25


@patch("app.domains.usage.service.contract_repo")
@patch("app.domains.usage.service.repo")
@patch("app.domains.usage.service.get_configuration", new_callable=AsyncMock)
async def test_decline_alert_boundary_no_alert(
    mock_get_config, mock_repo, mock_contract_repo, mock_session, make_current_user, make_config
):
    """Exactly at threshold boundary: ratio=0.75, threshold=0.75 → no alert (strict <)."""
    config = make_config(usage_decline_alert_pct=25)
    mock_get_config.return_value = config

    sub_id = UUID(int=100)
    mock_repo.get_subscriptions_with_multiple_usage_records = AsyncMock(
        return_value=[sub_id]
    )

    current = _make_usage_record(
        period_end=date(2025, 2, 1), usage_value=Decimal("75")
    )
    prior = _make_usage_record(
        period_end=date(2025, 1, 1), usage_value=Decimal("100")
    )
    mock_repo.get_two_most_recent_usage_records = AsyncMock(
        return_value=[current, prior]
    )

    results = await get_usage_decline_alerts(
        mock_session, make_current_user()
    )
    assert len(results) == 0


@patch("app.domains.usage.service.contract_repo")
@patch("app.domains.usage.service.repo")
@patch("app.domains.usage.service.get_configuration", new_callable=AsyncMock)
async def test_decline_alert_prior_zero_skipped(
    mock_get_config, mock_repo, mock_contract_repo, mock_session, make_current_user, make_config
):
    config = make_config(usage_decline_alert_pct=25)
    mock_get_config.return_value = config

    sub_id = UUID(int=100)
    mock_repo.get_subscriptions_with_multiple_usage_records = AsyncMock(
        return_value=[sub_id]
    )

    current = _make_usage_record(
        period_end=date(2025, 2, 1), usage_value=Decimal("50")
    )
    prior = _make_usage_record(
        period_end=date(2025, 1, 1), usage_value=Decimal("0")
    )
    mock_repo.get_two_most_recent_usage_records = AsyncMock(
        return_value=[current, prior]
    )

    results = await get_usage_decline_alerts(
        mock_session, make_current_user()
    )
    assert len(results) == 0


@patch("app.domains.usage.service.contract_repo")
@patch("app.domains.usage.service.repo")
@patch("app.domains.usage.service.get_configuration", new_callable=AsyncMock)
async def test_decline_alert_fewer_than_two_records_skipped(
    mock_get_config, mock_repo, mock_contract_repo, mock_session, make_current_user, make_config
):
    config = make_config(usage_decline_alert_pct=25)
    mock_get_config.return_value = config

    sub_id = UUID(int=100)
    mock_repo.get_subscriptions_with_multiple_usage_records = AsyncMock(
        return_value=[sub_id]
    )

    single_record = _make_usage_record(
        period_end=date(2025, 2, 1), usage_value=Decimal("100")
    )
    mock_repo.get_two_most_recent_usage_records = AsyncMock(
        return_value=[single_record]
    )

    results = await get_usage_decline_alerts(
        mock_session, make_current_user()
    )
    assert len(results) == 0


@patch("app.domains.usage.service.contract_repo")
@patch("app.domains.usage.service.repo")
@patch("app.domains.usage.service.get_configuration", new_callable=AsyncMock)
async def test_decline_alert_no_subscriptions(
    mock_get_config, mock_repo, mock_contract_repo, mock_session, make_current_user, make_config
):
    config = make_config(usage_decline_alert_pct=25)
    mock_get_config.return_value = config

    mock_repo.get_subscriptions_with_multiple_usage_records = AsyncMock(
        return_value=[]
    )

    results = await get_usage_decline_alerts(
        mock_session, make_current_user()
    )
    assert len(results) == 0


@patch("app.domains.usage.service.contract_repo")
@patch("app.domains.usage.service.repo")
@patch("app.domains.usage.service.get_configuration", new_callable=AsyncMock)
async def test_decline_alert_usage_increased_no_alert(
    mock_get_config, mock_repo, mock_contract_repo, mock_session, make_current_user, make_config
):
    """Usage increased — ratio > 1.0 — should not trigger an alert."""
    config = make_config(usage_decline_alert_pct=25)
    mock_get_config.return_value = config

    sub_id = UUID(int=100)
    mock_repo.get_subscriptions_with_multiple_usage_records = AsyncMock(
        return_value=[sub_id]
    )

    current = _make_usage_record(
        period_end=date(2025, 2, 1), usage_value=Decimal("120")
    )
    prior = _make_usage_record(
        period_end=date(2025, 1, 1), usage_value=Decimal("100")
    )
    mock_repo.get_two_most_recent_usage_records = AsyncMock(
        return_value=[current, prior]
    )

    results = await get_usage_decline_alerts(
        mock_session, make_current_user()
    )
    assert len(results) == 0


# ═══════════════════════════════════════════════════════════════════════════
# get_dormant_subscriptions
# ═══════════════════════════════════════════════════════════════════════════


@patch("app.domains.usage.service.repo")
@patch("app.domains.usage.service.get_configuration", new_callable=AsyncMock)
async def test_dormant_no_usage_ever(
    mock_get_config, mock_repo, mock_session, make_current_user, make_config, make_subscription
):
    from app.domains.usage.service import get_dormant_subscriptions

    config = make_config(dormant_threshold_months=6)
    mock_get_config.return_value = config

    sub = make_subscription(
        start_date=date.today() - timedelta(days=365),
    )
    mock_repo.get_dormant_subscriptions = AsyncMock(return_value=[sub])
    mock_repo.get_latest_usage_record = AsyncMock(return_value=None)

    results = await get_dormant_subscriptions(
        mock_session, make_current_user()
    )
    assert len(results) == 1
    assert results[0].last_usage_date is None
    assert results[0].months_dormant >= 6


@patch("app.domains.usage.service.repo")
@patch("app.domains.usage.service.get_configuration", new_callable=AsyncMock)
async def test_dormant_empty_results(
    mock_get_config, mock_repo, mock_session, make_current_user, make_config
):
    config = make_config(dormant_threshold_months=6)
    mock_get_config.return_value = config

    mock_repo.get_dormant_subscriptions = AsyncMock(return_value=[])

    from app.domains.usage.service import get_dormant_subscriptions

    results = await get_dormant_subscriptions(
        mock_session, make_current_user()
    )
    assert len(results) == 0


@patch("app.domains.usage.service.repo")
@patch("app.domains.usage.service.get_configuration", new_callable=AsyncMock)
async def test_dormant_with_old_usage(
    mock_get_config, mock_repo, mock_session, make_current_user, make_config, make_subscription
):
    from app.domains.usage.service import get_dormant_subscriptions

    config = make_config(dormant_threshold_months=3)
    mock_get_config.return_value = config

    sub = make_subscription()
    mock_repo.get_dormant_subscriptions = AsyncMock(return_value=[sub])

    last_usage = MagicMock()
    last_usage.created_at = datetime.now(timezone.utc) - timedelta(days=180)
    mock_repo.get_latest_usage_record = AsyncMock(return_value=last_usage)

    results = await get_dormant_subscriptions(
        mock_session, make_current_user()
    )
    assert len(results) == 1
    assert results[0].months_dormant >= 3
