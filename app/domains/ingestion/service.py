"""Service layer for data ingestion pipeline (FM-08).

Orchestrates: template download, file upload, validation, duplicate detection,
data loading, and post-load processing.
"""

import csv
import io
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from app.core.exceptions import BusinessRuleViolation, EntityNotFound, IngestionError
from app.core.security import CurrentUser
from app.domains.contracts.models import Contract, Subscription, SubscriptionCostHistory
from app.domains.usage.models import UsageRecord
from app.domains.vendors.models import TenantVendorNote
from app.domains.ingestion import repository as repo
from app.domains.ingestion.models import DataIngestionBatch
from app.domains.ingestion.parsers import parse_csv_bytes, validate_headers
from app.domains.ingestion.templates import (
    generate_template_csv,
    get_required_columns,
    get_template_headers,
)
from app.domains.ingestion.validators import (
    validate_cost_update_rows,
    validate_subscription_rows,
    validate_usage_data_rows,
    validate_vendor_notes_rows,
)
from app.shared.audit import model_to_dict, write_audit_log
from app.shared.enums import (
    ConfidenceLevel,
    ContractStatus,
    CostChangeReason,
    DataSource,
    IngestionBatchStatus,
    IngestionMode,
    SubscriptionStatus,
    TemplateType,
    UsageType,
    VendorNoteType,
)


MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024  # 10MB


# ─── Template Download ────────────────────────────────────────────────────────


def get_template(template_type: TemplateType) -> str:
    """Generate CSV template content for download."""
    return generate_template_csv(template_type)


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

    # Parse CSV
    rows, file_hash = parse_csv_bytes(file_content)
    if not rows:
        raise IngestionError("CSV file contains no data rows")

    # Validate headers
    expected_headers = get_template_headers(template_type)
    required_headers = get_required_columns(template_type)
    actual_headers = list(rows[0].keys())
    header_errors = validate_headers(actual_headers, expected_headers, required_headers)
    if header_errors:
        raise IngestionError(f"Invalid CSV headers: {'; '.join(header_errors)}")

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

    # Transition → VALIDATING
    batch.status = IngestionBatchStatus.VALIDATING
    batch.started_at = datetime.now(timezone.utc)
    await session.flush()

    # Run validation — wrapped to prevent batch stuck in VALIDATING on errors
    try:
        if template_type == TemplateType.SUBSCRIPTIONS:
            validated_rows, errors = await validate_subscription_rows(session, rows)
        elif template_type == TemplateType.USAGE_DATA:
            validated_rows, errors = await validate_usage_data_rows(session, rows)
        elif template_type == TemplateType.VENDOR_NOTES:
            validated_rows, errors = await validate_vendor_notes_rows(session, rows)
        elif template_type == TemplateType.COST_UPDATE:
            validated_rows, errors = await validate_cost_update_rows(session, rows)
        else:
            raise IngestionError(f"Unsupported template type: {template_type.value}")
    except Exception:
        batch.status = IngestionBatchStatus.FAILED
        batch.completed_at = datetime.now(timezone.utc)
        await session.flush()
        raise

    # Update batch with results
    successful = len(validated_rows)
    failed = len({e["row_number"] for e in errors})  # unique failed rows

    batch.successful_rows = successful
    batch.failed_rows = failed
    batch.validated_data = validated_rows if validated_rows else None
    batch.error_details = errors if errors else None

    # R-ING-01: reject entire batch if >50% fail
    if len(rows) > 0 and failed / len(rows) > 0.50:
        batch.status = IngestionBatchStatus.FAILED
        batch.completed_at = datetime.now(timezone.utc)
    else:
        batch.status = IngestionBatchStatus.VALIDATED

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

    rows_to_load = [r for r in batch.validated_data if r["row_number"] not in skip_rows]

    if batch.template_type == TemplateType.SUBSCRIPTIONS:
        result = await _load_subscriptions(
            session, rows_to_load, batch, current_user, merge_rows,
        )
    elif batch.template_type == TemplateType.USAGE_DATA:
        result = await _load_usage_data(session, rows_to_load, batch, current_user)
    elif batch.template_type == TemplateType.VENDOR_NOTES:
        result = await _load_vendor_notes(session, rows_to_load, batch, current_user)
    elif batch.template_type == TemplateType.COST_UPDATE:
        result = await _load_cost_updates(session, rows_to_load, batch, current_user)
    else:
        raise IngestionError(
            f"Loading for template type '{batch.template_type.value}' "
            f"is not yet implemented"
        )

    # Update batch status
    if batch.failed_rows > 0:
        batch.status = IngestionBatchStatus.PARTIALLY_LOADED
    else:
        batch.status = IngestionBatchStatus.FULLY_LOADED
    batch.completed_at = datetime.now(timezone.utc)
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


