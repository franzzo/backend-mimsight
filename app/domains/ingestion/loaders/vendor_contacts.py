"""Loader for VENDOR_CONTACTS template — creates VendorContact records."""

from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.ingestion.models import DataIngestionBatch
from app.domains.ingestion.row_models.vendor_contacts import ValidatedVendorContactRow
from app.domains.vendors.models import VendorContact
from app.shared.audit import model_to_dict, write_audit_log
from app.shared.enums import ContactRole, IngestionMode


async def _demote_existing_primary(
    session: AsyncSession,
    tenant_id: UUID,
    user_id: UUID,
    vendor_id: UUID,
    excluding_contact_id: UUID | None,
) -> None:
    """Demote the current primary contact for a vendor to non-primary.

    Soft-demotes (sets is_primary=False) the existing primary contact for
    the given vendor, excluding a specific contact_id (used when updating
    an existing record in place so we don't demote it before updating).

    Writes an audit log entry for the demotion.
    """
    q = select(VendorContact).where(
        VendorContact.vendor_id == vendor_id,
        VendorContact.is_primary.is_(True),
        VendorContact.deleted_at.is_(None),
    )
    if excluding_contact_id is not None:
        q = q.where(VendorContact.contact_id != excluding_contact_id)

    result = await session.execute(q)
    existing_primary = result.scalars().first()

    if existing_primary is not None:
        old = model_to_dict(existing_primary)
        existing_primary.is_primary = False
        existing_primary.updated_by = user_id
        await session.flush()
        await write_audit_log(
            session,
            tenant_id=tenant_id,
            user_id=user_id,
            action="vendor_contact.demote_primary",
            entity_type="VENDOR_CONTACT",
            entity_id=existing_primary.contact_id,
            old_values=old,
            new_values=model_to_dict(existing_primary),
        )


async def _load_vendor_contacts(
    session: AsyncSession,
    rows: list[ValidatedVendorContactRow],
    batch: DataIngestionBatch,
    user_id: UUID,
) -> dict:
    """Create or update VendorContact records from validated rows.

    For each row:
      - APPEND: skip if (vendor_id, contact_email) already exists
        (increment skipped_rows). Rows without a contact_email are always
        created (cannot dedup without an email key).
      - INCREMENTAL_UPDATE: find by (vendor_id, contact_email) and update
        mutable fields. Rows without contact_email are always created.
      - FULL_REPLACE: soft-delete all existing contacts for each vendor
        (once per unique vendor_id), then insert fresh.
      - is_primary conflict: if is_primary=True, automatically demote the
        existing primary contact for this vendor before creating/updating.

    Returns summary dict with vendor_contacts_created, vendor_contacts_updated,
    vendor_contacts_skipped.
    """
    tenant_id = batch.tenant_id
    mode = batch.ingestion_mode

    vendor_contacts_created = 0
    vendor_contacts_updated = 0
    vendor_contacts_skipped = 0

    # FULL_REPLACE: track which vendors have already been cleared
    cleared_vendors: set[UUID] = set()

    for row in rows:
        vendor_id = row.vendor_id

        # ── FULL_REPLACE: soft-delete all contacts for this vendor once ──
        if mode == IngestionMode.FULL_REPLACE and vendor_id not in cleared_vendors:
            now = datetime.now(timezone.utc)
            existing_result = await session.execute(
                select(VendorContact).where(
                    VendorContact.vendor_id == vendor_id,
                    VendorContact.deleted_at.is_(None),
                )
            )
            for existing_contact in existing_result.scalars().all():
                old = model_to_dict(existing_contact)
                existing_contact.deleted_at = now
                existing_contact.updated_by = user_id
                await write_audit_log(
                    session,
                    tenant_id=tenant_id,
                    user_id=user_id,
                    action="vendor_contact.delete",
                    entity_type="VENDOR_CONTACT",
                    entity_id=existing_contact.contact_id,
                    old_values=old,
                )
            await session.flush()
            cleared_vendors.add(vendor_id)

        # ── Find existing record by (vendor_id, contact_email) ───────────
        # If contact_email is None, we cannot dedup — always create.
        existing: VendorContact | None = None
        if row.contact_email is not None:
            check_result = await session.execute(
                select(VendorContact).where(
                    VendorContact.vendor_id == vendor_id,
                    VendorContact.contact_email == row.contact_email,
                    VendorContact.deleted_at.is_(None),
                )
            )
            existing = check_result.scalars().first()

        if existing is not None:
            if mode == IngestionMode.APPEND:
                # APPEND: skip existing records
                vendor_contacts_skipped += 1
                continue

            elif mode == IngestionMode.INCREMENTAL_UPDATE:
                # INCREMENTAL_UPDATE: update mutable fields
                old = model_to_dict(existing)
                existing.contact_name = row.contact_name
                existing.contact_title = row.contact_title
                existing.contact_phone = row.contact_phone
                existing.contact_role = ContactRole(row.contact_role)
                existing.notes = row.notes
                existing.updated_by = user_id

                # Handle is_primary conflict: demote existing primary before
                # setting this contact as primary (exclude itself from the check)
                if row.is_primary and not existing.is_primary:
                    await _demote_existing_primary(
                        session, tenant_id, user_id, vendor_id,
                        excluding_contact_id=existing.contact_id,
                    )
                existing.is_primary = row.is_primary

                if row.is_active is not None:
                    existing.is_active = row.is_active

                await session.flush()
                await write_audit_log(
                    session,
                    tenant_id=tenant_id,
                    user_id=user_id,
                    action="vendor_contact.update",
                    entity_type="VENDOR_CONTACT",
                    entity_id=existing.contact_id,
                    old_values=old,
                    new_values=model_to_dict(existing),
                )
                vendor_contacts_updated += 1
                continue

            # FULL_REPLACE: after clearing, no existing record will be found
            # (it was soft-deleted above), so this branch is unreachable in
            # FULL_REPLACE mode. Fall through to create.

        # ── Create new VendorContact ──────────────────────────────────────
        # Handle is_primary conflict: demote existing primary if any
        if row.is_primary:
            await _demote_existing_primary(
                session, tenant_id, user_id, vendor_id,
                excluding_contact_id=None,
            )

        contact = VendorContact(
            tenant_id=tenant_id,
            vendor_id=vendor_id,
            contact_name=row.contact_name,
            contact_title=row.contact_title,
            contact_email=row.contact_email,
            contact_phone=row.contact_phone,
            contact_role=ContactRole(row.contact_role),
            is_primary=row.is_primary,
            is_active=row.is_active if row.is_active is not None else True,
            notes=row.notes,
            created_by=user_id,
        )
        session.add(contact)
        await session.flush()

        await write_audit_log(
            session,
            tenant_id=tenant_id,
            user_id=user_id,
            action="vendor_contact.create",
            entity_type="VENDOR_CONTACT",
            entity_id=contact.contact_id,
            new_values=model_to_dict(contact),
        )
        vendor_contacts_created += 1

    return {
        "vendor_contacts_created": vendor_contacts_created,
        "vendor_contacts_updated": vendor_contacts_updated,
        "vendor_contacts_skipped": vendor_contacts_skipped,
    }
