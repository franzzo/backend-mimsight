"""Integration tests for the CONTRACT_ENRICHMENT ingestion loader and validator.

Covers:
 1. CLAUSE row with contract lookup by reference — creates ContractClause
 2. CLAUSE row with contract lookup by dates — creates ContractClause
 3. Ambiguous date lookup (two contracts match) — produces BUSINESS_RULE error
 4. ESCALATION_TERM row — creates ContractEscalationTerm
 5. Invalid clause_type value — produces VALIDATION error
 6. Non-existent contract — produces REFERENTIAL_INTEGRITY error
 7. INCREMENTAL_UPDATE updates existing clause and term
 8. FULL_REPLACE deletes all existing clauses/terms and re-inserts
 9. FIXED_PERCENTAGE without fixed_rate_pct — produces cross-field error
10. created_by is set on all created records
"""

import uuid
from datetime import date
from decimal import Decimal
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

from app.domains.contracts.models import ContractClause, ContractEscalationTerm
from app.domains.ingestion.loaders.contract_enrichment import _load_contract_enrichment
from app.domains.ingestion.row_models.contract_enrichment import ValidatedContractEnrichmentRow
from app.domains.ingestion.validators.contract_enrichment import validate_contract_enrichment_rows
from app.shared.enums import ClauseType, EscalationType, IngestionMode, RenewalRelevance

# ─── Deterministic test IDs ────────────────────────────────────────────────────

TENANT_ID = uuid.UUID(int=1)
USER_ID = uuid.UUID(int=2)
VENDOR_ID = uuid.UUID(int=3)
CONTRACT_ID = uuid.UUID(int=4)
CONTRACT_ID_2 = uuid.UUID(int=5)
CLAUSE_ID = uuid.UUID(int=6)
TERM_ID = uuid.UUID(int=7)


# ─── Shared helpers ────────────────────────────────────────────────────────────


def _make_batch(mode: IngestionMode = IngestionMode.APPEND) -> MagicMock:
    batch = MagicMock()
    batch.tenant_id = TENANT_ID
    batch.ingestion_mode = mode
    return batch


def _make_clause_row(**overrides: Any) -> ValidatedContractEnrichmentRow:
    defaults: dict[str, Any] = dict(
        row_number=1,
        enrichment_type="CLAUSE",
        vendor_name="Bloomberg",
        vendor_id=VENDOR_ID,
        contract_lookup="BLG-2024-001",
        contract_id=CONTRACT_ID,
        clause_type="MFN",
        clause_summary="Most favoured nation clause",
        renewal_relevance="CRITICAL",
    )
    defaults.update(overrides)
    return ValidatedContractEnrichmentRow(**defaults)


def _make_term_row(**overrides: Any) -> ValidatedContractEnrichmentRow:
    defaults: dict[str, Any] = dict(
        row_number=1,
        enrichment_type="ESCALATION_TERM",
        vendor_name="Refinitiv",
        vendor_id=VENDOR_ID,
        contract_lookup="2024-01-01|2025-12-31",
        contract_id=CONTRACT_ID,
        escalation_type="CPI_PLUS",
        cpi_spread_pct=Decimal("1.5"),
        cap_pct=Decimal("5.0"),
        applies_from_year=1,
    )
    defaults.update(overrides)
    return ValidatedContractEnrichmentRow(**defaults)


def _make_session_no_existing() -> AsyncMock:
    """AsyncMock session with no pre-existing records."""
    session = AsyncMock()

    execute_result = MagicMock()
    execute_result.scalars.return_value.first.return_value = None
    execute_result.scalars.return_value.all.return_value = []
    session.execute = AsyncMock(return_value=execute_result)

    added: list = []

    def _add(obj):
        if isinstance(obj, ContractClause) and not getattr(obj, "clause_id", None):
            obj.clause_id = uuid.uuid4()
        if isinstance(obj, ContractEscalationTerm) and not getattr(obj, "escalation_term_id", None):
            obj.escalation_term_id = uuid.uuid4()
        added.append(obj)

    session.add = MagicMock(side_effect=_add)
    session._added = added
    return session


# ─── Loader Tests ──────────────────────────────────────────────────────────────


