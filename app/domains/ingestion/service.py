"""Service layer for data ingestion pipeline (FM-08).

Orchestrates: template download, file upload, validation, duplicate detection,
data loading, and post-load processing.
"""

import csv
import io
from datetime import date, datetime, timezone
from uuid import UUID

from sqlalchemy import and_, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from app.core.config import settings
from app.core.exceptions import BusinessRuleViolation, EntityNotFound, IngestionError
from app.core.security import CurrentUser
from app.domains.contracts.models import Contract, Subscription
from app.domains.ingestion import repository as repo
from app.domains.ingestion.loaders import (
    load_business_units,
    load_contract_enrichment,
    load_cost_updates,
    load_subscriptions,
    load_subscription_dependencies,
    load_usage_data,
    load_vendor_catalog,
    load_vendor_contacts,
    load_vendor_notes,
    load_product_catalog,
    load_user_assignments,
    load_vendor_relationship_scores,
    load_vendor_switching_conditions,
    load_product_coverage,
    load_product_capabilities,
    load_product_delivery_methods,
)
from app.domains.ingestion.models import DataIngestionBatch
from app.domains.ingestion.parsers import parse_upload_bytes, validate_headers
from app.domains.ingestion.row_models import (
    ValidatedBusinessUnitRow,
    ValidatedContractEnrichmentRow,
    ValidatedCostUpdateRow,
    ValidatedProductCatalogRow,
    ValidatedSubscriptionRow,
    ValidatedSubscriptionDependencyRow,
    ValidatedUsageDataRow,
    ValidatedVendorCatalogRow,
    ValidatedVendorContactRow,
    ValidatedVendorNoteRow,
    ValidatedUserAssignmentRow,
    ValidatedVendorRelationshipScoreRow,
    ValidatedVendorSwitchingConditionRow,
    ValidatedProductCoverageRow,
    ValidatedProductCapabilityRow,
    ValidatedProductDeliveryMethodRow,
)
from app.domains.ingestion.templates import (
    generate_template_csv,
    get_required_columns,
    get_template_headers,
)
from app.domains.ingestion.templates.base import TAXONOMY_TEMPLATE_FACTORIES
from app.domains.taxonomy import repository as taxonomy_repo
from app.domains.ingestion.validators import (
    validate_business_unit_rows,
    validate_contract_enrichment_rows,
    validate_cost_update_rows,
    validate_subscription_rows,
    validate_subscription_dependency_rows,
    validate_usage_data_rows,
    validate_vendor_contact_rows,
    validate_vendor_notes_rows,
    validate_user_assignment_rows,
    validate_vendor_catalog_rows,
    validate_product_catalog_rows,
    validate_vendor_relationship_score_rows,
    validate_vendor_switching_condition_rows,
    validate_product_coverage_rows,
    validate_product_capability_rows,
    validate_product_delivery_method_rows,
)
from app.domains.tenants.models import TenantConfiguration
from app.shared.audit import write_audit_log
from app.shared.enums import (
    IngestionBatchStatus,
    IngestionMode,
    SubscriptionStatus,
    TemplateType,
)


MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024  # 10MB

# Rows <= threshold → synchronous path; rows > threshold → async background job.
# Configurable via INGESTION_ASYNC_THRESHOLD env var.
ASYNC_THRESHOLD_ROWS = settings.ingestion_async_threshold


# ─── Alembic Revision Helper ──────────────────────────────────────────────────


async def get_current_alembic_revision(session: AsyncSession) -> str:
    """Return the current applied Alembic migration revision.

    Used to detect schema drift between upload (validate) and load in async mode.
    """
    result = await session.execute(text("SELECT version_num FROM alembic_version"))
    row = result.fetchone()
    return row[0] if row else "unknown"


# ─── Arq Job Enqueue Helper ───────────────────────────────────────────────────


