"""Ensure all ORM models are loaded so SQLAlchemy mapper resolution succeeds.

When tests instantiate real ORM objects (e.g. OptimisationScenario), SQLAlchemy
resolves all string-based relationship references. This requires every model
class referenced transitively (Contract -> Vendor, etc.) to be imported.
"""

import app.domains.contracts.models  # noqa: F401
import app.domains.costs.models  # noqa: F401
import app.domains.ingestion.models  # noqa: F401
import app.domains.overlaps.models  # noqa: F401
import app.domains.renewals.models  # noqa: F401
import app.domains.scenarios.models  # noqa: F401
import app.domains.tenants.models  # noqa: F401
import app.domains.usage.models  # noqa: F401
import app.domains.vendors.models  # noqa: F401