async def _load_subscriptions(
    session: AsyncSession,
    rows: list[dict],
    batch: DataIngestionBatch,
    current_user: CurrentUser,
    merge_rows: dict[int, str] | None = None,
) -> dict:
    """Create contracts and subscriptions from validated rows.

    Groups rows by (vendor_id, contract_start_date, contract_end_date, currency)
    into one contract per group.
    """
    # FULL_REPLACE: soft-delete all existing subscriptions and contracts first
    if batch.ingestion_mode == IngestionMode.FULL_REPLACE:
        await _soft_delete_all_subscriptions_and_contracts(session, current_user)

    contracts_created = 0
    subs_created = 0
    subs_updated = 0

    # Group rows by contract-level key
    contract_groups: dict[tuple, list[dict]] = {}
    for row in rows:
        key = (
            row["vendor_id"],
            row["contract_start_date"],
            row["contract_end_date"],
            row["currency_code"],
        )
        contract_groups.setdefault(key, []).append(row)

    for (vendor_id_str, start_str, end_str, currency), group_rows in contract_groups.items():
        vendor_id = UUID(vendor_id_str)
        start_date = date.fromisoformat(start_str)
        end_date = date.fromisoformat(end_str)

        # Sum annual costs for contract-level value
        total_annual = sum(Decimal(r["annual_cost"]) for r in group_rows)

        # Contract-level fields: use majority vote across group rows
        # This prevents silently taking first row when rows disagree
        auto_values = [r.get("auto_renewal", False) for r in group_rows]
        auto_renewal = auto_values.count(True) > auto_values.count(False)
        notice_values = [r.get("notice_period_days") for r in group_rows if r.get("notice_period_days")]
        notice_days = max(notice_values) if notice_values else None

        if batch.ingestion_mode == IngestionMode.INCREMENTAL_UPDATE:
            existing_contract = await _find_existing_contract(
                session, vendor_id, start_date, end_date,
            )
            if existing_contract:
                contract = existing_contract
            else:
                contract = await _create_contract(
                    session, current_user,
                    vendor_id=vendor_id,
                    start_date=start_date,
                    end_date=end_date,
                    annual_value=total_annual,
                    currency=currency,
                    auto_renewal=auto_renewal,
                    notice_days=notice_days,
                )
                contracts_created += 1
        else:
            # APPEND or FULL_REPLACE: always create new contracts
            contract = await _create_contract(
                session, current_user,
                vendor_id=vendor_id,
                start_date=start_date,
                end_date=end_date,
                annual_value=total_annual,
                currency=currency,
                auto_renewal=auto_renewal,
                notice_days=notice_days,
            )
            contracts_created += 1

        # Create/update subscriptions
        _merge_rows = merge_rows or {}
        for row in group_rows:
            product_id = UUID(row["product_id"])
            bu_id = UUID(row["business_unit_id"])
            annual_cost = Decimal(row["annual_cost"])
            licensed_seats = row.get("licensed_seats")
            owner_id = UUID(row["internal_owner_id"]) if row.get("internal_owner_id") else None

            # Handle "merge" resolution: update existing subscription
            row_num = row["row_number"]
            if row_num in _merge_rows:
                existing_sub_id = UUID(_merge_rows[row_num])
                result_obj = await session.execute(
                    select(Subscription).where(
                        Subscription.subscription_id == existing_sub_id,
                    )
                )
                existing_sub = result_obj.scalars().first()
                if existing_sub:
                    await _update_subscription(
                        session, existing_sub, current_user,
                        annual_cost=annual_cost,
                        licensed_seats=licensed_seats,
                        start_date=start_date,
                        end_date=end_date,
                        currency=currency,
                        owner_id=owner_id,
                    )
                    subs_updated += 1
                    continue

            if batch.ingestion_mode == IngestionMode.INCREMENTAL_UPDATE:
                existing_sub = await _find_existing_subscription(
                    session, contract.vendor_id, product_id, bu_id,
                )
                if existing_sub:
                    await _update_subscription(
                        session, existing_sub, current_user,
                        annual_cost=annual_cost,
                        licensed_seats=licensed_seats,
                        start_date=start_date,
                        end_date=end_date,
                        currency=currency,
                        owner_id=owner_id,
                    )
                    subs_updated += 1
                    continue

            await _create_subscription(
                session, current_user,
                contract=contract,
                product_id=product_id,
                bu_id=bu_id,
                annual_cost=annual_cost,
                currency=currency,
                licensed_seats=licensed_seats,
                start_date=start_date,
                end_date=end_date,
                owner_id=owner_id,
            )
            subs_created += 1

    # Post-load processing (synchronous for now)
    # Collect all contract IDs touched during loading
    touched_contract_ids: set[UUID] = set()
    for (vendor_id_str, start_str, end_str, currency), group_rows in contract_groups.items():
        vendor_id = UUID(vendor_id_str)
        start_d = date.fromisoformat(start_str)
        end_d = date.fromisoformat(end_str)
        existing = await _find_existing_contract(session, vendor_id, start_d, end_d)
        if existing:
            touched_contract_ids.add(existing.contract_id)

    # Recompute renewal milestones for touched contracts (delegated to renewal engine)
    from app.domains.renewals.service import recompute_contract_milestones

    for cid in touched_contract_ids:
        await recompute_contract_milestones(session, cid, current_user)

    # TODO: Trigger overlap recomputation after ingestion (POST /overlaps/compute)

    return {
        "contracts_created": contracts_created,
        "subscriptions_created": subs_created,
        "subscriptions_updated": subs_updated,
    }


