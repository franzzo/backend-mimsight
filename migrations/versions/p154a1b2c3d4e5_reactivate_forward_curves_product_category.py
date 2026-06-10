"""Reactivate FORWARD_CURVES in taxonomy_product_categories.

FORWARD_CURVES was soft-deleted in p92 alongside TRANSACTION_DATA on the grounds
that it described data content rather than product form. In p141, SATELLITE_DERIVED_METRICS
and COST_CURVES were reactivated because live product rows referenced them; FORWARD_CURVES
was left soft-deleted as no live rows referenced it at the time.

Reactivating now because ingested vendor catalogue data (PRODUCT_CATALOG CSV) correctly
classifies forward-curves data services as FORWARD_CURVES product category. The pre-flight
taxonomy validator rejects the upload without this code being active.

Revision ID: p154a1b2c3d4e5
Revises: p153a1b2c3d4e5
Create Date: 2026-06-10
"""

from __future__ import annotations

from alembic import op


revision: str = "p154a1b2c3d4e5"
down_revision: str | tuple | None = "p153a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    op.execute("""
        UPDATE taxonomy_product_categories
        SET    is_active  = true,
               deleted_at = NULL,
               updated_at = NOW()
        WHERE  code = 'FORWARD_CURVES'
          AND  is_active = false
    """)


def downgrade() -> None:
    op.execute("""
        UPDATE taxonomy_product_categories
        SET    is_active  = false,
               deleted_at = NOW(),
               updated_at = NOW()
        WHERE  code = 'FORWARD_CURVES'
          AND  is_active = true
    """)