async def _enqueue_arq_job(function_name: str, *args: object) -> None:
    """Enqueue an arq background job via Redis."""
    from arq.connections import create_pool, RedisSettings
    pool = await create_pool(RedisSettings.from_dsn(settings.redis_url))
    try:
        await pool.enqueue_job(function_name, *args)
    finally:
        await pool.aclose()


# ─── Taxonomy Helper ──────────────────────────────────────────────────────────


async def _fetch_valid_taxonomy(
    session: AsyncSession,
    template_type: TemplateType,
) -> dict[str, list[str]]:
    """Fetch taxonomy codes needed for the given taxonomy-driven template.

    Queries only the dimensions required by the template to minimise DB round-trips.
    Returns a dict keyed by dimension name mapping to a list of active code strings.
    """
    taxonomy: dict[str, list[str]] = {}

    if template_type == TemplateType.VENDOR_CATALOG:
        taxonomy["vendor_categories"] = [r.code for r in await taxonomy_repo.list_vendor_categories(session)]
        taxonomy["market_segments"] = [r.code for r in await taxonomy_repo.list_segments(session)]
        taxonomy["market_sectors"] = [r.code for r in await taxonomy_repo.list_market_sectors(session)]
        taxonomy["regions"] = [r.code for r in await taxonomy_repo.list_regions(session)]
        taxonomy["pricing_models"] = [r.code for r in await taxonomy_repo.list_pricing_models(session)]

    elif template_type == TemplateType.PRODUCT_CATALOG:
        taxonomy["product_categories"] = [r.code for r in await taxonomy_repo.list_product_categories(session)]
        taxonomy["pricing_models"] = [r.code for r in await taxonomy_repo.list_pricing_models(session)]
        taxonomy["product_criticalities"] = [r.code for r in await taxonomy_repo.list_criticalities(session)]
        taxonomy["embeddedness_indicators"] = [r.code for r in await taxonomy_repo.list_embeddedness_indicators(session)]
        taxonomy["vendor_subsegments"] = [r.code for r in await taxonomy_repo.list_subsegments(session)]
        taxonomy["update_frequencies"] = [r.code for r in await taxonomy_repo.list_update_frequencies(session)]

    elif template_type == TemplateType.VENDOR_SWITCHING_CONDITIONS:
        taxonomy["usage_contexts"] = [r.code for r in await taxonomy_repo.list_usage_contexts(session)]

    return taxonomy


# ─── Template Download ────────────────────────────────────────────────────────


def get_template(template_type: TemplateType) -> str:
    """Generate CSV template content for download."""
    return generate_template_csv(template_type)


# ─── Ingestion Config (Fix 7) ─────────────────────────────────────────────────


async def get_ingestion_config(
    session: AsyncSession,
    current_user: CurrentUser,
) -> dict:
    """Return the tenant's configured default ingestion mode.

    Fix 7: tenant_id comes exclusively from current_user.tenant_id (session-bound).
    Never accepts tenant_id as a query parameter — hard security requirement.
    Falls back to APPEND if no TenantConfiguration row exists.
    """
    result = await session.execute(
        select(TenantConfiguration).where(
            TenantConfiguration.tenant_id == current_user.tenant_id,
        )
    )
    config = result.scalars().first()
    default_mode = config.data_ingestion_default_mode if config else IngestionMode.APPEND
    return {"default_ingestion_mode": default_mode}


# ─── File Upload & Validation ─────────────────────────────────────────────────


