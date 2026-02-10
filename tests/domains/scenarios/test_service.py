"""Tests for the scenario modelling service — CRUD, workflow, savings, permissions."""

import uuid
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from app.domains.scenarios.service import (
    VALID_TRANSITIONS,
    _check_scenario_bu_access,
    _recompute_scenario_totals,
    clone_scenario,
    compute_seat_reduction_savings,
    create_action,
    create_scenario,
    delete_action,
    delete_scenario,
    get_scenario_detail,
    list_scenarios,
    transition_status,
    update_action,
    update_scenario,
)
from app.shared.enums import (
    ScenarioActionType,
    ScenarioStatus,
    ScenarioType,
    SavingsConfidence,
)

# Deterministic UUIDs (matching conftest.py)
TENANT_ID = uuid.UUID(int=1)
USER_ID = uuid.UUID(int=2)
SCENARIO_ID = uuid.UUID(int=60)
ACTION_ID = uuid.UUID(int=70)
SUBSCRIPTION_ID = uuid.UUID(int=30)


# ═══════════════════════════════════════════════════════════════════════════
# Pure helper tests (no mocking needed)
# ═══════════════════════════════════════════════════════════════════════════


class TestComputeSeatReductionSavings:
    """R-CST-03: Seat reduction with volume discount awareness."""

    def test_basic_reduction(self):
        savings, warning = compute_seat_reduction_savings(
            current_seats=50,
            proposed_seats=30,
            per_seat_cost=Decimal("100.00"),
        )
        # (50-30) * 100 * 0.85 = 1700.00
        assert savings == Decimal("1700.00")
        # 20/50 = 40% > 20% threshold
        assert warning is True

    def test_small_reduction_no_warning(self):
        savings, warning = compute_seat_reduction_savings(
            current_seats=100,
            proposed_seats=90,
            per_seat_cost=Decimal("50.00"),
        )
        # (100-90) * 50 * 0.85 = 425.00
        assert savings == Decimal("425.00")
        # 10/100 = 10% < 20% threshold
        assert warning is False

    def test_no_reduction(self):
        savings, warning = compute_seat_reduction_savings(
            current_seats=30,
            proposed_seats=50,
            per_seat_cost=Decimal("100.00"),
        )
        assert savings == Decimal("0")
        assert warning is False

    def test_custom_volume_discount_factor(self):
        savings, warning = compute_seat_reduction_savings(
            current_seats=50,
            proposed_seats=30,
            per_seat_cost=Decimal("100.00"),
            volume_discount_factor=Decimal("0.90"),
        )
        # (50-30) * 100 * 0.90 = 1800.00
        assert savings == Decimal("1800.00")

    def test_zero_per_seat_cost(self):
        savings, warning = compute_seat_reduction_savings(
            current_seats=50,
            proposed_seats=30,
            per_seat_cost=Decimal("0"),
        )
        assert savings == Decimal("0.00")


class TestValidTransitions:
    """Verify the status workflow map is correct."""

    def test_draft_can_go_to_under_review(self):
        assert ScenarioStatus.UNDER_REVIEW in VALID_TRANSITIONS[ScenarioStatus.DRAFT]

    def test_under_review_can_go_to_approved_or_draft(self):
        allowed = VALID_TRANSITIONS[ScenarioStatus.UNDER_REVIEW]
        assert ScenarioStatus.APPROVED in allowed
        assert ScenarioStatus.DRAFT in allowed

    def test_approved_can_go_to_implemented(self):
        assert ScenarioStatus.IMPLEMENTED in VALID_TRANSITIONS[ScenarioStatus.APPROVED]

    def test_implemented_can_go_to_archived(self):
        assert ScenarioStatus.ARCHIVED in VALID_TRANSITIONS[ScenarioStatus.IMPLEMENTED]

    def test_archived_has_no_transitions(self):
        assert ScenarioStatus.ARCHIVED not in VALID_TRANSITIONS

    def test_draft_cannot_go_to_approved(self):
        assert ScenarioStatus.APPROVED not in VALID_TRANSITIONS[ScenarioStatus.DRAFT]


# ═══════════════════════════════════════════════════════════════════════════
# Scenario CRUD tests
# ═══════════════════════════════════════════════════════════════════════════


