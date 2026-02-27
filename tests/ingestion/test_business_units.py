"""Integration tests for the BUSINESS_UNITS ingestion loader and validator.

Covers:
  1. Valid CSV with root and child units creates BusinessUnit records with
     correct parent_unit_id resolved (DB-existing parent)
  2. Child unit referencing a parent defined earlier in the SAME file
     creates correct hierarchy (in-file cross-row parent resolution)
  3. Child unit referencing a non-existent parent produces REFERENTIAL_INTEGRITY error
  4. Invalid unit_type produces hard validation error
  5. APPEND skips existing BU (same unit_name), increments bu_skipped
  6. INCREMENTAL_UPDATE updates unit_type and unit_code of existing BU
  7. FULL_REPLACE with existing subscriptions raises BusinessRuleViolation
  8. FULL_REPLACE with no subscriptions soft-deletes all BUs and re-creates
  9. created_by is set on all created records
"""

import uuid
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.core.exceptions import BusinessRuleViolation
from app.domains.ingestion.loaders.business_units import _load_business_units
from app.domains.ingestion.row_models.business_units import ValidatedBusinessUnitRow
from app.domains.ingestion.validators.business_units import validate_business_unit_rows
from app.domains.tenants.models import BusinessUnit
from app.shared.enums import BusinessUnitType, IngestionMode

# ─── Deterministic test IDs ───────────────────────────────────────────────────

TENANT_ID = uuid.UUID(int=1)
USER_ID = uuid.UUID(int=2)
DIVISION_BU_ID = uuid.UUID(int=10)
DESK_BU_ID = uuid.UUID(int=11)
EXISTING_BU_ID = uuid.UUID(int=20)


# ─── Shared helpers ───────────────────────────────────────────────────────────


def _make_batch(mode: IngestionMode = IngestionMode.APPEND) -> MagicMock:
    batch = MagicMock()
    batch.tenant_id = TENANT_ID
    batch.ingestion_mode = mode
    return batch


def _make_row(**overrides: Any) -> ValidatedBusinessUnitRow:
    defaults: dict[str, Any] = dict(
        row_number=1,
        business_unit_id=DIVISION_BU_ID,
        unit_name="Trading Division",
        unit_type="DIVISION",
        unit_code="TRD",
        parent_unit_name=None,
        parent_unit_id=None,
    )
    defaults.update(overrides)
    return ValidatedBusinessUnitRow(**defaults)


def _make_session_no_existing() -> AsyncMock:
    """AsyncMock session with no pre-existing BusinessUnit records."""
    session = AsyncMock()

    execute_result = MagicMock()
    execute_result.scalars.return_value.first.return_value = None
    execute_result.scalars.return_value.all.return_value = []
    execute_result.scalar_one.return_value = 0
    session.execute = AsyncMock(return_value=execute_result)

    added: list = []

    def _add(obj):
        added.append(obj)

    session.add = MagicMock(side_effect=_add)
    session._added = added
    return session


# ─── Loader Tests ─────────────────────────────────────────────────────────────


@patch("app.domains.ingestion.loaders.business_units.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.business_units.model_to_dict", return_value={})
async def test_bu_created_by_populated(mock_model_to_dict, mock_audit):
    """BusinessUnit.created_by is set from user_id on creation."""
    session = _make_session_no_existing()
    batch = _make_batch()
    row = _make_row()

    result = await _load_business_units(session, [row], batch, USER_ID)

    bus = [o for o in session._added if isinstance(o, BusinessUnit)]
    assert len(bus) == 1, "Expected one BusinessUnit"
    assert bus[0].created_by == USER_ID
    assert bus[0].updated_by == USER_ID
    assert result["bu_created"] == 1
    assert result["bu_updated"] == 0
    assert result["bu_skipped"] == 0


@patch("app.domains.ingestion.loaders.business_units.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.business_units.model_to_dict", return_value={})
async def test_root_bu_fields_populated(mock_model_to_dict, mock_audit):
    """All columns are stored correctly on a root BusinessUnit."""
    session = _make_session_no_existing()
    batch = _make_batch()
    row = _make_row(
        business_unit_id=DIVISION_BU_ID,
        unit_name="Trading Division",
        unit_type="DIVISION",
        unit_code="TRD",
        parent_unit_name=None,
        parent_unit_id=None,
    )

    await _load_business_units(session, [row], batch, USER_ID)

    bu = next(o for o in session._added if isinstance(o, BusinessUnit))
    assert bu.tenant_id == TENANT_ID
    assert bu.business_unit_id == DIVISION_BU_ID
    assert bu.unit_name == "Trading Division"
    assert bu.unit_type == BusinessUnitType.DIVISION
    assert bu.unit_code == "TRD"
    assert bu.parent_unit_id is None
    assert bu.is_active is True
    assert bu.created_by == USER_ID