# ─── Usage Data Loading ───────────────────────────────────────────────────────


async def _load_usage_data(
    session: AsyncSession,
    rows: list[dict],
    batch: DataIngestionBatch,
    current_user: CurrentUser,
) -> dict:
    """Load validated usage data rows into UsageRecord table.

    Requires matching vendor+product+BU to an existing active subscription.
    """
    records_created = 0

    for row in rows:
        product_id = UUID(row["product_id"])
        bu_id = UUID(row["business_unit_id"])
        vendor_id = UUID(row["vendor_id"])

        # Find the subscription that this usage record belongs to
        sub = await _find_existing_subscription(session, vendor_id, product_id, bu_id)
        if not sub:
            continue  # Skip rows with no matching subscription

        usage_value = Decimal(row["usage_value"])
        licensed_cap = Decimal(row["licensed_capacity"]) if row.get("licensed_capacity") else None
        utilisation = None
        if licensed_cap and licensed_cap > 0:
            utilisation = (usage_value / licensed_cap * 100).quantize(Decimal("0.01"))

        record = UsageRecord(
            tenant_id=current_user.tenant_id,
            subscription_id=sub.subscription_id,
            period_start=date.fromisoformat(row["period_start"]),
            period_end=date.fromisoformat(row["period_end"]),
            usage_type=UsageType(row["usage_type"]),
            usage_value=usage_value,
            licensed_capacity=licensed_cap,
            utilisation_pct=utilisation,
            data_source=DataSource(row["data_source"]),
            confidence_level=ConfidenceLevel(row.get("confidence_level", "MEDIUM")),
            notes=row.get("notes"),
        )
        session.add(record)
        records_created += 1

        await write_audit_log(
            session,
            tenant_id=current_user.tenant_id,
            user_id=current_user.user_id,
            action="usage_record.create",
            entity_type="USAGE_RECORD",
            entity_id=record.usage_record_id,
            new_values={
                "subscription_id": str(sub.subscription_id),
                "usage_type": row["usage_type"],
                "usage_value": str(usage_value),
            },
        )

    await session.flush()
    return {"records_created": records_created}


