"""Validation logic for SUBSCRIPTION_DEPENDENCIES template rows."""

import re
from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.contracts.models import Contract, Subscription
from app.domains.ingestion.loaders.base import _find_existing_subscription
from app.domains.ingestion.row_models.subscription_dependencies import ValidatedSubscriptionDependencyRow
from app.domains.ingestion.validators.base import (
    _LookupCache,
    _add_error,
    _build_lookup_cache,
    _parse_date,
    _parse_decimal,
    _parse_int,
)
from app.shared.enums import SubscriptionStatus

_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


async def _find_subscriptions_by_vendor_product(
    session: AsyncSession,
    vendor_id: UUID,
    product_id: UUID,
) -> list[Subscription]:
    """Find all active subscriptions for a vendor+product pair (no BU constraint).

    Used for alternative subscription resolution where no BU is provided.
    Multiple results are possible — caller sorts by start_date.
    """
    result = await session.execute(
        select(Subscription).where(
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status == SubscriptionStatus.ACTIVE,
            Subscription.product_id == product_id,
        ).join(
            Contract,
            and_(
                Subscription.contract_id == Contract.contract_id,
                Contract.vendor_id == vendor_id,
                Contract.deleted_at.is_(None),
            ),
        )
    )
    return list(result.scalars().all())


