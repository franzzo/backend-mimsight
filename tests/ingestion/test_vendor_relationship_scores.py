"""Integration tests for the VENDOR_RELATIONSHIP_SCORES ingestion loader and validator.

Covers:
  - VendorRelationshipScore created with correct fields including created_by and assessed_by
  - APPEND mode: always creates a new score record
  - INCREMENTAL_UPDATE mode: finds by (vendor_id, assessment_date) and updates
  - FULL_REPLACE mode: soft-deletes all existing scores for vendor, then inserts fresh
  - Validator: unknown vendor → REFERENTIAL_INTEGRITY error
  - Validator: unknown assessed_by_email → REFERENTIAL_INTEGRITY error
  - Validator: score outside 1–5 → BUSINESS_RULE error
  - Validator: assessment_date in the future → BUSINESS_RULE error
  - Validator: invalid strategic_importance → VALIDATION error
  - Validator: existing (vendor_id, assessment_date) → WARNING in errors, row still validated
"""

import uuid
from datetime import date, timedelta
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

from app.domains.ingestion.loaders.vendor_relationship_scores import (
    _load_vendor_relationship_scores,
)
from app.domains.ingestion.row_models.vendor_relationship_scores import (
    ValidatedVendorRelationshipScoreRow,
)
from app.domains.ingestion.validators.vendor_relationship_scores import (
    validate_vendor_relationship_score_rows,
)
from app.domains.vendors.models import VendorRelationshipScore
from app.shared.enums import IngestionMode, StrategicImportance

# ─── Deterministic test IDs ───────────────────────────────────────────────────

TENANT_ID = uuid.UUID(int=1)
USER_ID = uuid.UUID(int=2)
VENDOR_ID = uuid.UUID(int=3)
ASSESSOR_ID = uuid.UUID(int=5)
SCORE_ID = uuid.UUID(int=9)

_TODAY = date.today()
_ASSESSMENT_DATE = (_TODAY - timedelta(days=30)).isoformat()


# ─── Shared helpers ───────────────────────────────────────────────────────────


def _make_batch(mode: IngestionMode = IngestionMode.APPEND) -> MagicMock:
    batch = MagicMock()
    batch.tenant_id = TENANT_ID
    batch.ingestion_mode = mode
    return batch


def _make_row(**overrides: Any) -> ValidatedVendorRelationshipScoreRow:
    defaults: dict[str, Any] = dict(
        row_number=1,
        vendor_name="TestVendor",
        vendor_id=VENDOR_ID,
        assessment_date=_ASSESSMENT_DATE,
        assessed_by_email="alice@example.com",
        assessed_by_id=ASSESSOR_ID,
        overall_score=4,
        responsiveness_score=5,
        flexibility_score=3,
        product_quality_score=4,
        value_for_money_score=3,
        strategic_importance="CRITICAL",
    )
    defaults.update(overrides)
    return ValidatedVendorRelationshipScoreRow(**defaults)


def _make_session_no_existing() -> AsyncMock:
    """AsyncMock session with no pre-existing VendorRelationshipScore records."""
    session = AsyncMock()

    execute_result = MagicMock()
    execute_result.scalars.return_value.first.return_value = None
    execute_result.scalars.return_value.all.return_value = []
    session.execute = AsyncMock(return_value=execute_result)

    added: list = []

    def _add(obj):
        if isinstance(obj, VendorRelationshipScore) and not getattr(obj, "score_id", None):
            obj.score_id = uuid.uuid4()
        added.append(obj)

    session.add = MagicMock(side_effect=_add)
    session._added = added
    return session


# ─── Loader Tests ─────────────────────────────────────────────────────────────


@patch("app.domains.ingestion.loaders.vendor_relationship_scores.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.vendor_relationship_scores.model_to_dict", return_value={})
async def test_score_created_by_and_assessed_by_populated(mock_model_to_dict, mock_audit):
    """VendorRelationshipScore.created_by and assessed_by are set correctly."""
    session = _make_session_no_existing()
    batch = _make_batch()
    row = _make_row()

    result = await _load_vendor_relationship_scores(session, [row], batch, USER_ID)

    scores = [o for o in session._added if isinstance(o, VendorRelationshipScore)]
    assert len(scores) == 1, "Expected one VendorRelationshipScore"
    assert scores[0].created_by == USER_ID
    assert scores[0].assessed_by == ASSESSOR_ID
    assert result["relationship_scores_created"] == 1
    assert result["relationship_scores_updated"] == 0


