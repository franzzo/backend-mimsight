"""Validation logic for VENDOR_CONTACTS template rows."""

import re

from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.ingestion.row_models.vendor_contacts import ValidatedVendorContactRow
from app.domains.ingestion.validators.base import (
    _LookupCache,
    _add_error,
    _build_lookup_cache,
    _parse_bool,
)
from app.shared.enums import ContactRole

_VALID_CONTACT_ROLES = frozenset(e.value for e in ContactRole)
_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _validate_vendor_contact_row(
    row: dict[str, str],
    row_number: int,
    cache: _LookupCache,
    errors: list[dict],
) -> ValidatedVendorContactRow | None:
    """Validate a single vendor contact row.

    Returns ValidatedVendorContactRow with resolved vendor_id if valid,
    None if validation errors were found.
    """
    row_errors_before = len(errors)
    validated: dict = {"row_number": row_number}

    # ── Required: vendor_name ────────────────────────────────────────────
    vendor_name = row.get("vendor_name", "").strip()
    if not vendor_name:
        _add_error(
            errors, row_number, "vendor_name", "REQUIRED",
            "Non-empty text", "", "vendor_name is required",
        )
    else:
        vendor, suggestion = cache.find_vendor(vendor_name)
        if not vendor:
            hint = f" Did you mean '{suggestion}'?" if suggestion else ""
            _add_error(
                errors, row_number, "vendor_name", "REFERENTIAL_INTEGRITY",
                "Existing vendor name or alias", vendor_name,
                f"Vendor '{vendor_name}' not found.{hint}",
            )
        else:
            validated["vendor_name"] = vendor.vendor_name
            validated["vendor_id"] = str(vendor.vendor_id)

    # ── Required: contact_name ───────────────────────────────────────────
    contact_name = row.get("contact_name", "").strip()
    if not contact_name:
        _add_error(
            errors, row_number, "contact_name", "REQUIRED",
            "Non-empty text", "", "contact_name is required",
        )
    else:
        validated["contact_name"] = contact_name

    # ── Required: contact_role ───────────────────────────────────────────
    contact_role = row.get("contact_role", "").strip().upper()
    if not contact_role:
        _add_error(
            errors, row_number, "contact_role", "REQUIRED",
            f"One of: {', '.join(sorted(_VALID_CONTACT_ROLES))}", "",
            "contact_role is required",
        )
    elif contact_role not in _VALID_CONTACT_ROLES:
        _add_error(
            errors, row_number, "contact_role", "VALIDATION",
            f"One of: {', '.join(sorted(_VALID_CONTACT_ROLES))}", contact_role,
            f"Invalid contact_role: '{contact_role}'",
        )
    else:
        validated["contact_role"] = contact_role

    # ── Optional: contact_title ──────────────────────────────────────────
    validated["contact_title"] = row.get("contact_title", "").strip() or None

    # ── Optional: contact_email ──────────────────────────────────────────
    contact_email = row.get("contact_email", "").strip()
    if contact_email:
        if not _EMAIL_PATTERN.match(contact_email):
            _add_error(
                errors, row_number, "contact_email", "FORMAT",
                "Valid email address", contact_email,
                f"Invalid email format: '{contact_email}'",
            )
        else:
            validated["contact_email"] = contact_email
    else:
        validated["contact_email"] = None

    # ── Optional: contact_phone ──────────────────────────────────────────
    validated["contact_phone"] = row.get("contact_phone", "").strip() or None

    # ── Optional: is_primary (default: False) ────────────────────────────
    primary_str = row.get("is_primary", "").strip()
    if primary_str:
        primary_val = _parse_bool(primary_str)
        if primary_val is None:
            _add_error(
                errors, row_number, "is_primary", "FORMAT",
                "TRUE/FALSE", primary_str,
                f"Invalid boolean: '{primary_str}'",
            )
        else:
            validated["is_primary"] = primary_val
    else:
        validated["is_primary"] = False

    # ── Optional: is_active (default: None — use DB default on INSERT, skip on UPDATE) ──
    is_active_str = row.get("is_active", "").strip()
    if is_active_str:
        is_active_val = _parse_bool(is_active_str)
        if is_active_val is None:
            _add_error(
                errors, row_number, "is_active", "FORMAT",
                "TRUE/FALSE", is_active_str,
                f"Invalid boolean: '{is_active_str}'",
            )
        else:
            validated["is_active"] = is_active_val
    else:
        validated["is_active"] = None

    # ── Optional: notes ──────────────────────────────────────────────────
    validated["notes"] = row.get("notes", "").strip() or None

    # Return None if any errors were added
    if len(errors) > row_errors_before:
        return None

    return ValidatedVendorContactRow(**validated)


# ─── Public API ───────────────────────────────────────────────────────────────


async def validate_vendor_contact_rows(
    session: AsyncSession,
    rows: list[dict[str, str]],
) -> tuple[list[ValidatedVendorContactRow], list[dict]]:
    """Validate all vendor contact rows.

    Returns:
        (validated_rows, errors) where validated_rows contain resolved vendor_ids.
    """
    cache = await _build_lookup_cache(session)

    validated_rows: list[ValidatedVendorContactRow] = []
    errors: list[dict] = []

    for idx, row in enumerate(rows):
        row_number = idx + 1  # 1-indexed for user display
        result = _validate_vendor_contact_row(row, row_number, cache, errors)
        if result is not None:
            validated_rows.append(result)

    return validated_rows, errors