async def upload_and_validate(
    session: AsyncSession,
    *,
    file_content: bytes,
    file_name: str,
    template_type: TemplateType,
    ingestion_mode: IngestionMode,
    current_user: CurrentUser,
) -> DataIngestionBatch:
    """Upload CSV file, validate contents, create batch record.

    Status transitions: → UPLOADED → VALIDATING → VALIDATED/FAILED
    """
    # TODO: Integrate with antivirus scanning service (virus scan placeholder)

    if len(file_content) > MAX_FILE_SIZE_BYTES:
        raise IngestionError(
            f"File exceeds maximum size of {MAX_FILE_SIZE_BYTES // (1024 * 1024)}MB"
        )

    # Parse file (xlsx or CSV via magic-byte detection)
    rows, file_hash = parse_upload_bytes(file_content)
    if not rows:
        raise IngestionError("Uploaded file contains no data rows")

    # Validate headers
    # Taxonomy-driven templates (VENDOR_CATALOG, PRODUCT_CATALOG,
    # VENDOR_SWITCHING_CONDITIONS) are NOT in TEMPLATE_REGISTRY — they live in
    # TAXONOMY_TEMPLATE_FACTORIES and require live DB taxonomy values to build
    # their column list. Calling get_template_headers / get_required_columns for
    # these types raises KeyError, crashing the upload before the batch record
    # is even created.
    if template_type in TAXONOMY_TEMPLATE_FACTORIES:
        valid_taxonomy = await _fetch_valid_taxonomy(session, template_type)
        factory = TAXONOMY_TEMPLATE_FACTORIES[template_type]
        columns, _ = factory(valid_taxonomy)
        expected_headers = [c.name for c in columns]
        required_headers = {c.name for c in columns if c.required}
    else:
        expected_headers = get_template_headers(template_type)
        required_headers = get_required_columns(template_type)
    actual_headers = list(rows[0].keys())
    header_errors = validate_headers(actual_headers, expected_headers, required_headers)
    if header_errors:
        raise IngestionError(f"Invalid file headers: {'; '.join(header_errors)}")

    # Pre-flight: bulk-check all taxonomy/reference values before row-by-row validation
    from app.domains.ingestion.preflight import run_preflight_check
    preflight_errors = await run_preflight_check(session, template_type, rows)
    if preflight_errors:
        raise IngestionError(
            "Pre-flight validation failed — missing taxonomy/reference values:\n"
            + "\n".join(f"  - {e}" for e in preflight_errors)
        )

    # Create batch record — status=UPLOADED
    batch = DataIngestionBatch(
        tenant_id=current_user.tenant_id,
        uploaded_by=current_user.user_id,
        template_type=template_type,
        file_name=file_name,
        file_hash=file_hash,
        total_rows=len(rows),
        successful_rows=0,
        failed_rows=0,
        status=IngestionBatchStatus.UPLOADED,
        ingestion_mode=ingestion_mode,
        created_by=current_user.user_id,  # Fix 1
        updated_by=current_user.user_id,  # Fix 1
    )
    batch = await repo.create_batch(session, batch)

    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="ingestion.upload",
        entity_type="DATA_INGESTION_BATCH",
        entity_id=batch.batch_id,
        new_values={
            "file_name": file_name,
            "template_type": template_type.value,
            "total_rows": len(rows),
        },
    )

    # ── Branch: sync vs async path based on row count ─────────────────────
    if len(rows) <= ASYNC_THRESHOLD_ROWS:
        # ── Synchronous path (unchanged behaviour) ─────────────────────────
        # Transition → VALIDATING
        batch.status = IngestionBatchStatus.VALIDATING
        batch.started_at = datetime.now(timezone.utc)
        batch.updated_by = current_user.user_id  # Fix 1
        await session.flush()

        # Run validation — wrapped to prevent batch stuck in VALIDATING on errors
        validated_rows: (
            list[ValidatedBusinessUnitRow]
            | list[ValidatedSubscriptionRow]
            | list[ValidatedUsageDataRow]
            | list[ValidatedVendorNoteRow]
            | list[ValidatedCostUpdateRow]
            | list[ValidatedUserAssignmentRow]
            | list[ValidatedVendorContactRow]
            | list[ValidatedVendorRelationshipScoreRow]
            | list[ValidatedContractEnrichmentRow]
            | list[ValidatedSubscriptionDependencyRow]
            | list[ValidatedVendorCatalogRow]
            | list[ValidatedProductCatalogRow]
            | list[ValidatedVendorSwitchingConditionRow]
            | list[ValidatedProductCoverageRow]
            | list[ValidatedProductCapabilityRow]
            | list[ValidatedProductDeliveryMethodRow]
        )
        errors: list[dict]
        try:
            if template_type == TemplateType.BUSINESS_UNITS:
                validated_rows, errors = await validate_business_unit_rows(session, rows)
            elif template_type == TemplateType.SUBSCRIPTIONS:
                validated_rows, errors = await validate_subscription_rows(session, rows)
            elif template_type == TemplateType.USAGE_DATA:
                validated_rows, errors = await validate_usage_data_rows(session, rows)
            elif template_type == TemplateType.VENDOR_NOTES:
                validated_rows, errors = await validate_vendor_notes_rows(session, rows)
            elif template_type == TemplateType.COST_UPDATE:
                validated_rows, errors = await validate_cost_update_rows(session, rows)
            elif template_type == TemplateType.USER_ASSIGNMENTS:
                validated_rows, errors = await validate_user_assignment_rows(session, rows)
            elif template_type == TemplateType.VENDOR_CONTACTS:
                validated_rows, errors = await validate_vendor_contact_rows(session, rows)
            elif template_type == TemplateType.VENDOR_RELATIONSHIP_SCORES:
                validated_rows, errors = await validate_vendor_relationship_score_rows(session, rows)
            elif template_type == TemplateType.CONTRACT_ENRICHMENT:
                validated_rows, errors = await validate_contract_enrichment_rows(session, rows)
            elif template_type == TemplateType.SUBSCRIPTION_DEPENDENCIES:
                validated_rows, errors = await validate_subscription_dependency_rows(session, rows)
            elif template_type == TemplateType.VENDOR_CATALOG:
                validated_rows, errors = await validate_vendor_catalog_rows(session, rows)
            elif template_type == TemplateType.PRODUCT_CATALOG:
                validated_rows, errors = await validate_product_catalog_rows(session, rows)
            elif template_type == TemplateType.VENDOR_SWITCHING_CONDITIONS:
                validated_rows, errors = await validate_vendor_switching_condition_rows(session, rows)
            elif template_type == TemplateType.PRODUCT_COVERAGE:
                validated_rows, errors = await validate_product_coverage_rows(session, rows)
            elif template_type == TemplateType.PRODUCT_CAPABILITIES:
                validated_rows, errors = await validate_product_capability_rows(session, rows)
            elif template_type == TemplateType.PRODUCT_DELIVERY_METHODS:
                validated_rows, errors = await validate_product_delivery_method_rows(session, rows)
            else:
                raise IngestionError(f"Unsupported template type: {template_type.value}")
        except Exception:
            batch.status = IngestionBatchStatus.FAILED
            batch.completed_at = datetime.now(timezone.utc)
            batch.updated_by = current_user.user_id  # Fix 1
            await session.flush()
            raise

        # Update batch with results
        successful = len(validated_rows)
        failed = len({e["row_number"] for e in errors})  # unique failed rows

        batch.successful_rows = successful
        batch.failed_rows = failed
        # Serialize typed rows to JSON-safe dicts for JSONB storage
        batch.validated_data = (
            [r.model_dump(mode="json") for r in validated_rows] if validated_rows else None
        )
        batch.error_details = errors if errors else None

        # R-ING-01: reject entire batch if >50% fail
        if len(rows) > 0 and failed / len(rows) > 0.50:
            batch.status = IngestionBatchStatus.FAILED
            batch.completed_at = datetime.now(timezone.utc)
        else:
            batch.status = IngestionBatchStatus.VALIDATED
            batch.completed_at = datetime.now(timezone.utc)
        batch.updated_by = current_user.user_id  # Fix 1

        await session.flush()

        await write_audit_log(
            session,
            tenant_id=current_user.tenant_id,
            user_id=current_user.user_id,
            action="ingestion.validate",
            entity_type="DATA_INGESTION_BATCH",
            entity_id=batch.batch_id,
            new_values={
                "status": batch.status.value,
                "successful_rows": successful,
                "failed_rows": failed,
            },
        )

    else:
        # ── Async path — enqueue background validation job ─────────────────
        # Store raw rows in JSONB so the background job can deserialise them.
        # validated_data stores raw dicts at this stage (pre-validation).
        batch.validated_data = rows  # raw dicts from parser
        batch.schema_version = await get_current_alembic_revision(session)
        batch.job_queued_at = datetime.now(timezone.utc)
        batch.updated_by = current_user.user_id
        await session.flush()

        # Enqueue background validation job — returns immediately
        await _enqueue_arq_job("run_ingestion_validation", str(batch.batch_id))

    return batch


