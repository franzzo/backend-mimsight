"""Loader for VENDOR_RELATIONSHIP_SCORES template — creates VendorRelationshipScore records."""

from datetime import date, datetime, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.ingestion.models import DataIngestionBatch
from app.domains.ingestion.row_models.vendor_relationship_scores import (
    ValidatedVendorRelationshipScoreRow,
)
from app.domains.vendors.models import VendorRelationshipScore
from app.shared.audit import model_to_dict, write_audit_log
from app.shared.enums import IngestionMode, StrategicImportance


async def _load_vendor_relationship_scores(
    session: AsyncSession,
    rows: list[ValidatedVendorRelationshipScoreRow],
    batch: DataIngestionBatch,
    user_id: UUID,
) -> dict:
    """Create or update VendorRelationshipScore records from validated rows.

    For each row:
      - APPEND: always create a new score record.
      - INCREMENTAL_UPDATE: find by (vendor_id, assessment_date) and update
        all score fields and notes; create new record if none found.
      - FULL_REPLACE: soft-delete all existing scores for each vendor
        (once per unique vendor_id), then insert fresh.
      - Set assessed_by = assessed_by_id from the validated row.
      - Set created_by = user_id on all new records.

    Returns summary dict with relationship_scores_created,
    relationship_scores_updated.
    """
    tenant_id = batch.tenant_id
    mode = batch.ingestion_mode

    relationship_scores_created = 0
    relationship_scores_updated = 0

    # FULL_REPLACE: track which vendors have already been cleared
    cleared_vendors: set[UUID] = set()

    for row in rows:
        vendor_id = row.vendor_id
        assessment_date = date.fromisoformat(row.assessment_date)

        # ── FULL_REPLACE: soft-delete all scores for this vendor once ─────
        if mode == IngestionMode.FULL_REPLACE and vendor_id not in cleared_vendors:
            now = datetime.now(timezone.utc)
            existing_result = await session.execute(
                select(VendorRelationshipScore).where(
                    VendorRelationshipScore.vendor_id == vendor_id,
                    VendorRelationshipScore.deleted_at.is_(None),
                )
            )
            for existing_score in existing_result.scalars().all():
                old = model_to_dict(existing_score)
                existing_score.deleted_at = now
                existing_score.updated_by = user_id
                await write_audit_log(
                    session,
                    tenant_id=tenant_id,
                    user_id=user_id,
                    action="vendor_relationship_score.delete",
                    entity_type="VENDOR_RELATIONSHIP_SCORE",
                    entity_id=existing_score.score_id,
                    old_values=old,
                )
            await session.flush()
            cleared_vendors.add(vendor_id)

        # ── INCREMENTAL_UPDATE: find by (vendor_id, assessment_date) ─────
        if mode == IngestionMode.INCREMENTAL_UPDATE:
            check_result = await session.execute(
                select(VendorRelationshipScore).where(
                    VendorRelationshipScore.vendor_id == vendor_id,
                    VendorRelationshipScore.assessment_date == assessment_date,
                    VendorRelationshipScore.deleted_at.is_(None),
                )
            )
            existing = check_result.scalars().first()

            if existing is not None:
                # Update all score fields and notes
                old = model_to_dict(existing)
                existing.overall_score = row.overall_score
                existing.responsiveness_score = row.responsiveness_score
                existing.flexibility_score = row.flexibility_score
                existing.product_quality_score = row.product_quality_score
                existing.value_for_money_score = row.value_for_money_score
                existing.strategic_importance = StrategicImportance(row.strategic_importance)
                existing.notes = row.notes
                existing.updated_by = user_id
                await session.flush()

                await write_audit_log(
                    session,
                    tenant_id=tenant_id,
                    user_id=user_id,
                    action="vendor_relationship_score.update",
                    entity_type="VENDOR_RELATIONSHIP_SCORE",
                    entity_id=existing.score_id,
                    old_values=old,
                    new_values=model_to_dict(existing),
                )
                relationship_scores_updated += 1
                continue

        # ── Create new VendorRelationshipScore ────────────────────────────
        # (APPEND always creates; INCREMENTAL_UPDATE creates if not found;
        #  FULL_REPLACE creates after clearing)
        score = VendorRelationshipScore(
            tenant_id=tenant_id,
            vendor_id=vendor_id,
            assessment_date=assessment_date,
            assessed_by=row.assessed_by_id,
            overall_score=row.overall_score,
            responsiveness_score=row.responsiveness_score,
            flexibility_score=row.flexibility_score,
            product_quality_score=row.product_quality_score,
            value_for_money_score=row.value_for_money_score,
            strategic_importance=StrategicImportance(row.strategic_importance),
            notes=row.notes,
            created_by=user_id,
            updated_by=user_id,
        )
        session.add(score)
        await session.flush()

        await write_audit_log(
            session,
            tenant_id=tenant_id,
            user_id=user_id,
            action="vendor_relationship_score.create",
            entity_type="VENDOR_RELATIONSHIP_SCORE",
            entity_id=score.score_id,
            new_values=model_to_dict(score),
        )
        relationship_scores_created += 1

    return {
        "relationship_scores_created": relationship_scores_created,
        "relationship_scores_updated": relationship_scores_updated,
    }