@patch("app.domains.scenarios.service.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.scenarios.service.repo")
async def test_create_scenario_sets_defaults(
    mock_repo, mock_audit, mock_session, make_current_user, make_scenario
):
    scenario = make_scenario()
    mock_repo.create_scenario = AsyncMock(return_value=scenario)

    from app.domains.scenarios.schemas import ScenarioCreate

    data = ScenarioCreate(
        scenario_name="Test", scenario_type=ScenarioType.MIXED
    )
    user = make_current_user()

    result = await create_scenario(mock_session, data, user)

    # Verify create_scenario was called with correct ORM object
    call_args = mock_repo.create_scenario.call_args
    created_obj = call_args[0][1]  # positional arg: the ORM object
    assert created_obj.scenario_status == ScenarioStatus.DRAFT
    assert created_obj.current_annual_cost == Decimal("0")
    assert created_obj.projected_annual_cost == Decimal("0")
    assert created_obj.estimated_annual_savings == Decimal("0")
    assert created_obj.created_by == user.user_id
    assert created_obj.tenant_id == user.tenant_id

    mock_audit.assert_called_once()


@patch("app.domains.scenarios.service.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.scenarios.service.repo")
async def test_create_scenario_permission_denied_for_viewer(
    mock_repo, mock_audit, mock_session, make_current_user
):
    from app.domains.scenarios.schemas import ScenarioCreate

    data = ScenarioCreate(
        scenario_name="Test", scenario_type=ScenarioType.MIXED
    )
    user = make_current_user(role_name="BUSINESS_UNIT_VIEWER")

    with pytest.raises(HTTPException) as exc_info:
        await create_scenario(mock_session, data, user)

    assert exc_info.value.status_code == 403
    mock_repo.create_scenario.assert_not_called()


@patch("app.domains.scenarios.service.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.scenarios.service.repo")
async def test_update_scenario_validates_edit_permission(
    mock_repo, mock_audit, mock_session, make_current_user, make_scenario
):
    scenario = make_scenario(created_by=uuid.UUID(int=999))
    mock_repo.get_scenario_by_id = AsyncMock(return_value=scenario)

    from app.domains.scenarios.schemas import ScenarioUpdate

    data = ScenarioUpdate(scenario_name="Updated Name")
    user = make_current_user(role_name="FINANCE_REVIEWER")

    with pytest.raises(HTTPException) as exc_info:
        await update_scenario(mock_session, SCENARIO_ID, data, user)

    assert exc_info.value.status_code == 403


@patch("app.domains.scenarios.service.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.scenarios.service.repo")
async def test_update_scenario_allows_creator(
    mock_repo, mock_audit, mock_session, make_current_user, make_scenario
):
    """Creator can edit even if role is only PROCUREMENT_ANALYST."""
    scenario = make_scenario(created_by=USER_ID)
    mock_repo.get_scenario_by_id = AsyncMock(return_value=scenario)
    mock_repo.update_scenario = AsyncMock(return_value=scenario)

    from app.domains.scenarios.schemas import ScenarioUpdate

    data = ScenarioUpdate(scenario_name="Updated Name")
    user = make_current_user(role_name="PROCUREMENT_ANALYST")

    result = await update_scenario(mock_session, SCENARIO_ID, data, user)

    mock_repo.update_scenario.assert_called_once()


@patch("app.domains.scenarios.service.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.scenarios.service.repo")
async def test_delete_scenario_archives(
    mock_repo, mock_audit, mock_session, make_current_user, make_scenario
):
    scenario = make_scenario()
    mock_repo.get_scenario_by_id = AsyncMock(return_value=scenario)
    mock_repo.update_scenario = AsyncMock(return_value=scenario)

    user = make_current_user()
    await delete_scenario(mock_session, SCENARIO_ID, user)

    # Verify it set status to ARCHIVED
    update_call = mock_repo.update_scenario.call_args
    updates = update_call[0][2]  # third positional arg: dict
    assert updates["scenario_status"] == ScenarioStatus.ARCHIVED
    mock_audit.assert_called_once()


# ═══════════════════════════════════════════════════════════════════════════
# Status workflow tests
# ═══════════════════════════════════════════════════════════════════════════


@patch("app.domains.scenarios.service.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.scenarios.service.repo")
async def test_transition_draft_to_under_review(
    mock_repo, mock_audit, mock_session, make_current_user, make_scenario
):
    scenario = make_scenario(scenario_status=ScenarioStatus.DRAFT)
    mock_repo.get_scenario_by_id = AsyncMock(return_value=scenario)
    mock_repo.update_scenario = AsyncMock(return_value=scenario)

    user = make_current_user()
    await transition_status(
        mock_session, SCENARIO_ID, ScenarioStatus.UNDER_REVIEW, user
    )

    update_call = mock_repo.update_scenario.call_args
    updates = update_call[0][2]
    assert updates["scenario_status"] == ScenarioStatus.UNDER_REVIEW


