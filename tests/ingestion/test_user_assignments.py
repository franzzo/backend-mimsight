"""Integration tests for the USER_ASSIGNMENTS ingestion loader and validator.

Covers:
  - SubscriptionUserAssignment created with correct fields and created_by populated
  - APPEND mode: skips existing (subscription_id, user_identifier) pairs
  - INCREMENTAL_UPDATE mode: updates mutable fields on existing records
  - FULL_REPLACE mode: soft-deletes all existing assignments, then creates fresh
  - Skips rows when the subscription is soft-deleted at load time
  - Validator: unknown vendor → REFERENTIAL_INTEGRITY error
  - Validator: no active subscription for (vendor, product, BU) → error
  - Validator: within-batch duplicate (subscription_id, user_identifier) → BUSINESS_RULE error
  - xlsx parsing: machine keys read from Row 2, data from Row 4+
"""

import io
import uuid
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

from app.domains.contracts.models import Subscription, SubscriptionUserAssignment
from app.domains.ingestion.loaders.user_assignments import _load_user_assignments
from app.domains.ingestion.parsers import parse_upload_bytes
from app.domains.ingestion.row_models.user_assignments import ValidatedUserAssignmentRow
from app.domains.ingestion.validators.user_assignments import validate_user_assignment_rows
from app.shared.enums import AccessFrequency, IngestionMode

# ─── Deterministic test IDs ───────────────────────────────────────────────────

TENANT_ID = uuid.UUID(int=1)
USER_ID = uuid.UUID(int=2)
VENDOR_ID = uuid.UUID(int=3)
PRODUCT_ID = uuid.UUID(int=4)
BU_ID = uuid.UUID(int=5)
SUBSCRIPTION_ID = uuid.UUID(int=6)
EXISTING_ASSIGNMENT_ID = uuid.UUID(int=7)


# ─── Shared helpers ───────────────────────────────────────────────────────────


def _make_batch(mode: IngestionMode = IngestionMode.APPEND) -> MagicMock:
    batch = MagicMock()
    batch.tenant_id = TENANT_ID
    batch.ingestion_mode = mode
    return batch


def _make_row(**overrides: Any) -> ValidatedUserAssignmentRow:
    defaults: dict[str, Any] = dict(
        row_number=1,
        vendor_name="TestVendor",
        vendor_id=VENDOR_ID,
        product_name="TestProduct",
        product_id=PRODUCT_ID,
        business_unit_name="Trading",
        business_unit_id=BU_ID,
        subscription_id=SUBSCRIPTION_ID,
        user_identifier="john.smith@example.com",
        user_name="John Smith",
        assigned_date="2025-01-15",
    )
    defaults.update(overrides)
    return ValidatedUserAssignmentRow(**defaults)


def _make_active_subscription() -> MagicMock:
    sub = MagicMock(spec=Subscription)
    sub.subscription_id = SUBSCRIPTION_ID
    sub.deleted_at = None
    return sub


def _make_session_no_existing() -> AsyncMock:
    """AsyncMock session: active subscription, no pre-existing assignments.

    With a real DB, SQLAlchemy calls Python-side column defaults (default=new_uuid)
    during flush. With AsyncMock, flush is a no-op, so PKs stay None.
    Assigning them in add() side_effect reproduces the real behaviour.
    """
    session = AsyncMock()

    # session.get(Subscription, sub_id) → active subscription
    session.get = AsyncMock(return_value=_make_active_subscription())

    # session.execute(...) → no existing assignments
    execute_result = MagicMock()
    execute_result.scalars.return_value.first.return_value = None
    execute_result.scalars.return_value.all.return_value = []
    session.execute = AsyncMock(return_value=execute_result)

    added: list = []

    def _add(obj):
        if isinstance(obj, SubscriptionUserAssignment) and not getattr(obj, "assignment_id", None):
            obj.assignment_id = uuid.uuid4()
        added.append(obj)

    # session.add() is synchronous in real AsyncSession; use MagicMock so the
    # side_effect fires without an await (same pattern as test_subscriptions.py).
    session.add = MagicMock(side_effect=_add)
    session._added = added
    return session


def _build_xlsx(headers: list[str], data_rows: list[list[str]]) -> bytes:
    """Build a Tier 2 xlsx: labels in Row 1, machine keys in Row 2,
    description hints in Row 3, and data in Row 4+."""
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.append([h.replace("_", " ").title() for h in headers])   # Row 1: labels
    ws.append(headers)                                            # Row 2: machine keys
    ws.append(["# description"] * len(headers))                  # Row 3: hints
    for row in data_rows:
        ws.append(row)                                            # Row 4+: data
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ─── Loader Tests ─────────────────────────────────────────────────────────────