# ─── Duplicate Detection (R-ING-02) ──────────────────────────────────────────


async def get_or_detect_duplicates(
    session: AsyncSession,
    batch_id: UUID,
) -> list[dict]:
    """Return existing duplicate data if already detected, otherwise detect.

    Idempotent: subsequent calls return the stored result without re-detecting,
    preserving any user resolutions already applied.

    Duplicate = same vendor + product + BU + overlapping dates + ACTIVE status.
    """
    batch = await _get_batch(session, batch_id)

    if batch.status not in (IngestionBatchStatus.VALIDATED,):
        raise BusinessRuleViolation(
            "INGESTION-STATUS",
            f"Batch must be VALIDATED for duplicate detection "
            f"(current: {batch.status.value})",
        )

    # Return previously detected duplicates (preserves resolutions)
    if batch.duplicate_data is not None:
        return batch.duplicate_data

    if not batch.validated_data:
        return []

    # Batch query optimization: collect all criteria first, then query once
    # batch.validated_data is raw JSONB (list of dicts) — dict access is correct here
    criteria_list: list[dict] = []
    for row in batch.validated_data:
        required_keys = (
            "vendor_id", "product_id", "business_unit_id",
            "contract_start_date", "contract_end_date",
        )
        if not all(k in row for k in required_keys):
            continue

        criteria_list.append({
            "row_number": row["row_number"],
            "vendor_id": UUID(row["vendor_id"]),
            "product_id": UUID(row["product_id"]),
            "bu_id": UUID(row["business_unit_id"]),
            "row_start": date.fromisoformat(row["contract_start_date"]),
            "row_end": date.fromisoformat(row["contract_end_date"]),
            "vendor_name": row.get("vendor_name", ""),
            "product_name": row.get("product_name", ""),
            "business_unit_name": row.get("business_unit_name", ""),
        })

    # Fetch all potentially overlapping subscriptions in a single query
    duplicates: list[dict] = []
    if criteria_list:
        product_ids = {c["product_id"] for c in criteria_list}
        bu_ids_set = {c["bu_id"] for c in criteria_list}
        vendor_ids = {c["vendor_id"] for c in criteria_list}

        from sqlalchemy.orm import selectinload

        result = await session.execute(
            select(Subscription)
            .where(
                Subscription.deleted_at.is_(None),
                Subscription.subscription_status == SubscriptionStatus.ACTIVE,
                Subscription.product_id.in_(product_ids),
                Subscription.business_unit_id.in_(bu_ids_set),
            )
            .join(
                Contract,
                and_(
                    Subscription.contract_id == Contract.contract_id,
                    Contract.vendor_id.in_(vendor_ids),
                    Contract.deleted_at.is_(None),
                ),
            )
            # Eager load contract to avoid N+1 when accessing sub.contract.vendor_id
            .options(selectinload(Subscription.contract))
        )
        existing_subs = result.scalars().all()

        # Build lookup map: (vendor_id, product_id, bu_id) -> [subscriptions]
        sub_lookup: dict[tuple[UUID, UUID, UUID], list[Subscription]] = {}
        for sub in existing_subs:
            key = (sub.contract.vendor_id, sub.product_id, sub.business_unit_id)
            if key not in sub_lookup:
                sub_lookup[key] = []
            sub_lookup[key].append(sub)

        # Check for overlaps in memory
        for criteria in criteria_list:
            key = (criteria["vendor_id"], criteria["product_id"], criteria["bu_id"])
            candidates = sub_lookup.get(key, [])

            for existing in candidates:
                # Date overlap: existing.start < new.end AND existing.end > new.start
                if existing.start_date < criteria["row_end"] and existing.end_date > criteria["row_start"]:
                    duplicates.append({
                        "row_number": criteria["row_number"],
                        "existing_subscription_id": str(existing.subscription_id),
                        "vendor_name": criteria["vendor_name"],
                        "product_name": criteria["product_name"],
                        "business_unit_name": criteria["business_unit_name"],
                        "overlap_start": max(existing.start_date, criteria["row_start"]).isoformat(),
                        "overlap_end": min(existing.end_date, criteria["row_end"]).isoformat(),
                        "resolution": None,
                    })
                    break  # Only need first match per row

    batch.duplicate_data = duplicates if duplicates else None
    await session.flush()

    return duplicates