# ─── Vendor Notes Loading ────────────────────────────────────────────────────


async def _load_vendor_notes(
    session: AsyncSession,
    rows: list[dict],
    batch: DataIngestionBatch,
    current_user: CurrentUser,
) -> dict:
    """Load validated vendor notes rows into TenantVendorNote table."""
    notes_created = 0

    for row in rows:
        vendor_id = UUID(row["vendor_id"])

        note = TenantVendorNote(
            tenant_id=current_user.tenant_id,
            vendor_id=vendor_id,
            note_type=VendorNoteType(row["note_type"]),
            note_content=row["note_content"],
            created_by=current_user.user_id,
        )
        session.add(note)
        notes_created += 1

        await write_audit_log(
            session,
            tenant_id=current_user.tenant_id,
            user_id=current_user.user_id,
            action="vendor_note.create",
            entity_type="TENANT_VENDOR_NOTE",
            entity_id=note.note_id,
            new_values={
                "vendor_id": str(vendor_id),
                "note_type": row["note_type"],
            },
        )

    await session.flush()
    return {"notes_created": notes_created}


# ─── Cost Update Loading ─────────────────────────────────────────────────────


async def _load_cost_updates(
    session: AsyncSession,
    rows: list[dict],
    batch: DataIngestionBatch,
    current_user: CurrentUser,
) -> dict:
    """Load validated cost update rows.

    Finds existing subscription by vendor+product+BU and creates
    a SubscriptionCostHistory entry, updating the subscription's annual_cost.
    """
    records_created = 0
    subs_updated = 0

    for row in rows:
        vendor_id = UUID(row["vendor_id"])
        product_id = UUID(row["product_id"])
        bu_id = UUID(row["business_unit_id"])

        sub = await _find_existing_subscription(session, vendor_id, product_id, bu_id)
        if not sub:
            continue  # Skip rows with no matching subscription

        new_cost = Decimal(row["annual_cost"])
        old_cost = sub.annual_cost
        change_reason_str = row.get("change_reason")
        change_reason = CostChangeReason(change_reason_str) if change_reason_str else CostChangeReason.SCOPE_CHANGE

        change_pct = None
        if old_cost and old_cost > 0:
            change_pct = ((new_cost - old_cost) / old_cost * 100).quantize(Decimal("0.01"))

        history = SubscriptionCostHistory(
            tenant_id=current_user.tenant_id,
            subscription_id=sub.subscription_id,
            period_start=date.fromisoformat(row["period_start"]),
            period_end=date.fromisoformat(row["period_end"]),
            annual_cost=new_cost,
            currency_code=row["currency_code"],
            change_reason=change_reason,
            change_percentage=change_pct,
            notes=row.get("notes"),
        )
        session.add(history)
        records_created += 1

        # Update the subscription's current cost
        old_values = model_to_dict(sub)
        sub.annual_cost = new_cost
        sub.currency_code = row["currency_code"]
        sub.per_seat_cost = _compute_per_seat_cost(new_cost, sub.licensed_seats)
        await session.flush()
        subs_updated += 1

        await write_audit_log(
            session,
            tenant_id=current_user.tenant_id,
            user_id=current_user.user_id,
            action="subscription.cost_update",
            entity_type="SUBSCRIPTION",
            entity_id=sub.subscription_id,
            old_values=old_values,
            new_values=model_to_dict(sub),
        )

    await session.flush()
    return {"cost_records_created": records_created, "subscriptions_updated": subs_updated}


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


