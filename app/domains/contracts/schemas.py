"""Pydantic v2 schemas for Contract, Subscription, SubscriptionCostHistory, SubscriptionUserAssignment."""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from app.shared.schemas import ApiResponseModel, ReadBaseModel

from app.shared.enums import (
    AccessFrequency,
    ClauseType,
    ContractPricingStructure,
    ContractStatus,
    CostAllocationMethod,
    CostChangeReason,
    CostComponentType,
    EscalationType,
    OwnershipRole,
    PaymentFrequency,
    RenewalRelevance,
    SubscriptionStatus,
)


# ─── Contract ───────────────────────────────────────────────────────────────


class ContractCreate(BaseModel):
    vendor_id: UUID
    contract_reference: str | None = Field(None, max_length=255)
    contract_status: ContractStatus = ContractStatus.DRAFT
    contract_start_date: date
    contract_end_date: date
    total_contract_value: Decimal | None = Field(None, ge=Decimal("0"))
    annual_contract_value: Decimal = Field(..., gt=Decimal("0"))
    currency_code: str = Field(..., min_length=3, max_length=3)
    pricing_structure: ContractPricingStructure = ContractPricingStructure.ITEMIZED
    payment_frequency: PaymentFrequency | None = None
    auto_renewal: bool = False
    auto_renewal_term_months: int | None = Field(None, ge=1)
    notice_period_days: int | None = Field(None, ge=0)
    price_escalation_clause: str | None = None
    contract_notes: str | None = None
    internal_owner_id: UUID | None = None
    # Phase 9A: ownership
    backup_owner_id: UUID | None = None
    ownership_role: OwnershipRole = OwnershipRole.RESPONSIBLE

    @model_validator(mode="after")
    def _validate_contract_create(self):
        if self.contract_end_date <= self.contract_start_date:
            raise ValueError("contract_end_date must be after contract_start_date")
        if self.notice_period_days is not None:
            contract_duration = (self.contract_end_date - self.contract_start_date).days
            if self.notice_period_days >= contract_duration:
                raise ValueError(
                    "notice_period_days must be less than the contract duration "
                    f"({contract_duration} days)"
                )

        # M7: auto-renewal requires both notice period and renewal term
        if self.auto_renewal:
            if self.auto_renewal_term_months is None:
                raise ValueError(
                    "auto_renewal_term_months is required when auto_renewal is true"
                )
            if self.notice_period_days is None:
                raise ValueError(
                    "notice_period_days is required when auto_renewal is true"
                )

        return self


class ContractUpdate(BaseModel):
    # Reassignable only while zero active subscriptions exist under the contract —
    # enforced in service.update_contract, not by this schema (see CONTRACT-VENDOR-LOCKED).
    vendor_id: UUID | None = None
    contract_reference: str | None = Field(None, max_length=255)
    contract_status: ContractStatus | None = None
    contract_start_date: date | None = None
    contract_end_date: date | None = None
    total_contract_value: Decimal | None = Field(None, ge=Decimal("0"))
    annual_contract_value: Decimal | None = Field(None, gt=Decimal("0"))
    currency_code: str | None = Field(None, min_length=3, max_length=3)
    pricing_structure: ContractPricingStructure | None = None
    payment_frequency: PaymentFrequency | None = None
    auto_renewal: bool | None = None
    auto_renewal_term_months: int | None = Field(None, ge=1)
    notice_period_days: int | None = Field(None, ge=0)
    price_escalation_clause: str | None = None
    contract_notes: str | None = None
    internal_owner_id: UUID | None = None
    # Phase 9A: ownership
    backup_owner_id: UUID | None = None
    ownership_role: OwnershipRole | None = None

    @model_validator(mode="after")
    def _validate_contract_update(self):
        if self.contract_start_date is not None and self.contract_end_date is not None:
            if self.contract_end_date <= self.contract_start_date:
                raise ValueError("contract_end_date must be after contract_start_date")
        return self


