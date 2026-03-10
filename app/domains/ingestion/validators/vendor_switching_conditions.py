"""Validation logic for VENDOR_SWITCHING_CONDITIONS template rows.

Validates vendor switching difficulty condition rows for upsert into the
shared vendor_switching_difficulty_conditions table. Not tenant-scoped.

Pre-loads:
  - All non-deleted vendors (name→id cache) for referential integrity.
  - All non-deleted conditions ((vendor_id, usage_context)→condition_id cache)
    for upsert resolution.
"""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.ingestion.row_models.vendor_switching_conditions import (
    ValidatedVendorSwitchingConditionRow,
)
from app.domains.ingestion.validators.base import _add_error
from app.domains.vendors.models import Vendor, VendorSwitchingDifficultyCondition
from app.domains.taxonomy import repository as taxonomy_repo
from app.shared.enums import SwitchingDifficulty

_VALID_SWITCHING_DIFFICULTY = frozenset(e.value for e in SwitchingDifficulty)


async def _build_vendor_name_cache(session: AsyncSession) -> dict[str, UUID]:
    """Pre-load all non-deleted vendors (including inactive) keyed by lowercase name."""
    result = await session.execute(
        select(Vendor.vendor_name, Vendor.vendor_id).where(Vendor.deleted_at.is_(None))
    )
    return {name.lower(): vid for name, vid in result.all()}


async def _build_condition_cache(
    session: AsyncSession,
) -> dict[tuple[UUID, str], UUID]:
    """Pre-load all non-deleted conditions keyed by (vendor_id, usage_context) for upsert."""
    result = await session.execute(
        select(
            VendorSwitchingDifficultyCondition.vendor_id,
            VendorSwitchingDifficultyCondition.usage_context,
            VendorSwitchingDifficultyCondition.id,
        ).where(VendorSwitchingDifficultyCondition.deleted_at.is_(None))
    )
    return {
        (vendor_id, usage_context): condition_id
        for vendor_id, usage_context, condition_id in result.all()
    }


def _validate_vendor_switching_condition_row(
    row: dict[str, str],
    row_number: int,
    vendor_name_cache: dict[str, UUID],
    condition_cache: dict[tuple[UUID, str], UUID],
    errors: list[dict],
    valid_usage_contexts: frozenset[str],
) -> ValidatedVendorSwitchingConditionRow | None:
    """Validate a single VENDOR_SWITCHING_CONDITIONS row.

    Returns ValidatedVendorSwitchingConditionRow with resolved vendor_id and
    existing_condition_id if valid, None if any validation errors were found.
    """
    row_errors_before = len(errors)
    validated: dict = {"row_number": row_number}

    # ── Required: vendor_name ────────────────────────────────────────────────
    vendor_name = row.get("vendor_name", "").strip()
    if not vendor_name:
        _add_error(
            errors, row_number, "vendor_name", "REQUIRED",
            "Non-empty text matching an existing vendor", "",
            "vendor_name is required",
        )
    else:
        validated["vendor_name"] = vendor_name
        vendor_id = vendor_name_cache.get(vendor_name.lower())
        if vendor_id is None:
            _add_error(
                errors, row_number, "vendor_name", "REFERENTIAL_INTEGRITY",
                "Must match an existing vendor in the vendor catalog", vendor_name,
                f"Vendor '{vendor_name}' not found in the vendor catalog",
            )
        else:
            validated["vendor_id"] = vendor_id

    # ── Required: usage_context ──────────────────────────────────────────────
    usage_context = row.get("usage_context", "").strip().upper()
    if not usage_context:
        _add_error(
            errors, row_number, "usage_context", "REQUIRED",
            f"One of: {', '.join(sorted(valid_usage_contexts))}", "",
            "usage_context is required",
        )
    elif usage_context not in valid_usage_contexts:
        _add_error(
            errors, row_number, "usage_context", "VALIDATION",
            f"One of: {', '.join(sorted(valid_usage_contexts))}", usage_context,
            f"Invalid usage_context: '{usage_context}'",
        )
    else:
        validated["usage_context"] = usage_context

    # ── Required: switching_difficulty ────────────────────────────────────────
    switching_difficulty = row.get("switching_difficulty", "").strip().upper()
    if not switching_difficulty:
        _add_error(
            errors, row_number, "switching_difficulty", "REQUIRED",
            f"One of: {', '.join(sorted(_VALID_SWITCHING_DIFFICULTY))}", "",
            "switching_difficulty is required",
        )
    elif switching_difficulty not in _VALID_SWITCHING_DIFFICULTY:
        _add_error(
            errors, row_number, "switching_difficulty", "VALIDATION",
            f"One of: {', '.join(sorted(_VALID_SWITCHING_DIFFICULTY))}", switching_difficulty,
            f"Invalid switching_difficulty: '{switching_difficulty}'",
        )
    else:
        validated["switching_difficulty"] = switching_difficulty

    # ── Optional: context_notes ───────────────────────────────────────────────
    validated["context_notes"] = row.get("context_notes", "").strip() or None

    if len(errors) > row_errors_before:
        return None

    # ── Resolve existing_condition_id for upsert ──────────────────────────────
    # Only possible if both vendor_id and usage_context were successfully validated.
    existing_condition_id: UUID | None = None
    if "vendor_id" in validated and "usage_context" in validated:
        existing_condition_id = condition_cache.get(
            (validated["vendor_id"], validated["usage_context"])
        )
    validated["existing_condition_id"] = existing_condition_id

    return ValidatedVendorSwitchingConditionRow(**validated)


# ─── Public API ───────────────────────────────────────────────────────────────


async def validate_vendor_switching_condition_rows(
    session: AsyncSession,
    rows: list[dict[str, str]],
) -> tuple[list[ValidatedVendorSwitchingConditionRow], list[dict]]:
    """Validate all VENDOR_SWITCHING_CONDITIONS rows.

    Pre-loads vendor name cache, condition cache, and taxonomy once to avoid N+1 queries.

    Returns:
        (validated_rows, errors) where validated_rows have resolved vendor_id
        and existing_condition_id.
    """
    vendor_name_cache = await _build_vendor_name_cache(session)
    condition_cache = await _build_condition_cache(session)

    # Pre-load taxonomy codes from DB (replaces module-level enum frozenset)
    valid_usage_contexts = frozenset(
        row.code for row in await taxonomy_repo.list_usage_contexts(session)
    )

    validated_rows: list[ValidatedVendorSwitchingConditionRow] = []
    errors: list[dict] = []

    for idx, row in enumerate(rows):
        row_number = idx + 1
        result = _validate_vendor_switching_condition_row(
            row, row_number, vendor_name_cache, condition_cache, errors, valid_usage_contexts
        )
        if result is not None:
            validated_rows.append(result)

    return validated_rows, errors