def _validate_subscription_dependency_row(
    row: dict[str, str],
    row_number: int,
    cache: _LookupCache,
    errors: list[dict],
    resolved_subscriptions: dict[tuple[UUID, UUID, UUID], UUID | None],
    resolved_alt_subscriptions: dict[tuple[UUID, UUID], list[Subscription]],
    valid_dependency_types: frozenset[str] | None = None,
    valid_criticalities: frozenset[str] | None = None,
) -> ValidatedSubscriptionDependencyRow | None:
    """Validate a single subscription dependency row.

    Returns ValidatedSubscriptionDependencyRow with resolved UUIDs if valid,
    None if any hard errors were produced.
    """
    row_errors_before = len(errors)
    validated: dict = {"row_number": row_number}
    warnings: list[str] = []

    # ── Required: vendor_name ────────────────────────────────────────────────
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

    # ── Required: product_name ───────────────────────────────────────────────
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

    # ── Required: business_unit_name ─────────────────────────────────────────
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

    # ── Required: dependency_type ────────────────────────────────────────────
    dep_type_str = row.get("dependency_type", "").strip().upper()
    dep_type_desc = (
        ", ".join(sorted(valid_dependency_types))
        if valid_dependency_types
        else "valid dependency type code"
    )
    if not dep_type_str:
        _add_error(
            errors, row_number, "dependency_type", "REQUIRED",
            dep_type_desc, "", "dependency_type is required",
        )
    elif valid_dependency_types is not None and dep_type_str not in valid_dependency_types:
        _add_error(
            errors, row_number, "dependency_type", "VALIDATION",
            dep_type_desc, dep_type_str,
            f"Invalid dependency_type: '{dep_type_str}'",
        )
    else:
        validated["dependency_type"] = dep_type_str

    # ── Required: criticality ────────────────────────────────────────────────
    criticality_str = row.get("criticality", "").strip().upper()
    criticality_desc = (
        ", ".join(sorted(valid_criticalities))
        if valid_criticalities
        else "valid criticality code"
    )
    if not criticality_str:
        _add_error(
            errors, row_number, "criticality", "REQUIRED",
            criticality_desc, "", "criticality is required",
        )
    elif valid_criticalities is not None and criticality_str not in valid_criticalities:
        _add_error(
            errors, row_number, "criticality", "VALIDATION",
            criticality_desc, criticality_str,
            f"Invalid criticality: '{criticality_str}'",
        )
    else:
        validated["criticality"] = criticality_str

    # ── Required: dependent_process ─────────────────────────────────────────
    dependent_process = row.get("dependent_process", "").strip()
    if not dependent_process:
        _add_error(
            errors, row_number, "dependent_process", "REQUIRED",
            "Non-empty text (max 500 chars)", "", "dependent_process is required",
        )
    elif len(dependent_process) > 500:
        _add_error(
            errors, row_number, "dependent_process", "VALIDATION",
            "Max 500 characters", dependent_process,
            f"dependent_process exceeds 500 characters (got {len(dependent_process)})",
        )
    else:
        validated["dependent_process"] = dependent_process

    # ── Required: last_assessed_date ────────────────────────────────────────
    assessed_date_str = row.get("last_assessed_date", "").strip()
    if not assessed_date_str:
        _add_error(
            errors, row_number, "last_assessed_date", "REQUIRED",
            "ISO 8601 date (YYYY-MM-DD)", "", "last_assessed_date is required",
        )
    else:
        assessed_date = _parse_date(assessed_date_str)
        if not assessed_date:
            _add_error(
                errors, row_number, "last_assessed_date", "FORMAT",
                "ISO 8601 date (YYYY-MM-DD)", assessed_date_str,
                f"Invalid date format: '{assessed_date_str}'",
            )
        elif assessed_date > date.today():
            _add_error(
                errors, row_number, "last_assessed_date", "BUSINESS_RULE",
                "Not in the future", assessed_date_str,
                f"last_assessed_date ({assessed_date_str}) must not be in the future",
            )
        else:
            validated["last_assessed_date"] = assessed_date.isoformat()

    # ── Required: assessed_by_email ─────────────────────────────────────────
    assessed_by_email = row.get("assessed_by_email", "").strip()
    if not assessed_by_email:
        _add_error(
            errors, row_number, "assessed_by_email", "REQUIRED",
            "Valid email address", "", "assessed_by_email is required",
        )
    elif not _EMAIL_PATTERN.match(assessed_by_email):
        _add_error(
            errors, row_number, "assessed_by_email", "FORMAT",
            "Valid email address", assessed_by_email,
            f"Invalid email format: '{assessed_by_email}'",
        )
    else:
        user = cache.find_user_by_email(assessed_by_email)
        if not user:
            _add_error(
                errors, row_number, "assessed_by_email", "REFERENTIAL_INTEGRITY",
                "Existing user email address", assessed_by_email,
                f"User with email '{assessed_by_email}' not found",
            )
        else:
            validated["assessed_by_email"] = user.email
            validated["assessed_by_id"] = str(user.user_id)

    # ── Optional: dependent_business_unit ────────────────────────────────────
    dep_bu_name = row.get("dependent_business_unit", "").strip()
    if dep_bu_name:
        dep_bu = cache.find_business_unit(dep_bu_name)
        if not dep_bu:
            warnings.append(
                f"Business unit '{dep_bu_name}' not found for dependent_business_unit. Field ignored."
            )
            validated["dependent_business_unit"] = None
            validated["dependent_business_unit_id"] = None
        else:
            validated["dependent_business_unit"] = dep_bu.unit_name
            validated["dependent_business_unit_id"] = str(dep_bu.business_unit_id)
    else:
        validated["dependent_business_unit"] = None
        validated["dependent_business_unit_id"] = None

    # ── Optional: switchover_time_days ───────────────────────────────────────
    switchover_days_str = row.get("switchover_time_days", "").strip()
    if switchover_days_str:
        switchover_days = _parse_int(switchover_days_str)
        if switchover_days is None:
            _add_error(
                errors, row_number, "switchover_time_days", "FORMAT",
                "Positive integer", switchover_days_str,
                f"Invalid integer: '{switchover_days_str}'",
            )
        elif switchover_days <= 0:
            _add_error(
                errors, row_number, "switchover_time_days", "BUSINESS_RULE",
                "Greater than 0", switchover_days_str,
                f"switchover_time_days must be > 0 (got {switchover_days})",
            )
        else:
            validated["switchover_time_days"] = switchover_days
    else:
        validated["switchover_time_days"] = None

    # ── Optional: switchover_cost_estimate ───────────────────────────────────
    # NOTE: no currency_code column — tenant default currency assumed (future phase)
    switchover_cost_str = row.get("switchover_cost_estimate", "").strip()
    if switchover_cost_str:
        switchover_cost = _parse_decimal(switchover_cost_str)
        if switchover_cost is None:
            _add_error(
                errors, row_number, "switchover_cost_estimate", "FORMAT",
                "Positive decimal", switchover_cost_str,
                f"Invalid decimal: '{switchover_cost_str}'",
            )
        elif switchover_cost <= Decimal("0"):
            _add_error(
                errors, row_number, "switchover_cost_estimate", "BUSINESS_RULE",
                "Greater than 0", switchover_cost_str,
                f"switchover_cost_estimate must be > 0 (got {switchover_cost})",
            )
        else:
            validated["switchover_cost_estimate"] = switchover_cost
    else:
        validated["switchover_cost_estimate"] = None

    # ── Optional: alternative vendor + product lookup ─────────────────────────
    alt_vendor = row.get("alternative_vendor", "").strip()
    alt_product = row.get("alternative_product", "").strip()
    validated["alternative_vendor"] = alt_vendor or None
    validated["alternative_product"] = alt_product or None
    validated["alternative_subscription_id"] = None

    if alt_vendor and alt_product:
        # Both provided — attempt subscription lookup
        alt_v_obj, _ = cache.find_vendor(alt_vendor)
        if alt_v_obj:
            alt_p_obj = cache.find_product(alt_v_obj.vendor_id, alt_product)
            if alt_p_obj:
                pair = (alt_v_obj.vendor_id, alt_p_obj.product_id)
                alt_subs = resolved_alt_subscriptions.get(pair, [])
                if len(alt_subs) == 0:
                    warnings.append(
                        f"No active subscription found for alternative "
                        f"{alt_vendor} / {alt_product}. Dependency saved "
                        f"without alternative_subscription_id."
                    )
                elif len(alt_subs) == 1:
                    validated["alternative_subscription_id"] = str(alt_subs[0].subscription_id)
                else:
                    # Multiple matches: deterministic selection by earliest start_date
                    earliest = alt_subs[0]  # pre-sorted ascending by start_date
                    validated["alternative_subscription_id"] = str(earliest.subscription_id)
                    warnings.append(
                        f"Multiple subscriptions found for alternative vendor/product. "
                        f"Selected subscription with earliest start date "
                        f"{earliest.start_date.isoformat()}. "
                        f"Provide business_unit_name to be explicit."
                    )
            else:
                # Product not found in cache — treat as zero matches
                warnings.append(
                    f"No active subscription found for alternative "
                    f"{alt_vendor} / {alt_product}. Dependency saved "
                    f"without alternative_subscription_id."
                )
        else:
            # Vendor not found in cache — treat as zero matches
            warnings.append(
                f"No active subscription found for alternative "
                f"{alt_vendor} / {alt_product}. Dependency saved "
                f"without alternative_subscription_id."
            )

    # ── Optional: regulatory_reference ──────────────────────────────────────
    validated["regulatory_reference"] = row.get("regulatory_reference", "").strip() or None

    # ── Optional: notes ──────────────────────────────────────────────────────
    validated["notes"] = row.get("notes", "").strip() or None

    # ── Subscription resolution ───────────────────────────────────────────────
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

    # Return None if any hard errors were added for this row
    if len(errors) > row_errors_before:
        return None

    # subscription_id is required — row is invalid without it
    if "subscription_id" not in validated:
        return None

    return ValidatedSubscriptionDependencyRow(**validated, warnings=warnings)