@patch("app.domains.scenarios.service.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.scenarios.service.repo")
async def test_transition_invalid_raises_error(
    mock_repo, mock_audit, mock_session, make_current_user, make_scenario
):
    from app.core.exceptions import BusinessRuleViolation

    scenario = make_scenario(scenario_status=ScenarioStatus.DRAFT)
    mock_repo.get_scenario_by_id = AsyncMock(return_value=scenario)

    user = make_current_user()

    with pytest.raises(BusinessRuleViolation) as exc_info:
        await transition_status(
            mock_session, SCENARIO_ID, ScenarioStatus.APPROVED, user
        )

    assert "SCENARIO-INVALID-TRANSITION" in str(exc_info.value)


@patch("app.domains.scenarios.service.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.scenarios.service.repo")
async def test_approve_requires_tenant_admin(
    mock_repo, mock_audit, mock_session, make_current_user, make_scenario
):
    scenario = make_scenario(scenario_status=ScenarioStatus.UNDER_REVIEW)
    mock_repo.get_scenario_by_id = AsyncMock(return_value=scenario)

    user = make_current_user(role_name="PROCUREMENT_ANALYST")

    with pytest.raises(HTTPException) as exc_info:
        await transition_status(
            mock_session, SCENARIO_ID, ScenarioStatus.APPROVED, user
        )

    assert exc_info.value.status_code == 403


@patch("app.domains.scenarios.service.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.scenarios.service.repo")
async def test_approve_succeeds_for_tenant_admin(
    mock_repo, mock_audit, mock_session, make_current_user, make_scenario
):
    scenario = make_scenario(scenario_status=ScenarioStatus.UNDER_REVIEW)
    mock_repo.get_scenario_by_id = AsyncMock(return_value=scenario)
    mock_repo.update_scenario = AsyncMock(return_value=scenario)

    user = make_current_user(role_name="TENANT_ADMIN")
    await transition_status(
        mock_session, SCENARIO_ID, ScenarioStatus.APPROVED, user
    )

    update_call = mock_repo.update_scenario.call_args
    updates = update_call[0][2]
    assert updates["scenario_status"] == ScenarioStatus.APPROVED


@patch("app.domains.scenarios.service.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.scenarios.service.repo")
async def test_reject_back_to_draft(
    mock_repo, mock_audit, mock_session, make_current_user, make_scenario
):
    """UNDER_REVIEW can transition back to DRAFT (rejected)."""
    scenario = make_scenario(scenario_status=ScenarioStatus.UNDER_REVIEW)
    mock_repo.get_scenario_by_id = AsyncMock(return_value=scenario)
    mock_repo.update_scenario = AsyncMock(return_value=scenario)

    user = make_current_user()
    await transition_status(
        mock_session, SCENARIO_ID, ScenarioStatus.DRAFT, user
    )

    update_call = mock_repo.update_scenario.call_args
    updates = update_call[0][2]
    assert updates["scenario_status"] == ScenarioStatus.DRAFT


@patch("app.domains.scenarios.service.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.scenarios.service.repo")
async def test_transition_denied_for_viewer_role(
    mock_repo, mock_audit, mock_session, make_current_user, make_scenario
):
    """BUG 2 fix: BUSINESS_UNIT_VIEWER cannot transition status (R-ACC-04)."""
    scenario = make_scenario(
        scenario_status=ScenarioStatus.DRAFT,
        created_by=uuid.UUID(int=999),  # different from test user
    )
    mock_repo.get_scenario_by_id = AsyncMock(return_value=scenario)

    user = make_current_user(role_name="BUSINESS_UNIT_VIEWER")

    with pytest.raises(HTTPException) as exc_info:
        await transition_status(
            mock_session, SCENARIO_ID, ScenarioStatus.UNDER_REVIEW, user
        )

    assert exc_info.value.status_code == 403


@patch("app.domains.scenarios.service.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.scenarios.service.repo")
async def test_transition_allowed_for_creator(
    mock_repo, mock_audit, mock_session, make_current_user, make_scenario
):
    """BUG 2 fix: Creator can transition even as PROCUREMENT_ANALYST."""
    scenario = make_scenario(
        scenario_status=ScenarioStatus.DRAFT,
        created_by=USER_ID,
    )
    mock_repo.get_scenario_by_id = AsyncMock(return_value=scenario)
    mock_repo.update_scenario = AsyncMock(return_value=scenario)

    user = make_current_user(role_name="PROCUREMENT_ANALYST")

    await transition_status(
        mock_session, SCENARIO_ID, ScenarioStatus.UNDER_REVIEW, user
    )

    update_call = mock_repo.update_scenario.call_args
    updates = update_call[0][2]
    assert updates["scenario_status"] == ScenarioStatus.UNDER_REVIEW


# ═══════════════════════════════════════════════════════════════════════════
# Clone tests
# ═══════════════════════════════════════════════════════════════════════════


