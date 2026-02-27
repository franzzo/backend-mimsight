"""Integration tests for the SUBSCRIPTION_DEPENDENCIES ingestion loader and validator.

Covers:
  1. Valid row creates SubscriptionDependency with correct subscription_id and assessed_by
  2. Unknown subscription produces REFERENTIAL_INTEGRITY error
  3. Unknown assessed_by_email produces REFERENTIAL_INTEGRITY error (hard error)
  4. Invalid criticality value produces validation error
  5. Alternative subscription: exactly one match sets alternative_subscription_id
  6. Alternative subscription: multiple matches selects earliest start_date + warning
  7. Alternative subscription: zero matches adds a warning, row still loads
  8. INCREMENTAL_UPDATE updates existing dependencies correctly
  9. FULL_REPLACE deletes all dependencies and re-inserts
  10. warnings_count in LoadResult reflects total warnings
"""

import uuid
from datetime import date
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

from app.domains.contracts.models import Subscription, SubscriptionDependency
from app.domains.ingestion.loaders.subscription_dependencies import _load_subscription_dependencies
from app.domains.ingestion.row_models.subscription_dependencies import ValidatedSubscriptionDependencyRow
from app.domains.ingestion.validators.subscription_dependencies import validate_subscription_dependency_rows
from app.shared.enums import Criticality, DependencyType, IngestionMode

# ─── Deterministic test IDs ───────────────────────────────────────────────────

TENANT_ID = uuid.UUID(int=1)
USER_ID = uuid.UUID(int=2)
VENDOR_ID = uuid.UUID(int=3)
PRODUCT_ID = uuid.UUID(int=4)
BU_ID = uuid.UUID(int=5)
SUBSCRIPTION_ID = uuid.UUID(int=6)
ASSESSOR_USER_ID = uuid.UUID(int=7)
EXISTING_DEP_ID = uuid.UUID(int=8)
ALT_VENDOR_ID = uuid.UUID(int=9)
ALT_PRODUCT_ID = uuid.UUID(int=10)
ALT_SUBSCRIPTION_ID_1 = uuid.UUID(int=11)
ALT_SUBSCRIPTION_ID_2 = uuid.UUID(int=12)


# ─── Shared helpers ───────────────────────────────────────────────────────────


def _make_batch(mode: IngestionMode = IngestionMode.APPEND) -> MagicMock:
    batch = MagicMock()
    batch.tenant_id = TENANT_ID
    batch.ingestion_mode = mode
    return batch


def _make_row(**overrides: Any) -> ValidatedSubscriptionDependencyRow:
    defaults: dict[str, Any] = dict(
        row_number=1,
        vendor_name="TestVendor",
        vendor_id=VENDOR_ID,
        product_name="TestProduct",
        product_id=PRODUCT_ID,
        business_unit_name="Trading",
        business_unit_id=BU_ID,
        subscription_id=SUBSCRIPTION_ID,
        dependency_type=DependencyType.PRICING_BENCHMARK.value,
        criticality=Criticality.MISSION_CRITICAL.value,
        dependent_process="Daily crude oil price benchmarking",
        last_assessed_date="2024-01-15",
        assessed_by_email="assessor@example.com",
        assessed_by_id=ASSESSOR_USER_ID,
    )
    defaults.update(overrides)
    return ValidatedSubscriptionDependencyRow(**defaults)


def _make_active_subscription(sub_id: uuid.UUID = SUBSCRIPTION_ID) -> MagicMock:
    sub = MagicMock(spec=Subscription)
    sub.subscription_id = sub_id
    sub.deleted_at = None
    return sub


def _make_session_no_existing() -> AsyncMock:
    """AsyncMock session: active subscription, no pre-existing dependencies."""
    session = AsyncMock()
    session.get = AsyncMock(return_value=_make_active_subscription())

    execute_result = MagicMock()
    execute_result.scalars.return_value.first.return_value = None
    execute_result.scalars.return_value.all.return_value = []
    session.execute = AsyncMock(return_value=execute_result)

    added: list = []

    def _add(obj):
        if isinstance(obj, SubscriptionDependency) and not getattr(obj, "dependency_id", None):
            obj.dependency_id = uuid.uuid4()
        added.append(obj)

    session.add = MagicMock(side_effect=_add)
    session._added = added
    return session


