"""Integration tests for the VENDOR_CONTACTS ingestion loader and validator.

Covers:
  - VendorContact created with correct fields including created_by
  - APPEND mode: skips existing (vendor_id, contact_email) pairs
  - INCREMENTAL_UPDATE mode: updates mutable fields on existing records
  - FULL_REPLACE mode: soft-deletes all existing contacts for vendor, then inserts fresh
  - is_primary conflict: auto-demotes existing primary before creating new primary
  - is_primary conflict: auto-demotes existing primary during INCREMENTAL_UPDATE
  - Validator: unknown vendor → REFERENTIAL_INTEGRITY error
  - Validator: invalid contact_role → VALIDATION error
  - Validator: invalid is_primary boolean → FORMAT error
  - Validator: invalid contact_email format → FORMAT error
"""

import uuid
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

from app.domains.ingestion.loaders.vendor_contacts import _load_vendor_contacts
from app.domains.ingestion.row_models.vendor_contacts import ValidatedVendorContactRow
from app.domains.ingestion.validators.vendor_contacts import validate_vendor_contact_rows
from app.domains.vendors.models import VendorContact
from app.shared.enums import ContactRole, IngestionMode

# ─── Deterministic test IDs ───────────────────────────────────────────────────

TENANT_ID = uuid.UUID(int=1)
USER_ID = uuid.UUID(int=2)
VENDOR_ID = uuid.UUID(int=3)
CONTACT_ID = uuid.UUID(int=7)
EXISTING_PRIMARY_ID = uuid.UUID(int=8)


# ─── Shared helpers ───────────────────────────────────────────────────────────


def _make_batch(mode: IngestionMode = IngestionMode.APPEND) -> MagicMock:
    batch = MagicMock()
    batch.tenant_id = TENANT_ID
    batch.ingestion_mode = mode
    return batch


def _make_row(**overrides: Any) -> ValidatedVendorContactRow:
    defaults: dict[str, Any] = dict(
        row_number=1,
        vendor_name="TestVendor",
        vendor_id=VENDOR_ID,
        contact_name="Sarah Chen",
        contact_role="ACCOUNT_MANAGER",
        contact_email="sarah.chen@bloomberg.com",
        is_primary=False,
    )
    defaults.update(overrides)
    return ValidatedVendorContactRow(**defaults)


def _make_session_no_existing() -> AsyncMock:
    """AsyncMock session with no pre-existing VendorContact records."""
    session = AsyncMock()

    execute_result = MagicMock()
    execute_result.scalars.return_value.first.return_value = None
    execute_result.scalars.return_value.all.return_value = []
    session.execute = AsyncMock(return_value=execute_result)

    added: list = []

    def _add(obj):
        if isinstance(obj, VendorContact) and not getattr(obj, "contact_id", None):
            obj.contact_id = uuid.uuid4()
        added.append(obj)

    session.add = MagicMock(side_effect=_add)
    session._added = added
    return session


# ─── Loader Tests ─────────────────────────────────────────────────────────────


@patch("app.domains.ingestion.loaders.vendor_contacts.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.vendor_contacts.model_to_dict", return_value={})
async def test_contact_created_by_populated(mock_model_to_dict, mock_audit):
    """VendorContact.created_by is set from user_id."""
    session = _make_session_no_existing()
    batch = _make_batch()
    row = _make_row()

    result = await _load_vendor_contacts(session, [row], batch, USER_ID)

    contacts = [o for o in session._added if isinstance(o, VendorContact)]
    assert len(contacts) == 1, "Expected one VendorContact"
    assert contacts[0].created_by == USER_ID
    assert result["vendor_contacts_created"] == 1
    assert result["vendor_contacts_updated"] == 0
    assert result["vendor_contacts_skipped"] == 0


@patch("app.domains.ingestion.loaders.vendor_contacts.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.vendor_contacts.model_to_dict", return_value={})
async def test_contact_fields_populated(mock_model_to_dict, mock_audit):
    """All explicitly-set columns are stored correctly on the created contact."""
    session = _make_session_no_existing()
    batch = _make_batch()
    row = _make_row(
        contact_title="Senior Account Manager",
        contact_phone="+44 20 7392 6300",
        is_primary=False,
        notes="Primary negotiation contact",
    )

    await _load_vendor_contacts(session, [row], batch, USER_ID)

    c = next(o for o in session._added if isinstance(o, VendorContact))
    assert c.tenant_id == TENANT_ID
    assert c.vendor_id == VENDOR_ID
    assert c.contact_name == "Sarah Chen"
    assert c.contact_role == ContactRole.ACCOUNT_MANAGER
    assert c.contact_title == "Senior Account Manager"
    assert c.contact_email == "sarah.chen@bloomberg.com"
    assert c.contact_phone == "+44 20 7392 6300"
    assert c.is_primary is False
    assert c.notes == "Primary negotiation contact"
    assert c.created_by == USER_ID


