"""Typed row contract for the CONTRACT_ENRICHMENT template."""

from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ValidatedContractEnrichmentRow(BaseModel):
    model_config = ConfigDict(frozen=True)

    row_number: int
    enrichment_type: str               # "CLAUSE" or "ESCALATION_TERM"
    vendor_name: str
    vendor_id: UUID
    contract_lookup: str               # raw value for reference in errors
    contract_id: UUID                  # resolved at validation time
    # CLAUSE fields
    clause_type: str | None = None
    clause_summary: str | None = None
    is_favorable: bool | None = None
    renewal_relevance: str | None = None
    source_reference: str | None = None
    # ESCALATION_TERM fields
    escalation_type: str | None = None
    fixed_rate_pct: Decimal | None = None
    cpi_spread_pct: Decimal | None = None
    cap_pct: Decimal | None = None
    floor_pct: Decimal | None = None
    applies_from_year: int | None = None
    applies_until_year: int | None = None
    notes: str | None = None