@patch("app.domains.ingestion.loaders.user_assignments.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.user_assignments.model_to_dict", return_value={})
async def test_assignment_created_by_populated(mock_model_to_dict, mock_audit):
    """SubscriptionUserAssignment.created_by is set from user_id (Fix 1 regression guard)."""
    session = _make_session_no_existing()
    batch = _make_batch()
    row = _make_row()

    result = await _load_user_assignments(session, [row], batch, USER_ID)

    assignments = [o for o in session._added if isinstance(o, SubscriptionUserAssignment)]
    assert len(assignments) == 1, "Expected one SubscriptionUserAssignment"
    assert assignments[0].created_by == USER_ID
    assert result["assignments_created"] == 1
    assert result["assignments_updated"] == 0
    assert result["assignments_skipped"] == 0


@patch("app.domains.ingestion.loaders.user_assignments.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.user_assignments.model_to_dict", return_value={})
async def test_assignment_fields_populated(mock_model_to_dict, mock_audit):
    """All explicitly-set columns are stored correctly on the created assignment."""
    session = _make_session_no_existing()
    batch = _make_batch()
    row = _make_row(
        user_email="john.smith@example.com",
        user_department="Energy Trading",
        last_access_date="2025-06-01",
        access_frequency="DAILY",
        is_primary_user=True,
        notes="Primary terminal user",
    )

    await _load_user_assignments(session, [row], batch, USER_ID)

    a = next(o for o in session._added if isinstance(o, SubscriptionUserAssignment))
    assert a.tenant_id == TENANT_ID
    assert a.subscription_id == SUBSCRIPTION_ID
    assert a.user_identifier == "john.smith@example.com"
    assert a.user_name == "John Smith"
    assert a.user_email == "john.smith@example.com"
    assert a.user_department == "Energy Trading"
    assert a.assigned_date is not None
    assert a.last_access_date is not None
    assert a.access_frequency == AccessFrequency.DAILY
    assert a.is_primary_user is True
    assert a.notes == "Primary terminal user"
    assert a.created_by == USER_ID


@patch("app.domains.ingestion.loaders.user_assignments.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.user_assignments.model_to_dict", return_value={})
async def test_append_mode_skips_existing(mock_model_to_dict, mock_audit):
    """APPEND mode: does not create a new record when (subscription_id, user_identifier) exists."""
    session = AsyncMock()
    session.get = AsyncMock(return_value=_make_active_subscription())

    existing_assign = MagicMock(spec=SubscriptionUserAssignment)
    existing_assign.assignment_id = EXISTING_ASSIGNMENT_ID
    existing_assign.deleted_at = None
    check_result = MagicMock()
    check_result.scalars.return_value.first.return_value = existing_assign
    session.execute = AsyncMock(return_value=check_result)

    added: list = []
    session.add = MagicMock(side_effect=added.append)
    session._added = added

    batch = _make_batch(IngestionMode.APPEND)
    row = _make_row()

    result = await _load_user_assignments(session, [row], batch, USER_ID)

    new_assignments = [o for o in session._added if isinstance(o, SubscriptionUserAssignment)]
    assert len(new_assignments) == 0, "APPEND should not create a new record"
    assert result["assignments_skipped"] == 1
    assert result["assignments_created"] == 0


@patch("app.domains.ingestion.loaders.user_assignments.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.user_assignments.model_to_dict", return_value={})
async def test_incremental_update_updates_mutable_fields(mock_model_to_dict, mock_audit):
    """INCREMENTAL_UPDATE: updates mutable fields on the existing record; does not create."""
    session = AsyncMock()
    session.get = AsyncMock(return_value=_make_active_subscription())

    existing_assign = MagicMock(spec=SubscriptionUserAssignment)
    existing_assign.assignment_id = EXISTING_ASSIGNMENT_ID
    existing_assign.deleted_at = None
    existing_assign.last_access_date = None
    existing_assign.access_frequency = AccessFrequency.NEVER
    existing_assign.is_primary_user = False
    existing_assign.removed_date = None
    existing_assign.notes = None
    existing_assign.updated_by = None
    check_result = MagicMock()
    check_result.scalars.return_value.first.return_value = existing_assign
    session.execute = AsyncMock(return_value=check_result)

    added: list = []
    session.add = MagicMock(side_effect=added.append)
    session._added = added

    batch = _make_batch(IngestionMode.INCREMENTAL_UPDATE)
    row = _make_row(
        access_frequency="WEEKLY",
        is_primary_user=True,
        notes="Updated notes",
    )

    result = await _load_user_assignments(session, [row], batch, USER_ID)

    # No new records created
    new_assignments = [o for o in session._added if isinstance(o, SubscriptionUserAssignment)]
    assert len(new_assignments) == 0, "INCREMENTAL_UPDATE should not create a new record"
    assert result["assignments_updated"] == 1
    assert result["assignments_created"] == 0

    # Mutable fields updated on the existing record
    assert existing_assign.access_frequency == AccessFrequency.WEEKLY
    assert existing_assign.is_primary_user is True
    assert existing_assign.notes == "Updated notes"
    assert existing_assign.updated_by == USER_ID


