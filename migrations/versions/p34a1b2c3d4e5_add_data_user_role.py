"""Add DATA_USER system role (completes the 8-role bootstrap set with p31).

Data migration — idempotent INSERT for the one role that p31 did not include.
Uses INSERT ... ON CONFLICT (role_name) DO NOTHING so re-running is always safe.

Bootstrap role inventory after this migration (p31 + p34):
  PLATFORM_ADMIN       — internal operations, full platform access
  TENANT_ADMIN         — customer primary admin, tenant-scoped full access
  PROCUREMENT_MANAGER  — renewals / negotiations / optimisations, full cost view
  PROCUREMENT_ANALYST  — research & analysis support, full cost view
  FINANCE_REVIEWER     — cost data & scenario review, view only
  EXECUTIVE_VIEWER     — summary dashboards & reports only
  BUSINESS_UNIT_VIEWER — own business-unit subscriptions only
  DATA_USER            — raw data access and API integrations, no cost visibility

Architecture note
-----------------
Alembic owns DDL + exactly these 8 role rows + the platform tenant + admin user
(p31, p32, p33, p34).  No future migration should INSERT catalogue data
(vendors, products, taxonomy) or tenant/test data.  Those live in the
ingestion pipeline and scripts/seed_test_data.py respectively.

Revision ID: p34a1b2c3d4e5
Revises: p43a1b2c3d4e5
Create Date: 2026-03-26
"""

from __future__ import annotations

from alembic import op

revision: str = "p34a1b2c3d4e5"
down_revision: str | tuple | None = "p43a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None

_ROLE = ("DATA_USER", "Raw data access and API integrations — no cost visibility")


def upgrade() -> None:
    role_name, role_description = _ROLE
    op.execute(f"""
        INSERT INTO roles (role_id, role_name, role_description, is_system_role)
        VALUES (
            gen_random_uuid(),
            '{role_name}',
            '{role_description}',
            true
        )
        ON CONFLICT (role_name) DO NOTHING;
    """)


def downgrade() -> None:
    role_name, _ = _ROLE
    op.execute(f"""
        DELETE FROM roles
        WHERE role_name = '{role_name}'
          AND NOT EXISTS (
              SELECT 1 FROM user_accounts ua WHERE ua.role_id = roles.role_id
          );
    """)
