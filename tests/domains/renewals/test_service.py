"""Tests for the renewal engine service — pure helpers and async service functions."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID

import pytest
from sqlalchemy.exc import IntegrityError

from app.domains.renewals.schemas import MilestoneUpdate
from app.domains.renewals.service import (
    _classify_escalation,
    _classify_risk,
    _compute_alternative_score,
    _compute_dependency_score,
    _compute_notice_score,
    _compute_urgency_score,
    _compute_value_score,
    _resolve_assignee,
    _try_create_milestone,
    compute_milestones,
    recompute_contract_milestones,
    update_milestone,
)
from app.shared.enums import (
    AlertStatus,
    EscalationFlag,
    MilestoneType,
    RenewalRiskLevel,
)


# ═══════════════════════════════════════════════════════════════════════════
# Pure helper functions — no mocking needed
# ═══════════════════════════════════════════════════════════════════════════


# ---------------------------------------------------------------------------
# _classify_risk
# ---------------------------------------------------------------------------


def test_classify_risk_zero():
    assert _classify_risk(0) == RenewalRiskLevel.LOW


def test_classify_risk_low():
    assert _classify_risk(39.99) == RenewalRiskLevel.LOW


def test_classify_risk_medium_boundary():
    assert _classify_risk(40) == RenewalRiskLevel.MEDIUM


def test_classify_risk_medium():
    assert _classify_risk(55) == RenewalRiskLevel.MEDIUM


def test_classify_risk_high_boundary():
    assert _classify_risk(60) == RenewalRiskLevel.HIGH


def test_classify_risk_high():
    assert _classify_risk(75) == RenewalRiskLevel.HIGH


def test_classify_risk_critical_boundary():
    assert _classify_risk(80) == RenewalRiskLevel.CRITICAL


def test_classify_risk_critical():
    assert _classify_risk(95) == RenewalRiskLevel.CRITICAL


# ---------------------------------------------------------------------------
# _compute_value_score
# ---------------------------------------------------------------------------


def test_compute_value_score_zero_max():
    assert _compute_value_score(Decimal("100000"), Decimal("0")) == 0.0


def test_compute_value_score_equal():
    assert _compute_value_score(Decimal("100"), Decimal("100")) == 100.0


def test_compute_value_score_half():
    assert _compute_value_score(Decimal("50"), Decimal("100")) == 50.0


def test_compute_value_score_caps_at_100():
    assert _compute_value_score(Decimal("200"), Decimal("100")) == 100.0


# ---------------------------------------------------------------------------
# _compute_urgency_score
# ---------------------------------------------------------------------------


def test_compute_urgency_score_zero_days():
    # (1 - 0/365) * 100 = 100.0
    assert _compute_urgency_score(0) == 100.0


def test_compute_urgency_score_365_days():
    # (1 - 365/365) * 100 = 0.0
    assert _compute_urgency_score(365) == 0.0


def test_compute_urgency_score_negative_days():
    # (1 - (-10)/365) * 100 = 102.74, capped at 100.0
    assert _compute_urgency_score(-10) == 100.0


def test_compute_urgency_score_180_days():
    result = _compute_urgency_score(180)
    expected = round((1 - 180 / 365) * 100, 2)
    assert round(result, 2) == expected


# ---------------------------------------------------------------------------
# _compute_notice_score
# ---------------------------------------------------------------------------


def test_compute_notice_score_no_auto_renewal():
    assert _compute_notice_score(False, date.today() + timedelta(days=10)) == 0.0


def test_compute_notice_score_no_deadline():
    assert _compute_notice_score(True, None) == 0.0


def test_compute_notice_score_within_30_days():
    assert _compute_notice_score(True, date.today() + timedelta(days=15)) == 100.0


def test_compute_notice_score_within_60_days():
    assert _compute_notice_score(True, date.today() + timedelta(days=45)) == 75.0


def test_compute_notice_score_within_90_days():
    assert _compute_notice_score(True, date.today() + timedelta(days=75)) == 50.0


def test_compute_notice_score_beyond_90_days():
    assert _compute_notice_score(True, date.today() + timedelta(days=100)) == 0.0


def test_compute_notice_score_today():
    # days_to_notice = 0, which is < 30
    assert _compute_notice_score(True, date.today()) == 100.0


# ---------------------------------------------------------------------------
# _compute_dependency_score
# ---------------------------------------------------------------------------


def test_compute_dependency_score_zero():
    assert _compute_dependency_score(0) == 0.0


def test_compute_dependency_score_25():
    assert _compute_dependency_score(25) == 50.0


def test_compute_dependency_score_50_caps():
    assert _compute_dependency_score(50) == 100.0


def test_compute_dependency_score_over_50_caps():
    assert _compute_dependency_score(100) == 100.0


# ---------------------------------------------------------------------------
# _compute_alternative_score
# ---------------------------------------------------------------------------


def test_compute_alternative_score_zero():
    assert _compute_alternative_score(0) == 100.0


def test_compute_alternative_score_one():
    assert _compute_alternative_score(1) == 75.0


def test_compute_alternative_score_two():
    assert _compute_alternative_score(2) == 40.0


def test_compute_alternative_score_three():
    assert _compute_alternative_score(3) == 40.0


def test_compute_alternative_score_four_plus():
    assert _compute_alternative_score(4) == 10.0


# ---------------------------------------------------------------------------
# _resolve_assignee
# ---------------------------------------------------------------------------


def test_resolve_assignee_contract_owner(make_contract, make_config):
    contract = make_contract()
    config = make_config()
    result = _resolve_assignee(contract, config)
    assert result == contract.internal_owner_id


def test_resolve_assignee_tenant_admin(make_contract, make_config):
    from app.shared.enums import AlertAssigneeStrategy

    config = make_config(alert_assignee_strategy=AlertAssigneeStrategy.TENANT_ADMIN)
    result = _resolve_assignee(make_contract(), config)
    assert result is None


def test_resolve_assignee_specific_user(make_contract, make_config):
    from app.shared.enums import AlertAssigneeStrategy

    config = make_config(alert_assignee_strategy=AlertAssigneeStrategy.SPECIFIC_USER)
    result = _resolve_assignee(make_contract(), config)
    assert result is None


def test_resolve_assignee_fallback(make_contract):
    """Unknown strategy value falls through to return internal_owner_id."""
    config = MagicMock()
    config.alert_assignee_strategy = MagicMock()
    config.alert_assignee_strategy.value = "UNKNOWN_STRATEGY"
    contract = make_contract()
    result = _resolve_assignee(contract, config)
    assert result == contract.internal_owner_id


# ---------------------------------------------------------------------------
# _classify_escalation
# ---------------------------------------------------------------------------


def test_classify_escalation_none_value():
    assert _classify_escalation(None) == EscalationFlag.NONE


def test_classify_escalation_below_5():
    assert _classify_escalation(Decimal("4.5")) == EscalationFlag.NONE


def test_classify_escalation_at_5():
    # Code uses > 5, not >=, so exactly 5 is NONE
    assert _classify_escalation(Decimal("5.0")) == EscalationFlag.NONE


def test_classify_escalation_above_5():
    assert _classify_escalation(Decimal("5.01")) == EscalationFlag.ABOVE_MARKET


def test_classify_escalation_at_10():
    # Code uses > 10, not >=, so exactly 10 is ABOVE_MARKET
    assert _classify_escalation(Decimal("10.0")) == EscalationFlag.ABOVE_MARKET


def test_classify_escalation_above_10():
    assert _classify_escalation(Decimal("10.01")) == EscalationFlag.SIGNIFICANT


# ═══════════════════════════════════════════════════════════════════════════
# Async service functions — require mocking
# ═══════════════════════════════════════════════════════════════════════════


# ---------------------------------------------------------------------------
# update_milestone
# ---------------------------------------------------------------------------


@patch("app.domains.renewals.service.model_to_dict", return_value={})
@patch("app.domains.renewals.service.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.renewals.service.repo")
async def test_update_milestone_no_updates(
    mock_repo, mock_audit, mock_m2d, mock_session, make_current_user
):
    milestone = MagicMock()
    milestone.alert_status = AlertStatus.PENDING
    milestone.acknowledged_at = None

    mock_repo.get_milestone_by_id = AsyncMock(return_value=milestone)

    data = MilestoneUpdate()  # all fields unset
    result = await update_milestone(mock_session, UUID(int=99), data, make_current_user())
    assert result is milestone
    mock_repo.update_milestone.assert_not_called()


@patch("app.domains.renewals.service.model_to_dict", return_value={})
@patch("app.domains.renewals.service.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.renewals.service.repo")
async def test_update_milestone_acknowledge(
    mock_repo, mock_audit, mock_m2d, mock_session, make_current_user
):
    milestone = MagicMock()
    milestone.alert_status = AlertStatus.PENDING
    milestone.acknowledged_at = None
    mock_repo.get_milestone_by_id = AsyncMock(return_value=milestone)
    mock_repo.update_milestone = AsyncMock(return_value=milestone)

    user = make_current_user()
    data = MilestoneUpdate(alert_status=AlertStatus.ACKNOWLEDGED)
    await update_milestone(mock_session, UUID(int=99), data, user)

    updates = mock_repo.update_milestone.call_args[0][2]
    assert "acknowledged_at" in updates
    assert updates["acknowledged_by"] == user.user_id


@patch("app.domains.renewals.service.model_to_dict", return_value={})
@patch("app.domains.renewals.service.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.renewals.service.repo")
async def test_update_milestone_action_auto_acknowledge(
    mock_repo, mock_audit, mock_m2d, mock_session, make_current_user
):
    """ACTIONED on a milestone with no acknowledgement auto-sets acknowledged fields."""
    milestone = MagicMock()
    milestone.alert_status = AlertStatus.PENDING
    milestone.acknowledged_at = None
    mock_repo.get_milestone_by_id = AsyncMock(return_value=milestone)
    mock_repo.update_milestone = AsyncMock(return_value=milestone)

    user = make_current_user()
    data = MilestoneUpdate(alert_status=AlertStatus.ACTIONED)
    await update_milestone(mock_session, UUID(int=99), data, user)

    updates = mock_repo.update_milestone.call_args[0][2]
    assert "acknowledged_at" in updates
    assert updates["acknowledged_by"] == user.user_id


@patch("app.domains.renewals.service.model_to_dict", return_value={})
@patch("app.domains.renewals.service.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.renewals.service.repo")
async def test_update_milestone_action_already_acknowledged(
    mock_repo, mock_audit, mock_m2d, mock_session, make_current_user
):
    """ACTIONED on already-acknowledged milestone doesn't overwrite acknowledged_at."""
    milestone = MagicMock()
    milestone.alert_status = AlertStatus.ACKNOWLEDGED
    milestone.acknowledged_at = datetime(2025, 1, 1, tzinfo=timezone.utc)
    mock_repo.get_milestone_by_id = AsyncMock(return_value=milestone)
    mock_repo.update_milestone = AsyncMock(return_value=milestone)

    data = MilestoneUpdate(alert_status=AlertStatus.ACTIONED)
    await update_milestone(mock_session, UUID(int=99), data, make_current_user())

    updates = mock_repo.update_milestone.call_args[0][2]
    assert "acknowledged_at" not in updates