async def resolve_duplicates(
    session: AsyncSession,
    batch_id: UUID,
    resolutions: list[dict],
    current_user: CurrentUser,
) -> DataIngestionBatch:
    """Apply user resolutions to detected duplicates."""
    batch = await _get_batch(session, batch_id)

    if not batch.duplicate_data:
        raise BusinessRuleViolation(
            "INGESTION-NO-DUPLICATES", "No duplicates to resolve",
        )

    resolution_map = {r["row_number"]: r["resolution"] for r in resolutions}

    for dup in batch.duplicate_data:
        if dup["row_number"] in resolution_map:
            dup["resolution"] = resolution_map[dup["row_number"]]

    flag_modified(batch, "duplicate_data")
    await session.flush()

    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="ingestion.resolve_duplicates",
        entity_type="DATA_INGESTION_BATCH",
        entity_id=batch.batch_id,
        new_values={"resolutions_applied": len(resolutions)},
    )

    return batch


# ─── Data Loading (R-ING-04) ─────────────────────────────────────────────────


async def load_batch(
    session: AsyncSession,
    batch_id: UUID,
    current_user: CurrentUser,
) -> dict:
    """Load validated rows into the database.

    Modes:
    - APPEND: add new records only
    - INCREMENTAL_UPDATE: match by vendor+product+BU, update matches, add new
    - FULL_REPLACE: soft-delete all then re-create (TENANT_ADMIN only)
    """
    batch = await _get_batch(session, batch_id)

    if batch.status != IngestionBatchStatus.VALIDATED:
        raise BusinessRuleViolation(
            "INGESTION-STATUS",
            f"Batch must be VALIDATED to load (current: {batch.status.value})",
        )

    if not batch.validated_data:
        raise IngestionError("No validated data to load")

    # Check unresolved duplicates
    if batch.duplicate_data:
        unresolved = [d for d in batch.duplicate_data if d.get("resolution") is None]
        if unresolved:
            raise BusinessRuleViolation(
                "INGESTION-UNRESOLVED-DUPLICATES",
                f"{len(unresolved)} duplicate(s) require resolution before loading",
            )

    # FULL_REPLACE requires TENANT_ADMIN
    if batch.ingestion_mode == IngestionMode.FULL_REPLACE:
        if current_user.role_name not in ("PLATFORM_ADMIN", "TENANT_ADMIN"):
            raise BusinessRuleViolation(
                "INGESTION-FULL-REPLACE-ROLE",
                "FULL_REPLACE mode requires TENANT_ADMIN role",
            )

    # Build resolution maps from duplicate data
    skip_rows: set[int] = set()
    merge_rows: dict[int, str] = {}  # row_number → existing_subscription_id
    if batch.duplicate_data:
        for dup in batch.duplicate_data:
            resolution = dup.get("resolution")
            if resolution == "skip":
                skip_rows.add(dup["row_number"])
            elif resolution == "merge":
                merge_rows[dup["row_number"]] = dup["existing_subscription_id"]

    # Filter skipped rows from raw JSONB dicts, then deserialize to typed rows
    raw_rows_to_load = [r for r in batch.validated_data if r["row_number"] not in skip_rows]

    # Fix 1: pass user_id (UUID) to loaders, not the full CurrentUser object.
    # Loaders accept user_id: UUID to support Phase 4 background job callers.
    user_id = current_user.user_id

    if batch.template_type == TemplateType.BUSINESS_UNITS:
        bu_rows = [ValidatedBusinessUnitRow(**r) for r in raw_rows_to_load]
        result = await load_business_units(session, bu_rows, batch, user_id)
    elif batch.template_type == TemplateType.SUBSCRIPTIONS:
        sub_rows = [ValidatedSubscriptionRow(**r) for r in raw_rows_to_load]
        result = await load_subscriptions(
            session, sub_rows, batch, user_id, merge_rows,
        )
    elif batch.template_type == TemplateType.USAGE_DATA:
        usage_rows = [ValidatedUsageDataRow(**r) for r in raw_rows_to_load]
        result = await load_usage_data(session, usage_rows, batch, user_id)
    elif batch.template_type == TemplateType.VENDOR_NOTES:
        note_rows = [ValidatedVendorNoteRow(**r) for r in raw_rows_to_load]
        result = await load_vendor_notes(session, note_rows, batch, user_id)
    elif batch.template_type == TemplateType.COST_UPDATE:
        cost_rows = [ValidatedCostUpdateRow(**r) for r in raw_rows_to_load]
        result = await load_cost_updates(session, cost_rows, batch, user_id)
    elif batch.template_type == TemplateType.USER_ASSIGNMENTS:
        assign_rows = [ValidatedUserAssignmentRow(**r) for r in raw_rows_to_load]
        result = await load_user_assignments(session, assign_rows, batch, user_id)
    elif batch.template_type == TemplateType.VENDOR_CONTACTS:
        contact_rows = [ValidatedVendorContactRow(**r) for r in raw_rows_to_load]
        result = await load_vendor_contacts(session, contact_rows, batch, user_id)
    elif batch.template_type == TemplateType.VENDOR_RELATIONSHIP_SCORES:
        score_rows = [ValidatedVendorRelationshipScoreRow(**r) for r in raw_rows_to_load]
        result = await load_vendor_relationship_scores(session, score_rows, batch, user_id)
    elif batch.template_type == TemplateType.CONTRACT_ENRICHMENT:
        enrichment_rows = [ValidatedContractEnrichmentRow(**r) for r in raw_rows_to_load]
        result = await load_contract_enrichment(session, enrichment_rows, batch, user_id)
    elif batch.template_type == TemplateType.SUBSCRIPTION_DEPENDENCIES:
        dep_rows = [ValidatedSubscriptionDependencyRow(**r) for r in raw_rows_to_load]
        result = await load_subscription_dependencies(session, dep_rows, batch, user_id)
    elif batch.template_type == TemplateType.VENDOR_CATALOG:
        catalog_rows = [ValidatedVendorCatalogRow(**r) for r in raw_rows_to_load]
        result = await load_vendor_catalog(session, catalog_rows, batch, user_id)
    elif batch.template_type == TemplateType.PRODUCT_CATALOG:
        product_rows = [ValidatedProductCatalogRow(**r) for r in raw_rows_to_load]
        result = await load_product_catalog(session, product_rows, batch, user_id)
    elif batch.template_type == TemplateType.VENDOR_SWITCHING_CONDITIONS:
        condition_rows = [ValidatedVendorSwitchingConditionRow(**r) for r in raw_rows_to_load]
        result = await load_vendor_switching_conditions(session, condition_rows, batch, user_id)
    elif batch.template_type == TemplateType.PRODUCT_COVERAGE:
        coverage_rows = [ValidatedProductCoverageRow(**r) for r in raw_rows_to_load]
        result = await load_product_coverage(session, coverage_rows, batch, user_id)
    elif batch.template_type == TemplateType.PRODUCT_CAPABILITIES:
        capability_rows = [ValidatedProductCapabilityRow(**r) for r in raw_rows_to_load]
        result = await load_product_capabilities(session, capability_rows, batch, user_id)
    elif batch.template_type == TemplateType.PRODUCT_DELIVERY_METHODS:
        dm_rows = [ValidatedProductDeliveryMethodRow(**r) for r in raw_rows_to_load]
        result = await load_product_delivery_methods(session, dm_rows, batch, user_id)
    else:
        raise IngestionError(
            f"Loading for template type '{batch.template_type.value}' "
            f"is not yet implemented"
        )

    # Update batch status.
    # Loaders use template-specific keys (e.g. vendor_contacts_skipped,
    # notes_skipped) as well as the generic "skipped_rows".  Sum all integer
    # values whose key ends with "_skipped" to get the total for this batch.
    batch.skipped_rows = sum(
        v for k, v in result.items() if k.endswith("_skipped") and isinstance(v, int)
    )
    if batch.failed_rows > 0:
        batch.status = IngestionBatchStatus.PARTIALLY_LOADED
    else:
        batch.status = IngestionBatchStatus.FULLY_LOADED
    batch.completed_at = datetime.now(timezone.utc)
    batch.updated_by = current_user.user_id  # Fix 1
    await session.flush()

    # Invalidate dashboard cache — ingested data affects all dashboards
    from app.core.cache import invalidate_dashboard
    await invalidate_dashboard(current_user.tenant_id)

    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="ingestion.load",
        entity_type="DATA_INGESTION_BATCH",
        entity_id=batch.batch_id,
        new_values={"status": batch.status.value, **result},
    )

    return {
        "batch_id": batch.batch_id,
        "status": batch.status,
        **result,
    }