@patch("app.domains.ingestion.loaders.business_units.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.business_units.model_to_dict", return_value={})
async def test_child_bu_parent_unit_id_set(mock_model_to_dict, mock_audit):
    """Child BusinessUnit has parent_unit_id correctly set to the pre-resolved UUID."""
    session = _make_session_no_existing()
    batch = _make_batch()

    root_row = _make_row(
        row_number=1,
        business_unit_id=DIVISION_BU_ID,
        unit_name="Trading Division",
        unit_type="DIVISION",
        parent_unit_name=None,
        parent_unit_id=None,
    )
    child_row = _make_row(
        row_number=2,
        business_unit_id=DESK_BU_ID,
        unit_name="Energy Desk",
        unit_type="DESK",
        unit_code="TRD-ENE",
        parent_unit_name="Trading Division",
        parent_unit_id=DIVISION_BU_ID,  # resolved by validator
    )

    result = await _load_business_units(session, [root_row, child_row], batch, USER_ID)

    bus = [o for o in session._added if isinstance(o, BusinessUnit)]
    assert len(bus) == 2
    child = next(b for b in bus if b.unit_name == "Energy Desk")
    assert child.parent_unit_id == DIVISION_BU_ID
    assert result["bu_created"] == 2


@patch("app.domains.ingestion.loaders.business_units.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.business_units.model_to_dict", return_value={})
async def test_append_mode_skips_existing_bu(mock_model_to_dict, mock_audit):
    """APPEND mode: does not create a new record when unit_name already exists."""
    session = AsyncMock()

    existing_bu = MagicMock(spec=BusinessUnit)
    existing_bu.business_unit_id = EXISTING_BU_ID
    existing_bu.deleted_at = None

    find_result = MagicMock()
    find_result.scalars.return_value.first.return_value = existing_bu
    session.execute = AsyncMock(return_value=find_result)

    added: list = []
    session.add = MagicMock(side_effect=added.append)
    session._added = added

    batch = _make_batch(IngestionMode.APPEND)
    row = _make_row()

    result = await _load_business_units(session, [row], batch, USER_ID)

    new_bus = [o for o in session._added if isinstance(o, BusinessUnit)]
    assert len(new_bus) == 0, "APPEND should not create a new record"
    assert result["bu_skipped"] == 1
    assert result["bu_created"] == 0


@patch("app.domains.ingestion.loaders.business_units.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.business_units.model_to_dict", return_value={})
async def test_incremental_update_updates_existing_bu(mock_model_to_dict, mock_audit):
    """INCREMENTAL_UPDATE: updates unit_type, unit_code, parent_unit_id of existing BU."""
    session = AsyncMock()

    existing_bu = MagicMock(spec=BusinessUnit)
    existing_bu.business_unit_id = EXISTING_BU_ID
    existing_bu.deleted_at = None
    existing_bu.unit_type = BusinessUnitType.DEPARTMENT
    existing_bu.unit_code = "OLD"
    existing_bu.parent_unit_id = None
    existing_bu.updated_by = None

    find_result = MagicMock()
    find_result.scalars.return_value.first.return_value = existing_bu
    session.execute = AsyncMock(return_value=find_result)

    added: list = []
    session.add = MagicMock(side_effect=added.append)
    session._added = added

    batch = _make_batch(IngestionMode.INCREMENTAL_UPDATE)
    row = _make_row(unit_type="DIVISION", unit_code="NEW-CODE")

    result = await _load_business_units(session, [row], batch, USER_ID)

    new_bus = [o for o in session._added if isinstance(o, BusinessUnit)]
    assert len(new_bus) == 0, "INCREMENTAL_UPDATE should not create a new record"
    assert result["bu_updated"] == 1
    assert result["bu_created"] == 0

    assert existing_bu.unit_type == BusinessUnitType.DIVISION
    assert existing_bu.unit_code == "NEW-CODE"
    assert existing_bu.updated_by == USER_ID


@patch("app.domains.ingestion.loaders.business_units.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.business_units.model_to_dict", return_value={})
async def test_full_replace_blocked_when_subscriptions_exist(mock_model_to_dict, mock_audit):
    """FULL_REPLACE raises BusinessRuleViolation when active subscriptions exist."""
    session = AsyncMock()

    # Subscription count check returns 2 (subscriptions exist)
    count_result = MagicMock()
    count_result.scalar_one.return_value = 2
    session.execute = AsyncMock(return_value=count_result)
    session.add = MagicMock()

    batch = _make_batch(IngestionMode.FULL_REPLACE)
    row = _make_row()

    with pytest.raises(BusinessRuleViolation) as exc_info:
        await _load_business_units(session, [row], batch, USER_ID)

    assert "BUSINESS_UNITS-FULL-REPLACE-BLOCKED" in str(exc_info.value)


