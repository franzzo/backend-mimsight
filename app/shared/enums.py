"""All platform ENUMs — single source of truth, matching ER spec exactly."""

import enum


# ─── Tenant ──────────────────────────────────────────────────────────────────

class SubscriptionTier(str, enum.Enum):
    PILOT = "PILOT"
    STANDARD = "STANDARD"
    PROFESSIONAL = "PROFESSIONAL"
    ENTERPRISE = "ENTERPRISE"


class OnboardingStatus(str, enum.Enum):
    PROVISIONING = "PROVISIONING"
    ONBOARDING = "ONBOARDING"
    ACTIVE = "ACTIVE"
    SUSPENDED = "SUSPENDED"
    CHURNED = "CHURNED"


# ─── Business Unit ───────────────────────────────────────────────────────────

class BusinessUnitType(str, enum.Enum):
    DIVISION = "DIVISION"
    DEPARTMENT = "DEPARTMENT"
    TEAM = "TEAM"
    DESK = "DESK"


# ─── Vendor ──────────────────────────────────────────────────────────────────

class SwitchingDifficulty(str, enum.Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    VERY_HIGH = "VERY_HIGH"


# ─── Vendor Product ──────────────────────────────────────────────────────────

class UpdateFrequency(str, enum.Enum):
    REAL_TIME = "REAL_TIME"
    INTRADAY = "INTRADAY"
    DAILY = "DAILY"
    WEEKLY = "WEEKLY"
    BIWEEKLY = "BIWEEKLY"
    MONTHLY = "MONTHLY"
    QUARTERLY = "QUARTERLY"
    YEARLY = "YEARLY"
    ONE_YEAR_FORWARD = "ONE_YEAR_FORWARD"
    TWO_YEAR_FORWARD = "TWO_YEAR_FORWARD"
    AD_HOC = "AD_HOC"


# ─── Product Coverage ────────────────────────────────────────────────────────

class CommodityCoverageDepth(str, enum.Enum):
    BENCHMARK_ONLY = "BENCHMARK_ONLY"
    STANDARD = "STANDARD"
    DEEP = "DEEP"
    COMPREHENSIVE = "COMPREHENSIVE"


class GeographyCoverageDepth(str, enum.Enum):
    HEADLINE_ONLY = "HEADLINE_ONLY"
    STANDARD = "STANDARD"
    DEEP = "DEEP"
    COMPREHENSIVE = "COMPREHENSIVE"


class DatatypeCoverageDepth(str, enum.Enum):
    """Coverage depth for data types (Phase 4)."""
    BASIC = "BASIC"
    STANDARD = "STANDARD"
    ADVANCED = "ADVANCED"
    COMPREHENSIVE = "COMPREHENSIVE"


# ─── Contract ────────────────────────────────────────────────────────────────

class ContractStatus(str, enum.Enum):
    DRAFT = "DRAFT"
    ACTIVE = "ACTIVE"
    EXPIRING = "EXPIRING"
    EXPIRED = "EXPIRED"
    TERMINATED = "TERMINATED"
    RENEWED = "RENEWED"


class PaymentFrequency(str, enum.Enum):
    ANNUAL = "ANNUAL"
    SEMI_ANNUAL = "SEMI_ANNUAL"
    QUARTERLY = "QUARTERLY"
    MONTHLY = "MONTHLY"


# ─── Subscription ────────────────────────────────────────────────────────────

class SubscriptionStatus(str, enum.Enum):
    ACTIVE = "ACTIVE"
    SUSPENDED = "SUSPENDED"
    PENDING_RENEWAL = "PENDING_RENEWAL"
    CANCELLED = "CANCELLED"
    EXPIRED = "EXPIRED"


class CostAllocationMethod(str, enum.Enum):
    DIRECT = "DIRECT"
    SHARED = "SHARED"
    ENTERPRISE = "ENTERPRISE"


# ─── Subscription Cost History ───────────────────────────────────────────────

class CostChangeReason(str, enum.Enum):
    NEW = "NEW"
    RENEWAL = "RENEWAL"
    RENEGOTIATION = "RENEGOTIATION"
    ESCALATION = "ESCALATION"
    SEAT_CHANGE = "SEAT_CHANGE"
    SCOPE_CHANGE = "SCOPE_CHANGE"


# ─── Usage ───────────────────────────────────────────────────────────────────

class UsageType(str, enum.Enum):
    LOGIN_COUNT = "LOGIN_COUNT"
    ACTIVE_USERS = "ACTIVE_USERS"
    API_CALLS = "API_CALLS"
    DATA_DOWNLOADS = "DATA_DOWNLOADS"
    SESSION_HOURS = "SESSION_HOURS"
    PAGE_VIEWS = "PAGE_VIEWS"
    REPORT_DOWNLOADS = "REPORT_DOWNLOADS"
    QUERY_COUNT = "QUERY_COUNT"
    SEATS_USED = "SEATS_USED"
    REPORTS_GENERATED = "REPORTS_GENERATED"
    PEAK_CONCURRENT_USERS = "PEAK_CONCURRENT_USERS"


class DataSource(str, enum.Enum):
    CLIENT_PROVIDED = "CLIENT_PROVIDED"
    VENDOR_REPORT = "VENDOR_REPORT"
    SELF_REPORTED = "SELF_REPORTED"
    ESTIMATED = "ESTIMATED"
    SYSTEM_TRACKED = "SYSTEM_TRACKED"
    USER_PROVIDED = "USER_PROVIDED"
    INFERRED = "INFERRED"


class ConfidenceLevel(str, enum.Enum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    ESTIMATED = "ESTIMATED"
    NONE = "NONE"  # R-USG-03: signals "do not show utilisation metrics"


class UtilisationMethod(str, enum.Enum):
    SEAT_BASED = "SEAT_BASED"
    LOGIN_FREQUENCY = "LOGIN_FREQUENCY"
    API_VOLUME = "API_VOLUME"
    QUALITATIVE = "QUALITATIVE"


class AccessFrequency(str, enum.Enum):
    DAILY = "DAILY"
    WEEKLY = "WEEKLY"
    MONTHLY = "MONTHLY"
    RARELY = "RARELY"
    NEVER = "NEVER"


class PeriodType(str, enum.Enum):
    DAILY = "DAILY"
    WEEKLY = "WEEKLY"
    MONTHLY = "MONTHLY"


# ─── Overlap Analysis ────────────────────────────────────────────────────────

class OverlapSeverity(str, enum.Enum):
    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


# ─── Optimisation Scenario ───────────────────────────────────────────────────

class ScenarioStatus(str, enum.Enum):
    DRAFT = "DRAFT"
    UNDER_REVIEW = "UNDER_REVIEW"
    APPROVED = "APPROVED"
    IMPLEMENTED = "IMPLEMENTED"
    ARCHIVED = "ARCHIVED"


class ScenarioType(str, enum.Enum):
    SEAT_REDUCTION = "SEAT_REDUCTION"
    VENDOR_CONSOLIDATION = "VENDOR_CONSOLIDATION"
    PRODUCT_SUBSTITUTION = "PRODUCT_SUBSTITUTION"
    CONTRACT_RENEGOTIATION = "CONTRACT_RENEGOTIATION"
    LICENSE_DOWNGRADE = "LICENSE_DOWNGRADE"
    MIXED = "MIXED"


class PlaybookScenarioType(str, enum.Enum):
    SEAT_REDUCTION = "SEAT_REDUCTION"
    VENDOR_CONSOLIDATION = "VENDOR_CONSOLIDATION"
    PRODUCT_SUBSTITUTION = "PRODUCT_SUBSTITUTION"
    CONTRACT_RENEGOTIATION = "CONTRACT_RENEGOTIATION"
    LICENSE_DOWNGRADE = "LICENSE_DOWNGRADE"
    MIXED = "MIXED"
    GENERIC = "GENERIC"   # catch-all for multi-purpose / system templates
    STANDARD_RENEWAL = "STANDARD_RENEWAL"
    COMPETITIVE_BID = "COMPETITIVE_BID"


class ScenarioActionType(str, enum.Enum):
    REDUCE_SEATS = "REDUCE_SEATS"
    CANCEL_SUBSCRIPTION = "CANCEL_SUBSCRIPTION"
    SUBSTITUTE_PRODUCT = "SUBSTITUTE_PRODUCT"
    CONSOLIDATE_VENDOR = "CONSOLIDATE_VENDOR"
    RENEGOTIATE_PRICE = "RENEGOTIATE_PRICE"
    DOWNGRADE_TIER = "DOWNGRADE_TIER"
    ADD_SEATS = "ADD_SEATS"  # Phase 9A: seat transfer from Vendor A to Vendor B (negative savings)


class SavingsConfidence(str, enum.Enum):
    INDICATIVE = "INDICATIVE"
    ESTIMATED = "ESTIMATED"
    VALIDATED = "VALIDATED"


class ImplementationRisk(str, enum.Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


# ─── Renewal Milestone ───────────────────────────────────────────────────────

class MilestoneType(str, enum.Enum):
    NOTICE_DEADLINE = "NOTICE_DEADLINE"
    RENEWAL_WINDOW = "RENEWAL_WINDOW"  # Generic: window_days column specifies the interval
    CONTRACT_EXPIRY = "CONTRACT_EXPIRY"


class AlertStatus(str, enum.Enum):
    PENDING = "PENDING"
    SENT = "SENT"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    ACTIONED = "ACTIONED"
    SNOOZED = "SNOOZED"


# ─── Notifications ───────────────────────────────────────────────────────────

class AlertPriority(str, enum.Enum):
    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class AlertChannel(str, enum.Enum):
    IN_APP = "IN_APP"
    EMAIL = "EMAIL"
    BOTH = "BOTH"


class DigestSchedule(str, enum.Enum):
    """Email delivery timing per R-NOT-01.

    IMMEDIATE: sent as soon as notification is created (CRITICAL)
    DAILY:     batched into daily digest email (HIGH)
    WEEKLY:    batched into weekly digest email (MEDIUM)
    NONE:      no email — in-app only (LOW)
    """
    IMMEDIATE = "IMMEDIATE"
    DAILY = "DAILY"
    WEEKLY = "WEEKLY"
    NONE = "NONE"


class AlertAssigneeStrategy(str, enum.Enum):
    CONTRACT_OWNER = "CONTRACT_OWNER"
    TENANT_ADMIN = "TENANT_ADMIN"
    SPECIFIC_USER = "SPECIFIC_USER"


# ─── Data Ingestion ──────────────────────────────────────────────────────────

class TemplateType(str, enum.Enum):
    BUSINESS_UNITS = "BUSINESS_UNITS"
    SUBSCRIPTIONS = "SUBSCRIPTIONS"
    USAGE_DATA = "USAGE_DATA"
    VENDOR_NOTES = "VENDOR_NOTES"
    COST_UPDATE = "COST_UPDATE"
    USER_ASSIGNMENTS = "USER_ASSIGNMENTS"
    VENDOR_CONTACTS = "VENDOR_CONTACTS"
    VENDOR_RELATIONSHIP_SCORES = "VENDOR_RELATIONSHIP_SCORES"
    CONTRACT_ENRICHMENT = "CONTRACT_ENRICHMENT"
    SUBSCRIPTION_DEPENDENCIES = "SUBSCRIPTION_DEPENDENCIES"
    VENDOR_CATALOG = "VENDOR_CATALOG"
    PRODUCT_CATALOG = "PRODUCT_CATALOG"
    VENDOR_SWITCHING_CONDITIONS = "VENDOR_SWITCHING_CONDITIONS"
    PRODUCT_COVERAGE = "PRODUCT_COVERAGE"
    PRODUCT_CAPABILITIES = "PRODUCT_CAPABILITIES"


class IngestionBatchStatus(str, enum.Enum):
    UPLOADED = "UPLOADED"
    VALIDATING = "VALIDATING"
    VALIDATED = "VALIDATED"
    PARTIALLY_LOADED = "PARTIALLY_LOADED"
    FULLY_LOADED = "FULLY_LOADED"
    FAILED = "FAILED"


class IngestionMode(str, enum.Enum):
    APPEND = "APPEND"
    FULL_REPLACE = "FULL_REPLACE"
    INCREMENTAL_UPDATE = "INCREMENTAL_UPDATE"


# ─── Renewal Risk ───────────────────────────────────────────────────────────

class RenewalRiskLevel(str, enum.Enum):
    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class EscalationFlag(str, enum.Enum):
    NONE = "NONE"
    ABOVE_MARKET = "ABOVE_MARKET"      # >5% avg annual escalation
    SIGNIFICANT = "SIGNIFICANT"         # >10% avg annual escalation


# ─── Contract Escalation Terms (Phase 3) ────────────────────────────────────

class EscalationType(str, enum.Enum):
    FIXED_PERCENTAGE = "FIXED_PERCENTAGE"
    CPI_PLUS = "CPI_PLUS"
    CPI_ONLY = "CPI_ONLY"
    NEGOTIATED = "NEGOTIATED"
    NONE = "NONE"
    CUSTOM = "CUSTOM"


# ─── Contract Clauses (Phase 3) ─────────────────────────────────────────────

class ClauseType(str, enum.Enum):
    TERMINATION_FOR_CONVENIENCE = "TERMINATION_FOR_CONVENIENCE"
    MFN = "MFN"
    AUDIT_RIGHTS = "AUDIT_RIGHTS"
    DATA_RIGHTS = "DATA_RIGHTS"
    EXCLUSIVITY = "EXCLUSIVITY"
    VOLUME_COMMITMENT = "VOLUME_COMMITMENT"
    BENCHMARK_CLAUSE = "BENCHMARK_CLAUSE"
    SLA = "SLA"
    AUTO_RENEWAL = "AUTO_RENEWAL"
    PRICE_PROTECTION = "PRICE_PROTECTION"
    LIABILITY_CAP = "LIABILITY_CAP"
    OTHER = "OTHER"


class RenewalRelevance(str, enum.Enum):
    CRITICAL = "CRITICAL"
    IMPORTANT = "IMPORTANT"
    INFORMATIONAL = "INFORMATIONAL"


# ─── Subscription Cost Components (Phase 3) ─────────────────────────────────

class CostComponentType(str, enum.Enum):
    BASE_LICENSE = "BASE_LICENSE"
    PER_SEAT = "PER_SEAT"
    DATA_FEED = "DATA_FEED"
    SUPPORT = "SUPPORT"
    TRAINING = "TRAINING"
    IMPLEMENTATION = "IMPLEMENTATION"
    CUSTOM = "CUSTOM"


# ─── FX Rate Provider Source (Phase 3) ──────────────────────────────────────

class FxRateProviderSource(str, enum.Enum):
    """Provider/source of an individual FX rate record.

    Distinct from FxRateMode which is a tenant-level config setting
    (SYSTEM vs CUSTOM).
    """
    ECB = "ECB"
    FED = "FED"
    BLOOMBERG = "BLOOMBERG"
    MANUAL = "MANUAL"
    BUDGET = "BUDGET"


# ─── Overlap Exclusion ──────────────────────────────────────────────────────

class OverlapExclusionReason(str, enum.Enum):
    REGULATORY_COMPLIANCE = "REGULATORY_COMPLIANCE"
    BUSINESS_CONTINUITY = "BUSINESS_CONTINUITY"
    DIFFERENT_USER_GROUPS = "DIFFERENT_USER_GROUPS"
    CONTRACTUAL_OBLIGATION = "CONTRACTUAL_OBLIGATION"
    OTHER = "OTHER"


# ─── Tenant Vendor Note ──────────────────────────────────────────────────────

class VendorNoteType(str, enum.Enum):
    RELATIONSHIP_QUALITY = "RELATIONSHIP_QUALITY"
    NEGOTIATION_HISTORY = "NEGOTIATION_HISTORY"
    INTERNAL_RATING = "INTERNAL_RATING"
    GENERAL = "GENERAL"


# ─── Tenant Configuration ────────────────────────────────────────────────────

class FxRateMode(str, enum.Enum):
    """Tenant-level setting: use system-provided or custom FX rates.

    Distinct from FxRateProviderSource which identifies the provider of
    individual FX rate records (ECB, FED, BLOOMBERG, etc.).
    """
    SYSTEM = "SYSTEM"
    CUSTOM = "CUSTOM"


# Backwards-compatible alias for existing imports
FxRateSource = FxRateMode


class CostVisibilityLevel(str, enum.Enum):
    SUMMARY_ONLY = "SUMMARY_ONLY"
    FULL = "FULL"


# ─── Notifications (Phase 7) ───────────────────────────────────────────────

class NotificationType(str, enum.Enum):
    NOTICE_DEADLINE_APPROACHING = "NOTICE_DEADLINE_APPROACHING"
    RENEWAL_WINDOW_APPROACHING = "RENEWAL_WINDOW_APPROACHING"
    CONTRACT_EXPIRING = "CONTRACT_EXPIRING"
    DORMANT_SUBSCRIPTION = "DORMANT_SUBSCRIPTION"
    USAGE_DECLINE = "USAGE_DECLINE"
    OVERLAP_DETECTED = "OVERLAP_DETECTED"
    SCENARIO_COMPLETED = "SCENARIO_COMPLETED"
    CONTRACT_STATUS_CHANGE = "CONTRACT_STATUS_CHANGE"
    ESCALATION = "ESCALATION"
    ATTESTATION_SURVEY = "ATTESTATION_SURVEY"  # Phase 2: survey invite to DATA_USERs
    ATTESTATION_UNDER_UTILISATION = "ATTESTATION_UNDER_UTILISATION"  # Phase 5: campaign sync flagged under-utilised subs
    ATTESTATION_CANCEL_SIGNAL = "ATTESTATION_CANCEL_SIGNAL"  # Phase 5: ≥70% of respondents recommend cancellation
    ATTESTATION_LOW_RESPONSE_RATE = "ATTESTATION_LOW_RESPONSE_RATE"  # Phase 5: campaign approaching deadline with <50% responses


class NotificationStatus(str, enum.Enum):
    UNREAD = "UNREAD"
    READ = "READ"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    SNOOZED = "SNOOZED"
    DISMISSED = "DISMISSED"


# ─── Reporting (Phase 7) ───────────────────────────────────────────────────

class ReportType(str, enum.Enum):
    EXECUTIVE_SUMMARY = "EXECUTIVE_SUMMARY"
    SUBSCRIPTION_LIST = "SUBSCRIPTION_LIST"
    RENEWAL_CALENDAR = "RENEWAL_CALENDAR"
    OVERLAP_ANALYSIS = "OVERLAP_ANALYSIS"
    COST_BREAKDOWN = "COST_BREAKDOWN"


class ReportFormat(str, enum.Enum):
    CSV = "CSV"
    PDF = "PDF"


class ReportStatus(str, enum.Enum):
    """Report export lifecycle states.

    The Phase 7 spec implies PENDING, COMPLETED, FAILED. PROCESSING is an
    implementation-level intermediate state set when the worker picks up the
    job but before generation completes. This prevents the same export from
    being processed concurrently and lets the UI show a "Generating…" status.
    """
    PENDING = "PENDING"
    PROCESSING = "PROCESSING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


# ─── Product Capabilities (Phase 4) ─────────────────────────────────────────

class CapabilityType(str, enum.Enum):
    """Product capability types."""
    FORWARD_CURVE = "FORWARD_CURVE"
    HISTORICAL_ARCHIVE = "HISTORICAL_ARCHIVE"
    EXCEL_INTEGRATION = "EXCEL_INTEGRATION"
    API_ACCESS = "API_ACCESS"
    CUSTOM_ALERTS = "CUSTOM_ALERTS"
    PORTFOLIO_TOOLS = "PORTFOLIO_TOOLS"
    MOBILE_ACCESS = "MOBILE_ACCESS"
    COLLABORATION = "COLLABORATION"
    EXPORT_FORMATS = "EXPORT_FORMATS"
    WHITE_LABELING = "WHITE_LABELING"
    REAL_TIME_DATA = "REAL_TIME_DATA"
    CHARTING = "CHARTING"
    SCREENING = "SCREENING"
    ANALYTICS = "ANALYTICS"


# ─── Overlap Coverage Detail (Phase 4) ──────────────────────────────────────

class OverlapDimension(str, enum.Enum):
    """Overlap analysis dimension."""
    COMMODITY = "COMMODITY"
    GEOGRAPHY = "GEOGRAPHY"
    DATATYPE = "DATATYPE"


class DepthComparison(str, enum.Enum):
    """Coverage depth comparison result."""
    A_DEEPER = "A_DEEPER"
    B_DEEPER = "B_DEEPER"
    EQUAL = "EQUAL"
    NOT_COMPARABLE = "NOT_COMPARABLE"


# ─── Subscription Dependency (Phase 4) ──────────────────────────────────────

class DependencyType(str, enum.Enum):
    """Subscription dependency type."""
    PRICING_BENCHMARK = "PRICING_BENCHMARK"
    REGULATORY_REQUIREMENT = "REGULATORY_REQUIREMENT"
    TRADING_WORKFLOW = "TRADING_WORKFLOW"
    RISK_MODEL_INPUT = "RISK_MODEL_INPUT"
    REPORTING_REQUIREMENT = "REPORTING_REQUIREMENT"
    CLIENT_DELIVERABLE = "CLIENT_DELIVERABLE"
    VALUATION_SOURCE = "VALUATION_SOURCE"
    AUDIT_REQUIREMENT = "AUDIT_REQUIREMENT"


class Criticality(str, enum.Enum):
    """Dependency criticality level."""
    MISSION_CRITICAL = "MISSION_CRITICAL"
    IMPORTANT = "IMPORTANT"
    NICE_TO_HAVE = "NICE_TO_HAVE"


# ─── Budget & Forecast (Phase 6) ─────────────────────────────────────────────

class BudgetStatus(str, enum.Enum):
    DRAFT = "DRAFT"
    APPROVED = "APPROVED"
    LOCKED = "LOCKED"


class ForecastBasis(str, enum.Enum):
    CONTRACTUAL = "CONTRACTUAL"
    ESTIMATED = "ESTIMATED"
    BUDGET_PLACEHOLDER = "BUDGET_PLACEHOLDER"


# ─── Vendor Negotiation Intelligence (Phase 7) ───────────────────────────────

class ContactRole(str, enum.Enum):
    ACCOUNT_MANAGER = "ACCOUNT_MANAGER"
    SALES_DIRECTOR = "SALES_DIRECTOR"
    SUPPORT = "SUPPORT"
    LEGAL = "LEGAL"
    EXECUTIVE = "EXECUTIVE"
    TECHNICAL = "TECHNICAL"


class StrategicImportance(str, enum.Enum):
    CRITICAL = "CRITICAL"
    IMPORTANT = "IMPORTANT"
    STANDARD = "STANDARD"
    MARGINAL = "MARGINAL"


class NegotiationEventType(str, enum.Enum):
    INITIAL_OFFER = "INITIAL_OFFER"
    COUNTER_OFFER = "COUNTER_OFFER"
    FINAL_AGREEMENT = "FINAL_AGREEMENT"
    WALK_AWAY = "WALK_AWAY"
    ESCALATION_TO_LEADERSHIP = "ESCALATION_TO_LEADERSHIP"
    RFI_ISSUED = "RFI_ISSUED"
    ALTERNATIVE_PRESENTED = "ALTERNATIVE_PRESENTED"
    INTENT_TO_NOT_RENEW = "INTENT_TO_NOT_RENEW"


class OutcomeAssessment(str, enum.Enum):
    EXCELLENT = "EXCELLENT"
    GOOD = "GOOD"
    ACCEPTABLE = "ACCEPTABLE"
    POOR = "POOR"


class BatnaStrength(str, enum.Enum):
    STRONG = "STRONG"
    MODERATE = "MODERATE"
    WEAK = "WEAK"


class PlaybookInstanceStatus(str, enum.Enum):
    """Overall status of an instantiated playbook."""
    NOT_STARTED = "NOT_STARTED"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"


class StepOutcomeRating(str, enum.Enum):
    """Outcome rating for an individual playbook step."""
    ACHIEVED = "ACHIEVED"
    PARTIALLY_ACHIEVED = "PARTIALLY_ACHIEVED"
    NOT_ACHIEVED = "NOT_ACHIEVED"
    DEFERRED = "DEFERRED"


# ─── Phase 9A: Approval Workflows, Attestation, Contract Ownership, ROI ───────

class ActionStatus(str, enum.Enum):
    """Implementation status for individual scenario actions."""
    PENDING = "PENDING"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    BLOCKED = "BLOCKED"
    DEFERRED = "DEFERRED"


class OwnershipRole(str, enum.Enum):
    """RACI ownership role for contract owners."""
    RESPONSIBLE = "RESPONSIBLE"
    ACCOUNTABLE = "ACCOUNTABLE"
    CONSULTED = "CONSULTED"
    INFORMED = "INFORMED"


class ApprovalEntityType(str, enum.Enum):
    """Types of entities that can go through an approval workflow."""
    SCENARIO = "SCENARIO"
    CONTRACT = "CONTRACT"
    BUDGET = "BUDGET"


class ApprovalStatus(str, enum.Enum):
    """Overall status of an approval request."""
    PENDING = "PENDING"
    IN_PROGRESS = "IN_PROGRESS"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    WITHDRAWN = "WITHDRAWN"


class ApprovalDecisionType(str, enum.Enum):
    """Decision made by an approver at a given step."""
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    APPROVED_WITH_CONDITIONS = "APPROVED_WITH_CONDITIONS"


class AttestationCampaignType(str, enum.Enum):
    """Type of business-user attestation campaign."""
    QUARTERLY_REVIEW = "QUARTERLY_REVIEW"
    PRE_RENEWAL = "PRE_RENEWAL"
    AD_HOC = "AD_HOC"


class AttestationCampaignStatus(str, enum.Enum):
    """Lifecycle status of an attestation campaign."""
    DRAFT = "DRAFT"
    ACTIVE = "ACTIVE"
    CLOSED = "CLOSED"
    CANCELLED = "CANCELLED"


class CriticalityAssessment(str, enum.Enum):
    """Business user assessment of subscription criticality."""
    MISSION_CRITICAL = "MISSION_CRITICAL"
    IMPORTANT = "IMPORTANT"
    NICE_TO_HAVE = "NICE_TO_HAVE"
    NOT_NEEDED = "NOT_NEEDED"


class RenewalRecommendation(str, enum.Enum):
    """Business user recommendation for subscription renewal."""
    RENEW = "RENEW"
    RENEGOTIATE = "RENEGOTIATE"
    CANCEL = "CANCEL"
    UNSURE = "UNSURE"


# ─── Phase 10: Benchmark Pricing Network ─────────────────────────────────────

class CompanySizeBand(str, enum.Enum):
    """Company size classification for benchmark anonymisation."""
    SME = "SME"
    MID = "MID"
    LARGE = "LARGE"
    ENTERPRISE = "ENTERPRISE"