class ContractRead(ReadBaseModel):
    contract_id: UUID
    tenant_id: UUID
    vendor_id: UUID
    vendor_name: str | None
    contract_reference: str | None
    contract_status: ContractStatus
    contract_start_date: date
    contract_end_date: date
    total_contract_value: Decimal | None
    annual_contract_value: Decimal
    currency_code: str
    pricing_structure: ContractPricingStructure
    payment_frequency: PaymentFrequency | None
    auto_renewal: bool
    auto_renewal_term_months: int | None
    notice_period_days: int | None
    notice_deadline_date: date | None
    price_escalation_clause: str | None
    contract_notes: str | None
    internal_owner_id: UUID | None
    # Phase 9A: ownership
    backup_owner_id: UUID | None
    backup_owner_name: str | None
    ownership_role: OwnershipRole
    owner_name_legacy: str | None
    created_at: datetime
    updated_at: datetime
    # Portfolio insights — vendor risk context
    vendor_quadrant: str | None = None
    vendor_final_risk_score: Decimal | None = None
    vendor_risk_flag: bool | None = None
    # Value reconciliation triage signal (list-page badge): % gap between
    # annual_contract_value and the contract's subscribed annual cost, both
    # normalised to reporting_currency. None when not computed or FX-unavailable.
    annual_value_variance_pct: Decimal | None = None


# ─── Phase 9A: Contract Ownership Schemas ───────────────────────────────────


class ContractOwnerUpdate(BaseModel):
    """Reassign the primary owner of a contract, optionally also setting the backup owner."""
    new_owner_id: UUID
    new_backup_owner_id: UUID | None = Field(
        None, description="Optional backup owner to set alongside the primary reassignment. Omitted/None leaves the existing backup owner unchanged."
    )
    reason: str | None = Field(None, description="Reason for reassignment (audit trail)")


class ContractOwnershipHistoryEntryRead(ApiResponseModel):
    """One ownership-change event reconstructed from the audit log."""
    changed_at: str
    previous_owner_name: str | None
    new_owner_name: str | None
    reason: str | None
    changed_by_name: str | None


class ContractOwnershipEntry(ApiResponseModel):
    """A single contract row in the ownership directory."""
    contract_id: UUID
    contract_reference: str | None
    vendor_name: str
    annual_contract_value: Decimal
    currency_code: str
    internal_owner_id: UUID | None
    owner_name: str | None
    owner_email: str | None
    owner_role: str | None
    backup_owner_id: UUID | None
    backup_owner_name: str | None
    backup_owner_email: str | None
    raci_assignments: list[dict]


class ContractOwnerSummary(ApiResponseModel):
    """One owner's portfolio of contracts. total_contract_value is in reporting_currency."""
    owner_id: UUID
    owner_name: str
    owner_email: str | None
    owner_role: str | None
    contract_count: int
    total_contract_value: Decimal
    reporting_currency: str
    contracts: list[ContractOwnershipEntry]


class OwnershipDirectoryRead(ApiResponseModel):
    """Full ownership directory for a tenant."""
    reporting_currency: str
    owner_groups: list[ContractOwnerSummary]
    unowned_count: int
    unowned_contracts: list[ContractOwnershipEntry]


class RaciEntry(ApiResponseModel):
    """A single row in the RACI matrix."""
    contract_id: UUID
    contract_reference: str | None
    vendor_name: str | None
    annual_contract_value: Decimal
    owner_id: UUID | None
    owner_name: str | None
    backup_owner_id: UUID | None
    backup_owner_name: str | None
    ownership_role: str


class RaciMatrixRead(ApiResponseModel):
    """RACI matrix of contracts × ownership roles."""
    entries: list[RaciEntry]
    total: int


# ─── Subscription ───────────────────────────────────────────────────────────