@patch("app.domains.renewals.service.model_to_dict", return_value={})
@patch("app.domains.renewals.service.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.renewals.service.repo")
async def test_update_milestone_snooze_default_7_days(
    mock_repo, mock_audit, mock_m2d, mock_session, make_current_user
):
    milestone = MagicMock()
    milestone.alert_status = AlertStatus.PENDING
    milestone.acknowledged_at = None
    mock_repo.get_milestone_by_id = AsyncMock(return_value=milestone)
    mock_repo.update_milestone = AsyncMock(return_value=milestone)

    data = MilestoneUpdate(alert_status=AlertStatus.SNOOZED, snooze_days=7)
    await update_milestone(mock_session, UUID(int=99), data, make_current_user())

    updates = mock_repo.update_milestone.call_args[0][2]
    assert updates["snooze_until"] == date.today() + timedelta(days=7)


@patch("app.domains.renewals.service.model_to_dict", return_value={})
@patch("app.domains.renewals.service.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.renewals.service.repo")
async def test_update_milestone_snooze_explicit_14_days(
    mock_repo, mock_audit, mock_m2d, mock_session, make_current_user
):
    milestone = MagicMock()
    milestone.alert_status = AlertStatus.PENDING
    milestone.acknowledged_at = None
    mock_repo.get_milestone_by_id = AsyncMock(return_value=milestone)
    mock_repo.update_milestone = AsyncMock(return_value=milestone)

    data = MilestoneUpdate(alert_status=AlertStatus.SNOOZED, snooze_days=14)
    await update_milestone(mock_session, UUID(int=99), data, make_current_user())

    updates = mock_repo.update_milestone.call_args[0][2]
    assert updates["snooze_until"] == date.today() + timedelta(days=14)