def _compute_notice_deadline(end_date: date, notice_days: int | None) -> date | None:
    if notice_days and notice_days > 0:
        return end_date - timedelta(days=notice_days)
    return None


def _compute_per_seat_cost(annual_cost: Decimal, seats: int | None) -> Decimal | None:
    if seats and seats > 0:
        return (annual_cost / Decimal(seats)).quantize(Decimal("0.01"))
    return None


async def _create_contract(
    session: AsyncSession,
    current_user: CurrentUser,
    *,
    vendor_id: UUID,
    start_date: date,
    end_date: date,
    annual_value: Decimal,
    currency: str,
    auto_renewal: bool,
    notice_days: int | None,
) -> Contract:
    contract = Contract(
        tenant_id=current_user.tenant_id,
        vendor_id=vendor_id,
        contract_status=ContractStatus.ACTIVE,
        contract_start_date=start_date,
        contract_end_date=end_date,
        annual_contract_value=annual_value,
        currency_code=currency,
        auto_renewal=auto_renewal,
        notice_period_days=notice_days,
        notice_deadline_date=_compute_notice_deadline(end_date, notice_days),
    )
    session.add(contract)
    await session.flush()

    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="contract.create",
        entity_type="CONTRACT",
        entity_id=contract.contract_id,
        new_values=model_to_dict(contract),
    )
    return contract


async def _create_subscription(
    session: AsyncSession,
    current_user: CurrentUser,
    *,
    contract: Contract,
    product_id: UUID,
    bu_id: UUID,
    annual_cost: Decimal,
    currency: str,
    licensed_seats: int | None,
    start_date: date,
    end_date: date,
    owner_id: UUID | None,
) -> Subscription:
    sub = Subscription(
        tenant_id=current_user.tenant_id,
        contract_id=contract.contract_id,
        product_id=product_id,
        business_unit_id=bu_id,
        subscription_status=SubscriptionStatus.ACTIVE,
        licensed_seats=licensed_seats,
        annual_cost=annual_cost,
        currency_code=currency,
        per_seat_cost=_compute_per_seat_cost(annual_cost, licensed_seats),
        start_date=start_date,
        end_date=end_date,
        internal_owner_id=owner_id,
    )
    session.add(sub)
    await session.flush()

    # Create initial cost history entry
    history = SubscriptionCostHistory(
        tenant_id=current_user.tenant_id,
        subscription_id=sub.subscription_id,
        period_start=start_date,
        period_end=end_date,
        annual_cost=annual_cost,
        currency_code=currency,
        change_reason=CostChangeReason.NEW,
    )
    session.add(history)
    await session.flush()

    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="subscription.create",
        entity_type="SUBSCRIPTION",
        entity_id=sub.subscription_id,
        new_values=model_to_dict(sub),
    )
    return sub


