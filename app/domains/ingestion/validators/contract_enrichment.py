"""Validation logic for CONTRACT_ENRICHMENT template rows."""

from datetime import date
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.contracts.models import Contract
from app.domains.ingestion.row_models.contract_enrichment import ValidatedContractEnrichmentRow
from app.domains.ingestion.validators.base import (
    _LookupCache,
    _add_error,
    _build_lookup_cache,
    _parse_bool,
    _parse_date,
    _parse_decimal,
    _parse_int,
)
from app.shared.enums import ClauseType, EscalationType, RenewalRelevance

_VALID_CLAUSE_TYPES = frozenset(e.value for e in ClauseType)
_VALID_ESCALATION_TYPES = frozenset(e.value for e in EscalationType)
_VALID_RENEWAL_RELEVANCES = frozenset(e.value for e in RenewalRelevance)
_VALID_ENRICHMENT_TYPES = frozenset({"CLAUSE", "ESCALATION_TERM"})


# ─── Contract resolution helpers ──────────────────────────────────────────────


async def _resolve_contract_by_reference(
    session: AsyncSession,
    vendor_id: UUID,
    contract_reference: str,
) -> UUID | None:
    """Look up contract by vendor_id + contract_reference using parameterized query."""
    result = await session.execute(
        select(Contract).where(
            Contract.deleted_at.is_(None),
            Contract.vendor_id == vendor_id,
            Contract.contract_reference == contract_reference,
        )
    )
    contract = result.scalars().first()
    return contract.contract_id if contract else None


async def _resolve_contract_by_dates(
    session: AsyncSession,
    vendor_id: UUID,
    start_date: date,
    end_date: date,
) -> tuple[UUID | None, bool]:
    """Look up contract by vendor_id + start/end dates using parameterized query.

    Returns (contract_id | None, is_ambiguous).
    If is_ambiguous is True, more than one contract matched — caller must error.
    """
    result = await session.execute(
        select(Contract).where(
            Contract.deleted_at.is_(None),
            Contract.vendor_id == vendor_id,
            Contract.contract_start_date == start_date,
            Contract.contract_end_date == end_date,
        )
    )
    contracts = list(result.scalars().all())
    if len(contracts) == 0:
        return None, False
    if len(contracts) > 1:
        return None, True
    return contracts[0].contract_id, False


# ─── Per-row validation ────────────────────────────────────────────────────────


