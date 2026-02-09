"""Shared test fixtures for Phase 5 business logic engine tests."""

import uuid
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import CurrentUser
from app.shared.enums import (
    AlertAssigneeStrategy,
    ContractStatus,
    FxRateSource,
    SubscriptionStatus,
)


# ---------------------------------------------------------------------------
# Deterministic UUIDs for reproducible test assertions
# ---------------------------------------------------------------------------

TENANT_ID = uuid.UUID(int=1)
USER_ID = uuid.UUID(int=2)
CONTRACT_ID = uuid.UUID(int=10)
VENDOR_ID = uuid.UUID(int=20)
SUBSCRIPTION_ID = uuid.UUID(int=30)
PRODUCT_ID = uuid.UUID(int=40)
BU_ID = uuid.UUID(int=50)


# ---------------------------------------------------------------------------
# Factory fixtures
# ---------------------------------------------------------------------------


@pytest.fixture()
def make_current_user():
    """Factory that returns a real CurrentUser instance with deterministic defaults."""

    def _make(
        *,
        user_id=USER_ID,
        tenant_id=TENANT_ID,
        role_name="TENANT_ADMIN",
        email="test@example.com",
    ):
        return CurrentUser(
            user_id=user_id,
            tenant_id=tenant_id,
            role_name=role_name,
            email=email,
        )

    return _make


@pytest.fixture()
def make_config():
    """Factory that returns a MagicMock mimicking TenantConfiguration.

    Uses real enum values for fields that are compared with ``==`` in service code.
    """

    def _make(**overrides):
        config = MagicMock()

        # Renewal engine (R-REN-01, R-REN-02)
        config.renewal_window_days = [90, 60, 30]
        config.notice_deadline_alert_days = [30, 14, 7, 0]
        config.alert_assignee_strategy = AlertAssigneeStrategy.CONTRACT_OWNER
        config.escalation_days = 7

        # Usage engine (R-USG-02)
        config.under_utilised_threshold_pct = 50
        config.dormant_threshold_months = 3
        config.usage_decline_alert_pct = 25

        # Overlap engine (R-OVL-01, R-OVL-02)
        config.overlap_commodity_weight = Decimal("0.45")
        config.overlap_geography_weight = Decimal("0.30")
        config.overlap_datatype_weight = Decimal("0.25")
        config.overlap_critical_threshold = 75
        config.overlap_high_threshold = 60
        config.overlap_medium_threshold = 40
        config.overlap_critical_cost_threshold = Decimal("50000.00")
        config.overlap_high_cost_threshold = Decimal("100000.00")

        # Risk score weights (R-REN-03)
        config.risk_weight_value = Decimal("0.25")
        config.risk_weight_urgency = Decimal("0.25")
        config.risk_weight_notice = Decimal("0.20")
        config.risk_weight_dependency = Decimal("0.15")
        config.risk_weight_alternative = Decimal("0.15")

        # Cost engine (R-CST-03)
        config.volume_discount_impact_factor = Decimal("0.85")

        # FX — use real enum for == comparisons in normalise_cost
        config.fx_rate_source = FxRateSource.SYSTEM

        for key, val in overrides.items():
            setattr(config, key, val)

        return config

    return _make


@pytest.fixture()
def make_contract():
    """Factory that returns a MagicMock mimicking a Contract ORM object."""

    def _make(**overrides):
        contract = MagicMock()
        contract.contract_id = CONTRACT_ID
        contract.vendor_id = VENDOR_ID
        contract.contract_reference = "CTR-001"
        contract.contract_status = ContractStatus.ACTIVE
        contract.contract_start_date = date.today() - timedelta(days=365)
        contract.contract_end_date = date.today() + timedelta(days=60)
        contract.annual_contract_value = Decimal("100000.00")
        contract.currency_code = "USD"
        contract.auto_renewal = False
        contract.notice_period_days = None
        contract.notice_deadline_date = None
        contract.internal_owner_id = USER_ID
        contract.deleted_at = None

        vendor_mock = MagicMock()
        vendor_mock.vendor_name = "TestVendor"
        contract.vendor = vendor_mock

        for key, val in overrides.items():
            setattr(contract, key, val)

        return contract

    return _make


@pytest.fixture()
def make_subscription():
    """Factory that returns a MagicMock mimicking a Subscription ORM object."""

    def _make(**overrides):
        sub = MagicMock()
        sub.subscription_id = SUBSCRIPTION_ID
        sub.contract_id = CONTRACT_ID
        sub.product_id = PRODUCT_ID
        sub.business_unit_id = BU_ID
        sub.annual_cost = Decimal("25000.00")
        sub.currency_code = "USD"
        sub.licensed_seats = 50
        sub.actual_users = 30
        sub.per_seat_cost = Decimal("500.00")
        sub.start_date = date.today() - timedelta(days=365)
        sub.end_date = date.today() + timedelta(days=60)
        sub.subscription_status = SubscriptionStatus.ACTIVE
        sub.deleted_at = None

        product_mock = MagicMock()
        product_mock.product_name = "TestProduct"
        vendor_in_product = MagicMock()
        vendor_in_product.vendor_name = "TestVendor"
        product_mock.vendor = vendor_in_product
        sub.product = product_mock

        contract_mock = MagicMock()
        contract_vendor = MagicMock()
        contract_vendor.vendor_name = "TestVendor"
        contract_mock.vendor = contract_vendor
        sub.contract = contract_mock

        bu_mock = MagicMock()
        bu_mock.unit_name = "Trading"
        bu_mock.business_unit_id = BU_ID
        sub.business_unit = bu_mock

        for key, val in overrides.items():
            setattr(sub, key, val)

        return sub

    return _make


@pytest.fixture()
def mock_session():
    """An AsyncMock that behaves like an async SQLAlchemy session."""
    return AsyncMock(spec=AsyncSession)