class SubscriptionCreate(BaseModel):
    contract_id: UUID
    product_id: UUID
    business_unit_id: UUID
    subscription_status: SubscriptionStatus = SubscriptionStatus.ACTIVE
    licensed_seats: int | None = Field(None, ge=1)
    actual_users: int | None = Field(None, ge=0)
    # Optional — a subscription may exist without a known individual fee when the
    # business only negotiated a total contract value rather than per-product pricing.
    annual_cost: Decimal | None = Field(None, ge=Decimal("0"))
    currency_code: str = Field(..., min_length=3, max_length=3)
    cost_allocation_method: CostAllocationMethod = CostAllocationMethod.DIRECT
    start_date: date
    end_date: date
    internal_owner_id: UUID | None = None
    business_justification: str | None = None
    notes: str | None = None
    regulatory_relevance: str | None = None
    pricing_model: str | None = None
    license_structure: str | None = None

    @model_validator(mode="after")
    def _validate_dates_and_pricing(self):
        if self.end_date <= self.start_date:
            raise ValueError("end_date must be after start_date")
        # PER_SEAT pricing model requires licensed_seats to make per_seat_cost meaningful
        if self.pricing_model == "PER_SEAT" and self.licensed_seats is None:
            raise ValueError("licensed_seats is required when pricing_model is PER_SEAT")
        # ENTERPRISE_WIDE license structure implies unlimited access — licensed_seats is semantically
        # undefined and would produce a misleading per_seat_cost figure
        if self.license_structure == "ENTERPRISE_WIDE" and self.licensed_seats is not None:
            raise ValueError(
                "licensed_seats should not be set when license_structure is ENTERPRISE_WIDE "
                "(unlimited-access licence; per-seat cost is not applicable)"
            )
        return self


class SubscriptionUpdate(BaseModel):
    contract_id: UUID | None = None
    product_id: UUID | None = None
    business_unit_id: UUID | None = None
    subscription_status: SubscriptionStatus | None = None
    licensed_seats: int | None = Field(None, ge=1)
    actual_users: int | None = Field(None, ge=0)
    annual_cost: Decimal | None = Field(None, ge=Decimal("0"))
    currency_code: str | None = Field(None, min_length=3, max_length=3)
    cost_allocation_method: CostAllocationMethod | None = None
    start_date: date | None = None
    end_date: date | None = None
    internal_owner_id: UUID | None = None
    business_justification: str | None = None
    notes: str | None = None
    criticality_override: str | None = None
    regulatory_relevance: str | None = None
    pricing_model: str | None = None
    license_structure: str | None = None

    @model_validator(mode="after")
    def _validate_dates_and_pricing(self):
        if self.start_date is not None and self.end_date is not None:
            if self.end_date <= self.start_date:
                raise ValueError("end_date must be after start_date")
        # PER_SEAT requires licensed_seats — but only when both fields are explicitly
        # present in the PATCH payload. If licensed_seats is absent the DB value stands,
        # so we cannot know here whether the rule is satisfied; the existing DB row is
        # trusted. model_fields_set contains only the fields the caller included.
        if (
            "pricing_model" in self.model_fields_set
            and self.pricing_model == "PER_SEAT"
            and "licensed_seats" in self.model_fields_set
            and self.licensed_seats is None
        ):
            raise ValueError("licensed_seats is required when pricing_model is PER_SEAT")
        # ENTERPRISE_WIDE contradicts a seat count — enforce only when license_structure
        # and a non-null licensed_seats are both explicitly present in the same payload.
        if (
            "license_structure" in self.model_fields_set
            and self.license_structure == "ENTERPRISE_WIDE"
            and "licensed_seats" in self.model_fields_set
            and self.licensed_seats is not None
        ):
            raise ValueError(
                "licensed_seats should not be set when license_structure is ENTERPRISE_WIDE "
                "(unlimited-access licence; per-seat cost is not applicable)"
            )
        return self