@patch("app.domains.ingestion.loaders.contract_enrichment.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.contract_enrichment.model_to_dict", return_value={})
async def test_clause_created_by_set(mock_model_to_dict, mock_audit):
    """ContractClause.created_by is set from user_id (test 10)."""
    session = _make_session_no_existing()
    batch = _make_batch()
    row = _make_clause_row()

    result = await _load_contract_enrichment(session, [row], batch, USER_ID)

    clauses = [o for o in session._added if isinstance(o, ContractClause)]
    assert len(clauses) == 1
    assert clauses[0].created_by == USER_ID
    assert result["clauses_created"] == 1
    assert result["clauses_updated"] == 0
    assert result["clauses_skipped"] == 0


@patch("app.domains.ingestion.loaders.contract_enrichment.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.contract_enrichment.model_to_dict", return_value={})
async def test_clause_fields_populated(mock_model_to_dict, mock_audit):
    """All clause fields are set correctly on the created ContractClause (test 1 — ref lookup)."""
    session = _make_session_no_existing()
    batch = _make_batch()
    row = _make_clause_row(
        is_favorable=True,
        source_reference="Section 7.3, Page 14",
    )

    await _load_contract_enrichment(session, [row], batch, USER_ID)

    clause = next(o for o in session._added if isinstance(o, ContractClause))
    assert clause.tenant_id == TENANT_ID
    assert clause.contract_id == CONTRACT_ID
    assert clause.clause_type == ClauseType.MFN
    assert clause.clause_summary == "Most favoured nation clause"
    assert clause.is_favorable is True
    assert clause.renewal_relevance == RenewalRelevance.CRITICAL
    assert clause.source_reference == "Section 7.3, Page 14"
    assert clause.created_by == USER_ID


@patch("app.domains.ingestion.loaders.contract_enrichment.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.contract_enrichment.model_to_dict", return_value={})
async def test_clause_created_by_dates_lookup(mock_model_to_dict, mock_audit):
    """CLAUSE row with contract resolved via date-range lookup creates ContractClause (test 2)."""
    session = _make_session_no_existing()
    batch = _make_batch()
    row = _make_clause_row(contract_lookup="2024-01-01|2025-12-31")

    result = await _load_contract_enrichment(session, [row], batch, USER_ID)

    clauses = [o for o in session._added if isinstance(o, ContractClause)]
    assert len(clauses) == 1
    assert result["clauses_created"] == 1


@patch("app.domains.ingestion.loaders.contract_enrichment.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.contract_enrichment.model_to_dict", return_value={})
async def test_escalation_term_created(mock_model_to_dict, mock_audit):
    """ContractEscalationTerm is created correctly (test 4)."""
    session = _make_session_no_existing()
    batch = _make_batch()
    row = _make_term_row()

    result = await _load_contract_enrichment(session, [row], batch, USER_ID)

    terms = [o for o in session._added if isinstance(o, ContractEscalationTerm)]
    assert len(terms) == 1
    t = terms[0]
    assert t.tenant_id == TENANT_ID
    assert t.contract_id == CONTRACT_ID
    assert t.escalation_type == EscalationType.CPI_PLUS
    assert t.cpi_spread_pct == Decimal("1.5")
    assert t.cap_pct == Decimal("5.0")
    assert t.applies_from_year == 1
    assert t.created_by == USER_ID
    assert result["escalation_terms_created"] == 1
    assert result["escalation_terms_updated"] == 0
    assert result["escalation_terms_skipped"] == 0


@patch("app.domains.ingestion.loaders.contract_enrichment.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.contract_enrichment.model_to_dict", return_value={})
async def test_append_mode_skips_existing_clause(mock_model_to_dict, mock_audit):
    """APPEND: skips existing clause (contract_id, clause_type) match."""
    session = AsyncMock()
    existing_clause = MagicMock(spec=ContractClause)
    existing_clause.clause_id = CLAUSE_ID
    existing_clause.deleted_at = None

    check_result = MagicMock()
    check_result.scalars.return_value.first.return_value = existing_clause
    session.execute = AsyncMock(return_value=check_result)

    added: list = []
    session.add = MagicMock(side_effect=added.append)
    session._added = added

    batch = _make_batch(IngestionMode.APPEND)
    row = _make_clause_row()

    result = await _load_contract_enrichment(session, [row], batch, USER_ID)

    new_clauses = [o for o in session._added if isinstance(o, ContractClause)]
    assert len(new_clauses) == 0
    assert result["clauses_skipped"] == 1
    assert result["clauses_created"] == 0


