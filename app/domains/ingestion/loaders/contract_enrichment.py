"""Loader for CONTRACT_ENRICHMENT template.

Creates ContractClause and ContractEscalationTerm records from validated rows.
Supports APPEND, INCREMENTAL_UPDATE, and FULL_REPLACE ingestion modes for both
record types independently.
"""

from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.contracts.models import ContractClause, ContractEscalationTerm
from app.domains.ingestion.models import DataIngestionBatch
from app.domains.ingestion.row_models.contract_enrichment import ValidatedContractEnrichmentRow
from app.shared.audit import model_to_dict, write_audit_log
from app.shared.enums import ClauseType, EscalationType, IngestionMode, RenewalRelevance


async def _load_contract_enrichment(
    session: AsyncSession,
    rows: list[ValidatedContractEnrichmentRow],
    batch: DataIngestionBatch,
    user_id: UUID,
) -> dict:
    """Create or update ContractClause and ContractEscalationTerm records.

    For CLAUSE rows:
      - APPEND: create new ContractClause; skip if (contract_id, clause_type)
        already exists.
      - INCREMENTAL_UPDATE: find by (contract_id, clause_type) and update
        clause_summary, is_favorable, renewal_relevance, source_reference.
      - FULL_REPLACE: soft-delete all clauses for the contract (once per
        contract), then insert fresh.

    For ESCALATION_TERM rows:
      - APPEND: create new ContractEscalationTerm; skip if
        (contract_id, escalation_type) already exists.
      - INCREMENTAL_UPDATE: find by (contract_id, escalation_type) and update
        all rate fields and notes.
      - FULL_REPLACE: soft-delete all escalation terms for the contract (once
        per contract), then insert fresh.

    Returns summary dict with clause and escalation term counts.
    """
    tenant_id = batch.tenant_id
    mode = batch.ingestion_mode

    clauses_created = 0
    clauses_updated = 0
    clauses_skipped = 0
    escalation_terms_created = 0
    escalation_terms_updated = 0
    escalation_terms_skipped = 0

    # FULL_REPLACE: track which contracts have already been cleared
    cleared_clause_contracts: set[UUID] = set()
    cleared_escalation_contracts: set[UUID] = set()

    for row in rows:
        contract_id = row.contract_id

        # ── CLAUSE rows ───────────────────────────────────────────────────────
        if row.enrichment_type == "CLAUSE":
            # Step 1 — FULL_REPLACE: soft-delete all clauses for this contract once
            if mode == IngestionMode.FULL_REPLACE and contract_id not in cleared_clause_contracts:
                now = datetime.now(timezone.utc)
                existing_result = await session.execute(
                    select(ContractClause).where(
                        ContractClause.contract_id == contract_id,
                        ContractClause.deleted_at.is_(None),
                    )
                )
                for existing_clause in existing_result.scalars().all():
                    old = model_to_dict(existing_clause)
                    existing_clause.deleted_at = now
                    existing_clause.updated_by = user_id
                    await write_audit_log(
                        session,
                        tenant_id=tenant_id,
                        user_id=user_id,
                        action="contract_clause.delete",
                        entity_type="CONTRACT_CLAUSE",
                        entity_id=existing_clause.clause_id,
                        old_values=old,
                    )
                await session.flush()
                cleared_clause_contracts.add(contract_id)

            # Step 2 — Check for existing clause by (contract_id, clause_type)
            existing_result = await session.execute(
                select(ContractClause).where(
                    ContractClause.contract_id == contract_id,
                    ContractClause.clause_type == ClauseType(row.clause_type),
                    ContractClause.deleted_at.is_(None),
                )
            )
            existing = existing_result.scalars().first()

            if existing is not None:
                if mode == IngestionMode.APPEND:
                    clauses_skipped += 1
                    continue

                elif mode == IngestionMode.INCREMENTAL_UPDATE:
                    old = model_to_dict(existing)
                    if row.clause_summary is not None:
                        existing.clause_summary = row.clause_summary
                    if row.is_favorable is not None:
                        existing.is_favorable = row.is_favorable
                    if row.renewal_relevance is not None:
                        existing.renewal_relevance = RenewalRelevance(row.renewal_relevance)
                    if row.source_reference is not None:
                        existing.source_reference = row.source_reference
                    existing.updated_by = user_id
                    await session.flush()
                    await write_audit_log(
                        session,
                        tenant_id=tenant_id,
                        user_id=user_id,
                        action="contract_clause.update",
                        entity_type="CONTRACT_CLAUSE",
                        entity_id=existing.clause_id,
                        old_values=old,
                        new_values=model_to_dict(existing),
                    )
                    clauses_updated += 1
                    continue

                # FULL_REPLACE: existing was soft-deleted in Step 1 — fall through to create

            # Step 3 — Create new ContractClause
            clause = ContractClause(
                tenant_id=tenant_id,
                contract_id=contract_id,
                clause_type=ClauseType(row.clause_type),
                clause_summary=row.clause_summary,
                is_favorable=row.is_favorable,
                renewal_relevance=(
                    RenewalRelevance(row.renewal_relevance)
                    if row.renewal_relevance
                    else RenewalRelevance.INFORMATIONAL
                ),
                source_reference=row.source_reference,
                created_by=user_id,
            )
            session.add(clause)
            await session.flush()
            await write_audit_log(
                session,
                tenant_id=tenant_id,
                user_id=user_id,
                action="contract_clause.create",
                entity_type="CONTRACT_CLAUSE",
                entity_id=clause.clause_id,
                new_values=model_to_dict(clause),
            )
            clauses_created += 1

        # ── ESCALATION_TERM rows ──────────────────────────────────────────────
        elif row.enrichment_type == "ESCALATION_TERM":
            # Step 1 — FULL_REPLACE: soft-delete all escalation terms once per contract
            if mode == IngestionMode.FULL_REPLACE and contract_id not in cleared_escalation_contracts:
                now = datetime.now(timezone.utc)
                term_clear_result = await session.execute(
                    select(ContractEscalationTerm).where(
                        ContractEscalationTerm.contract_id == contract_id,
                        ContractEscalationTerm.deleted_at.is_(None),
                    )
                )
                for term_to_delete in term_clear_result.scalars().all():
                    old = model_to_dict(term_to_delete)
                    term_to_delete.deleted_at = now
                    term_to_delete.updated_by = user_id
                    await write_audit_log(
                        session,
                        tenant_id=tenant_id,
                        user_id=user_id,
                        action="contract_escalation_term.delete",
                        entity_type="CONTRACT_ESCALATION_TERM",
                        entity_id=term_to_delete.escalation_term_id,
                        old_values=old,
                    )
                await session.flush()
                cleared_escalation_contracts.add(contract_id)

            # Step 2 — Check for existing by (contract_id, escalation_type)
            term_check_result = await session.execute(
                select(ContractEscalationTerm).where(
                    ContractEscalationTerm.contract_id == contract_id,
                    ContractEscalationTerm.escalation_type == EscalationType(row.escalation_type),
                    ContractEscalationTerm.deleted_at.is_(None),
                )
            )
            existing_term: ContractEscalationTerm | None = term_check_result.scalars().first()

            if existing_term is not None:
                if mode == IngestionMode.APPEND:
                    escalation_terms_skipped += 1
                    continue

                elif mode == IngestionMode.INCREMENTAL_UPDATE:
                    old = model_to_dict(existing_term)
                    if row.fixed_rate_pct is not None:
                        existing_term.fixed_rate_pct = row.fixed_rate_pct
                    if row.cpi_spread_pct is not None:
                        existing_term.cpi_spread_pct = row.cpi_spread_pct
                    if row.cap_pct is not None:
                        existing_term.cap_pct = row.cap_pct
                    if row.floor_pct is not None:
                        existing_term.floor_pct = row.floor_pct
                    if row.applies_from_year is not None:
                        existing_term.applies_from_year = row.applies_from_year
                    if row.applies_until_year is not None:
                        existing_term.applies_until_year = row.applies_until_year
                    if row.notes is not None:
                        existing_term.notes = row.notes
                    existing_term.updated_by = user_id
                    await session.flush()
                    await write_audit_log(
                        session,
                        tenant_id=tenant_id,
                        user_id=user_id,
                        action="contract_escalation_term.update",
                        entity_type="CONTRACT_ESCALATION_TERM",
                        entity_id=existing_term.escalation_term_id,
                        old_values=old,
                        new_values=model_to_dict(existing_term),
                    )
                    escalation_terms_updated += 1
                    continue

                # FULL_REPLACE: existing was soft-deleted in Step 1 — fall through to create

            # Step 3 — Create new ContractEscalationTerm
            term = ContractEscalationTerm(
                tenant_id=tenant_id,
                contract_id=contract_id,
                escalation_type=EscalationType(row.escalation_type),
                fixed_rate_pct=row.fixed_rate_pct,
                cpi_spread_pct=row.cpi_spread_pct,
                cap_pct=row.cap_pct,
                floor_pct=row.floor_pct,
                applies_from_year=row.applies_from_year if row.applies_from_year is not None else 1,
                applies_until_year=row.applies_until_year,
                notes=row.notes,
                created_by=user_id,
            )
            session.add(term)
            await session.flush()
            await write_audit_log(
                session,
                tenant_id=tenant_id,
                user_id=user_id,
                action="contract_escalation_term.create",
                entity_type="CONTRACT_ESCALATION_TERM",
                entity_id=term.escalation_term_id,
                new_values=model_to_dict(term),
            )
            escalation_terms_created += 1

    return {
        "clauses_created": clauses_created,
        "clauses_updated": clauses_updated,
        "clauses_skipped": clauses_skipped,
        "escalation_terms_created": escalation_terms_created,
        "escalation_terms_updated": escalation_terms_updated,
        "escalation_terms_skipped": escalation_terms_skipped,
    }
