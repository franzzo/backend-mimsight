"""Integration tests for the COST_UPDATE ingestion loader.

Verifies that after loading a minimal valid row through the pipeline:
  - SubscriptionCostHistory is created with created_by populated (Fix 1)
  - escalation_flag is computed from the percentage change (Fix 2)
  - Dedup guard skips duplicate rows in APPEND mode (Fix 4)
  - All non-nullable, explicitly-set columns are not None
"""

import uuid
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

from app.domains.contracts.models import SubscriptionCostHistory
from app.domains.ingestion.loaders.cost_update import _load_cost_updates
from app.domains.ingestion.row_models.cost_update import ValidatedCostUpdateRow
from app.shared.enums import EscalationFlag, IngestionMode

# ─── Deterministic test IDs ───────────────────────────────────────────────────

TENANT_ID = uuid.UUID(int=1)
USER_ID = uuid.UUID(int=2)
VENDOR_ID = uuid.UUID(int=3)
PRODUCT_ID = uuid.UUID(int=4)
BU_ID = uuid.UUID(int=5)
SUBSCRIPTION_ID = uuid.UUID(int=6)


# ─── Helpers ─────────────────────────────────────────────────────────────────


def _make_batch(mode: IngestionMode = IngestionMode.APPEND) -> MagicMock:
    batch = MagicMock()
    batch.tenant_id = TENANT_ID
    batch.ingestion_mode = mode
    return batch


def _make_session(existing_history=None) -> AsyncMock:
    """AsyncMock session. existing_history controls dedup check return value."""
    session = AsyncMock()

    execute_result = MagicMock()
    execute_result.scalars.return_value.first.return_value = existing_history
    session.execute.return_value = execute_result

    added: list = []

    def _add(obj):
        if isinstance(obj, SubscriptionCostHistory) and not getattr(obj, "cost_history_id", None):
            obj.cost_history_id = uuid.uuid4()
        added.append(obj)

    # In Python 3.13+, AsyncMock child attributes are AsyncMock by default.
    # session.add() is synchronous in real AsyncSession, so use an explicit
    # MagicMock so the side_effect fires without an await.
    session.add = MagicMock(side_effect=_add)
    session._added = added
    return session


def _make_existing_sub(old_cost: Decimal = Decimal("10000.00")) -> MagicMock:
    sub = MagicMock()
    sub.subscription_id = SUBSCRIPTION_ID
    sub.tenant_id = TENANT_ID
    sub.annual_cost = old_cost
    sub.licensed_seats = 10
    sub.currency_code = "USD"
    # model_to_dict iterates __table__.columns — provide an empty list
    sub.__table__ = MagicMock()
    sub.__table__.columns = []
    return sub


def _make_row(**overrides) -> ValidatedCostUpdateRow:
    defaults = dict(
        row_number=1,
        vendor_name="TestVendor",
        vendor_id=VENDOR_ID,
        product_name="TestProduct",
        product_id=PRODUCT_ID,
        business_unit_name="Trading",
        business_unit_id=BU_ID,
        period_start="2025-01-01",
        period_end="2025-12-31",
        annual_cost=Decimal("12000.00"),
        currency_code="USD",
        change_reason="RENEWAL",
        notes=None,
    )
    defaults.update(overrides)
    return ValidatedCostUpdateRow(**defaults)


# ─── Tests ───────────────────────────────────────────────────────────────────


@patch("app.domains.ingestion.loaders.cost_update.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.cost_update.model_to_dict", return_value={})
@patch("app.domains.ingestion.loaders.cost_update._find_existing_subscription", new_callable=AsyncMock)
async def test_cost_history_created_by_populated(mock_find_sub, mock_model_to_dict, mock_audit):
    """SubscriptionCostHistory has created_by set to the ingesting user (Fix 1)."""
    mock_find_sub.return_value = _make_existing_sub(old_cost=Decimal("10000.00"))
    session = _make_session()
    batch = _make_batch()
    row = _make_row(annual_cost=Decimal("12000.00"))

    await _load_cost_updates(session, [row], batch, USER_ID)

    histories = [o for o in session._added if isinstance(o, SubscriptionCostHistory)]
    assert len(histories) == 1, "Expected one SubscriptionCostHistory"
    assert histories[0].created_by == USER_ID, "SubscriptionCostHistory.created_by not set"


@patch("app.domains.ingestion.loaders.cost_update.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.cost_update.model_to_dict", return_value={})
@patch("app.domains.ingestion.loaders.cost_update._find_existing_subscription", new_callable=AsyncMock)
async def test_cost_history_escalation_flag_significant(mock_find_sub, mock_model_to_dict, mock_audit):
    """escalation_flag = SIGNIFICANT when cost increases >10% (Fix 2)."""
    # 10000 -> 12000 = +20% -> SIGNIFICANT
    mock_find_sub.return_value = _make_existing_sub(old_cost=Decimal("10000.00"))
    session = _make_session()
    batch = _make_batch()
    row = _make_row(annual_cost=Decimal("12000.00"))

    await _load_cost_updates(session, [row], batch, USER_ID)

    histories = [o for o in session._added if isinstance(o, SubscriptionCostHistory)]
    assert len(histories) == 1
    assert histories[0].escalation_flag == EscalationFlag.SIGNIFICANT