@patch("app.domains.scenarios.service.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.scenarios.service.repo")
async def test_clone_scenario_deep_copies(
    mock_repo, mock_audit, mock_session, make_current_user, make_scenario, make_scenario_action
):
    original = make_scenario(
        scenario_name="Original",
        current_annual_cost=Decimal("50000.00"),
        projected_annual_cost=Decimal("40000.00"),
        estimated_annual_savings=Decimal("10000.00"),
    )
    action = make_scenario_action()
    mock_repo.get_scenario_by_id = AsyncMock(return_value=original)
    mock_repo.list_actions_for_scenario = AsyncMock(return_value=[action])

    cloned_scenario = make_scenario(scenario_name="Copy of Original")
    mock_repo.create_scenario = AsyncMock(return_value=cloned_scenario)
    mock_repo.create_action = AsyncMock()

    user = make_current_user()
    result = await clone_scenario(mock_session, SCENARIO_ID, user)

    # Verify cloned scenario was created
    create_call = mock_repo.create_scenario.call_args
    new_scenario = create_call[0][1]
    assert new_scenario.scenario_name.startswith("Copy of ")
    assert new_scenario.scenario_status == ScenarioStatus.DRAFT
    assert new_scenario.created_by == user.user_id

    # Verify action was cloned
    mock_repo.create_action.assert_called_once()


@patch("app.domains.scenarios.service.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.scenarios.service.repo")
async def test_clone_permission_denied_for_viewer(
    mock_repo, mock_audit, mock_session, make_current_user
):
    user = make_current_user(role_name="BUSINESS_UNIT_VIEWER")

    with pytest.raises(HTTPException) as exc_info:
        await clone_scenario(mock_session, SCENARIO_ID, user)

    assert exc_info.value.status_code == 403


# ═══════════════════════════════════════════════════════════════════════════
# Action CRUD tests
# ═══════════════════════════════════════════════════════════════════════════


@patch("app.domains.scenarios.service.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.scenarios.service.repo")
async def test_create_action_computes_savings(
    mock_repo, mock_audit, mock_session, make_current_user, make_scenario,
    make_scenario_action
):
    scenario = make_scenario(scenario_status=ScenarioStatus.DRAFT)
    mock_repo.get_scenario_by_id = AsyncMock(return_value=scenario)

    action = make_scenario_action()
    mock_repo.create_action = AsyncMock(return_value=action)
    mock_repo.list_actions_for_scenario = AsyncMock(return_value=[action])
    mock_repo.update_scenario = AsyncMock(return_value=scenario)

    # Mock subscription FK validation
    sub_mock = MagicMock()
    with patch(
        "app.domains.contracts.repository.get_subscription_by_id",
        new_callable=AsyncMock,
        return_value=sub_mock,
    ):
        from app.domains.scenarios.schemas import ScenarioActionCreate

        data = ScenarioActionCreate(
            action_type=ScenarioActionType.REDUCE_SEATS,
            subscription_id=SUBSCRIPTION_ID,
            current_cost=Decimal("25000.00"),
            proposed_cost=Decimal("15000.00"),
        )
        user = make_current_user()

        result = await create_action(mock_session, SCENARIO_ID, data, user)

    # Verify savings_amount was computed: 25000 - 15000 = 10000
    create_call = mock_repo.create_action.call_args
    new_action = create_call[0][1]
    assert new_action.savings_amount == Decimal("10000.00")

    # Verify recompute was called
    mock_repo.list_actions_for_scenario.assert_called()
    mock_repo.update_scenario.assert_called()


@patch("app.domains.scenarios.service.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.scenarios.service.repo")
async def test_create_action_fails_on_approved_scenario(
    mock_repo, mock_audit, mock_session, make_current_user, make_scenario
):
    from app.core.exceptions import BusinessRuleViolation

    scenario = make_scenario(scenario_status=ScenarioStatus.APPROVED)
    mock_repo.get_scenario_by_id = AsyncMock(return_value=scenario)

    from app.domains.scenarios.schemas import ScenarioActionCreate

    data = ScenarioActionCreate(
        action_type=ScenarioActionType.CANCEL_SUBSCRIPTION,
        subscription_id=SUBSCRIPTION_ID,
        current_cost=Decimal("10000.00"),
        proposed_cost=Decimal("0"),
    )
    user = make_current_user()

    with pytest.raises(BusinessRuleViolation) as exc_info:
        await create_action(mock_session, SCENARIO_ID, data, user)

    assert "SCENARIO-NOT-EDITABLE" in str(exc_info.value)