class SubscriptionRead(ReadBaseModel):
    subscription_id: UUID
    tenant_id: UUID
    contract_id: UUID
    product_id: UUID
    vendor_id: UUID
    vendor_name: str | None
    product_name: str | None
    business_unit_id: UUID
    business_unit_name: str | None
    subscription_status: SubscriptionStatus
    licensed_seats: int | None
    actual_users: int | None
    annual_cost: Decimal | None
    contract_amount: Decimal | None
    currency_code: str
    cost_allocation_method: CostAllocationMethod
    per_seat_cost: Decimal | None
    # Billing cycle: denormalized read-only from parent Contract.payment_frequency
    payment_frequency: PaymentFrequency | None = None
    start_date: date
    end_date: date
    internal_owner_id: UUID | None
    business_justification: str | None
    notes: str | None
    criticality_override: str | None = None
    regulatory_relevance: str | None = None
    pricing_model: str | None = None
    license_structure: str | None = None
    highest_criticality: str | None = None
    highest_embeddedness_label: str | None = None
    created_at: datetime
    updated_at: datetime


# ─── SubscriptionCostHistory ────────────────────────────────────────────────


class CostHistoryCreate(BaseModel):
    period_start: date
    period_end: date
    annual_cost: Decimal = Field(..., ge=Decimal("0"))
    currency_code: str = Field(..., min_length=3, max_length=3)
    change_reason: CostChangeReason | None = None
    change_percentage: Decimal | None = None
    notes: str | None = None

    @model_validator(mode="after")
    def _validate_dates(self):
        if self.period_end <= self.period_start:
            raise ValueError("period_end must be after period_start")
        return self


class CostHistoryRead(ReadBaseModel):
    cost_history_id: UUID
    tenant_id: UUID
    subscription_id: UUID
    period_start: date
    period_end: date
    annual_cost: Decimal
    currency_code: str
    change_reason: CostChangeReason | None
    change_percentage: Decimal | None
    notes: str | None
    pricing_model: str | None = None
    license_structure: str | None = None
    created_at: datetime


# ─── Detail Schemas (with nested related data) ────────────────────────────


class SubscriptionDetailRead(SubscriptionRead):
    """Subscription with contract details and cost history."""

    contract_reference: str | None
    contract_end_date: date
    auto_renewal: bool
    cost_history: list[CostHistoryRead] = []


class ContractDetailRead(ContractRead):
    """Contract with embedded subscriptions and vendor procurement intel."""

    subscription_count: int
    total_subscription_cost: Decimal | None = None
    # Currency that total_subscription_cost is denominated in (tenant reporting_currency).
    # Included so the frontend can format the projected cost correctly without a separate tenant fetch.
    reporting_currency: str | None = None
    # annual_contract_value converted to reporting_currency, for apples-to-apples comparison
    # against total_subscription_cost. None when the contract's currency has no FX rate on file.
    annual_contract_value_reporting_currency: Decimal | None = None
    # total_subscription_cost - annual_contract_value_reporting_currency, in reporting_currency.
    # annual_value_variance_pct itself is inherited from ContractRead (shared with the list page).
    annual_value_variance_amount: Decimal | None = None
    # Vendor procurement enrichment (populated via vendor_service)
    procurement_negotiation_leverage_notes: str | None = None
    typical_discount_range_low: Decimal | None = None
    typical_discount_range_high: Decimal | None = None
    # Advisory warnings (discount/escalation band checks)
    vendor_warnings: list[str] = []


# ─── SubscriptionUserAssignment ────────────────────────────────────────────


class SubscriptionUserAssignmentCreate(BaseModel):
    user_identifier: str = Field(..., min_length=1, max_length=255)
    user_name: str = Field(..., min_length=1, max_length=255)
    user_email: str | None = Field(None, max_length=255)
    user_department: str | None = Field(None, max_length=255)
    user_office_location: str | None = Field(None, max_length=255)
    business_unit_id: UUID | None = None
    assigned_date: date
    removed_date: date | None = None
    last_access_date: date | None = None
    access_frequency: AccessFrequency = AccessFrequency.NEVER
    is_primary_user: bool = False
    notes: str | None = None

    @model_validator(mode="after")
    def _validate_dates(self):
        if self.removed_date is not None and self.assigned_date is not None:
            if self.removed_date < self.assigned_date:
                raise ValueError("removed_date cannot be before assigned_date")
        if self.last_access_date is not None and self.assigned_date is not None:
            if self.last_access_date < self.assigned_date:
                raise ValueError("last_access_date cannot be before assigned_date")
        return self


