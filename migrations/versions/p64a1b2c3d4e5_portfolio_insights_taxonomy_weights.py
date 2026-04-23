"""Phase 11 — add numeric_value to criticalities + embeddedness; new taxonomy_rating_levels.

Revision ID: p64a1b2c3d4e5
Revises: p63a1b2c3d4e5
"""

import sqlalchemy as sa
from alembic import op

revision = "p64a1b2c3d4e5"
down_revision = "p63a1b2c3d4e5"

def upgrade() -> None:
    # 1. Numeric weights on existing taxonomy tables
    op.add_column(
        "taxonomy_criticalities",
        sa.Column("numeric_value", sa.Numeric(5, 2), nullable=True),
    )
    op.add_column(
        "taxonomy_embeddedness_indicators",
        sa.Column("numeric_value", sa.Numeric(5, 2), nullable=True),
    )

    # Seed numeric values — criticality drives the dependency-matrix Y axis (0-100)
    op.execute("""
        UPDATE taxonomy_criticalities SET numeric_value = CASE code
            WHEN 'MISSION_CRITICAL' THEN 100
            WHEN 'IMPORTANT'        THEN 70
            WHEN 'RISK_MANAGEMENT'  THEN 80
            WHEN 'NICE_TO_HAVE'     THEN 30
            ELSE 50
        END
        WHERE numeric_value IS NULL;
    """)

    # 2. New taxonomy: rating levels (H/M/L scale used for embeddedness dimensions)
    op.create_table(
        "taxonomy_rating_levels",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("code", sa.String(20), unique=True, nullable=False),
        sa.Column("label", sa.String(50), nullable=False),
        sa.Column("numeric_value", sa.Numeric(5, 2), nullable=False),
        sa.Column("display_order", sa.Integer, nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.execute("""
        INSERT INTO taxonomy_rating_levels (id, code, label, numeric_value, display_order) VALUES
            (gen_random_uuid(), 'HIGH',   'High',   3, 10),
            (gen_random_uuid(), 'MEDIUM', 'Medium', 2, 20),
            (gen_random_uuid(), 'LOW',    'Low',    1, 30);
    """)

def downgrade() -> None:
    op.drop_table("taxonomy_rating_levels")
    op.drop_column("taxonomy_embeddedness_indicators", "numeric_value")
    op.drop_column("taxonomy_criticalities", "numeric_value")
