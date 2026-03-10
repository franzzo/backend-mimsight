"""Fix platform admin password hash — previous hash was generated with shell
escape corruption (zsh history expansion converted the exclamation mark to
a backslash-exclamation, causing bcrypt to hash the wrong password).

Revision ID: p33a1b2c3d4e5
Revises: p32a1b2c3d4e5
Create Date: 2026-03-10
"""

from __future__ import annotations

from alembic import op

revision: str = "p33a1b2c3d4e5"
down_revision: str | tuple | None = "p32a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None

PLATFORM_ADMIN_ID = "cccccccc-cccc-cccc-cccc-cccccccccccd"

# Correct bcrypt hash of "TestPass123!" — generated via heredoc to avoid
# zsh history expansion corrupting the '!' character.
CORRECT_PASSWORD_HASH = "$2b$12$2YZbJ6jugP909Nqxr/nx1Oxrb4DUMNAzTTJkqTr1yRbzcYBIzi77m"


def upgrade() -> None:
    op.execute(f"""
        UPDATE user_accounts
        SET password_hash = '{CORRECT_PASSWORD_HASH}',
            updated_at    = NOW()
        WHERE user_id = '{PLATFORM_ADMIN_ID}';
    """)


def downgrade() -> None:
    # Old (broken) hash — restores previous state but login will not work
    old_broken_hash = "$2b$12$.OclpShJ1zzoZOe6sclz2ut9K4k.RMsc9e1soZnmZ5Rt5uTQ7P06a"
    op.execute(f"""
        UPDATE user_accounts
        SET password_hash = '{old_broken_hash}',
            updated_at    = NOW()
        WHERE user_id = '{PLATFORM_ADMIN_ID}';
    """)