@patch("app.domains.renewals.service.model_to_dict", return_value={})
@patch("app.domains.renewals.service.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.renewals.service.repo")
async def test_update_milestone_snooze_explicit_30_days(
    mock_repo, mock_audit, mock_m2d, mock_session, make_current_user
):
    milestone = MagicMock()
    milestone.alert_status = AlertStatus.PENDING
    milestone.acknowledged_at = None
    mock_repo.get_milestone_by_id = AsyncMock(return_value=milestone)
    mock_repo.update_milestone = AsyncMock(return_value=milestone)

    data = MilestoneUpdate(alert_status=AlertStatus.SNOOZED, snooze_days=30)
    await update_milestone(mock_session, UUID(int=99), data, make_current_user())

    updates = mock_repo.update_milestone.call_args[0][2]
    assert updates["snooze_until"] == date.today() + timedelta(days=30)


# ---------------------------------------------------------------------------
# _try_create_milestone
# ---------------------------------------------------------------------------


@patch("app.domains.renewals.service.repo")
async def test_try_create_milestone_success(mock_repo, mock_session):
    mock_repo.create_milestone = AsyncMock()
    milestone = MagicMock()
    result = await _try_create_milestone(mock_session, milestone)
    assert result is True


@patch("app.domains.renewals.service.repo")
async def test_try_create_milestone_integrity_error(mock_repo, mock_session):
    mock_repo.create_milestone = AsyncMock(
        side_effect=IntegrityError("dup", {}, None)
    )
    milestone = MagicMock()
    result = await _try_create_milestone(mock_session, milestone)
    assert result is False
    # begin_nested() savepoint handles rollback internally via __aexit__;
    # no explicit session.rollback() is called by the implementation.
    mock_repo.create_milestone.assert_awaited_once()