@patch("app.domains.ingestion.loaders.contract_enrichment.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.contract_enrichment.model_to_dict", return_value={})
async def test_incremental_update_updates_clause(mock_model_to_dict, mock_audit):
    """INCREMENTAL_UPDATE: updates mutable clause fields (test 7)."""
    session = AsyncMock()

    existing_clause = MagicMock(spec=ContractClause)
    existing_clause.clause_id = CLAUSE_ID
    existing_clause.deleted_at = None
    existing_clause.clause_summary = "Old summary"
    existing_clause.is_favorable = None
    existing_clause.renewal_relevance = RenewalRelevance.INFORMATIONAL
    existing_clause.source_reference = None
    existing_clause.updated_by = None

    check_result = MagicMock()
    check_result.scalars.return_value.first.return_value = existing_clause
    session.execute = AsyncMock(return_value=check_result)

    added: list = []
    session.add = MagicMock(side_effect=added.append)
    session._added = added

    batch = _make_batch(IngestionMode.INCREMENTAL_UPDATE)
    row = _make_clause_row(
        clause_summary="Updated MFN clause text",
        is_favorable=True,
        renewal_relevance="IMPORTANT",
        source_reference="Page 22",
    )

    result = await _load_contract_enrichment(session, [row], batch, USER_ID)

    new_clauses = [o for o in session._added if isinstance(o, ContractClause)]
    assert len(new_clauses) == 0
    assert result["clauses_updated"] == 1
    assert result["clauses_created"] == 0
    assert existing_clause.clause_summary == "Updated MFN clause text"
    assert existing_clause.is_favorable is True
    assert existing_clause.renewal_relevance == RenewalRelevance.IMPORTANT
    assert existing_clause.source_reference == "Page 22"
    assert existing_clause.updated_by == USER_ID


@patch("app.domains.ingestion.loaders.contract_enrichment.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.contract_enrichment.model_to_dict", return_value={})
async def test_incremental_update_updates_term(mock_model_to_dict, mock_audit):
    """INCREMENTAL_UPDATE: updates mutable escalation term fields (test 7)."""
    session = AsyncMock()

    existing_term = MagicMock(spec=ContractEscalationTerm)
    existing_term.escalation_term_id = TERM_ID
    existing_term.deleted_at = None
    existing_term.fixed_rate_pct = None
    existing_term.cpi_spread_pct = Decimal("1.0")
    existing_term.cap_pct = None
    existing_term.floor_pct = None
    existing_term.applies_from_year = 1
    existing_term.applies_until_year = None
    existing_term.notes = None
    existing_term.updated_by = None

    check_result = MagicMock()
    check_result.scalars.return_value.first.return_value = existing_term
    session.execute = AsyncMock(return_value=check_result)

    added: list = []
    session.add = MagicMock(side_effect=added.append)
    session._added = added

    batch = _make_batch(IngestionMode.INCREMENTAL_UPDATE)
    row = _make_term_row(
        cpi_spread_pct=Decimal("2.0"),
        cap_pct=Decimal("6.0"),
        notes="Updated cap",
    )

    result = await _load_contract_enrichment(session, [row], batch, USER_ID)

    new_terms = [o for o in session._added if isinstance(o, ContractEscalationTerm)]
    assert len(new_terms) == 0
    assert result["escalation_terms_updated"] == 1
    assert result["escalation_terms_created"] == 0
    assert existing_term.cpi_spread_pct == Decimal("2.0")
    assert existing_term.cap_pct == Decimal("6.0")
    assert existing_term.notes == "Updated cap"
    assert existing_term.updated_by == USER_ID


@patch("app.domains.ingestion.loaders.contract_enrichment.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.contract_enrichment.model_to_dict", return_value={})
async def test_full_replace_clauses(mock_model_to_dict, mock_audit):
    """FULL_REPLACE: soft-deletes all existing clauses for contract, then inserts fresh (test 8)."""
    session = AsyncMock()

    existing_clause = MagicMock(spec=ContractClause)
    existing_clause.clause_id = CLAUSE_ID
    existing_clause.deleted_at = None
    existing_clause.updated_by = None

    # First execute: FULL_REPLACE clearing → returns existing clause
    clear_result = MagicMock()
    clear_result.scalars.return_value.all.return_value = [existing_clause]
    # Second execute: duplicate check after clearing → none found
    check_result = MagicMock()
    check_result.scalars.return_value.first.return_value = None

    session.execute = AsyncMock(side_effect=[clear_result, check_result])

    added: list = []

    def _add(obj):
        if isinstance(obj, ContractClause) and not getattr(obj, "clause_id", None):
            obj.clause_id = uuid.uuid4()
        added.append(obj)

    session.add = MagicMock(side_effect=_add)
    session._added = added

    batch = _make_batch(IngestionMode.FULL_REPLACE)
    row = _make_clause_row()

    result = await _load_contract_enrichment(session, [row], batch, USER_ID)

    assert existing_clause.deleted_at is not None, "Existing clause should be soft-deleted"
    assert existing_clause.updated_by == USER_ID
    new_clauses = [o for o in session._added if isinstance(o, ContractClause)]
    assert len(new_clauses) == 1
    assert result["clauses_created"] == 1
    assert result["clauses_skipped"] == 0