def _make_mock_cache(
    vendor_id: uuid.UUID = VENDOR_ID,
    product_id: uuid.UUID = PRODUCT_ID,
    bu_id: uuid.UUID = BU_ID,
    assessor_id: uuid.UUID = ASSESSOR_USER_ID,
) -> MagicMock:
    """Mock _LookupCache with resolvable vendor, product, BU, and assessor user."""
    mock_vendor = MagicMock()
    mock_vendor.vendor_id = vendor_id
    mock_vendor.vendor_name = "TestVendor"

    mock_product = MagicMock()
    mock_product.product_id = product_id
    mock_product.product_name = "TestProduct"

    mock_bu = MagicMock()
    mock_bu.business_unit_id = bu_id
    mock_bu.unit_name = "Trading"

    mock_user = MagicMock()
    mock_user.user_id = assessor_id
    mock_user.email = "assessor@example.com"

    cache = MagicMock()
    cache.find_vendor.return_value = (mock_vendor, None)
    cache.find_product.return_value = mock_product
    cache.find_business_unit.return_value = mock_bu
    cache.find_user_by_email.return_value = mock_user
    return cache


def _minimal_row(**overrides) -> dict:
    """Return the minimum required fields for a SUBSCRIPTION_DEPENDENCIES CSV row."""
    base = {
        "vendor_name": "TestVendor",
        "product_name": "TestProduct",
        "business_unit_name": "Trading",
        "dependency_type": "PRICING_BENCHMARK",
        "criticality": "MISSION_CRITICAL",
        "dependent_process": "Daily crude oil price benchmarking",
        "last_assessed_date": "2024-01-15",
        "assessed_by_email": "assessor@example.com",
    }
    base.update(overrides)
    return base


# ─── Loader Tests ─────────────────────────────────────────────────────────────


@patch("app.domains.ingestion.loaders.subscription_dependencies.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.subscription_dependencies.model_to_dict", return_value={})
async def test_dependency_created_with_correct_subscription_and_assessor(mock_model_to_dict, mock_audit):
    """Test 1: Valid row creates SubscriptionDependency with correct subscription_id and assessed_by."""
    session = _make_session_no_existing()
    batch = _make_batch()
    row = _make_row()

    result = await _load_subscription_dependencies(session, [row], batch, USER_ID)

    deps = [o for o in session._added if isinstance(o, SubscriptionDependency)]
    assert len(deps) == 1, "Expected one SubscriptionDependency"
    dep = deps[0]
    assert dep.subscription_id == SUBSCRIPTION_ID
    assert dep.assessed_by == ASSESSOR_USER_ID
    assert dep.created_by == USER_ID
    assert dep.dependency_type == DependencyType.PRICING_BENCHMARK
    assert dep.criticality == Criticality.MISSION_CRITICAL
    assert dep.dependent_process == "Daily crude oil price benchmarking"
    assert dep.last_assessed_date == date(2024, 1, 15)
    assert result["dependencies_created"] == 1
    assert result["dependencies_updated"] == 0
    assert result["dependencies_skipped"] == 0


@patch("app.domains.ingestion.loaders.subscription_dependencies.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.subscription_dependencies.model_to_dict", return_value={})
async def test_append_mode_skips_existing_dependency(mock_model_to_dict, mock_audit):
    """APPEND: skip when (subscription_id, dependency_type, dependent_process) already exists."""
    session = AsyncMock()
    session.get = AsyncMock(return_value=_make_active_subscription())

    existing_dep = MagicMock(spec=SubscriptionDependency)
    existing_dep.dependency_id = EXISTING_DEP_ID
    existing_dep.deleted_at = None
    check_result = MagicMock()
    check_result.scalars.return_value.first.return_value = existing_dep
    session.execute = AsyncMock(return_value=check_result)

    added: list = []
    session.add = MagicMock(side_effect=added.append)
    session._added = added

    batch = _make_batch(IngestionMode.APPEND)
    row = _make_row()

    result = await _load_subscription_dependencies(session, [row], batch, USER_ID)

    new_deps = [o for o in session._added if isinstance(o, SubscriptionDependency)]
    assert len(new_deps) == 0, "APPEND should not create a new record"
    assert result["dependencies_skipped"] == 1
    assert result["dependencies_created"] == 0


