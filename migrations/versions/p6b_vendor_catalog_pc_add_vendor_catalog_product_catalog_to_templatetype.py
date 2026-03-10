"""Add VENDOR_CATALOG and PRODUCT_CATALOG to templatetype enum.

PostgreSQL ALTER TYPE ADD VALUE cannot run inside a transaction block.
op.execute(sa.text("COMMIT")) exits the Alembic transaction before the ALTER.
Downgrade is a no-op — PostgreSQL does not support removing enum values.

These two new template types support the shared vendor and product catalog
ingestion workflow, restricted to PLATFORM_ADMIN users. FULL_REPLACE is
intentionally blocked at the loader level (not here) to protect FK references
from tenant subscriptions, contracts, and overlap analyses.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "p6b_vendor_catalog_pc"
down_revision: str | tuple | None = "p0a1b2c3d4e5"   # after Phase 0 seed migration
branch_labels = None
depends_on = None


def upgrade() -> None:
    # PostgreSQL requires ALTER TYPE ADD VALUE outside a transaction block.
    op.execute(sa.text("COMMIT"))
    op.execute(sa.text("ALTER TYPE templatetype ADD VALUE IF NOT EXISTS 'VENDOR_CATALOG'"))
    op.execute(sa.text("ALTER TYPE templatetype ADD VALUE IF NOT EXISTS 'PRODUCT_CATALOG'"))


def downgrade() -> None:
    pass  # PostgreSQL does not support removing enum values
