"""Integration tests for the VENDOR_NOTES ingestion loader.

Verifies that after loading a minimal valid row through the pipeline:
  - TenantVendorNote is created with created_by populated (Fix 1)
  - All non-nullable columns are not None
  - created_by is nullable=False on this model — a DB-level enforcement
"""

import uuid
from unittest.mock import AsyncMock, MagicMock, patch

from app.domains.ingestion.loaders.vendor_notes import _load_vendor_notes
from app.domains.ingestion.row_models.vendor_notes import ValidatedVendorNoteRow
from app.domains.vendors.models import TenantVendorNote
from app.shared.enums import IngestionMode

# ─── Deterministic test IDs ───────────────────────────────────────────────────

TENANT_ID = uuid.UUID(int=1)
USER_ID = uuid.UUID(int=2)
VENDOR_ID = uuid.UUID(int=3)


# ─── Helpers ─────────────────────────────────────────────────────────────────


def _make_batch() -> MagicMock:
    batch = MagicMock()
    batch.tenant_id = TENANT_ID
    batch.ingestion_mode = IngestionMode.APPEND
    return batch


def _make_session() -> AsyncMock:
    session = AsyncMock()
    added: list = []

    def _add(obj):
        if isinstance(obj, TenantVendorNote) and not getattr(obj, "note_id", None):
            obj.note_id = uuid.uuid4()
        added.append(obj)

    # In Python 3.13+, AsyncMock child attributes are AsyncMock by default.
    # session.add() is synchronous in real AsyncSession, so use an explicit
    # MagicMock so the side_effect fires without an await.
    session.add = MagicMock(side_effect=_add)
    session._added = added

    # In Python 3.13+, session.execute.return_value is AsyncMock by default,
    # making .scalars() return a coroutine instead of a MagicMock (causing
    # AttributeError: 'coroutine' object has no attribute 'first').
    # Explicitly wire execute → MagicMock with the expected chain.
    execute_result = MagicMock()
    execute_result.scalars.return_value.first.return_value = None
    execute_result.scalars.return_value.all.return_value = []
    session.execute = AsyncMock(return_value=execute_result)

    return session


def _make_row(**overrides) -> ValidatedVendorNoteRow:
    defaults = dict(
        row_number=1,
        vendor_name="TestVendor",
        vendor_id=VENDOR_ID,
        note_type="GENERAL",
        note_content="Test vendor note content.",
    )
    defaults.update(overrides)
    return ValidatedVendorNoteRow(**defaults)


# ─── Tests ───────────────────────────────────────────────────────────────────


@patch("app.domains.ingestion.loaders.vendor_notes.write_audit_log", new_callable=AsyncMock)
async def test_vendor_note_created_by_populated(mock_audit):
    """TenantVendorNote has created_by set to the ingesting user (Fix 1).

    Note: created_by is nullable=False on TenantVendorNote — the strongest
    possible enforcement. This test would also fail at the DB level without Fix 1.
    """
    session = _make_session()
    batch = _make_batch()
    row = _make_row()

    await _load_vendor_notes(session, [row], batch, USER_ID)

    notes = [o for o in session._added if isinstance(o, TenantVendorNote)]
    assert len(notes) == 1, "Expected one TenantVendorNote"
    assert notes[0].created_by == USER_ID, "TenantVendorNote.created_by not set"


@patch("app.domains.ingestion.loaders.vendor_notes.write_audit_log", new_callable=AsyncMock)
async def test_vendor_note_non_nullable_columns_populated(mock_audit):
    """All explicitly-set non-nullable columns have values after loading."""
    session = _make_session()
    batch = _make_batch()
    row = _make_row()

    await _load_vendor_notes(session, [row], batch, USER_ID)

    notes = [o for o in session._added if isinstance(o, TenantVendorNote)]
    assert len(notes) == 1
    n = notes[0]

    assert n.tenant_id == TENANT_ID
    assert n.vendor_id == VENDOR_ID
    assert n.note_type is not None
    assert n.note_content == "Test vendor note content."


@patch("app.domains.ingestion.loaders.vendor_notes.write_audit_log", new_callable=AsyncMock)
async def test_vendor_note_multiple_rows_all_created(mock_audit):
    """Each valid row produces exactly one TenantVendorNote."""
    session = _make_session()
    batch = _make_batch()
    rows = [
        _make_row(row_number=1, note_content="First note"),
        _make_row(row_number=2, note_content="Second note", note_type="NEGOTIATION_HISTORY"),
    ]

    result = await _load_vendor_notes(session, rows, batch, USER_ID)

    notes = [o for o in session._added if isinstance(o, TenantVendorNote)]
    assert len(notes) == 2
    assert result["notes_created"] == 2
    assert all(n.created_by == USER_ID for n in notes)