def _validate_contract_enrichment_row(
    row: dict[str, str],
    row_number: int,
    cache: _LookupCache,
    errors: list[dict],
    resolved_contracts: dict[tuple[UUID, str], UUID | None],
    ambiguous_contracts: set[tuple[UUID, str]],
) -> ValidatedContractEnrichmentRow | None:
    """Validate a single CONTRACT_ENRICHMENT row.

    Returns ValidatedContractEnrichmentRow with resolved UUIDs if valid,
    None if any validation errors were found.
    """
    row_errors_before = len(errors)
    validated: dict = {"row_number": row_number}

    # ── Required: enrichment_type ──────────────────────────────────────────────
    enrichment_type = row.get("enrichment_type", "").strip().upper()
    if not enrichment_type:
        _add_error(
            errors, row_number, "enrichment_type", "REQUIRED",
            "CLAUSE or ESCALATION_TERM", "", "enrichment_type is required",
        )
    elif enrichment_type not in _VALID_ENRICHMENT_TYPES:
        _add_error(
            errors, row_number, "enrichment_type", "VALIDATION",
            "CLAUSE or ESCALATION_TERM", enrichment_type,
            f"Invalid enrichment_type: '{enrichment_type}'",
        )
    else:
        validated["enrichment_type"] = enrichment_type

    # ── Required: vendor_name ──────────────────────────────────────────────────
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

    # ── Required: contract_lookup ──────────────────────────────────────────────
    contract_lookup = row.get("contract_lookup", "").strip()
    validated["contract_lookup"] = contract_lookup  # always stored for error messages
    if not contract_lookup:
        _add_error(
            errors, row_number, "contract_lookup", "REQUIRED",
            "contract_reference or YYYY-MM-DD|YYYY-MM-DD", "",
            "contract_lookup is required",
        )
    elif "vendor_id" in validated:
        vendor_id = UUID(validated["vendor_id"])
        key = (vendor_id, contract_lookup)

        if key in ambiguous_contracts:
            # Extract dates from lookup string for a descriptive error message
            if "|" in contract_lookup:
                parts = contract_lookup.split("|", 1)
                start_str = parts[0].strip()
                end_str = parts[1].strip()
                _add_error(
                    errors, row_number, "contract_lookup", "BUSINESS_RULE",
                    "Unique contract match", contract_lookup,
                    f"Ambiguous contract lookup: multiple contracts found for vendor "
                    f"'{vendor_name}' with dates {start_str} to {end_str}. "
                    f"Use contract_reference instead.",
                )
            else:
                _add_error(
                    errors, row_number, "contract_lookup", "BUSINESS_RULE",
                    "Unique contract match", contract_lookup,
                    f"Ambiguous contract lookup for vendor '{vendor_name}'. "
                    f"Use contract_reference instead.",
                )
        elif key in resolved_contracts:
            contract_id = resolved_contracts[key]
            if contract_id is None:
                _add_error(
                    errors, row_number, "contract_lookup", "REFERENTIAL_INTEGRITY",
                    "Existing contract reference or date range", contract_lookup,
                    f"Contract not found for vendor '{vendor_name}' "
                    f"with lookup '{contract_lookup}'",
                )
            else:
                validated["contract_id"] = str(contract_id)
    elif "|" in contract_lookup:
        # Vendor resolution failed but format is suspicious — validate date syntax
        parts = contract_lookup.split("|", 1)
        if len(parts) == 2:
            start_d = _parse_date(parts[0].strip())
            end_d = _parse_date(parts[1].strip())
            if not start_d or not end_d:
                _add_error(
                    errors, row_number, "contract_lookup", "FORMAT",
                    "YYYY-MM-DD|YYYY-MM-DD", contract_lookup,
                    f"Invalid date range format: '{contract_lookup}'. "
                    f"Expected YYYY-MM-DD|YYYY-MM-DD",
                )

    # ── Derive enrichment_type for field-level validation ─────────────────────
    enrichment_type_val = validated.get("enrichment_type", "")

    # ── CLAUSE fields ──────────────────────────────────────────────────────────
    if enrichment_type_val == "CLAUSE":
        # Required: clause_type
        clause_type = row.get("clause_type", "").strip().upper()
        if not clause_type:
            _add_error(
                errors, row_number, "clause_type", "REQUIRED",
                ", ".join(e.value for e in ClauseType), "",
                "clause_type is required for CLAUSE rows",
            )
        elif clause_type not in _VALID_CLAUSE_TYPES:
            _add_error(
                errors, row_number, "clause_type", "VALIDATION",
                ", ".join(e.value for e in ClauseType), clause_type,
                f"Invalid clause_type: '{clause_type}'",
            )
        else:
            validated["clause_type"] = clause_type

        # Required: clause_summary
        clause_summary = row.get("clause_summary", "").strip()
        if not clause_summary:
            _add_error(
                errors, row_number, "clause_summary", "REQUIRED",
                "Non-empty text", "", "clause_summary is required for CLAUSE rows",
            )
        else:
            validated["clause_summary"] = clause_summary

        # Optional: is_favorable
        favorable_str = row.get("is_favorable", "").strip()
        if favorable_str:
            favorable_val = _parse_bool(favorable_str)
            if favorable_val is None:
                _add_error(
                    errors, row_number, "is_favorable", "FORMAT",
                    "TRUE/FALSE", favorable_str,
                    f"Invalid boolean: '{favorable_str}'",
                )
            else:
                validated["is_favorable"] = favorable_val
        else:
            validated["is_favorable"] = None

        # Optional: renewal_relevance (default: INFORMATIONAL)
        relevance_str = row.get("renewal_relevance", "").strip().upper()
        if relevance_str:
            if relevance_str not in _VALID_RENEWAL_RELEVANCES:
                _add_error(
                    errors, row_number, "renewal_relevance", "VALIDATION",
                    ", ".join(e.value for e in RenewalRelevance), relevance_str,
                    f"Invalid renewal_relevance: '{relevance_str}'",
                )
            else:
                validated["renewal_relevance"] = relevance_str
        else:
            validated["renewal_relevance"] = RenewalRelevance.INFORMATIONAL.value

        # Optional: source_reference
        validated["source_reference"] = row.get("source_reference", "").strip() or None

    # ── ESCALATION_TERM fields ─────────────────────────────────────────────────
    elif enrichment_type_val == "ESCALATION_TERM":
        # Required: escalation_type
        escalation_type = row.get("escalation_type", "").strip().upper()
        if not escalation_type:
            _add_error(
                errors, row_number, "escalation_type", "REQUIRED",
                ", ".join(e.value for e in EscalationType), "",
                "escalation_type is required for ESCALATION_TERM rows",
            )
        elif escalation_type not in _VALID_ESCALATION_TYPES:
            _add_error(
                errors, row_number, "escalation_type", "VALIDATION",
                ", ".join(e.value for e in EscalationType), escalation_type,
                f"Invalid escalation_type: '{escalation_type}'",
            )
        else:
            validated["escalation_type"] = escalation_type

        # Optional: fixed_rate_pct
        fixed_rate_str = row.get("fixed_rate_pct", "").strip()
        if fixed_rate_str:
            fixed_rate = _parse_decimal(fixed_rate_str)
            if fixed_rate is None:
                _add_error(
                    errors, row_number, "fixed_rate_pct", "FORMAT",
                    "Decimal number", fixed_rate_str,
                    f"Invalid decimal: '{fixed_rate_str}'",
                )
            else:
                validated["fixed_rate_pct"] = fixed_rate
        else:
            validated["fixed_rate_pct"] = None

        # Optional: cpi_spread_pct
        cpi_str = row.get("cpi_spread_pct", "").strip()
        if cpi_str:
            cpi_spread = _parse_decimal(cpi_str)
            if cpi_spread is None:
                _add_error(
                    errors, row_number, "cpi_spread_pct", "FORMAT",
                    "Decimal number", cpi_str,
                    f"Invalid decimal: '{cpi_str}'",
                )
            else:
                validated["cpi_spread_pct"] = cpi_spread
        else:
            validated["cpi_spread_pct"] = None

        # Optional: cap_pct
        cap_str = row.get("cap_pct", "").strip()
        if cap_str:
            cap_pct = _parse_decimal(cap_str)
            if cap_pct is None:
                _add_error(
                    errors, row_number, "cap_pct", "FORMAT",
                    "Decimal number", cap_str,
                    f"Invalid decimal: '{cap_str}'",
                )
            else:
                validated["cap_pct"] = cap_pct
        else:
            validated["cap_pct"] = None

        # Optional: floor_pct
        floor_str = row.get("floor_pct", "").strip()
        if floor_str:
            floor_pct = _parse_decimal(floor_str)
            if floor_pct is None:
                _add_error(
                    errors, row_number, "floor_pct", "FORMAT",
                    "Decimal number", floor_str,
                    f"Invalid decimal: '{floor_str}'",
                )
            else:
                validated["floor_pct"] = floor_pct
        else:
            validated["floor_pct"] = None

        # Optional: applies_from_year (default: 1)
        from_year_str = row.get("applies_from_year", "").strip()
        if from_year_str:
            from_year = _parse_int(from_year_str)
            if from_year is None:
                _add_error(
                    errors, row_number, "applies_from_year", "FORMAT",
                    "Integer", from_year_str,
                    f"Invalid integer: '{from_year_str}'",
                )
            else:
                validated["applies_from_year"] = from_year
        else:
            validated["applies_from_year"] = 1

        # Optional: applies_until_year
        until_year_str = row.get("applies_until_year", "").strip()
        if until_year_str:
            until_year = _parse_int(until_year_str)
            if until_year is None:
                _add_error(
                    errors, row_number, "applies_until_year", "FORMAT",
                    "Integer", until_year_str,
                    f"Invalid integer: '{until_year_str}'",
                )
            else:
                validated["applies_until_year"] = until_year
        else:
            validated["applies_until_year"] = None

        # Optional: notes
        validated["notes"] = row.get("notes", "").strip() or None

        # ── Cross-field validation ─────────────────────────────────────────────
        if "escalation_type" in validated:
            esc_type = validated["escalation_type"]
            fixed_rate = validated.get("fixed_rate_pct")
            cpi_spread = validated.get("cpi_spread_pct")
            cap = validated.get("cap_pct")
            floor = validated.get("floor_pct")
            from_yr = validated.get("applies_from_year")
            until_yr = validated.get("applies_until_year")

            if esc_type == EscalationType.FIXED_PERCENTAGE.value:
                if fixed_rate is None or fixed_rate <= 0:
                    _add_error(
                        errors, row_number, "fixed_rate_pct", "BUSINESS_RULE",
                        "Positive decimal",
                        str(fixed_rate) if fixed_rate is not None else "",
                        "FIXED_PERCENTAGE escalation_type requires fixed_rate_pct > 0",
                    )

            if esc_type == EscalationType.CPI_PLUS.value:
                if cpi_spread is None:
                    _add_error(
                        errors, row_number, "cpi_spread_pct", "BUSINESS_RULE",
                        "Decimal number", "",
                        "CPI_PLUS escalation_type requires cpi_spread_pct to be set",
                    )

            if cap is not None and floor is not None and cap <= floor:
                _add_error(
                    errors, row_number, "cap_pct", "BUSINESS_RULE",
                    f"> floor_pct ({floor})", str(cap),
                    f"cap_pct ({cap}) must be > floor_pct ({floor})",
                )

            if until_yr is not None and from_yr is not None and until_yr <= from_yr:
                _add_error(
                    errors, row_number, "applies_until_year", "BUSINESS_RULE",
                    f"> applies_from_year ({from_yr})", str(until_yr),
                    f"applies_until_year ({until_yr}) must be > applies_from_year ({from_yr})",
                )

    # ── Return None if any errors were added ──────────────────────────────────
    if len(errors) > row_errors_before:
        return None

    # contract_id is required — row is invalid without it.
    # In practice all contract lookup failures add an error above, so this branch
    # is unreachable. The guard remains as a safety net and now explicitly records
    # an error so the user always receives an explanation if it triggers.
    if "contract_id" not in validated:
        _add_error(
            errors, row_number, "contract_lookup", "INTERNAL",
            "Resolved contract_id", validated.get("contract_lookup", ""),
            "Contract could not be resolved — check vendor_name and contract_lookup",
        )
        return None

    return ValidatedContractEnrichmentRow(**validated)


