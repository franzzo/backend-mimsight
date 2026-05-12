"""Typed row contract for the SUBSCRIPTIONS template."""

from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ValidatedSubscriptionRow(BaseModel):
    model_config = ConfigDict(frozen=True)

    row_number: int
    vendor_name: str
    vendor_id: UUID
    product_name: str
    product_id: UUID
    business_unit_name: str
    business_unit_id: UUID
    contract_start_date: str      # ISO date string
    contract_end_date: str        # ISO date string
    annual_cost: Decimal
    currency_code: str
    licensed_seats: int | None
    internal_owner_email: str | None
    internal_owner_id: UUID | None
    auto_renewal: bool
    notice_period_days: int | None
    commodity_focus: str | None
    # Optional new columns (Goal 7)
    contract_reference: str | None = None
    payment_frequency: str | None = None
    auto_renewal_term_months: int | None = None
    contract_notes: str | None = None
    cost_allocation_method: str | None = None
    business_justification: str | None = None
    backup_owner_email: str | None = None
    backup_owner_id: UUID | None = None
    ownership_role: str | None = None
    # p104 — tenant-scope regulatory relevance classification
    regulatory_relevance: str | None = None