@patch("app.domains.scenarios.service.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.scenarios.service.repo")
async def test_update_action_recomputes_totals(
    mock_repo, mock_audit, mock_session, make_current_user, make_scenario,
    make_scenario_action
):
    scenario = make_scenario(scenario_status=ScenarioStatus.DRAFT)
    mock_repo.get_scenario_by_id = AsyncMock(return_value=scenario)

    action = make_scenario_action(
        current_cost=Decimal("20000.00"),
        proposed_cost=Decimal("10000.00"),
    )
    mock_repo.get_action_by_id = AsyncMock(return_value=action)
    mock_repo.update_action = AsyncMock(return_value=action)
    mock_repo.list_actions_for_scenario = AsyncMock(return_value=[action])
    mock_repo.update_scenario = AsyncMock(return_value=scenario)

    from app.domains.scenarios.schemas import ScenarioActionUpdate

    data = ScenarioActionUpdate(proposed_cost=Decimal("8000.00"))
    user = make_current_user()

    await update_action(
        mock_session, SCENARIO_ID, ACTION_ID, data, user
    )

    # Verify savings_amount was recomputed in updates
    update_call = mock_repo.update_action.call_args
    updates = update_call[0][2]
    # current_cost (20000) - new proposed_cost (8000) = 12000
    assert updates["savings_amount"] == Decimal("12000.00")

    # Verify recompute was called
    mock_repo.update_scenario.assert_called()


@patch("app.domains.scenarios.service.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.scenarios.service.repo")
async def test_delete_action_recomputes_totals(
    mock_repo, mock_audit, mock_session, make_current_user, make_scenario,
    make_scenario_action
):
    scenario = make_scenario(scenario_status=ScenarioStatus.DRAFT)
    mock_repo.get_scenario_by_id = AsyncMock(return_value=scenario)

    action = make_scenario_action()
    mock_repo.get_action_by_id = AsyncMock(return_value=action)
    mock_repo.delete_action = AsyncMock()
    mock_repo.list_actions_for_scenario = AsyncMock(return_value=[])
    mock_repo.update_scenario = AsyncMock(return_value=scenario)

    user = make_current_user()

    await delete_action(mock_session, SCENARIO_ID, ACTION_ID, user)

    mock_repo.delete_action.assert_called_once()
    # After deleting the only action, totals should be recomputed to 0
    update_call = mock_repo.update_scenario.call_args
    updates = update_call[0][2]
    assert updates["current_annual_cost"] == Decimal("0")
    assert updates["projected_annual_cost"] == Decimal("0")
    assert updates["estimated_annual_savings"] == Decimal("0")


# ═══════════════════════════════════════════════════════════════════════════
# Recompute scenario totals
# ═══════════════════════════════════════════════════════════════════════════


@patch("app.domains.scenarios.service.repo")
async def test_recompute_scenario_totals_sums_correctly(
    mock_repo, mock_session, make_scenario, make_scenario_action
):
    scenario = make_scenario()

    a1 = make_scenario_action(
        current_cost=Decimal("10000.00"), proposed_cost=Decimal("7000.00")
    )
    a2 = make_scenario_action(
        action_id=uuid.UUID(int=71),
        current_cost=Decimal("20000.00"),
        proposed_cost=Decimal("15000.00"),
    )
    a3 = make_scenario_action(
        action_id=uuid.UUID(int=72),
        current_cost=Decimal("5000.00"),
        proposed_cost=Decimal("0"),
    )

    mock_repo.list_actions_for_scenario = AsyncMock(return_value=[a1, a2, a3])
    mock_repo.update_scenario = AsyncMock(return_value=scenario)

    await _recompute_scenario_totals(mock_session, scenario)

    update_call = mock_repo.update_scenario.call_args
    updates = update_call[0][2]
    assert updates["current_annual_cost"] == Decimal("35000.00")
    assert updates["projected_annual_cost"] == Decimal("22000.00")
    assert updates["estimated_annual_savings"] == Decimal("13000.00")


@patch("app.domains.scenarios.service.repo")
async def test_recompute_scenario_totals_empty_actions(
    mock_repo, mock_session, make_scenario
):
    scenario = make_scenario()

    mock_repo.list_actions_for_scenario = AsyncMock(return_value=[])
    mock_repo.update_scenario = AsyncMock(return_value=scenario)

    await _recompute_scenario_totals(mock_session, scenario)

    update_call = mock_repo.update_scenario.call_args
    updates = update_call[0][2]
    assert updates["current_annual_cost"] == Decimal("0")
    assert updates["projected_annual_cost"] == Decimal("0")
    assert updates["estimated_annual_savings"] == Decimal("0")


# ═══════════════════════════════════════════════════════════════════════════
# Permission matrix tests
# ═══════════════════════════════════════════════════════════════════════════