@patch("app.domains.ingestion.loaders.user_assignments.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.user_assignments.model_to_dict", return_value={})
async def test_full_replace_soft_deletes_then_inserts(mock_model_to_dict, mock_audit):
    """FULL_REPLACE: soft-deletes all existing assignments for the subscription
    before inserting a fresh record."""
    session = AsyncMock()
    session.get = AsyncMock(return_value=_make_active_subscription())

    existing_assign = MagicMock(spec=SubscriptionUserAssignment)
    existing_assign.assignment_id = EXISTING_ASSIGNMENT_ID
    existing_assign.deleted_at = None
    existing_assign.updated_by = None

    # First execute call: FULL_REPLACE clearing query → returns existing assignments
    clear_result = MagicMock()
    clear_result.scalars.return_value.all.return_value = [existing_assign]
    # Second execute call: duplicate check after clearing → no existing (cleared)
    check_result = MagicMock()
    check_result.scalars.return_value.first.return_value = None
    session.execute = AsyncMock(side_effect=[clear_result, check_result])

    added: list = []

    def _add(obj):
        if isinstance(obj, SubscriptionUserAssignment) and not getattr(obj, "assignment_id", None):
            obj.assignment_id = uuid.uuid4()
        added.append(obj)

    session.add = MagicMock(side_effect=_add)
    session._added = added

    batch = _make_batch(IngestionMode.FULL_REPLACE)
    row = _make_row()

    result = await _load_user_assignments(session, [row], batch, USER_ID)

    # Existing assignment was soft-deleted
    assert existing_assign.deleted_at is not None, "Existing assignment should have deleted_at set"
    assert existing_assign.updated_by == USER_ID

    # Fresh record created
    new_assignments = [o for o in session._added if isinstance(o, SubscriptionUserAssignment)]
    assert len(new_assignments) == 1, "Expected one new SubscriptionUserAssignment"
    assert result["assignments_created"] == 1
    assert result["assignments_skipped"] == 0


@patch("app.domains.ingestion.loaders.user_assignments.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.user_assignments.model_to_dict", return_value={})
async def test_deleted_subscription_is_skipped(mock_model_to_dict, mock_audit):
    """Rows whose subscription has been soft-deleted since validation are skipped at load time."""
    session = AsyncMock()

    # Subscription has deleted_at set — simulates the async gap between validate and load
    deleted_sub = MagicMock(spec=Subscription)
    deleted_sub.subscription_id = SUBSCRIPTION_ID
    deleted_sub.deleted_at = "2025-01-01T00:00:00+00:00"  # truthy
    session.get = AsyncMock(return_value=deleted_sub)

    added: list = []
    session.add = MagicMock(side_effect=added.append)
    session._added = added

    batch = _make_batch()
    row = _make_row()

    result = await _load_user_assignments(session, [row], batch, USER_ID)

    assert len(session._added) == 0, "No records should be created for deleted subscription"
    assert result["assignments_skipped"] == 1
    assert result["assignments_created"] == 0


# ─── Validator Tests ──────────────────────────────────────────────────────────


def _make_mock_cache(
    vendor_id: uuid.UUID = VENDOR_ID,
    product_id: uuid.UUID = PRODUCT_ID,
    bu_id: uuid.UUID = BU_ID,
) -> MagicMock:
    """Mock _LookupCache with a resolvable vendor, product, and BU."""
    mock_vendor = MagicMock()
    mock_vendor.vendor_id = vendor_id
    mock_vendor.vendor_name = "TestVendor"

    mock_product = MagicMock()
    mock_product.product_id = product_id
    mock_product.product_name = "TestProduct"

    mock_bu = MagicMock()
    mock_bu.business_unit_id = bu_id
    mock_bu.unit_name = "Trading"

    cache = MagicMock()
    cache.find_vendor.return_value = (mock_vendor, None)   # (vendor, suggestion)
    cache.find_product.return_value = mock_product
    cache.find_business_unit.return_value = mock_bu
    return cache


def _minimal_row(**overrides) -> dict:
    """Return the minimum required fields for a USER_ASSIGNMENTS CSV row."""
    base = {
        "vendor_name": "TestVendor",
        "product_name": "TestProduct",
        "business_unit_name": "Trading",
        "user_identifier": "user@example.com",
        "user_name": "Test User",
        "assigned_date": "2025-01-15",
    }
    base.update(overrides)
    return base


