"""Validation logic for VENDOR_RELATIONSHIP_SCORES template rows."""

from datetime import date
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.ingestion.row_models.vendor_relationship_scores import (
    ValidatedVendorRelationshipScoreRow,
)
from app.domains.ingestion.validators.base import (
    _LookupCache,
    _add_error,
    _build_lookup_cache,
    _parse_date,
    _parse_int,
)
from app.domains.vendors.models import VendorRelationshipScore
from app.shared.enums import StrategicImportance

_VALID_STRATEGIC_IMPORTANCE = frozenset(e.value for e in StrategicImportance)
_SCORE_COLUMNS = (
    "overall_score",
    "responsiveness_score",
    "flexibility_score",
    "product_quality_score",
    "value_for_money_score",
)


def _validate_vendor_relationship_score_row(
    row: dict[str, str],
    row_number: int,
    cache: _LookupCache,
    errors: list[dict],
) -> ValidatedVendorRelationshipScoreRow | None:
    """Validate a single vendor relationship score row.

    Returns ValidatedVendorRelationshipScoreRow with resolved UUIDs if valid,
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

    # ── Required: assessment_date ────────────────────────────────────────
    date_str = row.get("assessment_date", "").strip()
    parsed_date: date | None = None
    if not date_str:
        _add_error(
            errors, row_number, "assessment_date", "REQUIRED",
            "ISO 8601 date (YYYY-MM-DD)", "", "assessment_date is required",
        )
    else:
        parsed_date = _parse_date(date_str)
        if not parsed_date:
            _add_error(
                errors, row_number, "assessment_date", "FORMAT",
                "ISO 8601 date (YYYY-MM-DD)", date_str,
                f"Invalid date format: '{date_str}'",
            )
        elif parsed_date > date.today():
            _add_error(
                errors, row_number, "assessment_date", "BUSINESS_RULE",
                "Date must not be in the future", date_str,
                f"assessment_date ({date_str}) is in the future",
            )
        else:
            validated["assessment_date"] = parsed_date.isoformat()

    # ── Required: assessed_by_email ──────────────────────────────────────
    assessed_by_email = row.get("assessed_by_email", "").strip().lower()
    if not assessed_by_email:
        _add_error(
            errors, row_number, "assessed_by_email", "REQUIRED",
            "Valid email address of an existing user", "",
            "assessed_by_email is required",
        )
    else:
        user = cache.find_user_by_email(assessed_by_email)
        if not user:
            _add_error(
                errors, row_number, "assessed_by_email", "REFERENTIAL_INTEGRITY",
                "Email of an existing active user account", assessed_by_email,
                f"No active user found with email '{assessed_by_email}'",
            )
        else:
            validated["assessed_by_email"] = assessed_by_email
            validated["assessed_by_id"] = str(user.user_id)

    # ── Required: score columns (each must be integer 1–5) ───────────────
    for col in _SCORE_COLUMNS:
        raw = row.get(col, "").strip()
        if not raw:
            _add_error(
                errors, row_number, col, "REQUIRED",
                "Integer between 1 and 5", "", f"{col} is required",
            )
        else:
            val = _parse_int(raw)
            if val is None:
                _add_error(
                    errors, row_number, col, "FORMAT",
                    "Integer between 1 and 5", raw,
                    f"{col} must be an integer, got '{raw}'",
                )
            elif val < 1 or val > 5:
                _add_error(
                    errors, row_number, col, "BUSINESS_RULE",
                    "Integer between 1 and 5", raw,
                    f"{col} must be between 1 and 5, got {val}",
                )
            else:
                validated[col] = val

    # ── Required: strategic_importance ───────────────────────────────────
    si_raw = row.get("strategic_importance", "").strip().upper()
    if not si_raw:
        _add_error(
            errors, row_number, "strategic_importance", "REQUIRED",
            f"One of: {', '.join(sorted(_VALID_STRATEGIC_IMPORTANCE))}", "",
            "strategic_importance is required",
        )
    elif si_raw not in _VALID_STRATEGIC_IMPORTANCE:
        _add_error(
            errors, row_number, "strategic_importance", "VALIDATION",
            f"One of: {', '.join(sorted(_VALID_STRATEGIC_IMPORTANCE))}", si_raw,
            f"Invalid strategic_importance: '{si_raw}'",
        )
    else:
        validated["strategic_importance"] = si_raw

    # ── Optional: notes ──────────────────────────────────────────────────
    validated["notes"] = row.get("notes", "").strip() or None

    # Return None if any errors were added
    if len(errors) > row_errors_before:
        return None

    return ValidatedVendorRelationshipScoreRow(**validated)


# ─── Public API ───────────────────────────────────────────────────────────────


async def validate_vendor_relationship_score_rows(
    session: AsyncSession,
    rows: list[dict[str, str]],
) -> tuple[list[ValidatedVendorRelationshipScoreRow], list[dict]]:
    """Validate all vendor relationship score rows.

    Returns:
        (validated_rows, errors) where validated_rows contain resolved UUIDs.

    Idempotency check: rows with a (vendor_id, assessment_date) that already
    exists in the DB are flagged with error_type="WARNING" in the errors list
    but are still included in validated_rows (the row still loads). Note that
    service.py's failed_rows count includes rows with warnings; this is
    acceptable since warnings are informational only.
    """
    cache = await _build_lookup_cache(session)

    validated_rows: list[ValidatedVendorRelationshipScoreRow] = []
    errors: list[dict] = []

    for idx, row in enumerate(rows):
        row_number = idx + 1  # 1-indexed for user display
        result = _validate_vendor_relationship_score_row(row, row_number, cache, errors)
        if result is not None:
            validated_rows.append(result)

    # ── Idempotency check: batch query for existing (vendor_id, assessment_date) ──
    if validated_rows:
        unique_pairs: set[tuple[UUID, str]] = {
            (r.vendor_id, r.assessment_date) for r in validated_rows
        }
        vendor_ids = {pair[0] for pair in unique_pairs}

        existing_result = await session.execute(
            select(
                VendorRelationshipScore.vendor_id,
                VendorRelationshipScore.assessment_date,
            ).where(
                VendorRelationshipScore.vendor_id.in_(vendor_ids),
                VendorRelationshipScore.deleted_at.is_(None),
            )
        )
        existing_pairs: set[tuple[UUID, str]] = {
            (row_db.vendor_id, row_db.assessment_date.isoformat())
            for row_db in existing_result
        }

        # Produce a WARNING entry for each validated row that already has a score
        for r in validated_rows:
            if (r.vendor_id, r.assessment_date) in existing_pairs:
                errors.append({
                    "row_number": r.row_number,
                    "field_name": "assessment_date",
                    "error_type": "WARNING",
                    "expected_format": "No existing score for this vendor+date",
                    "actual_value": r.assessment_date,
                    "error_message": (
                        f"A score for vendor '{r.vendor_name}' on "
                        f"{r.assessment_date} already exists in the database. "
                        f"The row will still be loaded."
                    ),
                })

    return validated_rows, errors
