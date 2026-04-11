"""Validation logic for USER_ASSIGNMENTS template rows."""

import re
from datetime import date, timedelta
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.ingestion.loaders.base import _find_existing_subscription
from app.domains.ingestion.row_models.user_assignments import ValidatedUserAssignmentRow
from app.domains.ingestion.validators.base import (
    _LookupCache,
    _add_error,
    _build_lookup_cache,
    _parse_bool,
    _parse_date,
)
from app.shared.enums import AccessFrequency

_VALID_ACCESS_FREQUENCIES = frozenset(e.value for e in AccessFrequency)
_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _validate_user_assignment_row(
    row: dict[str, str],
    row_number: int,
    cache: _LookupCache,
    errors: list[dict],
    resolved_subscriptions: dict[tuple[UUID, UUID, UUID], UUID | None],
) -> ValidatedUserAssignmentRow | None:
    """Validate a single user assignment row.

    resolved_subscriptions: pre-loaded map of (vendor_id, product_id, bu_id) →
      subscription_id (or None if no active subscription exists).

    Returns ValidatedUserAssignmentRow with resolved UUIDs if valid, None if invalid.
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

    # ── Required: product_name ───────────────────────────────────────────
    product_name = row.get("product_name", "").strip()
    if not product_name:
        _add_error(
            errors, row_number, "product_name", "REQUIRED",
            "Non-empty text", "", "product_name is required",
        )
    elif "vendor_id" in validated:
        product = cache.find_product(UUID(validated["vendor_id"]), product_name)
        if not product:
            _add_error(
                errors, row_number, "product_name", "REFERENTIAL_INTEGRITY",
                f"Existing product for vendor '{vendor_name}'", product_name,
                f"Product '{product_name}' not found for vendor '{vendor_name}'",
            )
        else:
            validated["product_name"] = product.product_name
            validated["product_id"] = str(product.product_id)

    # ── Required: business_unit_name ─────────────────────────────────────
    bu_name = row.get("business_unit_name", "").strip()
    if not bu_name:
        _add_error(
            errors, row_number, "business_unit_name", "REQUIRED",
            "Non-empty text", "", "business_unit_name is required",
        )
    else:
        bu = cache.find_business_unit(bu_name)
        if not bu:
            _add_error(
                errors, row_number, "business_unit_name", "REFERENTIAL_INTEGRITY",
                "Existing business unit name", bu_name,
                f"Business unit '{bu_name}' not found",
            )
        else:
            validated["business_unit_name"] = bu.unit_name
            validated["business_unit_id"] = str(bu.business_unit_id)

    # ── Required: user_identifier ────────────────────────────────────────
    user_identifier = row.get("user_identifier", "").strip()
    if not user_identifier:
        _add_error(
            errors, row_number, "user_identifier", "REQUIRED",
            "Non-empty text (max 255 chars)", "", "user_identifier is required",
        )
    elif len(user_identifier) > 255:
        _add_error(
            errors, row_number, "user_identifier", "VALIDATION",
            "Max 255 characters", user_identifier,
            f"user_identifier exceeds 255 characters (got {len(user_identifier)})",
        )
    else:
        validated["user_identifier"] = user_identifier

    # ── Required: user_name ──────────────────────────────────────────────
    user_name_val = row.get("user_name", "").strip()
    if not user_name_val:
        _add_error(
            errors, row_number, "user_name", "REQUIRED",
            "Non-empty text (max 255 chars)", "", "user_name is required",
        )
    elif len(user_name_val) > 255:
        _add_error(
            errors, row_number, "user_name", "VALIDATION",
            "Max 255 characters", user_name_val,
            f"user_name exceeds 255 characters (got {len(user_name_val)})",
        )
    else:
        validated["user_name"] = user_name_val

    # ── Required: assigned_date ──────────────────────────────────────────
    assigned_str = row.get("assigned_date", "").strip()
    assigned_date: date | None = None
    if not assigned_str:
        _add_error(
            errors, row_number, "assigned_date", "REQUIRED",
            "ISO 8601 date (YYYY-MM-DD)", "", "assigned_date is required",
        )
    else:
        assigned_date = _parse_date(assigned_str)
        if not assigned_date:
            _add_error(
                errors, row_number, "assigned_date", "FORMAT",
                "ISO 8601 date (YYYY-MM-DD)", assigned_str,
                f"Invalid date format: '{assigned_str}'",
            )
        else:
            max_future = date.today() + timedelta(days=365)
            if assigned_date > max_future:
                _add_error(
                    errors, row_number, "assigned_date", "BUSINESS_RULE",
                    "Not more than 1 year in the future", assigned_str,
                    f"assigned_date ({assigned_str}) is more than 1 year in the future",
                )
            else:
                validated["assigned_date"] = assigned_date.isoformat()

    # ── Optional: user_email ─────────────────────────────────────────────
    user_email = row.get("user_email", "").strip()
    if user_email:
        if not _EMAIL_PATTERN.match(user_email):
            _add_error(
                errors, row_number, "user_email", "FORMAT",
                "Valid email address", user_email,
                f"Invalid email format: '{user_email}'",
            )
        else:
            validated["user_email"] = user_email
    else:
        validated["user_email"] = None

    # ── Optional: user_department ────────────────────────────────────────
    validated["user_department"] = row.get("user_department", "").strip() or None

    # ── Optional: user_office_location ───────────────────────────────────
    validated["user_office_location"] = row.get("user_office_location", "").strip() or None

    # ── Optional: user_business_unit (user's own BU) ─────────────────────
    user_bu_name = row.get("user_business_unit", "").strip()
    if user_bu_name:
        user_bu = cache.find_business_unit(user_bu_name)
        if not user_bu:
            _add_error(
                errors, row_number, "user_business_unit", "REFERENTIAL_INTEGRITY",
                "Existing business unit name", user_bu_name,
                f"Business unit '{user_bu_name}' not found",
            )
        else:
            validated["user_business_unit"] = user_bu.unit_name
            validated["user_business_unit_id"] = str(user_bu.business_unit_id)
    else:
        validated["user_business_unit"] = None
        validated["user_business_unit_id"] = None

    # ── Optional: last_access_date ───────────────────────────────────────
    last_access_str = row.get("last_access_date", "").strip()
    if last_access_str:
        last_access_date = _parse_date(last_access_str)
        if not last_access_date:
            _add_error(
                errors, row_number, "last_access_date", "FORMAT",
                "ISO 8601 date (YYYY-MM-DD)", last_access_str,
                f"Invalid date format: '{last_access_str}'",
            )
        elif assigned_date and last_access_date < assigned_date:
            _add_error(
                errors, row_number, "last_access_date", "BUSINESS_RULE",
                ">= assigned_date", last_access_str,
                f"last_access_date ({last_access_str}) must be >= assigned_date",
            )
        else:
            validated["last_access_date"] = last_access_date.isoformat()
    else:
        validated["last_access_date"] = None

    # ── Optional: access_frequency (default: NEVER) ──────────────────────
    freq_str = row.get("access_frequency", "").strip().upper()
    if freq_str:
        if freq_str not in _VALID_ACCESS_FREQUENCIES:
            _add_error(
                errors, row_number, "access_frequency", "VALIDATION",
                f"One of: {', '.join(sorted(_VALID_ACCESS_FREQUENCIES))}", freq_str,
                f"Invalid access_frequency: '{freq_str}'",
            )
        else:
            validated["access_frequency"] = freq_str
    else:
        validated["access_frequency"] = AccessFrequency.NEVER.value

    # ── Optional: is_primary_user (default: False) ───────────────────────
    primary_str = row.get("is_primary_user", "").strip()
    if primary_str:
        primary_val = _parse_bool(primary_str)
        if primary_val is None:
            _add_error(
                errors, row_number, "is_primary_user", "FORMAT",
                "TRUE/FALSE", primary_str,
                f"Invalid boolean: '{primary_str}'",
            )
        else:
            validated["is_primary_user"] = primary_val
    else:
        validated["is_primary_user"] = False

    # ── Optional: removed_date ───────────────────────────────────────────
    removed_str = row.get("removed_date", "").strip()
    if removed_str:
        removed_date = _parse_date(removed_str)
        if not removed_date:
            _add_error(
                errors, row_number, "removed_date", "FORMAT",
                "ISO 8601 date (YYYY-MM-DD)", removed_str,
                f"Invalid date format: '{removed_str}'",
            )
        elif assigned_date and removed_date < assigned_date:
            _add_error(
                errors, row_number, "removed_date", "BUSINESS_RULE",
                ">= assigned_date", removed_str,
                f"removed_date ({removed_str}) must be >= assigned_date",
            )
        else:
            validated["removed_date"] = removed_date.isoformat()
    else:
        validated["removed_date"] = None

    # ── Optional: notes ──────────────────────────────────────────────────
    validated["notes"] = row.get("notes", "").strip() or None

    # ── Subscription resolution ───────────────────────────────────────────
    # Only attempt if all three lookup fields resolved successfully
    if "vendor_id" in validated and "product_id" in validated and "business_unit_id" in validated:
        vendor_id = UUID(validated["vendor_id"])
        product_id = UUID(validated["product_id"])
        bu_id = UUID(validated["business_unit_id"])
        triplet = (vendor_id, product_id, bu_id)

        if triplet in resolved_subscriptions:
            sub_id = resolved_subscriptions[triplet]
            if sub_id is None:
                _add_error(
                    errors, row_number, "business_unit_name", "REFERENTIAL_INTEGRITY",
                    "Active subscription for vendor+product+BU", bu_name,
                    f"No active subscription found for vendor='{vendor_name}', "
                    f"product='{product_name}', business_unit='{bu_name}'",
                )
            else:
                validated["subscription_id"] = str(sub_id)
        # If triplet not in resolved_subscriptions: the lookup hasn't been done yet
        # (this shouldn't happen in normal usage since we pre-resolve all triplets)

    # Return validated row only if no errors were added
    if len(errors) > row_errors_before:
        return None

    # subscription_id is required — if it's still missing, the row is invalid
    if "subscription_id" not in validated:
        return None

    return ValidatedUserAssignmentRow(**validated)


# ─── Public API ───────────────────────────────────────────────────────────────


async def validate_user_assignment_rows(
    session: AsyncSession,
    rows: list[dict[str, str]],
) -> tuple[list[ValidatedUserAssignmentRow], list[dict]]:
    """Validate all user assignment rows.

    Returns:
        (validated_rows, errors) where validated_rows contain resolved UUIDs.
    """
    cache = await _build_lookup_cache(session)

    validated_rows: list[ValidatedUserAssignmentRow] = []
    errors: list[dict] = []

    # Pre-resolve subscriptions for unique (vendor, product, BU) triplets in the batch.
    # Avoids N DB round-trips for repeated combinations.
    unique_triplets: set[tuple[UUID, UUID, UUID]] = set()
    for row in rows:
        v_name = row.get("vendor_name", "").strip()
        p_name = row.get("product_name", "").strip()
        b_name = row.get("business_unit_name", "").strip()
        if not (v_name and p_name and b_name):
            continue
        vendor, _ = cache.find_vendor(v_name)
        if not vendor:
            continue
        product = cache.find_product(vendor.vendor_id, p_name)
        if not product:
            continue
        bu = cache.find_business_unit(b_name)
        if not bu:
            continue
        unique_triplets.add((vendor.vendor_id, product.product_id, bu.business_unit_id))

    # Resolve subscription UUIDs for all unique triplets
    resolved_subscriptions: dict[tuple[UUID, UUID, UUID], UUID | None] = {}
    for vendor_id, product_id, bu_id in unique_triplets:
        sub = await _find_existing_subscription(session, vendor_id, product_id, bu_id)
        resolved_subscriptions[(vendor_id, product_id, bu_id)] = (
            sub.subscription_id if sub else None
        )

    # Within-batch dedup: track (subscription_id, user_identifier) pairs
    seen_pairs: set[tuple[UUID, str]] = set()

    for idx, row in enumerate(rows):
        row_number = idx + 1  # 1-indexed for user display
        result = _validate_user_assignment_row(
            row, row_number, cache, errors, resolved_subscriptions,
        )
        if result is not None:
            dedup_key = (result.subscription_id, result.user_identifier)
            if dedup_key in seen_pairs:
                _add_error(
                    errors, row_number, "user_identifier", "BUSINESS_RULE",
                    "Unique (subscription, user_identifier) within batch",
                    result.user_identifier,
                    f"Duplicate entry: user_identifier '{result.user_identifier}' "
                    f"for this subscription already appears earlier in this batch",
                )
            else:
                seen_pairs.add(dedup_key)
                validated_rows.append(result)

    return validated_rows, errors
