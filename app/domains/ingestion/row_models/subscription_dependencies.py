"""Typed row contract for the SUBSCRIPTION_DEPENDENCIES template."""

from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ValidatedSubscriptionDependencyRow(BaseModel):
    model_config = ConfigDict(frozen=True)
    row_number: int
    vendor_name: str
    vendor_id: UUID
    product_name: str
    product_id: UUID
    business_unit_name: str
    business_unit_id: UUID
    subscription_id: UUID
    dependency_type: str
    criticality: str
    dependent_process: str
    last_assessed_date: str             # ISO date string
    assessed_by_email: str
    assessed_by_id: UUID
    dependent_business_unit: str | None = None
    dependent_business_unit_id: UUID | None = None
    switchover_time_days: int | None = None
    # NOTE: switchover_cost_estimate has no currency field — tenant default currency
    # assumed. A currency_code column will be added in a future phase.
    switchover_cost_estimate: Decimal | None = None
    alternative_vendor: str | None = None
    alternative_product: str | None = None
    alternative_subscription_id: UUID | None = None
    regulatory_reference: str | None = None
    notes: str | None = None
    # Warnings (not errors) accumulated during validation — rows with warnings still load.
    # tuple is used (not list) because frozen=True prevents reassigning the attribute;
    # a tuple is also intrinsically immutable, which matches the frozen model contract.
    warnings: tuple[str, ...] = ()
