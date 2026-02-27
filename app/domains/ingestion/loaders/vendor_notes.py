"""Loader for VENDOR_NOTES template — creates TenantVendorNotes."""

from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.ingestion.models import DataIngestionBatch
from app.domains.ingestion.row_models.vendor_notes import ValidatedVendorNoteRow
from app.domains.vendors.models import TenantVendorNote
from app.shared.audit import write_audit_log
from app.shared.enums import IngestionMode, VendorNoteType


async def _load_vendor_notes(
    session: AsyncSession,
    rows: list[ValidatedVendorNoteRow],
    batch: DataIngestionBatch,
    user_id: UUID,
) -> dict:
    """Load validated vendor notes rows into TenantVendorNote table.

    Dedup key: (tenant_id, vendor_id, note_type) — one active note per
    note_type per vendor per tenant.

    Mode behaviour:
      APPEND:             skip if (vendor_id, note_type) already exists.
      INCREMENTAL_UPDATE: find by (vendor_id, note_type) and update
                          note_content in place.
      FULL_REPLACE:       soft-delete all existing notes for each vendor
                          (once per unique vendor_id), then insert fresh.
    """
    tenant_id = batch.tenant_id
    mode = batch.ingestion_mode

    notes_created = 0
    notes_updated = 0
    notes_skipped = 0

    # FULL_REPLACE: track which vendors have already been cleared
    cleared_vendors: set[UUID] = set()

    for row in rows:
        vendor_id = row.vendor_id
        note_type = VendorNoteType(row.note_type)

        # ── FULL_REPLACE: soft-delete all notes for this vendor once ──────
        if mode == IngestionMode.FULL_REPLACE and vendor_id not in cleared_vendors:
            now = datetime.now(timezone.utc)
            existing_result = await session.execute(
                select(TenantVendorNote).where(
                    TenantVendorNote.tenant_id == tenant_id,
                    TenantVendorNote.vendor_id == vendor_id,
                    TenantVendorNote.deleted_at.is_(None),
                )
            )
            for existing_note in existing_result.scalars().all():
                existing_note.deleted_at = now
                existing_note.updated_by = user_id
                await write_audit_log(
                    session,
                    tenant_id=tenant_id,
                    user_id=user_id,
                    action="vendor_note.delete",
                    entity_type="TENANT_VENDOR_NOTE",
                    entity_id=existing_note.note_id,
                    old_values={
                        "vendor_id": str(vendor_id),
                        "note_type": existing_note.note_type.value,
                    },
                )
            await session.flush()
            cleared_vendors.add(vendor_id)

        # ── Find existing note by dedup key (vendor_id, note_type) ────────
        existing: TenantVendorNote | None = None
        if mode != IngestionMode.FULL_REPLACE:
            check_result = await session.execute(
                select(TenantVendorNote).where(
                    TenantVendorNote.tenant_id == tenant_id,
                    TenantVendorNote.vendor_id == vendor_id,
                    TenantVendorNote.note_type == note_type,
                    TenantVendorNote.deleted_at.is_(None),
                )
            )
            existing = check_result.scalars().first()

        if existing is not None:
            if mode == IngestionMode.APPEND:
                # APPEND: skip existing notes
                notes_skipped += 1
                continue

            # INCREMENTAL_UPDATE: update note_content in place
            existing.note_content = row.note_content
            existing.updated_by = user_id
            await session.flush()
            await write_audit_log(
                session,
                tenant_id=tenant_id,
                user_id=user_id,
                action="vendor_note.update",
                entity_type="TENANT_VENDOR_NOTE",
                entity_id=existing.note_id,
                new_values={
                    "vendor_id": str(vendor_id),
                    "note_type": row.note_type,
                    "note_content": row.note_content,
                },
            )
            notes_updated += 1
            continue

        # ── Create new TenantVendorNote ────────────────────────────────────
        note = TenantVendorNote(
            tenant_id=tenant_id,
            vendor_id=vendor_id,
            note_type=note_type,
            note_content=row.note_content,
            created_by=user_id,
        )
        session.add(note)
        await session.flush()

        await write_audit_log(
            session,
            tenant_id=tenant_id,
            user_id=user_id,
            action="vendor_note.create",
            entity_type="TENANT_VENDOR_NOTE",
            entity_id=note.note_id,
            new_values={
                "vendor_id": str(vendor_id),
                "note_type": row.note_type,
            },
        )
        notes_created += 1

    return {
        "notes_created": notes_created,
        "notes_updated": notes_updated,
        "notes_skipped": notes_skipped,
    }