@patch("app.domains.ingestion.loaders.vendor_contacts.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.vendor_contacts.model_to_dict", return_value={})
async def test_append_mode_skips_existing(mock_model_to_dict, mock_audit):
    """APPEND mode: does not create a new record when (vendor_id, contact_email) exists."""
    session = AsyncMock()

    existing_contact = MagicMock(spec=VendorContact)
    existing_contact.contact_id = CONTACT_ID
    existing_contact.deleted_at = None
    check_result = MagicMock()
    check_result.scalars.return_value.first.return_value = existing_contact
    session.execute = AsyncMock(return_value=check_result)

    added: list = []
    session.add = MagicMock(side_effect=added.append)
    session._added = added

    batch = _make_batch(IngestionMode.APPEND)
    row = _make_row()

    result = await _load_vendor_contacts(session, [row], batch, USER_ID)

    new_contacts = [o for o in session._added if isinstance(o, VendorContact)]
    assert len(new_contacts) == 0, "APPEND should not create a new record"
    assert result["vendor_contacts_skipped"] == 1
    assert result["vendor_contacts_created"] == 0


@patch("app.domains.ingestion.loaders.vendor_contacts.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.vendor_contacts.model_to_dict", return_value={})
async def test_incremental_update_updates_mutable_fields(mock_model_to_dict, mock_audit):
    """INCREMENTAL_UPDATE: updates mutable fields; does not create a new record."""
    session = AsyncMock()

    existing_contact = MagicMock(spec=VendorContact)
    existing_contact.contact_id = CONTACT_ID
    existing_contact.deleted_at = None
    existing_contact.contact_name = "Old Name"
    existing_contact.contact_title = None
    existing_contact.contact_phone = None
    existing_contact.contact_role = ContactRole.SUPPORT
    existing_contact.notes = None
    existing_contact.is_primary = False
    existing_contact.updated_by = None

    check_result = MagicMock()
    check_result.scalars.return_value.first.return_value = existing_contact
    session.execute = AsyncMock(return_value=check_result)

    added: list = []
    session.add = MagicMock(side_effect=added.append)
    session._added = added

    batch = _make_batch(IngestionMode.INCREMENTAL_UPDATE)
    row = _make_row(
        contact_name="Updated Name",
        contact_title="Director",
        contact_role="SALES_DIRECTOR",
        notes="Updated notes",
    )

    result = await _load_vendor_contacts(session, [row], batch, USER_ID)

    new_contacts = [o for o in session._added if isinstance(o, VendorContact)]
    assert len(new_contacts) == 0, "INCREMENTAL_UPDATE should not create a new record"
    assert result["vendor_contacts_updated"] == 1
    assert result["vendor_contacts_created"] == 0

    assert existing_contact.contact_name == "Updated Name"
    assert existing_contact.contact_title == "Director"
    assert existing_contact.contact_role == ContactRole.SALES_DIRECTOR
    assert existing_contact.notes == "Updated notes"
    assert existing_contact.updated_by == USER_ID


@patch("app.domains.ingestion.loaders.vendor_contacts.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.vendor_contacts.model_to_dict", return_value={})
async def test_full_replace_soft_deletes_then_inserts(mock_model_to_dict, mock_audit):
    """FULL_REPLACE: soft-deletes all existing contacts for vendor, then inserts fresh."""
    session = AsyncMock()

    existing_contact = MagicMock(spec=VendorContact)
    existing_contact.contact_id = CONTACT_ID
    existing_contact.deleted_at = None
    existing_contact.updated_by = None

    # First execute: FULL_REPLACE clearing → returns existing contacts
    clear_result = MagicMock()
    clear_result.scalars.return_value.all.return_value = [existing_contact]
    # Second execute: duplicate check after clearing → none found
    check_result = MagicMock()
    check_result.scalars.return_value.first.return_value = None
    session.execute = AsyncMock(side_effect=[clear_result, check_result])

    added: list = []

    def _add(obj):
        if isinstance(obj, VendorContact) and not getattr(obj, "contact_id", None):
            obj.contact_id = uuid.uuid4()
        added.append(obj)

    session.add = MagicMock(side_effect=_add)
    session._added = added

    batch = _make_batch(IngestionMode.FULL_REPLACE)
    row = _make_row()

    result = await _load_vendor_contacts(session, [row], batch, USER_ID)

    assert existing_contact.deleted_at is not None, "Existing contact should be soft-deleted"
    assert existing_contact.updated_by == USER_ID

    new_contacts = [o for o in session._added if isinstance(o, VendorContact)]
    assert len(new_contacts) == 1, "Expected one new VendorContact"
    assert result["vendor_contacts_created"] == 1
    assert result["vendor_contacts_skipped"] == 0