@patch("app.domains.ingestion.loaders.contract_enrichment.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.contract_enrichment.model_to_dict", return_value={})
async def test_full_replace_escalation_terms(mock_model_to_dict, mock_audit):
    """FULL_REPLACE: soft-deletes all existing escalation terms for contract, then inserts (test 8)."""
    session = AsyncMock()

    existing_term = MagicMock(spec=ContractEscalationTerm)
    existing_term.escalation_term_id = TERM_ID
    existing_term.deleted_at = None
    existing_term.updated_by = None

    clear_result = MagicMock()
    clear_result.scalars.return_value.all.return_value = [existing_term]
    check_result = MagicMock()
    check_result.scalars.return_value.first.return_value = None

    session.execute = AsyncMock(side_effect=[clear_result, check_result])

    added: list = []

    def _add(obj):
        if isinstance(obj, ContractEscalationTerm) and not getattr(obj, "escalation_term_id", None):
            obj.escalation_term_id = uuid.uuid4()
        added.append(obj)

    session.add = MagicMock(side_effect=_add)
    session._added = added

    batch = _make_batch(IngestionMode.FULL_REPLACE)
    row = _make_term_row()

    result = await _load_contract_enrichment(session, [row], batch, USER_ID)

    assert existing_term.deleted_at is not None
    assert existing_term.updated_by == USER_ID
    new_terms = [o for o in session._added if isinstance(o, ContractEscalationTerm)]
    assert len(new_terms) == 1
    assert result["escalation_terms_created"] == 1


# ─── Validator Tests ───────────────────────────────────────────────────────────


def _make_mock_cache(vendor_id: uuid.UUID = VENDOR_ID) -> MagicMock:
    """Mock _LookupCache with a resolvable vendor."""
    mock_vendor = MagicMock()
    mock_vendor.vendor_id = vendor_id
    mock_vendor.vendor_name = "Bloomberg"

    cache = MagicMock()
    cache.find_vendor.return_value = (mock_vendor, None)
    return cache


def _make_mock_contract(contract_id: uuid.UUID = CONTRACT_ID) -> MagicMock:
    """Mock Contract ORM object."""
    c = MagicMock()
    c.contract_id = contract_id
    return c


def _clause_row(**overrides) -> dict:
    """Minimal valid CLAUSE CSV row."""
    base = {
        "enrichment_type": "CLAUSE",
        "vendor_name": "Bloomberg",
        "contract_lookup": "BLG-2024-001",
        "clause_type": "MFN",
        "clause_summary": "Most favoured nation clause",
    }
    base.update(overrides)
    return base


def _term_row(**overrides) -> dict:
    """Minimal valid ESCALATION_TERM CSV row."""
    base = {
        "enrichment_type": "ESCALATION_TERM",
        "vendor_name": "Bloomberg",
        "contract_lookup": "2024-01-01|2025-12-31",
        "escalation_type": "CPI_PLUS",
        "cpi_spread_pct": "1.5",
    }
    base.update(overrides)
    return base


def _make_single_contract_execute_result(contract_id: uuid.UUID = CONTRACT_ID) -> MagicMock:
    """Return a mock execute result yielding exactly one contract."""
    contract = _make_mock_contract(contract_id)
    result = MagicMock()
    result.scalars.return_value.all.return_value = [contract]
    result.scalars.return_value.first.return_value = contract
    return result


@patch("app.domains.ingestion.validators.contract_enrichment._build_lookup_cache", new_callable=AsyncMock)
async def test_clause_by_reference_valid(mock_build_cache):
    """CLAUSE row with contract_lookup by reference produces a validated row (test 1)."""
    mock_build_cache.return_value = _make_mock_cache()
    session = AsyncMock()

    # Reference lookup — single contract found
    session.execute = AsyncMock(return_value=_make_single_contract_execute_result())

    validated, errors = await validate_contract_enrichment_rows(session, [_clause_row()])

    assert len(validated) == 1
    assert len(errors) == 0
    assert validated[0].contract_id == CONTRACT_ID
    assert validated[0].clause_type == "MFN"
    assert validated[0].renewal_relevance == RenewalRelevance.INFORMATIONAL.value  # default