@patch("app.domains.ingestion.loaders.business_units.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.business_units.model_to_dict", return_value={})
async def test_full_replace_soft_deletes_then_recreates(mock_model_to_dict, mock_audit):
    """FULL_REPLACE: soft-deletes existing BUs and inserts fresh records."""
    session = AsyncMock()

    existing_bu = MagicMock(spec=BusinessUnit)
    existing_bu.business_unit_id = EXISTING_BU_ID
    existing_bu.deleted_at = None
    existing_bu.updated_by = None

    # Call 1: subscription count → 0 (safe to replace)
    count_result = MagicMock()
    count_result.scalar_one.return_value = 0
    # Call 2: fetch existing BUs to soft-delete → one existing BU
    bu_list_result = MagicMock()
    bu_list_result.scalars.return_value.all.return_value = [existing_bu]
    session.execute = AsyncMock(side_effect=[count_result, bu_list_result])

    added: list = []
    session.add = MagicMock(side_effect=added.append)
    session._added = added

    batch = _make_batch(IngestionMode.FULL_REPLACE)
    row = _make_row()

    result = await _load_business_units(session, [row], batch, USER_ID)

    # Existing BU was soft-deleted
    assert existing_bu.deleted_at is not None, "Existing BU should be soft-deleted"
    assert existing_bu.updated_by == USER_ID

    # New BU inserted with fresh UUID (not EXISTING_BU_ID)
    new_bus = [o for o in session._added if isinstance(o, BusinessUnit)]
    assert len(new_bus) == 1
    assert new_bus[0].business_unit_id != EXISTING_BU_ID, "Fresh UUID must differ from old PK"
    assert result["bu_created"] == 1


@patch("app.domains.ingestion.loaders.business_units.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.business_units.model_to_dict", return_value={})
async def test_full_replace_parent_resolution_within_file(mock_model_to_dict, mock_audit):
    """FULL_REPLACE: child's parent_unit_id is resolved from the freshly created root."""
    session = AsyncMock()

    count_result = MagicMock()
    count_result.scalar_one.return_value = 0
    bu_list_result = MagicMock()
    bu_list_result.scalars.return_value.all.return_value = []
    session.execute = AsyncMock(side_effect=[count_result, bu_list_result])

    added: list = []
    session.add = MagicMock(side_effect=added.append)
    session._added = added

    batch = _make_batch(IngestionMode.FULL_REPLACE)
    root_row = _make_row(
        row_number=1,
        unit_name="Trading Division",
        unit_type="DIVISION",
        parent_unit_name=None,
        parent_unit_id=None,
    )
    child_row = _make_row(
        row_number=2,
        business_unit_id=DESK_BU_ID,
        unit_name="Energy Desk",
        unit_type="DESK",
        parent_unit_name="Trading Division",
        parent_unit_id=DIVISION_BU_ID,  # validator-assigned; loader will re-resolve
    )

    result = await _load_business_units(session, [root_row, child_row], batch, USER_ID)

    bus = [o for o in session._added if isinstance(o, BusinessUnit)]
    assert len(bus) == 2, "Both root and child should be created"
    root_bu = next(b for b in bus if b.unit_name == "Trading Division")
    child_bu = next(b for b in bus if b.unit_name == "Energy Desk")
    # Child's parent_unit_id must match the freshly assigned UUID of the root
    assert child_bu.parent_unit_id == root_bu.business_unit_id
    assert result["bu_created"] == 2


# ─── Validator Tests ──────────────────────────────────────────────────────────


def _make_mock_cache(existing_bus: dict | None = None) -> MagicMock:
    """Mock _LookupCache with optional pre-loaded business units."""
    cache = MagicMock()
    cache.business_units = existing_bus or {}
    return cache


def _minimal_row(**overrides) -> dict:
    """Return the minimum required fields for a BUSINESS_UNITS CSV row."""
    base = {
        "unit_name": "Trading Division",
        "unit_type": "DIVISION",
    }
    base.update(overrides)
    return base


@patch("app.domains.ingestion.validators.business_units._build_lookup_cache", new_callable=AsyncMock)
async def test_valid_root_row_produces_validated_bu(mock_build_cache):
    """A fully valid root row produces a ValidatedBusinessUnitRow with no parent_unit_id."""
    mock_build_cache.return_value = _make_mock_cache()

    session = AsyncMock()
    rows = [_minimal_row(unit_code="TRD")]

    validated, errors = await validate_business_unit_rows(session, rows)

    assert len(validated) == 1
    assert len(errors) == 0
    assert validated[0].unit_name == "Trading Division"
    assert validated[0].unit_type == "DIVISION"
    assert validated[0].unit_code == "TRD"
    assert validated[0].parent_unit_id is None
    assert validated[0].business_unit_id is not None