@patch("app.domains.ingestion.loaders.vendor_contacts.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.vendor_contacts.model_to_dict", return_value={})
async def test_is_primary_conflict_demotes_existing_primary(mock_model_to_dict, mock_audit):
    """When is_primary=True, the existing primary contact is auto-demoted before creating."""
    session = AsyncMock()

    existing_primary = MagicMock(spec=VendorContact)
    existing_primary.contact_id = EXISTING_PRIMARY_ID
    existing_primary.is_primary = True
    existing_primary.updated_by = None

    # First execute: check for existing (vendor_id, email) → none found (new contact)
    no_existing_result = MagicMock()
    no_existing_result.scalars.return_value.first.return_value = None
    # Second execute: _demote_existing_primary query → returns the existing primary
    demote_result = MagicMock()
    demote_result.scalars.return_value.first.return_value = existing_primary
    session.execute = AsyncMock(side_effect=[no_existing_result, demote_result])

    added: list = []

    def _add(obj):
        if isinstance(obj, VendorContact) and not getattr(obj, "contact_id", None):
            obj.contact_id = uuid.uuid4()
        added.append(obj)

    session.add = MagicMock(side_effect=_add)
    session._added = added

    batch = _make_batch(IngestionMode.APPEND)
    row = _make_row(is_primary=True)

    result = await _load_vendor_contacts(session, [row], batch, USER_ID)

    # Existing primary was demoted
    assert existing_primary.is_primary is False, "Existing primary should be demoted"
    assert existing_primary.updated_by == USER_ID

    # New contact created with is_primary=True
    new_contacts = [o for o in session._added if isinstance(o, VendorContact)]
    assert len(new_contacts) == 1
    assert new_contacts[0].is_primary is True
    assert result["vendor_contacts_created"] == 1


@patch("app.domains.ingestion.loaders.vendor_contacts.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.vendor_contacts.model_to_dict", return_value={})
async def test_is_primary_conflict_demotes_during_incremental_update(mock_model_to_dict, mock_audit):
    """INCREMENTAL_UPDATE: if is_primary changes to True, demotes the existing primary."""
    session = AsyncMock()

    # The contact being updated (not currently primary)
    existing_contact = MagicMock(spec=VendorContact)
    existing_contact.contact_id = CONTACT_ID
    existing_contact.deleted_at = None
    existing_contact.is_primary = False
    existing_contact.contact_name = "Sarah Chen"
    existing_contact.contact_title = None
    existing_contact.contact_phone = None
    existing_contact.contact_role = ContactRole.ACCOUNT_MANAGER
    existing_contact.notes = None
    existing_contact.updated_by = None

    # Some other contact that is currently primary
    other_primary = MagicMock(spec=VendorContact)
    other_primary.contact_id = EXISTING_PRIMARY_ID
    other_primary.is_primary = True
    other_primary.updated_by = None

    find_existing_result = MagicMock()
    find_existing_result.scalars.return_value.first.return_value = existing_contact

    demote_result = MagicMock()
    demote_result.scalars.return_value.first.return_value = other_primary

    session.execute = AsyncMock(side_effect=[find_existing_result, demote_result])
    session.add = MagicMock()
    session._added = []

    batch = _make_batch(IngestionMode.INCREMENTAL_UPDATE)
    row = _make_row(is_primary=True)

    result = await _load_vendor_contacts(session, [row], batch, USER_ID)

    # Other primary was demoted
    assert other_primary.is_primary is False
    assert other_primary.updated_by == USER_ID

    # The target contact was updated to is_primary=True
    assert existing_contact.is_primary is True
    assert result["vendor_contacts_updated"] == 1


# ─── Validator Tests ──────────────────────────────────────────────────────────