class TestScenarioPermissionMatrix:
    """Verify R-ACC-04 permission enforcement for all roles."""

    @patch("app.domains.scenarios.service.write_audit_log", new_callable=AsyncMock)
    @patch("app.domains.scenarios.service.repo")
    async def test_procurement_analyst_can_create(
        self, mock_repo, mock_audit, mock_session, make_current_user, make_scenario
    ):
        mock_repo.create_scenario = AsyncMock(return_value=make_scenario())

        from app.domains.scenarios.schemas import ScenarioCreate

        data = ScenarioCreate(
            scenario_name="Test", scenario_type=ScenarioType.MIXED
        )
        user = make_current_user(role_name="PROCUREMENT_ANALYST")

        result = await create_scenario(mock_session, data, user)
        mock_repo.create_scenario.assert_called_once()

    @patch("app.domains.scenarios.service.write_audit_log", new_callable=AsyncMock)
    @patch("app.domains.scenarios.service.repo")
    async def test_finance_reviewer_cannot_create(
        self, mock_repo, mock_audit, mock_session, make_current_user
    ):
        from app.domains.scenarios.schemas import ScenarioCreate

        data = ScenarioCreate(
            scenario_name="Test", scenario_type=ScenarioType.MIXED
        )
        user = make_current_user(role_name="FINANCE_REVIEWER")

        with pytest.raises(HTTPException) as exc_info:
            await create_scenario(mock_session, data, user)
        assert exc_info.value.status_code == 403

    @patch("app.domains.scenarios.service.write_audit_log", new_callable=AsyncMock)
    @patch("app.domains.scenarios.service.repo")
    async def test_executive_viewer_cannot_create(
        self, mock_repo, mock_audit, mock_session, make_current_user
    ):
        from app.domains.scenarios.schemas import ScenarioCreate

        data = ScenarioCreate(
            scenario_name="Test", scenario_type=ScenarioType.MIXED
        )
        user = make_current_user(role_name="EXECUTIVE_VIEWER")

        with pytest.raises(HTTPException) as exc_info:
            await create_scenario(mock_session, data, user)
        assert exc_info.value.status_code == 403

    @patch("app.domains.scenarios.service.write_audit_log", new_callable=AsyncMock)
    @patch("app.domains.scenarios.service.repo")
    async def test_procurement_manager_can_edit(
        self, mock_repo, mock_audit, mock_session, make_current_user, make_scenario
    ):
        scenario = make_scenario(created_by=uuid.UUID(int=999))
        mock_repo.get_scenario_by_id = AsyncMock(return_value=scenario)
        mock_repo.update_scenario = AsyncMock(return_value=scenario)

        from app.domains.scenarios.schemas import ScenarioUpdate

        data = ScenarioUpdate(scenario_name="Updated")
        user = make_current_user(role_name="PROCUREMENT_MANAGER")

        await update_scenario(mock_session, SCENARIO_ID, data, user)
        mock_repo.update_scenario.assert_called_once()

    @patch("app.domains.scenarios.service.write_audit_log", new_callable=AsyncMock)
    @patch("app.domains.scenarios.service.repo")
    async def test_creator_can_delete_even_as_analyst(
        self, mock_repo, mock_audit, mock_session, make_current_user, make_scenario
    ):
        """R-ACC-04: Creator can delete regardless of role."""
        scenario = make_scenario(created_by=USER_ID)
        mock_repo.get_scenario_by_id = AsyncMock(return_value=scenario)
        mock_repo.update_scenario = AsyncMock(return_value=scenario)

        user = make_current_user(role_name="PROCUREMENT_ANALYST")
        await delete_scenario(mock_session, SCENARIO_ID, user)
        mock_repo.update_scenario.assert_called_once()

    @patch("app.domains.scenarios.service.repo")
    async def test_non_creator_analyst_cannot_delete(
        self, mock_repo, mock_session, make_current_user, make_scenario
    ):
        """R-ACC-04: Non-creator PROCUREMENT_ANALYST cannot delete."""
        scenario = make_scenario(created_by=uuid.UUID(int=999))
        mock_repo.get_scenario_by_id = AsyncMock(return_value=scenario)

        user = make_current_user(role_name="PROCUREMENT_ANALYST")

        with pytest.raises(HTTPException) as exc_info:
            await delete_scenario(mock_session, SCENARIO_ID, user)
        assert exc_info.value.status_code == 403


# ═══════════════════════════════════════════════════════════════════════════
# BU Scoping tests
# ═══════════════════════════════════════════════════════════════════════════

BU_ID = uuid.UUID(int=50)
BU_ID_2 = uuid.UUID(int=51)