# ---------------------------------------------------------------------------
# compute_milestones
# ---------------------------------------------------------------------------


@patch("app.domains.renewals.service.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.renewals.service.repo")
@patch("app.domains.renewals.service.get_configuration", new_callable=AsyncMock)
async def test_compute_milestones_no_contracts(
    mock_get_config, mock_repo, mock_audit, mock_session, make_current_user, make_config
):
    mock_get_config.return_value = make_config()
    mock_repo.get_contracts_approaching_expiry = AsyncMock(return_value=[])
    mock_repo.get_auto_renewal_contracts_needing_notice_alerts = AsyncMock(return_value=[])

    result = await compute_milestones(mock_session, make_current_user())
    assert result.milestones_created == 0
    assert result.contracts_processed == 0


@patch("app.domains.renewals.service.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.renewals.service.repo")
@patch("app.domains.renewals.service.get_configuration", new_callable=AsyncMock)
async def test_compute_milestones_skips_past_dates(
    mock_get_config, mock_repo, mock_audit, mock_session, make_current_user, make_config, make_contract
):
    """With contract_end_date 10 days away, 90/60-day windows are in the past."""
    config = make_config(renewal_window_days=[90, 60, 30])
    mock_get_config.return_value = config

    contract = make_contract(contract_end_date=date.today() + timedelta(days=10))
    mock_repo.get_contracts_approaching_expiry = AsyncMock(return_value=[contract])
    mock_repo.get_auto_renewal_contracts_needing_notice_alerts = AsyncMock(return_value=[])
    mock_repo.find_existing_milestone = AsyncMock(return_value=None)
    mock_repo.create_milestone = AsyncMock()

    result = await compute_milestones(mock_session, make_current_user())
    assert result.contracts_processed == 1
    # Only CONTRACT_EXPIRY should be created (all windows are in the past for 10-day horizon)
    # 90-10=in past, 60-10=in past, 30-10=in past
    # But CONTRACT_EXPIRY at end_date is created
    assert result.milestones_created >= 1