class SubscriptionUserAssignmentUpdate(BaseModel):
    user_name: str | None = Field(None, min_length=1, max_length=255)
    user_email: str | None = Field(None, max_length=255)
    user_department: str | None = Field(None, max_length=255)
    user_office_location: str | None = Field(None, max_length=255)
    business_unit_id: UUID | None = None
    assigned_date: date | None = None
    removed_date: date | None = None
    last_access_date: date | None = None
    access_frequency: AccessFrequency | None = None
    is_primary_user: bool | None = None
    notes: str | None = None

    @model_validator(mode="after")
    def _validate_dates(self):
        if self.removed_date is not None and self.assigned_date is not None:
            if self.removed_date < self.assigned_date:
                raise ValueError("removed_date cannot be before assigned_date")
        if self.last_access_date is not None and self.assigned_date is not None:
            if self.last_access_date < self.assigned_date:
                raise ValueError("last_access_date cannot be before assigned_date")
        return self


class SubscriptionUserAssignmentRead(ReadBaseModel):
    assignment_id: UUID
    tenant_id: UUID
    subscription_id: UUID
    subscription_product_name: str | None
    user_identifier: str
    user_name: str
    user_email: str | None
    user_department: str | None
    user_office_location: str | None
    business_unit_id: UUID | None
    business_unit_name: str | None
    assigned_date: date
    removed_date: date | None
    last_access_date: date | None
    access_frequency: AccessFrequency
    is_primary_user: bool
    notes: str | None
    created_at: datetime
    updated_at: datetime


# ─── ContractEscalationTerm ───────────────────────────────────────────────


class EscalationTermCreate(BaseModel):
    escalation_type: EscalationType
    fixed_rate_pct: Decimal | None = Field(None, ge=Decimal("0"), le=Decimal("100"))
    cpi_spread_pct: Decimal | None = Field(None, ge=Decimal("-10"), le=Decimal("100"))
    cap_pct: Decimal | None = Field(None, ge=Decimal("0"), le=Decimal("100"))
    floor_pct: Decimal | None = Field(None, ge=Decimal("-10"), le=Decimal("100"))
    applies_from_year: int = Field(default=1, ge=1)
    applies_until_year: int | None = Field(None, ge=1)
    notes: str | None = None

    @model_validator(mode="after")
    def _validate_escalation_term(self):
        if self.applies_until_year is not None:
            if self.applies_until_year < self.applies_from_year:
                raise ValueError("applies_until_year must be >= applies_from_year")

        # H3: escalation type requires its corresponding rate field
        if self.escalation_type == EscalationType.FIXED_PERCENTAGE and self.fixed_rate_pct is None:
            raise ValueError("fixed_rate_pct is required when escalation_type is FIXED_PERCENTAGE")
        if self.escalation_type == EscalationType.CPI_PLUS and self.cpi_spread_pct is None:
            raise ValueError("cpi_spread_pct is required when escalation_type is CPI_PLUS")

        # M11: cap must be >= floor
        if self.cap_pct is not None and self.floor_pct is not None:
            if self.cap_pct < self.floor_pct:
                raise ValueError("cap_pct must be >= floor_pct")

        return self


class EscalationTermUpdate(BaseModel):
    escalation_type: EscalationType | None = None
    fixed_rate_pct: Decimal | None = Field(None, ge=Decimal("0"), le=Decimal("100"))
    cpi_spread_pct: Decimal | None = Field(None, ge=Decimal("-10"), le=Decimal("100"))
    cap_pct: Decimal | None = Field(None, ge=Decimal("0"), le=Decimal("100"))
    floor_pct: Decimal | None = Field(None, ge=Decimal("-10"), le=Decimal("100"))
    applies_from_year: int | None = Field(None, ge=1)
    applies_until_year: int | None = Field(None, ge=1)
    notes: str | None = None