@patch("app.domains.ingestion.validators.business_units._build_lookup_cache", new_callable=AsyncMock)
async def test_in_file_parent_resolved_from_earlier_row(mock_build_cache):
    """Child row references a parent defined earlier in the same file — parent_unit_id resolved."""
    mock_build_cache.return_value = _make_mock_cache()  # empty DB

    session = AsyncMock()
    rows = [
        _minimal_row(unit_name="Trading Division", unit_type="DIVISION"),
        _minimal_row(unit_name="Energy Desk", unit_type="DESK", parent_unit_name="Trading Division"),
    ]

    validated, errors = await validate_business_unit_rows(session, rows)

    assert len(errors) == 0
    assert len(validated) == 2

    parent_row = next(v for v in validated if v.unit_name == "Trading Division")
    child_row = next(v for v in validated if v.unit_name == "Energy Desk")

    assert child_row.parent_unit_id == parent_row.business_unit_id
    assert child_row.parent_unit_name == "Trading Division"


@patch("app.domains.ingestion.validators.business_units._build_lookup_cache", new_callable=AsyncMock)
async def test_db_existing_parent_resolved(mock_build_cache):
    """Parent that already exists in DB is resolved via the cache."""
    existing_bu = MagicMock()
    existing_bu.business_unit_id = DIVISION_BU_ID
    mock_build_cache.return_value = _make_mock_cache(
        existing_bus={"trading division": existing_bu}
    )

    session = AsyncMock()
    rows = [_minimal_row(unit_name="Energy Desk", unit_type="DESK", parent_unit_name="Trading Division")]

    validated, errors = await validate_business_unit_rows(session, rows)

    assert len(errors) == 0
    assert len(validated) == 1
    assert validated[0].parent_unit_id == DIVISION_BU_ID


@patch("app.domains.ingestion.validators.business_units._build_lookup_cache", new_callable=AsyncMock)
async def test_unknown_parent_produces_referential_integrity_error(mock_build_cache):
    """A row referencing a non-existent parent produces REFERENTIAL_INTEGRITY error."""
    mock_build_cache.return_value = _make_mock_cache()  # empty DB, no prior rows

    session = AsyncMock()
    rows = [_minimal_row(unit_name="Energy Desk", unit_type="DESK", parent_unit_name="Ghost Division")]

    validated, errors = await validate_business_unit_rows(session, rows)

    assert len(validated) == 0
    parent_errors = [e for e in errors if e["field_name"] == "parent_unit_name"]
    assert len(parent_errors) == 1
    assert parent_errors[0]["error_type"] == "REFERENTIAL_INTEGRITY"
    assert "Ghost Division" in parent_errors[0]["error_message"]


@patch("app.domains.ingestion.validators.business_units._build_lookup_cache", new_callable=AsyncMock)
async def test_invalid_unit_type_produces_validation_error(mock_build_cache):
    """A row with an invalid unit_type produces a VALIDATION error."""
    mock_build_cache.return_value = _make_mock_cache()

    session = AsyncMock()
    rows = [_minimal_row(unit_type="GALAXY")]

    validated, errors = await validate_business_unit_rows(session, rows)

    assert len(validated) == 0
    type_errors = [e for e in errors if e["field_name"] == "unit_type"]
    assert len(type_errors) == 1
    assert type_errors[0]["error_type"] == "VALIDATION"


@patch("app.domains.ingestion.validators.business_units._build_lookup_cache", new_callable=AsyncMock)
async def test_missing_unit_name_produces_required_error(mock_build_cache):
    """A row with an empty unit_name produces a REQUIRED error."""
    mock_build_cache.return_value = _make_mock_cache()

    session = AsyncMock()
    rows = [{"unit_name": "", "unit_type": "DIVISION"}]

    validated, errors = await validate_business_unit_rows(session, rows)

    assert len(validated) == 0
    name_errors = [e for e in errors if e["field_name"] == "unit_name"]
    assert len(name_errors) == 1
    assert name_errors[0]["error_type"] == "REQUIRED"


@patch("app.domains.ingestion.validators.business_units._build_lookup_cache", new_callable=AsyncMock)
async def test_existing_db_bu_gets_existing_uuid(mock_build_cache):
    """A BU already in DB gets its existing UUID (not a fresh pre-generated one)."""
    existing_bu = MagicMock()
    existing_bu.business_unit_id = EXISTING_BU_ID
    mock_build_cache.return_value = _make_mock_cache(
        existing_bus={"trading division": existing_bu}
    )

    session = AsyncMock()
    rows = [_minimal_row(unit_name="Trading Division", unit_type="DIVISION")]

    validated, errors = await validate_business_unit_rows(session, rows)

    assert len(errors) == 0
    assert validated[0].business_unit_id == EXISTING_BU_ID