def _make_mock_cache(vendor_id: uuid.UUID = VENDOR_ID) -> MagicMock:
    """Mock _LookupCache with a resolvable vendor."""
    mock_vendor = MagicMock()
    mock_vendor.vendor_id = vendor_id
    mock_vendor.vendor_name = "TestVendor"

    cache = MagicMock()
    cache.find_vendor.return_value = (mock_vendor, None)
    return cache


def _minimal_row(**overrides) -> dict:
    """Return the minimum required fields for a VENDOR_CONTACTS CSV row."""
    base = {
        "vendor_name": "TestVendor",
        "contact_name": "Sarah Chen",
        "contact_role": "ACCOUNT_MANAGER",
    }
    base.update(overrides)
    return base


@patch("app.domains.ingestion.validators.vendor_contacts._build_lookup_cache", new_callable=AsyncMock)
async def test_unknown_vendor_produces_referential_integrity_error(mock_build_cache):
    """A row with an unrecognised vendor_name produces a REFERENTIAL_INTEGRITY error."""
    cache = MagicMock()
    cache.find_vendor.return_value = (None, "Bloomberg")
    mock_build_cache.return_value = cache

    session = AsyncMock()
    rows = [_minimal_row(vendor_name="UnknownVendor")]

    validated, errors = await validate_vendor_contact_rows(session, rows)

    assert len(validated) == 0
    vendor_errors = [e for e in errors if e["field_name"] == "vendor_name"]
    assert len(vendor_errors) == 1
    assert vendor_errors[0]["error_type"] == "REFERENTIAL_INTEGRITY"


@patch("app.domains.ingestion.validators.vendor_contacts._build_lookup_cache", new_callable=AsyncMock)
async def test_invalid_contact_role_produces_validation_error(mock_build_cache):
    """A row with an invalid contact_role produces a VALIDATION error."""
    mock_build_cache.return_value = _make_mock_cache()

    session = AsyncMock()
    rows = [_minimal_row(contact_role="UNKNOWN_ROLE")]

    validated, errors = await validate_vendor_contact_rows(session, rows)

    assert len(validated) == 0
    role_errors = [e for e in errors if e["field_name"] == "contact_role"]
    assert len(role_errors) == 1
    assert role_errors[0]["error_type"] == "VALIDATION"


@patch("app.domains.ingestion.validators.vendor_contacts._build_lookup_cache", new_callable=AsyncMock)
async def test_invalid_email_format_produces_format_error(mock_build_cache):
    """A row with an invalid contact_email produces a FORMAT error."""
    mock_build_cache.return_value = _make_mock_cache()

    session = AsyncMock()
    rows = [_minimal_row(contact_email="not-an-email")]

    validated, errors = await validate_vendor_contact_rows(session, rows)

    assert len(validated) == 0
    email_errors = [e for e in errors if e["field_name"] == "contact_email"]
    assert len(email_errors) == 1
    assert email_errors[0]["error_type"] == "FORMAT"


@patch("app.domains.ingestion.validators.vendor_contacts._build_lookup_cache", new_callable=AsyncMock)
async def test_invalid_is_primary_produces_format_error(mock_build_cache):
    """A row with an invalid is_primary value produces a FORMAT error."""
    mock_build_cache.return_value = _make_mock_cache()

    session = AsyncMock()
    rows = [_minimal_row(is_primary="MAYBE")]

    validated, errors = await validate_vendor_contact_rows(session, rows)

    assert len(validated) == 0
    primary_errors = [e for e in errors if e["field_name"] == "is_primary"]
    assert len(primary_errors) == 1
    assert primary_errors[0]["error_type"] == "FORMAT"


@patch("app.domains.ingestion.validators.vendor_contacts._build_lookup_cache", new_callable=AsyncMock)
async def test_valid_row_produces_validated_contact(mock_build_cache):
    """A fully valid row produces a ValidatedVendorContactRow with resolved vendor_id."""
    mock_build_cache.return_value = _make_mock_cache()

    session = AsyncMock()
    rows = [
        _minimal_row(
            contact_email="sarah@bloomberg.com",
            contact_title="Senior AM",
            contact_phone="+44 20 7392 6300",
            is_primary="TRUE",
            notes="Primary contact",
        )
    ]

    validated, errors = await validate_vendor_contact_rows(session, rows)

    assert len(validated) == 1
    assert len(errors) == 0
    assert validated[0].vendor_id == VENDOR_ID
    assert validated[0].contact_name == "Sarah Chen"
    assert validated[0].contact_role == "ACCOUNT_MANAGER"
    assert validated[0].contact_email == "sarah@bloomberg.com"
    assert validated[0].is_primary is True
