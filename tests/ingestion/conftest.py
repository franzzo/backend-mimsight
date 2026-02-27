"""Populate the SQLAlchemy mapper registry before any test runs.

SQLAlchemy resolves string-referenced relationships (e.g. relationship("RenewalMilestone"))
lazily at mapper configuration time, which is triggered the first time a model class is
instantiated. If a referenced class is not yet in the registry, the mapper raises
InvalidRequestError.

Importing all domain model modules here ensures every class is registered before any
test creates a model instance, regardless of which subset the test itself imports.
"""

# Reference / lookup tables — no cross-domain dependencies
import app.shared.reference_data  # noqa: F401  (Commodity, Geography, DataType)

# Core domain models — ordered from fewest to most cross-domain dependencies
import app.domains.tenants.models  # noqa: F401  (UserAccount, BusinessUnit, TenantConfiguration)
import app.domains.vendors.models  # noqa: F401  (Vendor, VendorProduct, TenantVendorNote)
import app.domains.renewals.models  # noqa: F401  (RenewalMilestone)
import app.domains.contracts.models  # noqa: F401  (Contract, Subscription, SubscriptionCostHistory)
import app.domains.usage.models  # noqa: F401  (UsageRecord)
import app.domains.overlaps.models  # noqa: F401  (OverlapResult)
import app.domains.negotiation.models  # noqa: F401  (NegotiationSession, etc.)
import app.domains.scenarios.models  # noqa: F401  (Scenario, etc.)