class EscalationTermRead(ReadBaseModel):
    escalation_term_id: UUID
    tenant_id: UUID
    contract_id: UUID
    vendor_id: UUID
    vendor_name: str | None
    contract_reference: str | None
    escalation_type: EscalationType
    fixed_rate_pct: Decimal | None
    cpi_spread_pct: Decimal | None
    cap_pct: Decimal | None
    floor_pct: Decimal | None
    applies_from_year: int
    applies_until_year: int | None
    notes: str | None
    created_at: datetime
    updated_at: datetime


# ─── ContractClause ──────────────────────────────────────────────────────


class ClauseCreate(BaseModel):
    clause_type: ClauseType
    clause_summary: str = Field(..., min_length=1)
    is_favorable: bool | None = None
    renewal_relevance: RenewalRelevance = RenewalRelevance.INFORMATIONAL
    source_reference: str | None = Field(None, max_length=255)


class ClauseUpdate(BaseModel):
    clause_type: ClauseType | None = None
    clause_summary: str | None = Field(None, min_length=1)
    is_favorable: bool | None = None
    renewal_relevance: RenewalRelevance | None = None
    source_reference: str | None = Field(None, max_length=255)


class ClauseRead(ReadBaseModel):
    clause_id: UUID
    tenant_id: UUID
    contract_id: UUID
    vendor_id: UUID
    vendor_name: str | None
    contract_reference: str | None
    clause_type: ClauseType
    clause_summary: str
    is_favorable: bool | None
    renewal_relevance: RenewalRelevance
    source_reference: str | None
    created_at: datetime
    updated_at: datetime


# ─── SubscriptionCostComponent ────────────────────────────────────────────


class CostComponentCreate(BaseModel):
    component_type: CostComponentType
    description: str = Field(..., min_length=1, max_length=500)
    amount: Decimal = Field(..., ge=Decimal("0"))
    currency_code: str = Field(..., min_length=3, max_length=3)
    is_recurring: bool
    list_price: Decimal | None = Field(None, ge=Decimal("0"))
    discount_pct: Decimal | None = Field(None, ge=Decimal("0"), le=Decimal("100"))
    effective_from: date
    effective_until: date | None = None
    notes: str | None = None

    @model_validator(mode="after")
    def _validate_dates(self):
        if self.effective_until is not None and self.effective_until <= self.effective_from:
            raise ValueError("effective_until must be after effective_from")
        return self


class CostComponentUpdate(BaseModel):
    component_type: CostComponentType | None = None
    description: str | None = Field(None, min_length=1, max_length=500)
    amount: Decimal | None = Field(None, ge=Decimal("0"))
    currency_code: str | None = Field(None, min_length=3, max_length=3)
    is_recurring: bool | None = None
    list_price: Decimal | None = Field(None, ge=Decimal("0"))
    discount_pct: Decimal | None = Field(None, ge=Decimal("0"), le=Decimal("100"))
    effective_from: date | None = None
    effective_until: date | None = None
    notes: str | None = None


class CostComponentRead(ReadBaseModel):
    component_id: UUID
    tenant_id: UUID
    subscription_id: UUID
    vendor_id: UUID
    product_name: str | None
    vendor_name: str | None
    component_type: CostComponentType
    description: str
    amount: Decimal
    currency_code: str
    is_recurring: bool
    list_price: Decimal | None
    discount_pct: Decimal | None
    effective_from: date
    effective_until: date | None
    notes: str | None
    created_at: datetime
    updated_at: datetime


# ─── Clause Analysis (Phase 3) ───────────────────────────────────────────


class ClauseAnalysisRead(ApiResponseModel):
    clause_type: str
    total_contracts: int
    contracts_with_clause: int
    contracts_missing_clause: int
    missing_contract_ids: list[UUID]
    missing_contracts: list[dict]
    with_clause_contracts: list[dict] = []


# ─── SubscriptionDependency (Phase 4) ───────────────────────────────────────