@patch("app.domains.ingestion.loaders.vendor_relationship_scores.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.vendor_relationship_scores.model_to_dict", return_value={})
async def test_score_fields_populated(mock_model_to_dict, mock_audit):
    """All score fields are stored correctly on the created record."""
    session = _make_session_no_existing()
    batch = _make_batch()
    row = _make_row(
        notes="Good responsiveness, pricing could improve",
    )

    await _load_vendor_relationship_scores(session, [row], batch, USER_ID)

    s = next(o for o in session._added if isinstance(o, VendorRelationshipScore))
    assert s.tenant_id == TENANT_ID
    assert s.vendor_id == VENDOR_ID
    assert s.assessment_date == date.fromisoformat(_ASSESSMENT_DATE)
    assert s.overall_score == 4
    assert s.responsiveness_score == 5
    assert s.flexibility_score == 3
    assert s.product_quality_score == 4
    assert s.value_for_money_score == 3
    assert s.strategic_importance == StrategicImportance.CRITICAL
    assert s.notes == "Good responsiveness, pricing could improve"
    assert s.created_by == USER_ID
    assert s.assessed_by == ASSESSOR_ID


@patch("app.domains.ingestion.loaders.vendor_relationship_scores.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.vendor_relationship_scores.model_to_dict", return_value={})
async def test_append_always_creates(mock_model_to_dict, mock_audit):
    """APPEND mode always creates a new score record (no dedup)."""
    session = _make_session_no_existing()
    batch = _make_batch(IngestionMode.APPEND)
    rows = [_make_row(row_number=1), _make_row(row_number=2)]

    result = await _load_vendor_relationship_scores(session, rows, batch, USER_ID)

    scores = [o for o in session._added if isinstance(o, VendorRelationshipScore)]
    assert len(scores) == 2, "APPEND should create both records"
    assert result["relationship_scores_created"] == 2


@patch("app.domains.ingestion.loaders.vendor_relationship_scores.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.vendor_relationship_scores.model_to_dict", return_value={})
async def test_incremental_update_updates_existing(mock_model_to_dict, mock_audit):
    """INCREMENTAL_UPDATE: finds by (vendor_id, assessment_date) and updates fields."""
    session = AsyncMock()

    existing_score = MagicMock(spec=VendorRelationshipScore)
    existing_score.score_id = SCORE_ID
    existing_score.deleted_at = None
    existing_score.overall_score = 3
    existing_score.responsiveness_score = 3
    existing_score.flexibility_score = 3
    existing_score.product_quality_score = 3
    existing_score.value_for_money_score = 3
    existing_score.strategic_importance = StrategicImportance.STANDARD
    existing_score.notes = None
    existing_score.updated_by = None

    check_result = MagicMock()
    check_result.scalars.return_value.first.return_value = existing_score
    session.execute = AsyncMock(return_value=check_result)

    added: list = []
    session.add = MagicMock(side_effect=added.append)
    session._added = added

    batch = _make_batch(IngestionMode.INCREMENTAL_UPDATE)
    row = _make_row(
        overall_score=5,
        responsiveness_score=5,
        flexibility_score=4,
        product_quality_score=5,
        value_for_money_score=4,
        strategic_importance="IMPORTANT",
        notes="Re-assessed",
    )

    result = await _load_vendor_relationship_scores(session, [row], batch, USER_ID)

    new_scores = [o for o in session._added if isinstance(o, VendorRelationshipScore)]
    assert len(new_scores) == 0, "INCREMENTAL_UPDATE should not create a new record"
    assert result["relationship_scores_updated"] == 1
    assert result["relationship_scores_created"] == 0

    assert existing_score.overall_score == 5
    assert existing_score.responsiveness_score == 5
    assert existing_score.strategic_importance == StrategicImportance.IMPORTANT
    assert existing_score.notes == "Re-assessed"
    assert existing_score.updated_by == USER_ID


@patch("app.domains.ingestion.loaders.vendor_relationship_scores.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.vendor_relationship_scores.model_to_dict", return_value={})
async def test_full_replace_soft_deletes_then_inserts(mock_model_to_dict, mock_audit):
    """FULL_REPLACE: soft-deletes all existing scores for vendor, then inserts fresh."""
    session = AsyncMock()

    existing_score = MagicMock(spec=VendorRelationshipScore)
    existing_score.score_id = SCORE_ID
    existing_score.deleted_at = None
    existing_score.updated_by = None

    clear_result = MagicMock()
    clear_result.scalars.return_value.all.return_value = [existing_score]
    session.execute = AsyncMock(return_value=clear_result)

    added: list = []

    def _add(obj):
        if isinstance(obj, VendorRelationshipScore) and not getattr(obj, "score_id", None):
            obj.score_id = uuid.uuid4()
        added.append(obj)

    session.add = MagicMock(side_effect=_add)
    session._added = added

    batch = _make_batch(IngestionMode.FULL_REPLACE)
    row = _make_row()

    result = await _load_vendor_relationship_scores(session, [row], batch, USER_ID)

    assert existing_score.deleted_at is not None, "Existing score should be soft-deleted"
    assert existing_score.updated_by == USER_ID

    new_scores = [o for o in session._added if isinstance(o, VendorRelationshipScore)]
    assert len(new_scores) == 1, "Expected one new VendorRelationshipScore"
    assert result["relationship_scores_created"] == 1