@patch("app.domains.ingestion.validators.contract_enrichment._build_lookup_cache", new_callable=AsyncMock)
async def test_clause_by_dates_valid(mock_build_cache):
    """CLAUSE row with contract_lookup by date range produces a validated row (test 2)."""
    mock_build_cache.return_value = _make_mock_cache()
    session = AsyncMock()

    session.execute = AsyncMock(return_value=_make_single_contract_execute_result())

    validated, errors = await validate_contract_enrichment_rows(
        session,
        [_clause_row(contract_lookup="2024-01-01|2025-12-31")],
    )

    assert len(validated) == 1
    assert len(errors) == 0
    assert validated[0].contract_id == CONTRACT_ID


@patch("app.domains.ingestion.validators.contract_enrichment._build_lookup_cache", new_callable=AsyncMock)
async def test_ambiguous_date_lookup_produces_business_rule_error(mock_build_cache):
    """Ambiguous date-range lookup (two contracts match) produces a BUSINESS_RULE error (test 3)."""
    mock_build_cache.return_value = _make_mock_cache()
    session = AsyncMock()

    # Two contracts returned → ambiguous
    contract_a = _make_mock_contract(CONTRACT_ID)
    contract_b = _make_mock_contract(CONTRACT_ID_2)
    ambiguous_result = MagicMock()
    ambiguous_result.scalars.return_value.all.return_value = [contract_a, contract_b]
    session.execute = AsyncMock(return_value=ambiguous_result)

    validated, errors = await validate_contract_enrichment_rows(
        session,
        [_clause_row(contract_lookup="2024-01-01|2025-12-31")],
    )

    assert len(validated) == 0
    lookup_errors = [e for e in errors if e["field_name"] == "contract_lookup"]
    assert len(lookup_errors) == 1
    assert lookup_errors[0]["error_type"] == "BUSINESS_RULE"
    assert "Ambiguous" in lookup_errors[0]["error_message"]
    assert "contract_reference" in lookup_errors[0]["error_message"]


@patch("app.domains.ingestion.validators.contract_enrichment._build_lookup_cache", new_callable=AsyncMock)
async def test_escalation_term_valid(mock_build_cache):
    """ESCALATION_TERM row produces a validated row (test 4)."""
    mock_build_cache.return_value = _make_mock_cache()
    session = AsyncMock()

    session.execute = AsyncMock(return_value=_make_single_contract_execute_result())

    validated, errors = await validate_contract_enrichment_rows(session, [_term_row()])

    assert len(validated) == 1
    assert len(errors) == 0
    assert validated[0].enrichment_type == "ESCALATION_TERM"
    assert validated[0].escalation_type == "CPI_PLUS"


@patch("app.domains.ingestion.validators.contract_enrichment._build_lookup_cache", new_callable=AsyncMock)
async def test_invalid_clause_type_produces_validation_error(mock_build_cache):
    """Invalid clause_type produces a VALIDATION error (test 5)."""
    mock_build_cache.return_value = _make_mock_cache()
    session = AsyncMock()

    session.execute = AsyncMock(return_value=_make_single_contract_execute_result())

    validated, errors = await validate_contract_enrichment_rows(
        session,
        [_clause_row(clause_type="INVALID_TYPE")],
    )

    assert len(validated) == 0
    clause_errors = [e for e in errors if e["field_name"] == "clause_type"]
    assert len(clause_errors) == 1
    assert clause_errors[0]["error_type"] == "VALIDATION"


@patch("app.domains.ingestion.validators.contract_enrichment._build_lookup_cache", new_callable=AsyncMock)
async def test_nonexistent_contract_produces_referential_integrity_error(mock_build_cache):
    """Non-existent contract produces a REFERENTIAL_INTEGRITY error (test 6)."""
    mock_build_cache.return_value = _make_mock_cache()
    session = AsyncMock()

    # No contracts found
    not_found_result = MagicMock()
    not_found_result.scalars.return_value.all.return_value = []
    not_found_result.scalars.return_value.first.return_value = None
    session.execute = AsyncMock(return_value=not_found_result)

    validated, errors = await validate_contract_enrichment_rows(
        session,
        [_clause_row(contract_lookup="NONEXISTENT-REF")],
    )

    assert len(validated) == 0
    lookup_errors = [e for e in errors if e["field_name"] == "contract_lookup"]
    assert len(lookup_errors) == 1
    assert lookup_errors[0]["error_type"] == "REFERENTIAL_INTEGRITY"