class SubscriptionDependencyCreate(BaseModel):
    """Create a new subscription dependency."""

    dependency_type: str = Field(..., min_length=1, max_length=100)
    criticality: str = Field(..., min_length=1, max_length=100)
    dependent_process: str = Field(..., min_length=1, max_length=500)
    dependent_business_unit_id: UUID | None = None
    switchover_time_days: int | None = Field(None, ge=0)
    switchover_cost_estimate: Decimal | None = Field(None, ge=Decimal("0"))
    alternative_subscription_id: UUID | None = None
    last_assessed_date: date
    assessed_by: UUID
    regulatory_reference: str | None = Field(None, max_length=500)
    notes: str | None = None


class SubscriptionDependencyUpdate(BaseModel):
    """Update an existing subscription dependency."""

    dependency_type: str | None = Field(None, max_length=100)
    criticality: str | None = Field(None, max_length=100)
    dependent_process: str | None = Field(None, min_length=1, max_length=500)
    dependent_business_unit_id: UUID | None = None
    switchover_time_days: int | None = Field(None, ge=0)
    switchover_cost_estimate: Decimal | None = Field(None, ge=Decimal("0"))
    alternative_subscription_id: UUID | None = None
    last_assessed_date: date | None = None
    assessed_by: UUID | None = None
    regulatory_reference: str | None = Field(None, max_length=500)
    notes: str | None = None


class SubscriptionDependencyRead(ReadBaseModel):
    """Subscription dependency with denormalized fields."""

    dependency_id: UUID
    tenant_id: UUID
    subscription_id: UUID
    subscription_name: str | None
    dependency_type: str
    criticality: str
    dependent_process: str
    dependent_business_unit_id: UUID | None
    business_unit_name: str | None
    switchover_time_days: int | None
    switchover_cost_estimate: Decimal | None
    alternative_subscription_id: UUID | None
    alternative_subscription_name: str | None
    last_assessed_date: date
    assessed_by: UUID
    assessor_name: str | None
    regulatory_reference: str | None
    notes: str | None
    created_at: datetime
    updated_at: datetime


# ─── BU Allocation Matrix ─────────────────────────────────────────────────────


class BUAllocationMatrixRead(ApiResponseModel):
    """One (subscription × business_unit) cell in the BU allocation matrix.

    Uses ApiResponseModel (not ReadBaseModel) because this is constructed
    from a raw aggregation query, not loaded directly from an ORM model.
    Taxonomy fields (product_category) are plain str — never call .value on them.

    business_unit_id / business_unit_name are None for the synthetic "unallocated"
    row emitted for subscriptions that have no BU-assigned users — this row
    exists solely to keep the subscription visible in the matrix with its annual
    cost shown, even when no seat allocation has been recorded.

    annual_cost / currency_code — raw subscription values, kept for tooltip display.
    annual_cost is None when the subscription's fee hasn't been itemized yet.
    normalised_cost / reporting_currency — FX-converted to tenant reporting currency.
    normalised_cost is None either when annual_cost is unknown, or when no FX rate
    exists for the subscription's currency (R-CST-01: unconvertible amounts are
    excluded from aggregates, never silently treated as already in reporting currency).
    """

    subscription_id: str
    subscription_name: str
    vendor_name: str
    annual_cost: float | None
    currency_code: str
    normalised_cost: float | None
    reporting_currency: str
    business_unit_id: str | None
    business_unit_name: str | None
    user_count: int
    product_category: str
    pricing_model: str | None = None
    license_structure: str | None = None


class OfficeLocationMatrixRead(ApiResponseModel):
    """One (subscription × office_location) cell in the office location allocation matrix.

    office_location is None for the synthetic "unallocated" row — subscriptions whose
    users have no office_location set.  Same FX normalisation rules as BUAllocationMatrixRead.
    """

    subscription_id: str
    subscription_name: str
    vendor_name: str
    annual_cost: float | None
    currency_code: str
    normalised_cost: float | None
    reporting_currency: str
    office_location: str | None
    user_count: int
    product_category: str
    pricing_model: str | None = None
    license_structure: str | None = None