# ─── Error Report ─────────────────────────────────────────────────────────────


async def get_error_report_csv(
    session: AsyncSession,
    batch_id: UUID,
) -> str:
    """Generate CSV error report for a batch."""
    batch = await _get_batch(session, batch_id)

    if not batch.error_details:
        return ""

    output = io.StringIO()
    fieldnames = [
        "row_number", "field_name", "error_type",
        "expected_format", "actual_value", "error_message",
    ]
    writer = csv.DictWriter(output, fieldnames=fieldnames)
    writer.writeheader()
    for error in batch.error_details:
        writer.writerow({k: error.get(k, "") for k in fieldnames})

    return output.getvalue()


async def get_validation_errors_json(
    session: AsyncSession,
    batch_id: UUID,
    limit: int = 50,
    offset: int = 0,
) -> dict:
    """Return validation errors as a paginated JSON structure for inline UI display."""
    batch = await _get_batch(session, batch_id)
    errors: list[dict] = batch.error_details or []
    total = len(errors)
    page = errors[offset: offset + limit]
    fields = ["row_number", "field_name", "error_type", "expected_format", "actual_value", "error_message"]
    return {
        "batch_id": batch_id,
        "total": total,
        "limit": limit,
        "offset": offset,
        "errors": [{k: str(e.get(k, "")) for k in fields} for e in page],
    }


# ─── Batch Queries ────────────────────────────────────────────────────────────


async def get_batch(session: AsyncSession, batch_id: UUID) -> DataIngestionBatch:
    return await _get_batch(session, batch_id)


async def list_batches(
    session: AsyncSession,
    *,
    limit: int = 50,
    offset: int = 0,
    status: str | None = None,
    template_type: str | None = None,
    sort_by: str | None = None,
    sort_dir: str = "desc",
) -> tuple[list[DataIngestionBatch], int]:
    return await repo.list_batches(
        session,
        limit=limit,
        offset=offset,
        status=status,
        template_type=template_type,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )


# ─── Private Helpers ──────────────────────────────────────────────────────────


async def _get_batch(session: AsyncSession, batch_id: UUID) -> DataIngestionBatch:
    batch = await repo.get_batch_by_id(session, batch_id)
    if not batch:
        raise EntityNotFound("DataIngestionBatch", batch_id)
    return batch