# ─── Validator Tests ──────────────────────────────────────────────────────────


def _make_mock_cache(
    vendor_id: uuid.UUID = VENDOR_ID,
    assessor_id: uuid.UUID = ASSESSOR_ID,
) -> MagicMock:
    """Mock _LookupCache with a resolvable vendor and assessor user."""
    mock_vendor = MagicMock()
    mock_vendor.vendor_id = vendor_id
    mock_vendor.vendor_name = "TestVendor"

    mock_user = MagicMock()
    mock_user.user_id = assessor_id

    cache = MagicMock()
    cache.find_vendor.return_value = (mock_vendor, None)
    cache.find_user_by_email.return_value = mock_user
    return cache


def _minimal_row(**overrides) -> dict:
    """Return the minimum required fields for a VENDOR_RELATIONSHIP_SCORES CSV row."""
    base = {
        "vendor_name": "TestVendor",
        "assessment_date": _ASSESSMENT_DATE,
        "assessed_by_email": "alice@example.com",
        "overall_score": "4",
        "responsiveness_score": "5",
        "flexibility_score": "3",
        "product_quality_score": "4",
        "value_for_money_score": "3",
        "strategic_importance": "CRITICAL",
    }
    base.update(overrides)
    return base


@patch("app.domains.ingestion.validators.vendor_relationship_scores._build_lookup_cache", new_callable=AsyncMock)
async def test_unknown_vendor_produces_referential_integrity_error(mock_build_cache):
    """A row with an unrecognised vendor_name produces a REFERENTIAL_INTEGRITY error."""
    cache = MagicMock()
    cache.find_vendor.return_value = (None, "Bloomberg")
    mock_build_cache.return_value = cache

    session = AsyncMock()
    rows = [_minimal_row(vendor_name="UnknownVendor")]

    validated, errors = await validate_vendor_relationship_score_rows(session, rows)

    assert len(validated) == 0
    vendor_errors = [e for e in errors if e["field_name"] == "vendor_name"]
    assert len(vendor_errors) == 1
    assert vendor_errors[0]["error_type"] == "REFERENTIAL_INTEGRITY"


@patch("app.domains.ingestion.validators.vendor_relationship_scores._build_lookup_cache", new_callable=AsyncMock)
async def test_unknown_assessor_produces_referential_integrity_error(mock_build_cache):
    """A row with an unrecognised assessed_by_email produces a REFERENTIAL_INTEGRITY error."""
    mock_vendor = MagicMock()
    mock_vendor.vendor_id = VENDOR_ID
    mock_vendor.vendor_name = "TestVendor"

    cache = MagicMock()
    cache.find_vendor.return_value = (mock_vendor, None)
    cache.find_user_by_email.return_value = None  # user not found
    mock_build_cache.return_value = cache

    session = AsyncMock()
    rows = [_minimal_row(assessed_by_email="unknown@example.com")]

    validated, errors = await validate_vendor_relationship_score_rows(session, rows)

    assert len(validated) == 0
    user_errors = [e for e in errors if e["field_name"] == "assessed_by_email"]
    assert len(user_errors) == 1
    assert user_errors[0]["error_type"] == "REFERENTIAL_INTEGRITY"


@patch("app.domains.ingestion.validators.vendor_relationship_scores._build_lookup_cache", new_callable=AsyncMock)
async def test_score_below_minimum_produces_business_rule_error(mock_build_cache):
    """A score of 0 (< 1) produces a BUSINESS_RULE error."""
    mock_build_cache.return_value = _make_mock_cache()

    session = AsyncMock()
    rows = [_minimal_row(overall_score="0")]

    validated, errors = await validate_vendor_relationship_score_rows(session, rows)

    assert len(validated) == 0
    score_errors = [e for e in errors if e["field_name"] == "overall_score"]
    assert len(score_errors) == 1
    assert score_errors[0]["error_type"] == "BUSINESS_RULE"


