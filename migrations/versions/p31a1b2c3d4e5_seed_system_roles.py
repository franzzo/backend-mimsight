"""Seed system roles (reference data) required for all user accounts.

Data migration — inserts 7 system roles into the roles table.
Idempotent: uses INSERT ... ON CONFLICT DO NOTHING.

This migration exists because start.sh only runs alembic upgrade heads —
the reference_data.py seed script is never called on Railway, leaving the
roles table empty and making login impossible.

Revision ID: p31a1b2c3d4e5
Revises: p30a1b2c3d4e5
Create Date: 2026-03-10
"""

from __future__ import annotations

from alembic import op

revision: str = "p31a1b2c3d4e5"
down_revision: str | tuple | None = "p30a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None

SYSTEM_ROLES = [
    ("PLATFORM_ADMIN",       "Internal operations team — full platform access"),
    ("TENANT_ADMIN",         "Customer primary administrator — tenant-scoped full access"),
    ("PROCUREMENT_MANAGER",  "Runs renewals, negotiations, optimisations — full cost visibility"),
    ("PROCUREMENT_ANALYST",  "Supports procurement with research and analysis — full cost visibility"),
    ("FINANCE_REVIEWER",     "Reviews cost data and optimisation scenarios — view only"),
    ("EXECUTIVE_VIEWER",     "Senior stakeholders — summary dashboards and reports only"),
    ("BUSINESS_UNIT_VIEWER", "Business unit users — see only own unit subscriptions"),
]


def upgrade() -> None:
    for role_name, role_description in SYSTEM_ROLES:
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
    # Only remove roles that have no user_accounts referencing them
    # to avoid FK violations on a populated DB.
    role_names = ", ".join(f"'{r[0]}'" for r in SYSTEM_ROLES)
    op.execute(f"""
        DELETE FROM roles
        WHERE role_name IN ({role_names})
          AND NOT EXISTS (
              SELECT 1 FROM user_accounts ua WHERE ua.role_id = roles.role_id
          );
    """)
