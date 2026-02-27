"""Integration tests for the USAGE_DATA ingestion loader.

Verifies that after loading a minimal valid row through the pipeline:
  - UsageRecord is created with created_by populated (Fix 1)
  - Dedup guard skips duplicate rows in APPEND mode (Fix 3)
  - All non-nullable, explicitly-set columns are not None
"""

import uuid
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

from app.domains.ingestion.loaders.usage_data import _load_usage_data
from app.domains.ingestion.row_models.usage_data import ValidatedUsageDataRow
from app.domains.usage.models import UsageRecord
from app.shared.enums import IngestionMode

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


def _make_session(existing_record=None) -> AsyncMock:
    """AsyncMock session. existing_record controls dedup check return value."""
    session = AsyncMock()

    execute_result = MagicMock()
    execute_result.scalars.return_value.first.return_value = existing_record
    session.execute.return_value = execute_result

    added: list = []

    def _add(obj):
        if isinstance(obj, UsageRecord) and not getattr(obj, "usage_record_id", None):
            obj.usage_record_id = uuid.uuid4()
        added.append(obj)

    # In Python 3.13+, AsyncMock child attributes are AsyncMock by default.
    # session.add() is synchronous in real AsyncSession, so use an explicit
    # MagicMock so the side_effect fires without an await.
    session.add = MagicMock(side_effect=_add)
    session._added = added
    return session


def _make_existing_sub() -> MagicMock:
    sub = MagicMock()
    sub.subscription_id = SUBSCRIPTION_ID
    sub.tenant_id = TENANT_ID
    return sub


def _make_row(**overrides) -> ValidatedUsageDataRow:
    defaults = dict(
        row_number=1,
        vendor_name="TestVendor",
        vendor_id=VENDOR_ID,
        product_name="TestProduct",
        product_id=PRODUCT_ID,
        business_unit_name="Trading",
        business_unit_id=BU_ID,
        period_start="2025-01-01",
        period_end="2025-01-31",
        usage_type="API_CALLS",
        usage_value=Decimal("500.00"),
        licensed_capacity=None,
        data_source="CLIENT_PROVIDED",
        confidence_level="MEDIUM",
        notes=None,
    )
    defaults.update(overrides)
    return ValidatedUsageDataRow(**defaults)


# ─── Tests ───────────────────────────────────────────────────────────────────


@patch("app.domains.ingestion.loaders.usage_data.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.usage_data._find_existing_subscription", new_callable=AsyncMock)
async def test_usage_record_created_by_populated(mock_find_sub, mock_audit):
    """UsageRecord has created_by set to the ingesting user (Fix 1)."""
    mock_find_sub.return_value = _make_existing_sub()
    session = _make_session()
    batch = _make_batch()
    row = _make_row()

    await _load_usage_data(session, [row], batch, USER_ID)

    records = [o for o in session._added if isinstance(o, UsageRecord)]
    assert len(records) == 1, "Expected one UsageRecord"
    assert records[0].created_by == USER_ID, "UsageRecord.created_by not set"


@patch("app.domains.ingestion.loaders.usage_data.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.usage_data._find_existing_subscription", new_callable=AsyncMock)
async def test_usage_record_non_nullable_columns_populated(mock_find_sub, mock_audit):
    """All explicitly-set non-nullable columns have values after loading."""
    mock_find_sub.return_value = _make_existing_sub()
    session = _make_session()
    batch = _make_batch()
    row = _make_row()

    await _load_usage_data(session, [row], batch, USER_ID)

    records = [o for o in session._added if isinstance(o, UsageRecord)]
    assert len(records) == 1
    r = records[0]

    assert r.tenant_id == TENANT_ID
    assert r.subscription_id == SUBSCRIPTION_ID
    assert r.period_start is not None
    assert r.period_end is not None
    assert r.usage_type is not None
    assert r.usage_value == Decimal("500.00")
    assert r.data_source is not None
    assert r.confidence_level is not None


@patch("app.domains.ingestion.loaders.usage_data.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.usage_data._find_existing_subscription", new_callable=AsyncMock)
async def test_usage_dedup_skip_on_append(mock_find_sub, mock_audit):
    """Duplicate row is skipped (not inserted) in APPEND mode (Fix 3)."""
    mock_find_sub.return_value = _make_existing_sub()
    existing_record = MagicMock(spec=UsageRecord)
    session = _make_session(existing_record=existing_record)
    batch = _make_batch(mode=IngestionMode.APPEND)
    row = _make_row()

    result = await _load_usage_data(session, [row], batch, USER_ID)

    records = [o for o in session._added if isinstance(o, UsageRecord)]
    assert len(records) == 0, "Duplicate should be skipped in APPEND mode"
    assert result["skipped_rows"] == 1


@patch("app.domains.ingestion.loaders.usage_data.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.usage_data._find_existing_subscription", new_callable=AsyncMock)
async def test_usage_no_record_created_when_no_subscription(mock_find_sub, mock_audit):
    """Row is silently skipped when no matching subscription exists."""
    mock_find_sub.return_value = None  # no subscription found
    session = _make_session()
    batch = _make_batch()
    row = _make_row()

    await _load_usage_data(session, [row], batch, USER_ID)

    records = [o for o in session._added if isinstance(o, UsageRecord)]
    assert len(records) == 0


@patch("app.domains.ingestion.loaders.usage_data.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.usage_data._find_existing_subscription", new_callable=AsyncMock)
async def test_usage_confidence_reason_stored(mock_find_sub, mock_audit):
    """confidence_reason is stored on UsageRecord when provided (Goal 8)."""
    mock_find_sub.return_value = _make_existing_sub()
    session = _make_session()
    batch = _make_batch()
    row = _make_row(confidence_reason="Manual reconciliation from finance team")

    await _load_usage_data(session, [row], batch, USER_ID)

    records = [o for o in session._added if isinstance(o, UsageRecord)]
    assert len(records) == 1
    assert records[0].confidence_reason == "Manual reconciliation from finance team"
