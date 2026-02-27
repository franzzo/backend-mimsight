"""Validation logic for BUSINESS_UNITS template rows."""

import uuid as uuid_module
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.ingestion.row_models.business_units import ValidatedBusinessUnitRow
from app.domains.ingestion.validators.base import (
    _LookupCache,
    _add_error,
    _build_lookup_cache,
)
from app.shared.enums import BusinessUnitType

_VALID_UNIT_TYPES = frozenset(e.value for e in BusinessUnitType)


def _validate_business_unit_row(
    row: dict[str, str],
    row_number: int,
    cache: _LookupCache,
    working_map: dict[str, UUID],
    errors: list[dict],
) -> ValidatedBusinessUnitRow | None:
    """Validate a single business unit row.

    working_map is a name→UUID map seeded from DB-existing BUs and extended
    with each newly validated row (pre-generated UUID for new BUs, existing
    UUID for DB-existing BUs). This allows a parent defined earlier in the
    same file to be resolved for a later row.

    Returns ValidatedBusinessUnitRow with resolved parent_unit_id if valid,
    None if any validation errors were found.
    """
    row_errors_before = len(errors)
    validated: dict = {"row_number": row_number}

    # ── Required: unit_name ───────────────────────────────────────────────
    unit_name = row.get("unit_name", "").strip()
    if not unit_name:
        _add_error(
            errors, row_number, "unit_name", "REQUIRED",
            "Non-empty text", "", "unit_name is required",
        )
    else:
        validated["unit_name"] = unit_name
        # Determine business_unit_id: use existing DB UUID or pre-generate one
        existing_bu = cache.business_units.get(unit_name.lower())
        if existing_bu is not None:
            validated["business_unit_id"] = existing_bu.business_unit_id
        else:
            validated["business_unit_id"] = uuid_module.uuid4()

    # ── Required: unit_type ───────────────────────────────────────────────
    unit_type = row.get("unit_type", "").strip().upper()
    if not unit_type:
        _add_error(
            errors, row_number, "unit_type", "REQUIRED",
            f"One of: {', '.join(sorted(_VALID_UNIT_TYPES))}", "",
            "unit_type is required",
        )
    elif unit_type not in _VALID_UNIT_TYPES:
        _add_error(
            errors, row_number, "unit_type", "VALIDATION",
            f"One of: {', '.join(sorted(_VALID_UNIT_TYPES))}", unit_type,
            f"Invalid unit_type: '{unit_type}'",
        )
    else:
        validated["unit_type"] = unit_type

    # ── Optional: unit_code ───────────────────────────────────────────────
    validated["unit_code"] = row.get("unit_code", "").strip() or None

    # ── Optional: parent_unit_name ────────────────────────────────────────
    parent_unit_name = row.get("parent_unit_name", "").strip()
    if parent_unit_name:
        parent_uuid = working_map.get(parent_unit_name.lower())
        if parent_uuid is None:
            _add_error(
                errors, row_number, "parent_unit_name", "REFERENTIAL_INTEGRITY",
                "Existing business unit name or name defined earlier in this file",
                parent_unit_name,
                f"Parent business unit '{parent_unit_name}' not found. "
                f"Either it must already exist in the database or appear before "
                f"this row in the file.",
            )
        else:
            validated["parent_unit_name"] = parent_unit_name
            validated["parent_unit_id"] = parent_uuid
    else:
        validated["parent_unit_name"] = None
        validated["parent_unit_id"] = None

    if len(errors) > row_errors_before:
        return None

    return ValidatedBusinessUnitRow(**validated)


# ─── Public API ───────────────────────────────────────────────────────────────


async def validate_business_unit_rows(
    session: AsyncSession,
    rows: list[dict],
) -> tuple[list[ValidatedBusinessUnitRow], list[dict]]:
    """Validate all business unit rows.

    Builds a working name→UUID map seeded from DB-existing BUs (tenant-scoped
    via RLS). As each row is validated, its unit_name is added to the working
    map so subsequent rows can reference it as a parent.

    Returns:
        (validated_rows, errors) where validated_rows have resolved
        business_unit_id and parent_unit_id fields.
    """
    cache = await _build_lookup_cache(session)

    # Seed working map with all DB-existing BUs for this tenant (via RLS)
    working_map: dict[str, UUID] = {
        name: bu.business_unit_id
        for name, bu in cache.business_units.items()
    }

    validated_rows: list[ValidatedBusinessUnitRow] = []
    errors: list[dict] = []

    for idx, row in enumerate(rows):
        row_number = idx + 1
        result = _validate_business_unit_row(row, row_number, cache, working_map, errors)
        if result is not None:
            validated_rows.append(result)
            # Extend working_map with newly validated BU so later rows can
            # reference it as a parent (in-file cross-row parent resolution)
            if result.unit_name.lower() not in working_map:
                working_map[result.unit_name.lower()] = result.business_unit_id

    return validated_rows, errors