@patch("app.domains.ingestion.validators.user_assignments._find_existing_subscription", new_callable=AsyncMock)
@patch("app.domains.ingestion.validators.user_assignments._build_lookup_cache", new_callable=AsyncMock)
async def test_unknown_vendor_produces_referential_integrity_error(mock_build_cache, mock_find_sub):
    """A row with an unrecognised vendor_name produces a REFERENTIAL_INTEGRITY error."""
    cache = MagicMock()
    cache.find_vendor.return_value = (None, "Bloomberg")  # not found, with suggestion
    mock_build_cache.return_value = cache

    session = AsyncMock()
    rows = [_minimal_row(vendor_name="UnknownVendor")]

    validated, errors = await validate_user_assignment_rows(session, rows)

    assert len(validated) == 0
    vendor_errors = [e for e in errors if e["field_name"] == "vendor_name"]
    assert len(vendor_errors) == 1
    assert vendor_errors[0]["error_type"] == "REFERENTIAL_INTEGRITY"

    # Subscription lookup should never be called when the vendor didn't resolve
    mock_find_sub.assert_not_called()


@patch("app.domains.ingestion.validators.user_assignments._find_existing_subscription", new_callable=AsyncMock)
@patch("app.domains.ingestion.validators.user_assignments._build_lookup_cache", new_callable=AsyncMock)
async def test_no_active_subscription_produces_error(mock_build_cache, mock_find_sub):
    """A row whose (vendor, product, BU) triplet has no active subscription produces an error."""
    mock_build_cache.return_value = _make_mock_cache()
    mock_find_sub.return_value = None  # no subscription found

    session = AsyncMock()
    rows = [_minimal_row()]

    validated, errors = await validate_user_assignment_rows(session, rows)

    assert len(validated) == 0
    sub_errors = [e for e in errors if "subscription" in e["error_message"].lower()]
    assert len(sub_errors) >= 1
    assert sub_errors[0]["error_type"] == "REFERENTIAL_INTEGRITY"


@patch("app.domains.ingestion.validators.user_assignments._find_existing_subscription", new_callable=AsyncMock)
@patch("app.domains.ingestion.validators.user_assignments._build_lookup_cache", new_callable=AsyncMock)
async def test_within_batch_dedup_produces_business_rule_error(mock_build_cache, mock_find_sub):
    """Two rows with the same (subscription_id, user_identifier) produce a BUSINESS_RULE error
    on the second row; the first row is accepted."""
    mock_build_cache.return_value = _make_mock_cache()

    mock_sub = MagicMock()
    mock_sub.subscription_id = SUBSCRIPTION_ID
    mock_find_sub.return_value = mock_sub

    session = AsyncMock()
    row_a = _minimal_row()
    row_b = _minimal_row(user_name="Duplicate User")  # same user_identifier, different name
    rows = [row_a, row_b]

    validated, errors = await validate_user_assignment_rows(session, rows)

    assert len(validated) == 1, "First row should be accepted"
    assert len(errors) >= 1
    dedup_errors = [e for e in errors if "Duplicate" in e["error_message"]]
    assert len(dedup_errors) == 1
    assert dedup_errors[0]["error_type"] == "BUSINESS_RULE"
    assert dedup_errors[0]["row_number"] == 2


# ─── CSV / xlsx Parsing Test ─────────────────────────────────────────────────


def test_xlsx_parse_headers_for_user_assignments():
    """parse_upload_bytes() reads USER_ASSIGNMENTS machine keys from Row 2, data from Row 4+."""
    headers = [
        "vendor_name", "product_name", "business_unit_name",
        "user_identifier", "user_name", "assigned_date",
    ]
    data = [
        ["Bloomberg", "Terminal", "Trading Desk", "john@example.com", "John Smith", "2025-01-15"],
        ["Bloomberg", "Terminal", "Trading Desk", "alice@example.com", "Alice Jones", "2025-03-01"],
    ]

    content = _build_xlsx(headers, data)
    rows, file_hash = parse_upload_bytes(content)

    assert len(rows) == 2
    assert rows[0]["vendor_name"] == "Bloomberg"
    assert rows[0]["product_name"] == "Terminal"
    assert rows[0]["business_unit_name"] == "Trading Desk"
    assert rows[0]["user_identifier"] == "john@example.com"
    assert rows[0]["user_name"] == "John Smith"
    assert rows[0]["assigned_date"] == "2025-01-15"
    assert rows[1]["user_identifier"] == "alice@example.com"
    assert len(file_hash) == 64  # SHA-256 hex digest
