"""Seed 2 missing pricing model codes and 3 missing license structure codes.

Pure data migration — no schema changes. Taxonomy reference data only.

Gaps identified by real-world commodities trading industry validation
against taxonomy_pricing_models and taxonomy_license_structures (2026-05-25):

  Pricing Model gaps:
    HYBRID                  — contract combining two or more pricing structures
                              (e.g. platform base fee + per-seat + per-dataset).
                              The predominant real-world structure for major
                              commodities data vendors (Bloomberg, Refinitiv/LSEG).
    EXCHANGE_REDISTRIBUTOR_FEE — exchange-mandated fees (CME, ICE, LME) levied on
                              vendors or subscribers who redistribute exchange-derived
                              data; charged on top of the vendor subscription fee.

  License Structure gaps:
    INTERNAL_USE_ONLY       — data may only be used within the subscribing
                              organisation; redistribution to clients or third parties
                              is prohibited. The default restriction in virtually all
                              commodities market data contracts. CONTRACTUAL COMPLIANCE.
    REDISTRIBUTION_LICENSE  — explicitly permits onward distribution to clients,
                              broker platforms, or downstream systems; separately
                              negotiated and higher-priced. CONTRACTUAL COMPLIANCE.
    MACHINE_READABLE_LICENSE — covers feed/API access as distinct from human-readable
                              terminal/portal access; carries separate T&Cs and is
                              often licensed to a different legal entity
                              (e.g. Bloomberg Data License vs. Bloomberg Terminal).

Taxonomy inserts use ON CONFLICT (code) DO NOTHING — safe to re-run.
Not tenant-scoped — taxonomy_* tables have no RLS.

Revision ID: p119a1b2c3d4e5
Revises: p118a1b2c3d4e5
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p119a1b2c3d4e5"
down_revision: str | tuple | None = "p118a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    # ── Pricing Model Gap 1: HYBRID ───────────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_pricing_models
            (id, code, label, description, display_order, is_active, created_at, updated_at)
        VALUES (
            gen_random_uuid(),
            'HYBRID',
            'Hybrid',
            'A contract combining two or more pricing structures — for example, a platform base fee plus per-seat terminal access plus per-dataset data licences. The predominant real-world structure for major commodities data vendors such as Bloomberg and Refinitiv/LSEG.',
            11,
            true,
            now(),
            now()
        )
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Pricing Model Gap 2: EXCHANGE_REDISTRIBUTOR_FEE ──────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_pricing_models
            (id, code, label, description, display_order, is_active, created_at, updated_at)
        VALUES (
            gen_random_uuid(),
            'EXCHANGE_REDISTRIBUTOR_FEE',
            'Exchange Redistributor Fee',
            'Exchange-mandated fees levied by market operators (CME Group, ICE, LME) on vendors or subscribers who redistribute exchange-derived data. Charged in addition to the vendor subscription fee; governed by exchange data policies.',
            12,
            true,
            now(),
            now()
        )
        ON CONFLICT (code) DO NOTHING
    """))

    # ── License Structure Gap 1: INTERNAL_USE_ONLY ───────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_license_structures
            (id, code, label, description, display_order, is_active, created_at, updated_at)
        VALUES (
            gen_random_uuid(),
            'INTERNAL_USE_ONLY',
            'Internal Use Only',
            'The licence permits use of the data solely within the subscribing organisation. Redistribution to clients, counterparties, or third parties is prohibited. The default restriction clause in virtually all commodities market data contracts.',
            6,
            true,
            now(),
            now()
        )
        ON CONFLICT (code) DO NOTHING
    """))

    # ── License Structure Gap 2: REDISTRIBUTION_LICENSE ──────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_license_structures
            (id, code, label, description, display_order, is_active, created_at, updated_at)
        VALUES (
            gen_random_uuid(),
            'REDISTRIBUTION_LICENSE',
            'Redistribution License',
            'The licence explicitly permits onward distribution of the data to clients, broker platforms, or downstream systems. A separately negotiated and higher-priced licence type; required for firms that white-label or redistribute data commercially.',
            7,
            true,
            now(),
            now()
        )
        ON CONFLICT (code) DO NOTHING
    """))

    # ── License Structure Gap 3: MACHINE_READABLE_LICENSE ────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_license_structures
            (id, code, label, description, display_order, is_active, created_at, updated_at)
        VALUES (
            gen_random_uuid(),
            'MACHINE_READABLE_LICENSE',
            'Machine Readable License',
            'The licence covers machine-readable feed or API access, as distinct from human-readable terminal or portal access. Carries separate terms and is often licensed to a different legal entity — canonical examples are Bloomberg Data License and ICE feed licences.',
            8,
            true,
            now(),
            now()
        )
        ON CONFLICT (code) DO NOTHING
    """))


def downgrade() -> None:
    # ── Reverse License Structure gaps ────────────────────────────────────────
    op.execute(sa.text("""
        DELETE FROM taxonomy_license_structures
        WHERE code IN (
            'INTERNAL_USE_ONLY',
            'REDISTRIBUTION_LICENSE',
            'MACHINE_READABLE_LICENSE'
        )
    """))

    # ── Reverse Pricing Model gaps ────────────────────────────────────────────
    op.execute(sa.text("""
        DELETE FROM taxonomy_pricing_models
        WHERE code IN ('HYBRID', 'EXCHANGE_REDISTRIBUTOR_FEE')
    """))