class TestBuScoping:
    """Verify business-unit scoping for scenarios and actions."""

    @patch("app.domains.scenarios.service.repo")
    async def test_list_scenarios_passes_bu_ids_to_repo(
        self, mock_repo, mock_session, make_current_user
    ):
        """BU-restricted user: bu_ids and current_user_id forwarded to repo."""
        mock_repo.list_scenarios = AsyncMock(return_value=([], 0))

        user = make_current_user(role_name="PROCUREMENT_ANALYST")

        await list_scenarios(
            mock_session,
            bu_ids=[BU_ID],
            current_user_id=user.user_id,
        )

        call_kwargs = mock_repo.list_scenarios.call_args[1]
        assert call_kwargs["bu_ids"] == [BU_ID]
        assert call_kwargs["current_user_id"] == user.user_id

    @patch("app.domains.scenarios.service.repo")
    async def test_list_scenarios_unrestricted_passes_none(
        self, mock_repo, mock_session, make_current_user
    ):
        """TENANT_ADMIN: bu_ids=None forwarded (no filtering)."""
        mock_repo.list_scenarios = AsyncMock(return_value=([], 0))

        user = make_current_user(role_name="TENANT_ADMIN")

        await list_scenarios(
            mock_session,
            bu_ids=None,
            current_user_id=None,
        )

        call_kwargs = mock_repo.list_scenarios.call_args[1]
        assert call_kwargs["bu_ids"] is None
        assert call_kwargs["current_user_id"] is None

    @patch("app.domains.scenarios.service.repo")
    async def test_detail_filters_actions_by_bu(
        self, mock_repo, mock_session, make_current_user, make_scenario,
        make_scenario_action
    ):
        """BU-restricted: only matching + null-BU actions visible; totals recomputed."""
        action_in_bu = make_scenario_action(
            action_id=uuid.UUID(int=71),
            affected_business_unit_id=BU_ID,
            current_cost=Decimal("10000.00"),
            proposed_cost=Decimal("7000.00"),
        )
        action_other_bu = make_scenario_action(
            action_id=uuid.UUID(int=72),
            affected_business_unit_id=BU_ID_2,
            current_cost=Decimal("20000.00"),
            proposed_cost=Decimal("15000.00"),
        )
        action_null_bu = make_scenario_action(
            action_id=uuid.UUID(int=73),
            affected_business_unit_id=None,
            current_cost=Decimal("5000.00"),
            proposed_cost=Decimal("3000.00"),
        )
        scenario = make_scenario(
            created_by=uuid.UUID(int=999),  # different from test user
            actions=[action_in_bu, action_other_bu, action_null_bu],
        )
        mock_repo.get_scenario_by_id = AsyncMock(return_value=scenario)

        user = make_current_user(role_name="PROCUREMENT_ANALYST")

        result = await get_scenario_detail(
            mock_session,
            SCENARIO_ID,
            bu_ids=[BU_ID],
            current_user=user,
        )

        # Only action_in_bu and action_null_bu should be visible
        assert len(result.actions) == 2
        visible_ids = {a.action_id for a in result.actions}
        assert uuid.UUID(int=71) in visible_ids
        assert uuid.UUID(int=73) in visible_ids
        assert uuid.UUID(int=72) not in visible_ids

        # Totals recomputed from visible actions only
        assert result.current_annual_cost == Decimal("15000.00")
        assert result.projected_annual_cost == Decimal("10000.00")
        assert result.estimated_annual_savings == Decimal("5000.00")

        assert result.total_action_count == 3
        assert result.visible_action_count == 2
        assert result.totals_scope == "bu_filtered"

    @patch("app.domains.scenarios.service.repo")
    async def test_detail_unrestricted_sees_all(
        self, mock_repo, mock_session, make_current_user, make_scenario,
        make_scenario_action
    ):
        """TENANT_ADMIN: all actions, totals_scope='full'."""
        action1 = make_scenario_action(
            action_id=uuid.UUID(int=71),
            affected_business_unit_id=BU_ID,
            current_cost=Decimal("10000.00"),
            proposed_cost=Decimal("7000.00"),
        )
        action2 = make_scenario_action(
            action_id=uuid.UUID(int=72),
            affected_business_unit_id=BU_ID_2,
            current_cost=Decimal("20000.00"),
            proposed_cost=Decimal("15000.00"),
        )
        scenario = make_scenario(actions=[action1, action2])
        mock_repo.get_scenario_by_id = AsyncMock(return_value=scenario)

        user = make_current_user(role_name="TENANT_ADMIN")

        result = await get_scenario_detail(
            mock_session,
            SCENARIO_ID,
            bu_ids=None,
            current_user=user,
        )

        assert len(result.actions) == 2
        assert result.total_action_count == 2
        assert result.visible_action_count == 2
        assert result.totals_scope == "full"

    @patch("app.domains.scenarios.service.repo")
    async def test_detail_403_no_matching_actions(
        self, mock_repo, mock_session, make_current_user, make_scenario,
        make_scenario_action
    ):
        """BU-restricted non-creator with no BU-matching actions -> 403."""
        action = make_scenario_action(
            affected_business_unit_id=BU_ID_2,  # not in user's BU scope
        )
        scenario = make_scenario(
            created_by=uuid.UUID(int=999),
            actions=[action],
        )
        mock_repo.get_scenario_by_id = AsyncMock(return_value=scenario)

        user = make_current_user(role_name="PROCUREMENT_ANALYST")

        with pytest.raises(HTTPException) as exc_info:
            await get_scenario_detail(
                mock_session,
                SCENARIO_ID,
                bu_ids=[BU_ID],
                current_user=user,
            )
        assert exc_info.value.status_code == 403

    @patch("app.domains.scenarios.service.repo")
    async def test_detail_creator_bypass(
        self, mock_repo, mock_session, make_current_user, make_scenario,
        make_scenario_action
    ):
        """Creator sees scenario even with no matching actions; actions still BU-filtered."""
        action_other_bu = make_scenario_action(
            action_id=uuid.UUID(int=71),
            affected_business_unit_id=BU_ID_2,
            current_cost=Decimal("20000.00"),
            proposed_cost=Decimal("15000.00"),
        )
        action_null_bu = make_scenario_action(
            action_id=uuid.UUID(int=72),
            affected_business_unit_id=None,
            current_cost=Decimal("5000.00"),
            proposed_cost=Decimal("3000.00"),
        )
        scenario = make_scenario(
            created_by=USER_ID,  # same as test user
            actions=[action_other_bu, action_null_bu],
        )
        mock_repo.get_scenario_by_id = AsyncMock(return_value=scenario)

        user = make_current_user(role_name="PROCUREMENT_ANALYST")

        result = await get_scenario_detail(
            mock_session,
            SCENARIO_ID,
            bu_ids=[BU_ID],
            current_user=user,
        )

        # Creator can see the scenario, but actions are still BU-filtered
        # Only the null-BU action is visible (action_other_bu is filtered out)
        assert len(result.actions) == 1
        assert result.actions[0].action_id == uuid.UUID(int=72)
        assert result.total_action_count == 2
        assert result.visible_action_count == 1
        assert result.totals_scope == "bu_filtered"

    @patch("app.domains.scenarios.service.write_audit_log", new_callable=AsyncMock)
    @patch("app.domains.scenarios.service.repo")
    async def test_mutation_403_for_bu_restricted_no_access(
        self, mock_repo, mock_audit, mock_session, make_current_user, make_scenario,
        make_scenario_action
    ):
        """BU-restricted non-creator cannot update_scenario outside scope."""
        action = make_scenario_action(
            affected_business_unit_id=BU_ID_2,
        )
        scenario = make_scenario(
            created_by=uuid.UUID(int=999),
            actions=[action],
        )
        mock_repo.get_scenario_by_id = AsyncMock(return_value=scenario)

        from app.domains.scenarios.schemas import ScenarioUpdate

        data = ScenarioUpdate(scenario_name="Hacked")
        user = make_current_user(role_name="TENANT_ADMIN")

        with pytest.raises(HTTPException) as exc_info:
            await update_scenario(
                mock_session, SCENARIO_ID, data, user, bu_ids=[BU_ID]
            )
        assert exc_info.value.status_code == 403

    @patch("app.domains.scenarios.service.write_audit_log", new_callable=AsyncMock)
    @patch("app.domains.scenarios.service.repo")
    async def test_action_mutation_403_outside_bu(
        self, mock_repo, mock_audit, mock_session, make_current_user, make_scenario,
        make_scenario_action
    ):
        """BU-restricted user cannot update_action whose BU is outside scope."""
        # Scenario has an action in user's BU (so scenario-level check passes)
        action_in_bu = make_scenario_action(
            action_id=uuid.UUID(int=71),
            affected_business_unit_id=BU_ID,
        )
        # The action being updated is in a different BU
        action_other_bu = make_scenario_action(
            action_id=ACTION_ID,
            affected_business_unit_id=BU_ID_2,
        )
        scenario = make_scenario(
            scenario_status=ScenarioStatus.DRAFT,
            actions=[action_in_bu, action_other_bu],
        )
        mock_repo.get_scenario_by_id = AsyncMock(return_value=scenario)
        mock_repo.get_action_by_id = AsyncMock(return_value=action_other_bu)

        from app.domains.scenarios.schemas import ScenarioActionUpdate

        data = ScenarioActionUpdate(proposed_cost=Decimal("0"))
        user = make_current_user()

        with pytest.raises(HTTPException) as exc_info:
            await update_action(
                mock_session, SCENARIO_ID, ACTION_ID, data, user, bu_ids=[BU_ID]
            )
        assert exc_info.value.status_code == 403
        assert "action" in exc_info.value.detail