@patch("app.domains.ingestion.validators.vendor_relationship_scores._build_lookup_cache", new_callable=AsyncMock)
async def test_score_above_maximum_produces_business_rule_error(mock_build_cache):
    """A score of 6 (> 5) produces a BUSINESS_RULE error."""
    mock_build_cache.return_value = _make_mock_cache()

    session = AsyncMock()
    rows = [_minimal_row(responsiveness_score="6")]

    validated, errors = await validate_vendor_relationship_score_rows(session, rows)

    assert len(validated) == 0
    score_errors = [e for e in errors if e["field_name"] == "responsiveness_score"]
    assert len(score_errors) == 1
    assert score_errors[0]["error_type"] == "BUSINESS_RULE"


@patch("app.domains.ingestion.validators.vendor_relationship_scores._build_lookup_cache", new_callable=AsyncMock)
async def test_future_assessment_date_produces_business_rule_error(mock_build_cache):
    """An assessment_date in the future produces a BUSINESS_RULE error."""
    mock_build_cache.return_value = _make_mock_cache()

    session = AsyncMock()
    future_date = (date.today() + timedelta(days=1)).isoformat()
    rows = [_minimal_row(assessment_date=future_date)]

    validated, errors = await validate_vendor_relationship_score_rows(session, rows)

    assert len(validated) == 0
    date_errors = [e for e in errors if e["field_name"] == "assessment_date"]
    assert len(date_errors) == 1
    assert date_errors[0]["error_type"] == "BUSINESS_RULE"


@patch("app.domains.ingestion.validators.vendor_relationship_scores._build_lookup_cache", new_callable=AsyncMock)
async def test_invalid_strategic_importance_produces_validation_error(mock_build_cache):
    """An invalid strategic_importance produces a VALIDATION error."""
    mock_build_cache.return_value = _make_mock_cache()

    session = AsyncMock()
    rows = [_minimal_row(strategic_importance="VERY_CRITICAL")]

    validated, errors = await validate_vendor_relationship_score_rows(session, rows)

    assert len(validated) == 0
    si_errors = [e for e in errors if e["field_name"] == "strategic_importance"]
    assert len(si_errors) == 1
    assert si_errors[0]["error_type"] == "VALIDATION"


@patch("app.domains.ingestion.validators.vendor_relationship_scores._build_lookup_cache", new_callable=AsyncMock)
async def test_existing_score_produces_warning_row_still_loads(mock_build_cache):
    """A row whose (vendor_id, assessment_date) already exists gets a WARNING; row still validated."""
    mock_build_cache.return_value = _make_mock_cache()

    # Mock the session so the idempotency check returns an existing score
    session = AsyncMock()

    # The idempotency query returns a row with vendor_id + assessment_date
    existing_row_mock = MagicMock()
    existing_row_mock.vendor_id = VENDOR_ID
    existing_row_mock.assessment_date = date.fromisoformat(_ASSESSMENT_DATE)
    execute_result = MagicMock()
    execute_result.__iter__ = MagicMock(return_value=iter([existing_row_mock]))
    session.execute = AsyncMock(return_value=execute_result)

    rows = [_minimal_row()]

    validated, errors = await validate_vendor_relationship_score_rows(session, rows)

    # Row is still validated (not rejected)
    assert len(validated) == 1, "Row with duplicate date should still be validated"

    # A WARNING entry appears in errors
    warnings = [e for e in errors if e.get("error_type") == "WARNING"]
    assert len(warnings) == 1
    assert warnings[0]["row_number"] == 1
    assert "already exists" in warnings[0]["error_message"]


@patch("app.domains.ingestion.validators.vendor_relationship_scores._build_lookup_cache", new_callable=AsyncMock)
async def test_valid_row_produces_validated_score(mock_build_cache):
    """A fully valid row produces a ValidatedVendorRelationshipScoreRow with resolved IDs."""
    mock_build_cache.return_value = _make_mock_cache()

    session = AsyncMock()

    # Idempotency check: no existing scores
    execute_result = MagicMock()
    execute_result.__iter__ = MagicMock(return_value=iter([]))
    session.execute = AsyncMock(return_value=execute_result)

    rows = [_minimal_row(notes="Good vendor")]

    validated, errors = await validate_vendor_relationship_score_rows(session, rows)

    assert len(validated) == 1
    real_errors = [e for e in errors if e.get("error_type") != "WARNING"]
    assert len(real_errors) == 0

    r = validated[0]
    assert r.vendor_id == VENDOR_ID
    assert r.assessed_by_id == ASSESSOR_ID
    assert r.overall_score == 4
    assert r.strategic_importance == "CRITICAL"
    assert r.notes == "Good vendor"
