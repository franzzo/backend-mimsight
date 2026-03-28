"""NO-OP — Vendor catalogue data moved to Tier 2 (ingestion pipeline).

This migration originally seeded 28 vendor rows into the vendors table.
Per the Three-Tier Data Architecture, vendor catalogue data belongs in
Tier 2 (VENDOR_CATALOG CSV upload via the ingestion pipeline), not in
Tier 1 (Alembic migrations). Alembic owns only DDL, bootstrap rows
(roles, platform tenant, admin user), and taxonomy reference data.

The migration is kept as a no-op to preserve the alembic_version chain.

Revision ID: p0a1b2c3d4e5
Revises: p4b_criticality_embeddedness
Create Date: 2026-03-15 00:00:00.000000
"""

from __future__ import annotations

revision: str = "p0a1b2c3d4e5"
down_revision: str | tuple | None = "p4b_criticality_embeddedness"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
