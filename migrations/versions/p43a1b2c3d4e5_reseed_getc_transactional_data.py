"""NO-OP — GETC transactional data moved to seed_test_data.py (Tier 3).

This migration originally wiped and reseeded GETC tenant transactional data
(contracts, subscriptions, usage records, scenarios, overlaps, etc.).

It violated the Three-Tier Data Architecture: tenant-scoped test/demo data
belongs in scripts/seed_test_data.py (Tier 3), not in Alembic migrations
(Tier 1). On a fresh DB it fails because it references GETC users (Tier 3)
and vendors (Tier 2) that don't exist yet.

seed_test_data.py is a strict superset of everything this migration inserted.
The migration is kept as a no-op to preserve the alembic_version chain
(p42 -> p43 -> p44).

Revision ID: p43a1b2c3d4e5
Revises: p42a1b2c3d4e5
Create Date: 2026-03-26 00:00:00.000000
"""

revision: str = "p43a1b2c3d4e5"
down_revision = "p42a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
