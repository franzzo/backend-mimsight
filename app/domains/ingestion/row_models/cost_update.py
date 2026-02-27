"""Typed row contract for the COST_UPDATE template."""

from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ValidatedCostUpdateRow(BaseModel):
    model_config = ConfigDict(frozen=True)

    row_number: int
    vendor_name: str
    vendor_id: UUID
    product_name: str
    product_id: UUID
    business_unit_name: str
    business_unit_id: UUID
    period_start: str             # ISO date string
    period_end: str               # ISO date string
    annual_cost: Decimal
    currency_code: str
    change_reason: str | None
    notes: str | None