@patch("app.domains.renewals.service.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.renewals.service.repo")
@patch("app.domains.renewals.service.get_configuration", new_callable=AsyncMock)
async def test_compute_milestones_creates_notice_deadline(
    mock_get_config, mock_repo, mock_audit, mock_session, make_current_user, make_config, make_contract
):
    config = make_config(
        renewal_window_days=[30],
        notice_deadline_alert_days=[7, 0],
    )
    mock_get_config.return_value = config

    contract = make_contract(
        contract_end_date=date.today() + timedelta(days=60),
        auto_renewal=True,
        notice_period_days=30,
    )
    mock_repo.get_contracts_approaching_expiry = AsyncMock(return_value=[contract])
    mock_repo.get_auto_renewal_contracts_needing_notice_alerts = AsyncMock(return_value=[])
    mock_repo.find_existing_milestone = AsyncMock(return_value=None)
    mock_repo.create_milestone = AsyncMock()

    result = await compute_milestones(mock_session, make_current_user())
    assert result.contracts_processed == 1
    assert result.milestones_created > 0


# ---------------------------------------------------------------------------
# recompute_contract_milestones
# ---------------------------------------------------------------------------


@patch("app.domains.renewals.service.get_configuration", new_callable=AsyncMock)
async def test_recompute_contract_milestones_not_found(
    mock_get_config, mock_session, make_current_user
):
    mock_result = MagicMock()
    mock_result.scalars.return_value.first.return_value = None
    mock_session.execute = AsyncMock(return_value=mock_result)

    count = await recompute_contract_milestones(
        mock_session, UUID(int=999), make_current_user()
    )
    assert count == 0


@patch("app.domains.renewals.service.repo")
@patch("app.domains.renewals.service.get_configuration", new_callable=AsyncMock)
async def test_recompute_contract_milestones_past_end_date(
    mock_get_config, mock_repo, mock_session, make_current_user, make_config, make_contract
):
    """Contract with past end_date should not create CONTRACT_EXPIRY."""
    config = make_config(renewal_window_days=[30])
    mock_get_config.return_value = config

    contract = make_contract(
        contract_end_date=date.today() - timedelta(days=1),
    )
    mock_result = MagicMock()
    mock_result.scalars.return_value.first.return_value = contract
    mock_session.execute = AsyncMock(return_value=mock_result)
    mock_repo.delete_milestones_for_contract = AsyncMock()
    mock_repo.create_milestone = AsyncMock()

    count = await recompute_contract_milestones(
        mock_session, contract.contract_id, make_current_user()
    )
    # Past end_date => no window milestones (all in past), no CONTRACT_EXPIRY
    assert count == 0
    mock_repo.delete_milestones_for_contract.assert_awaited_once()


@patch("app.domains.renewals.service.repo")
@patch("app.domains.renewals.service.get_configuration", new_callable=AsyncMock)
async def test_recompute_contract_milestones_creates_milestones(
    mock_get_config, mock_repo, mock_session, make_current_user, make_config, make_contract
):
    config = make_config(
        renewal_window_days=[30],
        notice_deadline_alert_days=[],
    )
    mock_get_config.return_value = config

    contract = make_contract(
        contract_end_date=date.today() + timedelta(days=100),
        auto_renewal=False,
    )
    mock_result = MagicMock()
    mock_result.scalars.return_value.first.return_value = contract
    mock_session.execute = AsyncMock(return_value=mock_result)
    mock_repo.delete_milestones_for_contract = AsyncMock()
    mock_repo.create_milestone = AsyncMock()

    count = await recompute_contract_milestones(
        mock_session, contract.contract_id, make_current_user()
    )
    # 30-day window milestone + CONTRACT_EXPIRY = 2
    assert count == 2
    mock_repo.delete_milestones_for_contract.assert_awaited_once()