async def _update_subscription(
    session: AsyncSession,
    sub: Subscription,
    current_user: CurrentUser,
    *,
    annual_cost: Decimal,
    licensed_seats: int | None,
    start_date: date,
    end_date: date,
    currency: str,
    owner_id: UUID | None,
) -> Subscription:
    old = model_to_dict(sub)
    old_cost = sub.annual_cost

    sub.annual_cost = annual_cost
    sub.licensed_seats = licensed_seats
    sub.per_seat_cost = _compute_per_seat_cost(annual_cost, licensed_seats)
    sub.start_date = start_date
    sub.end_date = end_date
    sub.currency_code = currency
    sub.internal_owner_id = owner_id
    await session.flush()

    # Cost history if cost changed
    if old_cost != annual_cost:
        change_pct = None
        if old_cost and old_cost > 0:
            change_pct = ((annual_cost - old_cost) / old_cost * 100).quantize(
                Decimal("0.01")
            )
        history = SubscriptionCostHistory(
            tenant_id=current_user.tenant_id,
            subscription_id=sub.subscription_id,
            period_start=start_date,
            period_end=end_date,
            annual_cost=annual_cost,
            currency_code=currency,
            change_reason=CostChangeReason.SCOPE_CHANGE,
            change_percentage=change_pct,
        )
        session.add(history)
        await session.flush()

    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="subscription.update",
        entity_type="SUBSCRIPTION",
        entity_id=sub.subscription_id,
        old_values=old,
        new_values=model_to_dict(sub),
    )
    return sub


async def _find_existing_contract(
    session: AsyncSession,
    vendor_id: UUID,
    start_date: date,
    end_date: date,
) -> Contract | None:
    result = await session.execute(
        select(Contract).where(
            Contract.deleted_at.is_(None),
            Contract.vendor_id == vendor_id,
            Contract.contract_start_date == start_date,
            Contract.contract_end_date == end_date,
        )
    )
    return result.scalars().first()


async def _find_existing_subscription(
    session: AsyncSession,
    vendor_id: UUID,
    product_id: UUID,
    bu_id: UUID,
) -> Subscription | None:
    """Find existing active subscription matching vendor+product+BU."""
    result = await session.execute(
        select(Subscription).where(
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status == SubscriptionStatus.ACTIVE,
            Subscription.product_id == product_id,
            Subscription.business_unit_id == bu_id,
        ).join(
            Contract,
            and_(
                Subscription.contract_id == Contract.contract_id,
                Contract.vendor_id == vendor_id,
                Contract.deleted_at.is_(None),
            ),
        )
    )
    return result.scalars().first()


async def _soft_delete_all_subscriptions_and_contracts(
    session: AsyncSession,
    current_user: CurrentUser,
) -> None:
    """Soft-delete all subscriptions and their contracts for FULL_REPLACE.

    Contracts are soft-deleted alongside subscriptions to prevent orphans.
    Uses batch processing to avoid loading all records into memory at once.
    """
    now = datetime.now(timezone.utc)
    batch_size = 500  # Process in batches to prevent memory issues

    # Soft-delete all active subscriptions in batches
    # Note: Always use offset=0 because after soft-delete, previous batch is excluded
    while True:
        result = await session.execute(
            select(Subscription)
            .where(Subscription.deleted_at.is_(None))
            .limit(batch_size)
        )
        subs = list(result.scalars().all())

        if not subs:
            break

        for sub in subs:
            old = model_to_dict(sub)
            sub.deleted_at = now
            await write_audit_log(
                session,
                tenant_id=current_user.tenant_id,
                user_id=current_user.user_id,
                action="subscription.delete",
                entity_type="SUBSCRIPTION",
                entity_id=sub.subscription_id,
                old_values=old,
            )

        await session.flush()

    # Soft-delete all active contracts in batches (prevents orphans)
    # Note: Always use offset=0 because after soft-delete, previous batch is excluded
    while True:
        result = await session.execute(
            select(Contract)
            .where(Contract.deleted_at.is_(None))
            .limit(batch_size)
        )
        contracts = list(result.scalars().all())

        if not contracts:
            break

        for contract in contracts:
            old = model_to_dict(contract)
            contract.deleted_at = now
            await write_audit_log(
                session,
                tenant_id=current_user.tenant_id,
                user_id=current_user.user_id,
                action="contract.delete",
                entity_type="CONTRACT",
                entity_id=contract.contract_id,
                old_values=old,
            )

        await session.flush()