@patch("app.domains.ingestion.loaders.cost_update.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.cost_update.model_to_dict", return_value={})
@patch("app.domains.ingestion.loaders.cost_update._find_existing_subscription", new_callable=AsyncMock)
async def test_cost_history_escalation_flag_above_market(mock_find_sub, mock_model_to_dict, mock_audit):
    """escalation_flag = ABOVE_MARKET when cost increases 5-10% (Fix 2)."""
    # 10000 -> 10700 = +7% -> ABOVE_MARKET
    mock_find_sub.return_value = _make_existing_sub(old_cost=Decimal("10000.00"))
    session = _make_session()
    batch = _make_batch()
    row = _make_row(annual_cost=Decimal("10700.00"))

    await _load_cost_updates(session, [row], batch, USER_ID)

    histories = [o for o in session._added if isinstance(o, SubscriptionCostHistory)]
    assert len(histories) == 1
    assert histories[0].escalation_flag == EscalationFlag.ABOVE_MARKET


@patch("app.domains.ingestion.loaders.cost_update.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.cost_update.model_to_dict", return_value={})
@patch("app.domains.ingestion.loaders.cost_update._find_existing_subscription", new_callable=AsyncMock)
async def test_cost_history_escalation_flag_none_on_small_increase(mock_find_sub, mock_model_to_dict, mock_audit):
    """escalation_flag = NONE when cost increases <=5% (Fix 2)."""
    # 10000 -> 10300 = +3% -> NONE
    mock_find_sub.return_value = _make_existing_sub(old_cost=Decimal("10000.00"))
    session = _make_session()
    batch = _make_batch()
    row = _make_row(annual_cost=Decimal("10300.00"))

    await _load_cost_updates(session, [row], batch, USER_ID)

    histories = [o for o in session._added if isinstance(o, SubscriptionCostHistory)]
    assert len(histories) == 1
    assert histories[0].escalation_flag == EscalationFlag.NONE


@patch("app.domains.ingestion.loaders.cost_update.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.cost_update.model_to_dict", return_value={})
@patch("app.domains.ingestion.loaders.cost_update._find_existing_subscription", new_callable=AsyncMock)
async def test_cost_history_non_nullable_columns_populated(mock_find_sub, mock_model_to_dict, mock_audit):
    """All explicitly-set non-nullable columns have values after loading."""
    mock_find_sub.return_value = _make_existing_sub(old_cost=Decimal("10000.00"))
    session = _make_session()
    batch = _make_batch()
    row = _make_row(annual_cost=Decimal("12000.00"))

    await _load_cost_updates(session, [row], batch, USER_ID)

    histories = [o for o in session._added if isinstance(o, SubscriptionCostHistory)]
    assert len(histories) == 1
    h = histories[0]

    assert h.tenant_id == TENANT_ID
    assert h.subscription_id == SUBSCRIPTION_ID
    assert h.period_start is not None
    assert h.period_end is not None
    assert h.annual_cost == Decimal("12000.00")
    assert h.currency_code == "USD"
    assert h.escalation_flag is not None


@patch("app.domains.ingestion.loaders.cost_update.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.cost_update.model_to_dict", return_value={})
@patch("app.domains.ingestion.loaders.cost_update._find_existing_subscription", new_callable=AsyncMock)
async def test_cost_dedup_skip_on_append(mock_find_sub, mock_model_to_dict, mock_audit):
    """Duplicate cost history row is skipped in APPEND mode (Fix 4)."""
    mock_find_sub.return_value = _make_existing_sub(old_cost=Decimal("10000.00"))
    existing_history = MagicMock(spec=SubscriptionCostHistory)
    session = _make_session(existing_history=existing_history)
    batch = _make_batch(mode=IngestionMode.APPEND)
    row = _make_row(annual_cost=Decimal("12000.00"))

    result = await _load_cost_updates(session, [row], batch, USER_ID)

    histories = [o for o in session._added if isinstance(o, SubscriptionCostHistory)]
    assert len(histories) == 0, "Duplicate should be skipped in APPEND mode"
    assert result["skipped_rows"] == 1


@patch("app.domains.ingestion.loaders.cost_update.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.cost_update._find_existing_subscription", new_callable=AsyncMock)
async def test_cost_no_record_when_no_subscription(mock_find_sub, mock_audit):
    """Row is silently skipped when no matching subscription exists."""
    mock_find_sub.return_value = None
    session = _make_session()
    batch = _make_batch()
    row = _make_row()

    await _load_cost_updates(session, [row], batch, USER_ID)

    histories = [o for o in session._added if isinstance(o, SubscriptionCostHistory)]
    assert len(histories) == 0


@patch("app.domains.ingestion.loaders.cost_update.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.cost_update.model_to_dict", return_value={})
@patch("app.domains.ingestion.loaders.cost_update._find_existing_subscription", new_callable=AsyncMock)
async def test_cost_incremental_update_updates_existing(mock_find_sub, mock_model_to_dict, mock_audit):
    """INCREMENTAL_UPDATE updates existing cost history in place instead of inserting duplicate (Goal 9 / Fix 4)."""
    mock_find_sub.return_value = _make_existing_sub(old_cost=Decimal("10000.00"))
    existing_history = MagicMock(spec=SubscriptionCostHistory)
    session = _make_session(existing_history=existing_history)
    batch = _make_batch(mode=IngestionMode.INCREMENTAL_UPDATE)
    row = _make_row(annual_cost=Decimal("12000.00"))

    result = await _load_cost_updates(session, [row], batch, USER_ID)

    # No new SubscriptionCostHistory added — existing record updated in place
    new_histories = [o for o in session._added if isinstance(o, SubscriptionCostHistory)]
    assert len(new_histories) == 0, "INCREMENTAL_UPDATE must not insert a new record"
    assert existing_history.annual_cost == Decimal("12000.00")
    assert result["cost_records_updated"] == 1
    assert result["skipped_rows"] == 0
