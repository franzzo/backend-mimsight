"""Seed platform tenant and PLATFORM_ADMIN user account.

Data migration — creates the 'MktIntel Platform' tenant and the
platform-admin@mktintel.internal user with PLATFORM_ADMIN role.
Idempotent: uses INSERT ... ON CONFLICT DO NOTHING.

This migration exists because start.sh only runs alembic upgrade heads —
the auth_test_data.py seed script is never called on Railway, leaving no
usable login credentials on the live database.

Login credentials after this migration:
  Email:    platform-admin@mktintel.internal
  Password: TestPass123!

Revision ID: p32a1b2c3d4e5
Revises: p31a1b2c3d4e5
Create Date: 2026-03-10
"""

from __future__ import annotations

from alembic import op

revision: str = "p32a1b2c3d4e5"
down_revision: str | tuple | None = "p31a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None

# Fixed UUIDs — must match auth_test_data.py for idempotency
PLATFORM_TENANT_ID    = "cccccccc-cccc-cccc-cccc-cccccccccccc"
PLATFORM_ADMIN_ID     = "cccccccc-cccc-cccc-cccc-cccccccccccd"

# bcrypt hash of "TestPass123!" — generated via app.core.security.hash_password
PASSWORD_HASH = "$2b$12$.OclpShJ1zzoZOe6sclz2ut9K4k.RMsc9e1soZnmZ5Rt5uTQ7P06a"


def upgrade() -> None:
    # 1. Platform tenant
    op.execute(f"""
        INSERT INTO tenants (
            tenant_id,
            tenant_name,
            display_name,
            reporting_currency,
            timezone,
            subscription_tier,
            max_users,
            data_retention_months,
            onboarding_status,
            contract_start_date,
            contract_end_date,
            created_at,
            updated_at
        )
        VALUES (
            '{PLATFORM_TENANT_ID}',
            'MktIntel Platform',
            'Platform',
            'USD',
            'UTC',
            'ENTERPRISE',
            999,
            36,
            'ACTIVE',
            '2026-01-01',
            '2099-12-31',
            NOW(),
            NOW()
        )
        ON CONFLICT (tenant_id) DO NOTHING;
    """)

    # 2. Tenant configuration — all NOT NULL columns, using model defaults
    op.execute(f"""
        INSERT INTO tenant_configurations (
            tenant_id,
            renewal_window_days,
            notice_deadline_alert_days,
            alert_channel,
            alert_assignee_strategy,
            under_utilised_threshold_pct,
            dormant_threshold_months,
            usage_decline_alert_pct,
            overlap_commodity_weight,
            overlap_geography_weight,
            overlap_datatype_weight,
            overlap_critical_threshold,
            overlap_high_threshold,
            overlap_high_cost_threshold,
            overlap_critical_cost_threshold,
            overlap_medium_threshold,
            risk_weight_value,
            risk_weight_urgency,
            risk_weight_notice,
            risk_weight_dependency,
            risk_weight_alternative,
            volume_discount_impact_factor,
            escalation_days,
            fx_rate_source,
            cost_visibility_executive,
            data_ingestion_default_mode
        )
        VALUES (
            '{PLATFORM_TENANT_ID}',
            ARRAY[90, 60, 30],
            ARRAY[30, 14, 7, 0],
            'IN_APP',
            'CONTRACT_OWNER',
            50,
            3,
            25,
            0.45,
            0.30,
            0.25,
            75,
            60,
            100000.00,
            50000.00,
            40,
            0.25,
            0.25,
            0.20,
            0.15,
            0.15,
            0.85,
            7,
            'SYSTEM',
            'SUMMARY_ONLY',
            'APPEND'
        )
        ON CONFLICT (tenant_id) DO NOTHING;
    """)

    # 3. Platform admin user — look up PLATFORM_ADMIN role_id at migration time
    op.execute(f"""
        INSERT INTO user_accounts (
            user_id,
            tenant_id,
            email,
            full_name,
            job_title,
            role_id,
            password_hash,
            is_active,
            created_at,
            updated_at
        )
        SELECT
            '{PLATFORM_ADMIN_ID}'::uuid,
            '{PLATFORM_TENANT_ID}'::uuid,
            'platform-admin@mktintel.internal',
            'Platform Admin',
            'Platform Administrator',
            r.role_id,
            '{PASSWORD_HASH}',
            true,
            NOW(),
            NOW()
        FROM roles r
        WHERE r.role_name = 'PLATFORM_ADMIN'
        ON CONFLICT (user_id) DO NOTHING;
    """)


def downgrade() -> None:
    op.execute(f"DELETE FROM user_accounts WHERE user_id = '{PLATFORM_ADMIN_ID}';")
    op.execute(f"DELETE FROM tenant_configurations WHERE tenant_id = '{PLATFORM_TENANT_ID}';")
    op.execute(f"DELETE FROM tenants WHERE tenant_id = '{PLATFORM_TENANT_ID}';")