@patch("app.domains.ingestion.validators.contract_enrichment._build_lookup_cache", new_callable=AsyncMock)
async def test_fixed_percentage_without_rate_produces_business_rule_error(mock_build_cache):
    """FIXED_PERCENTAGE without fixed_rate_pct produces a BUSINESS_RULE error (test 9)."""
    mock_build_cache.return_value = _make_mock_cache()
    session = AsyncMock()

    session.execute = AsyncMock(return_value=_make_single_contract_execute_result())

    validated, errors = await validate_contract_enrichment_rows(
        session,
        [_term_row(escalation_type="FIXED_PERCENTAGE", cpi_spread_pct="")],
    )

    assert len(validated) == 0
    rate_errors = [e for e in errors if e["field_name"] == "fixed_rate_pct"]
    assert len(rate_errors) == 1
    assert rate_errors[0]["error_type"] == "BUSINESS_RULE"
    assert "FIXED_PERCENTAGE" in rate_errors[0]["error_message"]


@patch("app.domains.ingestion.validators.contract_enrichment._build_lookup_cache", new_callable=AsyncMock)
async def test_unknown_vendor_produces_referential_integrity_error(mock_build_cache):
    """Unknown vendor produces REFERENTIAL_INTEGRITY error on vendor_name."""
    cache = MagicMock()
    cache.find_vendor.return_value = (None, "Bloomberg")
    mock_build_cache.return_value = cache

    session = AsyncMock()
    validated, errors = await validate_contract_enrichment_rows(
        session,
        [_clause_row(vendor_name="UnknownVendor")],
    )

    assert len(validated) == 0
    vendor_errors = [e for e in errors if e["field_name"] == "vendor_name"]
    assert len(vendor_errors) == 1
    assert vendor_errors[0]["error_type"] == "REFERENTIAL_INTEGRITY"


@patch("app.domains.ingestion.validators.contract_enrichment._build_lookup_cache", new_callable=AsyncMock)
async def test_renewal_relevance_defaults_to_informational(mock_build_cache):
    """renewal_relevance defaults to INFORMATIONAL when not supplied."""
    mock_build_cache.return_value = _make_mock_cache()
    session = AsyncMock()

    session.execute = AsyncMock(return_value=_make_single_contract_execute_result())

    validated, errors = await validate_contract_enrichment_rows(
        session,
        [_clause_row(renewal_relevance="")],
    )

    assert len(validated) == 1
    assert len(errors) == 0
    assert validated[0].renewal_relevance == RenewalRelevance.INFORMATIONAL.value


@patch("app.domains.ingestion.validators.contract_enrichment._build_lookup_cache", new_callable=AsyncMock)
async def test_cap_below_floor_produces_business_rule_error(mock_build_cache):
    """cap_pct <= floor_pct produces a BUSINESS_RULE error."""
    mock_build_cache.return_value = _make_mock_cache()
    session = AsyncMock()

    session.execute = AsyncMock(return_value=_make_single_contract_execute_result())

    validated, errors = await validate_contract_enrichment_rows(
        session,
        [_term_row(cap_pct="2.0", floor_pct="5.0")],
    )

    assert len(validated) == 0
    cap_errors = [e for e in errors if e["field_name"] == "cap_pct"]
    assert len(cap_errors) == 1
    assert cap_errors[0]["error_type"] == "BUSINESS_RULE"


@patch("app.domains.ingestion.validators.contract_enrichment._build_lookup_cache", new_callable=AsyncMock)
async def test_applies_until_year_before_from_year_produces_error(mock_build_cache):
    """applies_until_year <= applies_from_year produces a BUSINESS_RULE error."""
    mock_build_cache.return_value = _make_mock_cache()
    session = AsyncMock()

    session.execute = AsyncMock(return_value=_make_single_contract_execute_result())

    validated, errors = await validate_contract_enrichment_rows(
        session,
        [_term_row(applies_from_year="3", applies_until_year="2")],
    )

    assert len(validated) == 0
    until_errors = [e for e in errors if e["field_name"] == "applies_until_year"]
    assert len(until_errors) == 1
    assert until_errors[0]["error_type"] == "BUSINESS_RULE"