# ─── Public API ────────────────────────────────────────────────────────────────


async def validate_contract_enrichment_rows(
    session: AsyncSession,
    rows: list[dict[str, str]],
) -> tuple[list[ValidatedContractEnrichmentRow], list[dict]]:
    """Validate all CONTRACT_ENRICHMENT rows.

    Resolves vendor names and contract lookups (by reference or date range)
    in bulk before per-row validation to avoid N DB round-trips.

    Returns:
        (validated_rows, errors) where validated_rows contain resolved UUIDs.
    """
    cache = await _build_lookup_cache(session)

    validated_rows: list[ValidatedContractEnrichmentRow] = []
    errors: list[dict] = []

    # ── Pre-resolve contracts for all unique (vendor_id, contract_lookup) pairs ──
    unique_lookups: set[tuple[UUID, str]] = set()
    for row in rows:
        v_name = row.get("vendor_name", "").strip()
        lookup = row.get("contract_lookup", "").strip()
        if not (v_name and lookup):
            continue
        vendor, _ = cache.find_vendor(v_name)
        if not vendor:
            continue
        unique_lookups.add((vendor.vendor_id, lookup))

    resolved_contracts: dict[tuple[UUID, str], UUID | None] = {}
    ambiguous_contracts: set[tuple[UUID, str]] = set()

    for vendor_id, lookup_str in unique_lookups:
        if "|" in lookup_str:
            # Date range lookup — split on first '|' only
            parts = lookup_str.split("|", 1)
            start_str = parts[0].strip()
            end_str = parts[1].strip()
            start_d = _parse_date(start_str)
            end_d = _parse_date(end_str)
            if start_d is None or end_d is None:
                # Invalid date format — mark not found; per-row validation errors
                resolved_contracts[(vendor_id, lookup_str)] = None
            else:
                contract_id, is_ambiguous = await _resolve_contract_by_dates(
                    session, vendor_id, start_d, end_d,
                )
                if is_ambiguous:
                    ambiguous_contracts.add((vendor_id, lookup_str))
                    resolved_contracts[(vendor_id, lookup_str)] = None
                else:
                    resolved_contracts[(vendor_id, lookup_str)] = contract_id
        else:
            # Reference lookup
            contract_id = await _resolve_contract_by_reference(
                session, vendor_id, lookup_str,
            )
            resolved_contracts[(vendor_id, lookup_str)] = contract_id

    # ── Per-row validation ────────────────────────────────────────────────────
    for idx, row in enumerate(rows):
        row_number = idx + 1  # 1-indexed for user display
        result = _validate_contract_enrichment_row(
            row, row_number, cache, errors, resolved_contracts, ambiguous_contracts,
        )
        if result is not None:
            validated_rows.append(result)

    return validated_rows, errors
