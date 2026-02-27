"""Validation logic for VENDOR_NOTES template rows."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.ingestion.row_models.vendor_notes import ValidatedVendorNoteRow
from app.domains.ingestion.validators.base import (
    _LookupCache,
    _add_error,
    _build_lookup_cache,
)
from app.shared.enums import VendorNoteType

_VALID_NOTE_TYPES = frozenset(e.value for e in VendorNoteType)


def _validate_vendor_notes_row(
    row: dict[str, str],
    row_number: int,
    cache: _LookupCache,
    errors: list[dict],
) -> ValidatedVendorNoteRow | None:
    """Validate a single vendor notes row."""
    row_errors_before = len(errors)
    validated: dict = {"row_number": row_number}

    # vendor_name (required)
    vendor_name = row.get("vendor_name", "").strip()
    if not vendor_name:
        _add_error(errors, row_number, "vendor_name", "REQUIRED",
                   "Non-empty text", "", "vendor_name is required")
    else:
        vendor, suggestion = cache.find_vendor(vendor_name)
        if not vendor:
            hint = f" Did you mean '{suggestion}'?" if suggestion else ""
            _add_error(errors, row_number, "vendor_name", "REFERENTIAL_INTEGRITY",
                       "Existing vendor name or alias", vendor_name,
                       f"Vendor '{vendor_name}' not found.{hint}")
        else:
            validated["vendor_name"] = vendor.vendor_name
            validated["vendor_id"] = str(vendor.vendor_id)

    # note_type (required, enum)
    note_type = row.get("note_type", "").strip().upper()
    if not note_type:
        _add_error(errors, row_number, "note_type", "REQUIRED",
                   f"One of: {', '.join(sorted(_VALID_NOTE_TYPES))}", "",
                   "note_type is required")
    elif note_type not in _VALID_NOTE_TYPES:
        _add_error(errors, row_number, "note_type", "VALIDATION",
                   f"One of: {', '.join(sorted(_VALID_NOTE_TYPES))}", note_type,
                   f"Invalid note_type: '{note_type}'")
    else:
        validated["note_type"] = note_type

    # note_content (required)
    content = row.get("note_content", "").strip()
    if not content:
        _add_error(errors, row_number, "note_content", "REQUIRED",
                   "Non-empty text", "", "note_content is required")
    else:
        validated["note_content"] = content

    if len(errors) > row_errors_before:
        return None
    return ValidatedVendorNoteRow(**validated)


# ─── Public API ───────────────────────────────────────────────────────────────


async def validate_vendor_notes_rows(
    session: AsyncSession,
    rows: list[dict[str, str]],
) -> tuple[list[ValidatedVendorNoteRow], list[dict]]:
    """Validate all vendor notes rows."""
    cache = await _build_lookup_cache(session)
    validated_rows: list[ValidatedVendorNoteRow] = []
    errors: list[dict] = []
    for idx, row in enumerate(rows):
        result = _validate_vendor_notes_row(row, idx + 1, cache, errors)
        if result is not None:
            validated_rows.append(result)
    return validated_rows, errors
