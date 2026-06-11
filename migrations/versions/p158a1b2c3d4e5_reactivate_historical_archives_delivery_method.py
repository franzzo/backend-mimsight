"""Reactivate HISTORICAL_ARCHIVES in taxonomy_delivery_methods.

p107 soft-deactivated this code reasoning that it is a "data content type,
not a delivery channel" and that "zero products reference it". The second
condition is no longer true: 9 Energy Aspects products in the platform
catalogue use HISTORICAL_ARCHIVES as a delivery method, confirming that
historical-archive portal access is a distinct delivery format in the
commodity data market (separate timed-series DB access, distinct from a
live API, FTP feed, or web platform subscription).

The export of product_delivery_methods.csv from the local DB includes these
9 rows. Railway's ingestion preflight (_preflight_product_delivery_methods)
correctly rejects inactive codes with include_inactive=False, blocking the
ingest until the code is reactivated here.

Revision ID: p158a1b2c3d4e5
Revises: p157a1b2c3d4e5
Create Date: 2026-06-10
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op


revision: str = "p158a1b2c3d4e5"
down_revision: str | tuple | None = "p157a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    op.execute(sa.text("""
        UPDATE taxonomy_delivery_methods
        SET is_active = true,
            updated_at = NOW()
        WHERE code = 'HISTORICAL_ARCHIVES'
    """))


def downgrade() -> None:
    op.execute(sa.text("""
        UPDATE taxonomy_delivery_methods
        SET is_active = false,
            updated_at = NOW()
        WHERE code = 'HISTORICAL_ARCHIVES'
    """))
