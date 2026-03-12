"""Add DATA_USER role for licensed vendor data users.

Data migration — inserts the DATA_USER system role for licensed vendor data
users who need app access solely to complete attestation surveys.
Idempotent: uses INSERT ... ON CONFLICT DO NOTHING.

Revision ID: p34a1b2c3d4e5
Revises: p33a1b2c3d4e5
Create Date: 2026-03-11
"""

from __future__ import annotations

from alembic import op

revision: str = "p34a1b2c3d4e5"
down_revision: str | tuple | None = "p33a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    op.execute("""
        INSERT INTO roles (role_id, role_name, role_description, is_system_role)
        VALUES (
            gen_random_uuid(),
            'DATA_USER',
            'Licensed vendor data user with access limited to attestation surveys only',
            true
        )
        ON CONFLICT (role_name) DO NOTHING;
    """)


def downgrade() -> None:
    op.execute("""
        DELETE FROM roles
        WHERE role_name = 'DATA_USER'
          AND NOT EXISTS (
              SELECT 1 FROM user_accounts ua WHERE ua.role_id = roles.role_id
          );
    """)