@patch("app.domains.ingestion.loaders.subscription_dependencies.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.subscription_dependencies.model_to_dict", return_value={})
async def test_incremental_update_updates_existing_dependency(mock_model_to_dict, mock_audit):
    """Test 8: INCREMENTAL_UPDATE updates criticality, switchover_time_days, and other mutable fields."""
    session = AsyncMock()
    session.get = AsyncMock(return_value=_make_active_subscription())

    existing_dep = MagicMock(spec=SubscriptionDependency)
    existing_dep.dependency_id = EXISTING_DEP_ID
    existing_dep.deleted_at = None
    existing_dep.criticality = Criticality.NICE_TO_HAVE
    existing_dep.switchover_time_days = None
    existing_dep.switchover_cost_estimate = None
    existing_dep.alternative_subscription_id = None
    existing_dep.notes = None
    existing_dep.last_assessed_date = date(2023, 6, 1)
    existing_dep.assessed_by = uuid.UUID(int=99)
    existing_dep.updated_by = None

    check_result = MagicMock()
    check_result.scalars.return_value.first.return_value = existing_dep
    session.execute = AsyncMock(return_value=check_result)

    added: list = []
    session.add = MagicMock(side_effect=added.append)
    session._added = added

    batch = _make_batch(IngestionMode.INCREMENTAL_UPDATE)
    row = _make_row(
        criticality=Criticality.IMPORTANT.value,
        switchover_time_days=30,
        notes="Updated notes",
    )

    result = await _load_subscription_dependencies(session, [row], batch, USER_ID)

    new_deps = [o for o in session._added if isinstance(o, SubscriptionDependency)]
    assert len(new_deps) == 0, "INCREMENTAL_UPDATE should not create a new record"
    assert result["dependencies_updated"] == 1
    assert result["dependencies_created"] == 0
    assert existing_dep.criticality == Criticality.IMPORTANT
    assert existing_dep.switchover_time_days == 30
    assert existing_dep.notes == "Updated notes"
    assert existing_dep.assessed_by == ASSESSOR_USER_ID
    assert existing_dep.updated_by == USER_ID


@patch("app.domains.ingestion.loaders.subscription_dependencies.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.subscription_dependencies.model_to_dict", return_value={})
async def test_full_replace_soft_deletes_then_inserts(mock_model_to_dict, mock_audit):
    """Test 9: FULL_REPLACE soft-deletes all existing dependencies for the subscription then creates fresh."""
    session = AsyncMock()
    session.get = AsyncMock(return_value=_make_active_subscription())

    existing_dep = MagicMock(spec=SubscriptionDependency)
    existing_dep.dependency_id = EXISTING_DEP_ID
    existing_dep.deleted_at = None
    existing_dep.updated_by = None

    # First execute call: FULL_REPLACE clearing query → returns existing deps
    clear_result = MagicMock()
    clear_result.scalars.return_value.all.return_value = [existing_dep]
    # Second execute call: dedup check after clearing → no existing (cleared)
    check_result = MagicMock()
    check_result.scalars.return_value.first.return_value = None
    session.execute = AsyncMock(side_effect=[clear_result, check_result])

    added: list = []

    def _add(obj):
        if isinstance(obj, SubscriptionDependency) and not getattr(obj, "dependency_id", None):
            obj.dependency_id = uuid.uuid4()
        added.append(obj)

    session.add = MagicMock(side_effect=_add)
    session._added = added

    batch = _make_batch(IngestionMode.FULL_REPLACE)
    row = _make_row()

    result = await _load_subscription_dependencies(session, [row], batch, USER_ID)

    # Existing dependency was soft-deleted
    assert existing_dep.deleted_at is not None, "Existing dependency should have deleted_at set"
    assert existing_dep.updated_by == USER_ID

    # Fresh record created
    new_deps = [o for o in session._added if isinstance(o, SubscriptionDependency)]
    assert len(new_deps) == 1, "Expected one new SubscriptionDependency"
    assert result["dependencies_created"] == 1
    assert result["dependencies_skipped"] == 0


