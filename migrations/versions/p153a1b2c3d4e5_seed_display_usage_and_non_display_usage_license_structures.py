"""Seed DISPLAY_USAGE and NON_DISPLAY_USAGE into taxonomy_license_structures.

Pure data migration — no schema changes. Taxonomy reference data only.

Gaps identified by real-world adversarially-verified research (3-0 votes)
against commodity and financial market intelligence vendors: Cboe Market
Data, S&P Global Platts, CME Group, Bloomberg, Argus Media, Wood Mackenzie.

  License Structure gaps:
    DISPLAY_USAGE     — Human-readable / GUI access (terminal, portal,
                        browser-based data display). Cboe formally defines
                        "Display Usage" as a named licence category with its
                        own fee schedule and contractual terms. The baseline
                        licence type for analyst and trader access across the
                        industry. Grounded basis: Cboe Market Data Policies
                        (3-0 confirmed).

    NON_DISPLAY_USAGE — Machine/automated consumption without human display:
                        algorithmic trading, automated order routing, risk
                        management systems, portfolio valuation engines,
                        systematic data processing, and (as of April 2026)
                        LLM/AI model training. Cboe's Market Data Policies
                        formally define this as a distinct licence category
                        with separate fee schedules and contractual terms.
                        The most consequential licensing distinction for
                        systematic and quant users. Grounded basis: Cboe
                        Market Data Policies (3-0 confirmed); Cboe AI/LLM
                        advisory (April 2026).

Taxonomy inserts use ON CONFLICT (code) DO NOTHING — safe to re-run.
Not tenant-scoped — taxonomy_license_structures has no RLS.

Revision ID: p153a1b2c3d4e5
Revises: p152a1b2c3d4e5
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p153a1b2c3d4e5"
down_revision: str | tuple | None = "p152a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    # ── License Structure Gap 1: DISPLAY_USAGE ───────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_license_structures
            (id, code, label, description, display_order, is_active, created_at, updated_at)
        VALUES (
            gen_random_uuid(),
            'DISPLAY_USAGE',
            'Display Usage',
            'Licence covering human-readable access to data — terminal displays, web portals, browser-based dashboards, and any GUI where data is presented to an individual user. Cboe formally defines Display Usage as a distinct licence category with its own fee schedule and contractual terms. The baseline licence type for analyst and trader access across the industry.',
            10,
            true,
            now(),
            now()
        )
        ON CONFLICT (code) DO NOTHING
    """))

    # ── License Structure Gap 2: NON_DISPLAY_USAGE ───────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_license_structures
            (id, code, label, description, display_order, is_active, created_at, updated_at)
        VALUES (
            gen_random_uuid(),
            'NON_DISPLAY_USAGE',
            'Non-Display Usage',
            'Licence covering machine/automated consumption of data without human display: algorithmic trading, automated order routing, risk management systems, portfolio valuation engines, systematic data processing, and (as of April 2026) LLM and AI model training. Cboe''s Market Data Policies formally define Non-Display Usage as a distinct licence category with separate fee schedules and contractual terms. The most consequential licensing distinction for systematic, quant, and technology-driven users.',
            11,
            true,
            now(),
            now()
        )
        ON CONFLICT (code) DO NOTHING
    """))


def downgrade() -> None:
    op.execute(sa.text("""
        DELETE FROM taxonomy_license_structures
        WHERE code IN ('DISPLAY_USAGE', 'NON_DISPLAY_USAGE')
    """))
