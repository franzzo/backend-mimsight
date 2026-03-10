"""Loader for VENDOR_SWITCHING_CONDITIONS template — upserts VendorSwitchingDifficultyCondition records.

Critical differences from tenant-scoped loaders:
  - Writes to the shared `vendor_switching_difficulty_conditions` table (no tenant_id, no RLS).
  - Requires PLATFORM_ADMIN role — checked before any DB reads or writes.
  - FULL_REPLACE is intentionally blocked: conditions are referenced logically by
    vendor + usage_context; a full replace with soft-delete would orphan analytical
    queries mid-flight. Use INCREMENTAL_UPDATE instead.
"""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import IngestionError
from app.domains.ingestion.models import DataIngestionBatch
from app.domains.ingestion.row_models.vendor_switching_conditions import (
    ValidatedVendorSwitchingConditionRow,
)
from app.domains.vendors.models import VendorSwitchingDifficultyCondition
from app.shared.enums import IngestionMode, SwitchingDifficulty


async def load_vendor_switching_conditions(
    session: AsyncSession,
    rows: list[ValidatedVendorSwitchingConditionRow],
    batch: DataIngestionBatch,
    user_id: UUID,
) -> dict:
    """Upsert VendorSwitchingDifficultyCondition records from validated rows.

    APPEND mode:
      - Rows with existing_condition_id IS None → INSERT new condition.
      - Rows with existing_condition_id IS NOT None → SKIP (increment conditions_skipped).

    INCREMENTAL_UPDATE mode:
      - Rows with existing_condition_id IS None → INSERT new condition.
      - Rows with existing_condition_id IS NOT None → UPDATE non-None fields only
        (usage_context, switching_difficulty, context_notes).

    Returns:
        {"conditions_created": int, "conditions_updated": int, "conditions_skipped": int}
    """
    # ── PERMISSION CHECK — must be the very first check, before any DB reads or writes ──
    from app.domains.auth.models import UserAccount
    user = await session.get(UserAccount, user_id)
    if not user or user.role.value != "PLATFORM_ADMIN":
        raise IngestionError(
            "VENDOR_SWITCHING_CONDITIONS ingestion requires PLATFORM_ADMIN role"
        )

    # ── FULL_REPLACE GUARD ────────────────────────────────────────────────────
    # FULL_REPLACE is intentionally not supported for vendor switching conditions.
    # Soft-deleting all conditions for a vendor would remove analytical context
    # mid-flight. Use INCREMENTAL_UPDATE to update existing conditions or APPEND
    # to add new ones.
    if batch.ingestion_mode == IngestionMode.FULL_REPLACE:
        raise IngestionError(
            "FULL_REPLACE is not supported for VENDOR_SWITCHING_CONDITIONS. "
            "Use INCREMENTAL_UPDATE to update existing conditions or APPEND to add new ones."
        )

    conditions_created = 0
    conditions_updated = 0
    conditions_skipped = 0

    for row in rows:
        if row.existing_condition_id is None:
            # ── INSERT new condition ──────────────────────────────────────────
            condition = VendorSwitchingDifficultyCondition(
                vendor_id=row.vendor_id,
                usage_context=row.usage_context,
                switching_difficulty=SwitchingDifficulty(row.switching_difficulty),
                context_notes=row.context_notes,
                created_by=user_id,
                updated_by=user_id,
            )
            session.add(condition)
            await session.flush()
            conditions_created += 1

        elif batch.ingestion_mode == IngestionMode.APPEND:
            # APPEND: skip existing conditions
            conditions_skipped += 1

        else:
            # INCREMENTAL_UPDATE: update non-None fields only
            existing = await session.get(VendorSwitchingDifficultyCondition, row.existing_condition_id)
            if existing is None:
                # Race condition — condition deleted between validation and load; skip.
                conditions_skipped += 1
                continue

            if row.usage_context is not None:
                setattr(existing, "usage_context", row.usage_context)
            if row.switching_difficulty is not None:
                setattr(existing, "switching_difficulty", SwitchingDifficulty(row.switching_difficulty))
            if row.context_notes is not None:
                setattr(existing, "context_notes", row.context_notes)
            setattr(existing, "updated_by", user_id)

            await session.flush()
            conditions_updated += 1

    return {
        "conditions_created": conditions_created,
        "conditions_updated": conditions_updated,
        "conditions_skipped": conditions_skipped,
    }