@patch("app.domains.ingestion.loaders.subscription_dependencies.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.loaders.subscription_dependencies.model_to_dict", return_value={})
async def test_warnings_count_reflects_total_warnings(mock_model_to_dict, mock_audit):
    """Test 10: warnings_count in the loader result equals sum of warnings across all rows."""
    session = _make_session_no_existing()
    batch = _make_batch()
    row_with_warnings = _make_row(warnings=["Warning 1", "Warning 2"])
    row_no_warnings = _make_row(row_number=2)

    result = await _load_subscription_dependencies(
        session, [row_with_warnings, row_no_warnings], batch, USER_ID
    )

    assert result["warnings_count"] == 2
    assert result["dependencies_created"] == 2


# ─── Validator Tests ──────────────────────────────────────────────────────────


@patch("app.domains.ingestion.validators.subscription_dependencies._find_existing_subscription", new_callable=AsyncMock)
@patch("app.domains.ingestion.validators.subscription_dependencies._find_subscriptions_by_vendor_product", new_callable=AsyncMock)
@patch("app.domains.ingestion.validators.subscription_dependencies._build_lookup_cache", new_callable=AsyncMock)
async def test_unknown_subscription_produces_referential_integrity_error(
    mock_build_cache, mock_find_alt, mock_find_sub,
):
    """Test 2: Unknown subscription (vendor+product+BU not found) produces REFERENTIAL_INTEGRITY error."""
    mock_build_cache.return_value = _make_mock_cache()
    mock_find_sub.return_value = None  # no subscription found
    mock_find_alt.return_value = []

    session = AsyncMock()
    rows = [_minimal_row()]

    validated, errors = await validate_subscription_dependency_rows(session, rows)

    assert len(validated) == 0
    sub_errors = [e for e in errors if "subscription" in e["error_message"].lower()]
    assert len(sub_errors) >= 1
    assert sub_errors[0]["error_type"] == "REFERENTIAL_INTEGRITY"


@patch("app.domains.ingestion.validators.subscription_dependencies._find_existing_subscription", new_callable=AsyncMock)
@patch("app.domains.ingestion.validators.subscription_dependencies._find_subscriptions_by_vendor_product", new_callable=AsyncMock)
@patch("app.domains.ingestion.validators.subscription_dependencies._build_lookup_cache", new_callable=AsyncMock)
async def test_unknown_assessed_by_email_produces_referential_integrity_error(
    mock_build_cache, mock_find_alt, mock_find_sub,
):
    """Test 3: Unknown assessed_by_email produces REFERENTIAL_INTEGRITY hard error — row blocked."""
    cache = _make_mock_cache()
    cache.find_user_by_email.return_value = None  # user not found

    mock_build_cache.return_value = cache

    mock_sub = MagicMock()
    mock_sub.subscription_id = SUBSCRIPTION_ID
    mock_find_sub.return_value = mock_sub
    mock_find_alt.return_value = []

    session = AsyncMock()
    rows = [_minimal_row()]

    validated, errors = await validate_subscription_dependency_rows(session, rows)

    assert len(validated) == 0, "Row must not load when assessor is not found"
    user_errors = [e for e in errors if e["field_name"] == "assessed_by_email"]
    assert len(user_errors) == 1
    assert user_errors[0]["error_type"] == "REFERENTIAL_INTEGRITY"


@patch("app.domains.ingestion.validators.subscription_dependencies._find_existing_subscription", new_callable=AsyncMock)
@patch("app.domains.ingestion.validators.subscription_dependencies._find_subscriptions_by_vendor_product", new_callable=AsyncMock)
@patch("app.domains.ingestion.validators.subscription_dependencies._build_lookup_cache", new_callable=AsyncMock)
async def test_invalid_criticality_produces_validation_error(
    mock_build_cache, mock_find_alt, mock_find_sub,
):
    """Test 4: Invalid criticality value produces a VALIDATION error."""
    mock_build_cache.return_value = _make_mock_cache()

    mock_sub = MagicMock()
    mock_sub.subscription_id = SUBSCRIPTION_ID
    mock_find_sub.return_value = mock_sub
    mock_find_alt.return_value = []

    session = AsyncMock()
    rows = [_minimal_row(criticality="SUPER_CRITICAL")]

    validated, errors = await validate_subscription_dependency_rows(session, rows)

    assert len(validated) == 0
    crit_errors = [e for e in errors if e["field_name"] == "criticality"]
    assert len(crit_errors) == 1
    assert crit_errors[0]["error_type"] == "VALIDATION"