# ─── Public API ───────────────────────────────────────────────────────────────


async def validate_subscription_dependency_rows(
    session: AsyncSession,
    rows: list[dict[str, str]],
) -> tuple[list[ValidatedSubscriptionDependencyRow], list[dict]]:
    """Validate all subscription dependency rows.

    Loads valid dependency_type and criticality codes from DB at call time
    (Pattern B — per ingestion CLAUDE.md rule #4 and taxonomy/CLAUDE.md Pattern B).

    Returns:
        (validated_rows, errors) where validated_rows contain resolved UUIDs
        and any warnings accumulated during optional lookups.
    """
    cache = await _build_lookup_cache(session)

    # Load valid codes from DB at request time (never hardcoded enum values)
    from app.domains.taxonomy import repository as taxonomy_repo
    dep_type_rows = await taxonomy_repo.list_dependency_types(session)
    valid_dependency_types: frozenset[str] = frozenset(r.code for r in dep_type_rows)
    criticality_rows = await taxonomy_repo.list_criticalities(session)
    valid_criticalities: frozenset[str] = frozenset(r.code for r in criticality_rows)

    validated_rows: list[ValidatedSubscriptionDependencyRow] = []
    errors: list[dict] = []

    # Pre-resolve subscriptions for unique (vendor, product, BU) triplets.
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

    resolved_subscriptions: dict[tuple[UUID, UUID, UUID], UUID | None] = {}
    for vendor_id, product_id, bu_id in unique_triplets:
        sub = await _find_existing_subscription(session, vendor_id, product_id, bu_id)
        resolved_subscriptions[(vendor_id, product_id, bu_id)] = (
            sub.subscription_id if sub else None
        )

    # Pre-resolve alternative subscriptions for unique (alt_vendor, alt_product) pairs.
    # No BU constraint for alternative subscriptions — multiple results are possible.
    unique_alt_pairs: set[tuple[UUID, UUID]] = set()
    for row in rows:
        alt_v = row.get("alternative_vendor", "").strip()
        alt_p = row.get("alternative_product", "").strip()
        if not (alt_v and alt_p):
            continue
        vendor, _ = cache.find_vendor(alt_v)
        if not vendor:
            continue
        product = cache.find_product(vendor.vendor_id, alt_p)
        if not product:
            continue
        unique_alt_pairs.add((vendor.vendor_id, product.product_id))

    resolved_alt_subscriptions: dict[tuple[UUID, UUID], list[Subscription]] = {}
    for vendor_id, product_id in unique_alt_pairs:
        subs = await _find_subscriptions_by_vendor_product(session, vendor_id, product_id)
        # Sort ascending by start_date for deterministic multi-match selection
        resolved_alt_subscriptions[(vendor_id, product_id)] = sorted(
            subs, key=lambda s: s.start_date
        )

    for idx, row in enumerate(rows):
        row_number = idx + 1
        result = _validate_subscription_dependency_row(
            row, row_number, cache, errors, resolved_subscriptions, resolved_alt_subscriptions,
            valid_dependency_types=valid_dependency_types,
            valid_criticalities=valid_criticalities,
        )
        if result is not None:
            validated_rows.append(result)

    return validated_rows, errors