@patch("app.domains.ingestion.validators.subscription_dependencies._find_existing_subscription", new_callable=AsyncMock)
@patch("app.domains.ingestion.validators.subscription_dependencies._find_subscriptions_by_vendor_product", new_callable=AsyncMock)
@patch("app.domains.ingestion.validators.subscription_dependencies._build_lookup_cache", new_callable=AsyncMock)
async def test_alternative_subscription_exact_match_sets_id(
    mock_build_cache, mock_find_alt, mock_find_sub,
):
    """Test 5: Exactly one alternative subscription match sets alternative_subscription_id."""
    cache = _make_mock_cache()
    # alt vendor/product also resolve in the cache
    alt_vendor = MagicMock()
    alt_vendor.vendor_id = ALT_VENDOR_ID
    alt_product = MagicMock()
    alt_product.product_id = ALT_PRODUCT_ID

    def _find_vendor(name):
        if name == "AltVendor":
            return (alt_vendor, None)
        return (cache.find_vendor.return_value[0], None)

    def _find_product(vid, name):
        if vid == ALT_VENDOR_ID and name == "AltProduct":
            return alt_product
        return cache.find_product.return_value

    cache.find_vendor.side_effect = _find_vendor
    cache.find_product.side_effect = _find_product
    mock_build_cache.return_value = cache

    mock_sub = MagicMock()
    mock_sub.subscription_id = SUBSCRIPTION_ID
    mock_find_sub.return_value = mock_sub

    # Single alternative subscription match
    alt_sub = MagicMock(spec=Subscription)
    alt_sub.subscription_id = ALT_SUBSCRIPTION_ID_1
    alt_sub.start_date = date(2023, 1, 1)
    mock_find_alt.return_value = [alt_sub]

    session = AsyncMock()
    rows = [_minimal_row(alternative_vendor="AltVendor", alternative_product="AltProduct")]

    validated, errors = await validate_subscription_dependency_rows(session, rows)

    assert len(validated) == 1
    assert len(errors) == 0
    assert validated[0].alternative_subscription_id == ALT_SUBSCRIPTION_ID_1
    assert len(validated[0].warnings) == 0


@patch("app.domains.ingestion.validators.subscription_dependencies._find_existing_subscription", new_callable=AsyncMock)
@patch("app.domains.ingestion.validators.subscription_dependencies._find_subscriptions_by_vendor_product", new_callable=AsyncMock)
@patch("app.domains.ingestion.validators.subscription_dependencies._build_lookup_cache", new_callable=AsyncMock)
async def test_alternative_subscription_multiple_matches_picks_earliest_and_warns(
    mock_build_cache, mock_find_alt, mock_find_sub,
):
    """Test 6: Multiple alternative matches: selects earliest start_date + adds warning, row still loads."""
    cache = _make_mock_cache()
    alt_vendor = MagicMock()
    alt_vendor.vendor_id = ALT_VENDOR_ID
    alt_product_obj = MagicMock()
    alt_product_obj.product_id = ALT_PRODUCT_ID

    def _find_vendor(name):
        if name == "AltVendor":
            return (alt_vendor, None)
        return (cache.find_vendor.return_value[0], None)

    def _find_product(vid, name):
        if vid == ALT_VENDOR_ID and name == "AltProduct":
            return alt_product_obj
        return cache.find_product.return_value

    cache.find_vendor.side_effect = _find_vendor
    cache.find_product.side_effect = _find_product
    mock_build_cache.return_value = cache

    mock_sub = MagicMock()
    mock_sub.subscription_id = SUBSCRIPTION_ID
    mock_find_sub.return_value = mock_sub

    # Two alternative subscription matches — earliest start_date should be chosen
    alt_sub_early = MagicMock(spec=Subscription)
    alt_sub_early.subscription_id = ALT_SUBSCRIPTION_ID_1
    alt_sub_early.start_date = date(2022, 1, 1)

    alt_sub_late = MagicMock(spec=Subscription)
    alt_sub_late.subscription_id = ALT_SUBSCRIPTION_ID_2
    alt_sub_late.start_date = date(2023, 6, 1)

    # Pre-sorted ascending by start_date (as the validator does)
    mock_find_alt.return_value = [alt_sub_early, alt_sub_late]

    session = AsyncMock()
    rows = [_minimal_row(alternative_vendor="AltVendor", alternative_product="AltProduct")]

    validated, errors = await validate_subscription_dependency_rows(session, rows)

    assert len(validated) == 1, "Row should still load despite multiple matches"
    assert len(errors) == 0
    assert validated[0].alternative_subscription_id == ALT_SUBSCRIPTION_ID_1
    assert len(validated[0].warnings) == 1
    assert "Multiple subscriptions found" in validated[0].warnings[0]
    assert "2022-01-01" in validated[0].warnings[0]


@patch("app.domains.ingestion.validators.subscription_dependencies._find_existing_subscription", new_callable=AsyncMock)
@patch("app.domains.ingestion.validators.subscription_dependencies._find_subscriptions_by_vendor_product", new_callable=AsyncMock)
@patch("app.domains.ingestion.validators.subscription_dependencies._build_lookup_cache", new_callable=AsyncMock)
async def test_alternative_subscription_zero_matches_warns_and_row_loads(
    mock_build_cache, mock_find_alt, mock_find_sub,
):
    """Test 7: Zero alternative subscription matches adds a warning; row still loads."""
    cache = _make_mock_cache()
    alt_vendor = MagicMock()
    alt_vendor.vendor_id = ALT_VENDOR_ID
    alt_product_obj = MagicMock()
    alt_product_obj.product_id = ALT_PRODUCT_ID

    def _find_vendor(name):
        if name == "AltVendor":
            return (alt_vendor, None)
        return (cache.find_vendor.return_value[0], None)

    def _find_product(vid, name):
        if vid == ALT_VENDOR_ID and name == "AltProduct":
            return alt_product_obj
        return cache.find_product.return_value

    cache.find_vendor.side_effect = _find_vendor
    cache.find_product.side_effect = _find_product
    mock_build_cache.return_value = cache

    mock_sub = MagicMock()
    mock_sub.subscription_id = SUBSCRIPTION_ID
    mock_find_sub.return_value = mock_sub

    # No alternative subscription matches
    mock_find_alt.return_value = []

    session = AsyncMock()
    rows = [_minimal_row(alternative_vendor="AltVendor", alternative_product="AltProduct")]

    validated, errors = await validate_subscription_dependency_rows(session, rows)

    assert len(validated) == 1, "Row should load even with zero alternative matches"
    assert len(errors) == 0
    assert validated[0].alternative_subscription_id is None
    assert len(validated[0].warnings) == 1
    assert "No active subscription found for alternative" in validated[0].warnings[0]


@patch("app.domains.ingestion.validators.subscription_dependencies._find_existing_subscription", new_callable=AsyncMock)
@patch("app.domains.ingestion.validators.subscription_dependencies._find_subscriptions_by_vendor_product", new_callable=AsyncMock)
@patch("app.domains.ingestion.validators.subscription_dependencies._build_lookup_cache", new_callable=AsyncMock)
async def test_valid_row_creates_dependency_end_to_end_via_validator(
    mock_build_cache, mock_find_alt, mock_find_sub,
):
    """Validator end-to-end: valid row produces a ValidatedSubscriptionDependencyRow with no errors."""
    mock_build_cache.return_value = _make_mock_cache()

    mock_sub = MagicMock()
    mock_sub.subscription_id = SUBSCRIPTION_ID
    mock_find_sub.return_value = mock_sub
    mock_find_alt.return_value = []

    session = AsyncMock()
    rows = [_minimal_row()]

    validated, errors = await validate_subscription_dependency_rows(session, rows)

    assert len(errors) == 0
    assert len(validated) == 1
    row = validated[0]
    assert row.subscription_id == SUBSCRIPTION_ID
    assert row.assessed_by_id == ASSESSOR_USER_ID
    assert row.assessed_by_email == "assessor@example.com"
    assert row.dependency_type == DependencyType.PRICING_BENCHMARK.value
    assert row.criticality == Criticality.MISSION_CRITICAL.value
    assert row.last_assessed_date == "2024-01-15"
    assert len(row.warnings) == 0
