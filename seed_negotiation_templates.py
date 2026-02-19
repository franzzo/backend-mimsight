"""Seed Phase 7 system negotiation playbook templates.

Creates three system-provided templates for all active tenants:
  1. Vendor Consolidation
  2. Standard Renewal
  3. Competitive Bid

Run after Phase 7 migration:
    python seed_negotiation_templates.py
"""

import asyncio
import os
import uuid

from dotenv import load_dotenv
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

load_dotenv()

# Import ALL domain models before any ORM queries so SQLAlchemy can resolve
# forward-reference relationships across the whole mapper registry.
import app.shared.reference_data  # noqa: F401, E402
import app.domains.tenants.models  # noqa: F401, E402
import app.domains.vendors.models  # noqa: F401, E402
import app.domains.contracts.models  # noqa: F401, E402
import app.domains.usage.models  # noqa: F401, E402
import app.domains.overlaps.models  # noqa: F401, E402
import app.domains.scenarios.models  # noqa: F401, E402
import app.domains.renewals.models  # noqa: F401, E402
import app.domains.costs.models  # noqa: F401, E402
import app.domains.budget.models  # noqa: F401, E402
import app.domains.notifications.models  # noqa: F401, E402
import app.domains.reporting.models  # noqa: F401, E402
import app.domains.ingestion.models  # noqa: F401, E402
import app.domains.negotiation.models  # noqa: F401, E402

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+asyncpg://mktintel:mktintel_dev@localhost:5434/market_intelligence",
)

# ── Template definitions ──────────────────────────────────────────────────────

SYSTEM_TEMPLATES = [
    {
        "scenario_type": "VENDOR_CONSOLIDATION",
        "playbook_name": "Vendor Consolidation Playbook",
        "description": (
            "Systematic approach for consolidating overlapping vendor subscriptions. "
            "Use when overlap analysis reveals >60% coverage duplication."
        ),
        "steps": [
            {
                "milestone_offset_days": -270,
                "action": "Run overlap analysis and identify consolidation candidates",
                "responsible_role": "PROCUREMENT_ANALYST",
                "deliverable": "Overlap analysis report with consolidation shortlist",
                "notes": "Use the platform overlap dashboard to pull current scores",
            },
            {
                "milestone_offset_days": -240,
                "action": "Assess subscription dependencies and switching costs",
                "responsible_role": "PROCUREMENT_ANALYST",
                "deliverable": "Dependency impact assessment per subscription",
                "notes": "Focus on MISSION_CRITICAL and IMPORTANT dependencies",
            },
            {
                "milestone_offset_days": -210,
                "action": "Issue RFI to 2–3 alternative vendors",
                "responsible_role": "PROCUREMENT_MANAGER",
                "deliverable": "RFI document and vendor responses",
                "notes": "Use product comparison data to frame RFI questions",
            },
            {
                "milestone_offset_days": -180,
                "action": "Present consolidation scenario to business units",
                "responsible_role": "PROCUREMENT_MANAGER",
                "deliverable": "Stakeholder sign-off document",
                "notes": "Address coverage gaps and transition timelines",
            },
            {
                "milestone_offset_days": -150,
                "action": "Issue formal RFP to shortlisted vendors",
                "responsible_role": "PROCUREMENT_MANAGER",
                "deliverable": "RFP responses and scoring matrix",
                "notes": None,
            },
            {
                "milestone_offset_days": -120,
                "action": "Open negotiations with preferred vendor using volume commitment leverage",
                "responsible_role": "PROCUREMENT_MANAGER",
                "deliverable": "Initial negotiation position paper",
                "notes": "Leverage consolidated volume; target 15–25% discount vs. current split spend",
            },
            {
                "milestone_offset_days": -90,
                "action": "Finalise contract terms and SLA commitments",
                "responsible_role": "LEGAL",
                "deliverable": "Redlined contract draft",
                "notes": "Ensure MFN, termination-for-convenience, and audit rights clauses",
            },
            {
                "milestone_offset_days": -60,
                "action": "Plan parallel run period and transition timeline",
                "responsible_role": "PROCUREMENT_ANALYST",
                "deliverable": "Transition plan with cutover dates",
                "notes": None,
            },
            {
                "milestone_offset_days": -30,
                "action": "Serve notice on cancelled subscriptions",
                "responsible_role": "PROCUREMENT_MANAGER",
                "deliverable": "Notice letters to discontinued vendors",
                "notes": "Verify notice period obligations per contract clauses",
            },
            {
                "milestone_offset_days": 0,
                "action": "Execute new consolidated contract and document lessons learned",
                "responsible_role": "PROCUREMENT_MANAGER",
                "deliverable": "Signed contract; negotiation outcome record",
                "notes": None,
            },
        ],
    },
    {
        "scenario_type": "STANDARD_RENEWAL",
        "playbook_name": "Standard Renewal Playbook",
        "description": (
            "Standard 6-month renewal process for existing vendor contracts. "
            "Suitable for STANDARD and IMPORTANT strategic importance vendors."
        ),
        "steps": [
            {
                "milestone_offset_days": -180,
                "action": "Review current contract terms and usage data",
                "responsible_role": "PROCUREMENT_ANALYST",
                "deliverable": "Contract review summary",
                "notes": "Check usage trends for underutilised seats",
            },
            {
                "milestone_offset_days": -150,
                "action": "Assess relationship score and vendor satisfaction",
                "responsible_role": "PROCUREMENT_ANALYST",
                "deliverable": "Relationship score update",
                "notes": "Log latest vendor relationship score in the platform",
            },
            {
                "milestone_offset_days": -120,
                "action": "Benchmark vendor pricing against market alternatives",
                "responsible_role": "PROCUREMENT_ANALYST",
                "deliverable": "Pricing benchmark report",
                "notes": "Use MARKET_BENCHMARK leverage tactic in negotiations",
            },
            {
                "milestone_offset_days": -90,
                "action": "Open renewal discussions with vendor account manager",
                "responsible_role": "PROCUREMENT_MANAGER",
                "deliverable": "Initial renewal proposal from vendor",
                "notes": None,
            },
            {
                "milestone_offset_days": -60,
                "action": "Counter-propose pricing using usage data and benchmark evidence",
                "responsible_role": "PROCUREMENT_MANAGER",
                "deliverable": "Counter-proposal document",
                "notes": "Use USAGE_DATA and BUDGET_CONSTRAINT leverage tactics",
            },
            {
                "milestone_offset_days": -30,
                "action": "Finalise renewal terms and legal review",
                "responsible_role": "LEGAL",
                "deliverable": "Approved renewal amendment",
                "notes": None,
            },
            {
                "milestone_offset_days": 0,
                "action": "Sign renewal; record outcome and lessons learned",
                "responsible_role": "PROCUREMENT_MANAGER",
                "deliverable": "Signed renewal; negotiation outcome record",
                "notes": None,
            },
        ],
    },
    {
        "scenario_type": "COMPETITIVE_BID",
        "playbook_name": "Competitive Bid Playbook",
        "description": (
            "Full competitive bid process when incumbent vendor is not delivering value "
            "or when BATNA strength is STRONG. Targets 20–35% cost reduction."
        ),
        "steps": [
            {
                "milestone_offset_days": -270,
                "action": "Confirm BATNA: validate alternative products can meet requirements",
                "responsible_role": "PROCUREMENT_ANALYST",
                "deliverable": "BATNA assessment report",
                "notes": "Use the platform BATNA score endpoint to confirm strength",
            },
            {
                "milestone_offset_days": -240,
                "action": "Notify incumbent of intent to run competitive process",
                "responsible_role": "PROCUREMENT_MANAGER",
                "deliverable": "Intent-to-bid letter",
                "notes": "Use INTENT_TO_NOT_RENEW leverage tactic",
            },
            {
                "milestone_offset_days": -210,
                "action": "Issue RFP to 3–4 alternative vendors",
                "responsible_role": "PROCUREMENT_MANAGER",
                "deliverable": "RFP with detailed scoring criteria",
                "notes": "Include coverage, SLA, pricing, and support criteria",
            },
            {
                "milestone_offset_days": -180,
                "action": "Evaluate RFP responses and shortlist to 2 finalists",
                "responsible_role": "PROCUREMENT_ANALYST",
                "deliverable": "Vendor evaluation scorecard",
                "notes": None,
            },
            {
                "milestone_offset_days": -150,
                "action": "Present competitive alternatives to incumbent; request best offer",
                "responsible_role": "PROCUREMENT_MANAGER",
                "deliverable": "Incumbent best-and-final offer",
                "notes": "Use COMPETITIVE_ALTERNATIVE leverage tactic",
            },
            {
                "milestone_offset_days": -120,
                "action": "Run finalist negotiations in parallel",
                "responsible_role": "PROCUREMENT_MANAGER",
                "deliverable": "Final bid comparison matrix",
                "notes": None,
            },
            {
                "milestone_offset_days": -90,
                "action": "Select preferred vendor; notify unsuccessful bidders",
                "responsible_role": "PROCUREMENT_MANAGER",
                "deliverable": "Award decision memo",
                "notes": None,
            },
            {
                "milestone_offset_days": -60,
                "action": "Legal contract negotiation with preferred vendor",
                "responsible_role": "LEGAL",
                "deliverable": "Executed contract draft",
                "notes": "Insist on MFN, termination-for-convenience, and price-protection clauses",
            },
            {
                "milestone_offset_days": -30,
                "action": "Plan parallel run and transition; serve notice on incumbent if switching",
                "responsible_role": "PROCUREMENT_ANALYST",
                "deliverable": "Transition plan",
                "notes": None,
            },
            {
                "milestone_offset_days": 0,
                "action": "Execute new contract; document outcome and lessons learned",
                "responsible_role": "PROCUREMENT_MANAGER",
                "deliverable": "Signed contract; negotiation outcome record",
                "notes": None,
            },
        ],
    },
]


async def seed_templates() -> None:
    engine = create_async_engine(DATABASE_URL, echo=False)
    async_session = async_sessionmaker(engine, expire_on_commit=False)

    async with async_session() as session:
        from app.domains.tenants.models import Tenant
        from app.domains.negotiation.models import NegotiationPlaybook

        # Fetch all active tenants
        tenant_result = await session.execute(
            select(Tenant).where(Tenant.deleted_at.is_(None))
        )
        tenants = tenant_result.scalars().all()

        if not tenants:
            print("No tenants found. Skipping seeding.")
            return

        for tenant in tenants:
            print(f"Seeding templates for tenant: {tenant.tenant_name} ({tenant.tenant_id})")

            for template_data in SYSTEM_TEMPLATES:
                # Check if template already exists for this tenant
                existing = await session.execute(
                    select(NegotiationPlaybook).where(
                        NegotiationPlaybook.tenant_id == tenant.tenant_id,
                        NegotiationPlaybook.playbook_name == template_data["playbook_name"],
                        NegotiationPlaybook.is_template.is_(True),
                    )
                )
                if existing.scalar_one_or_none():
                    print(f"  ↳ Already exists: {template_data['playbook_name']}")
                    continue

                playbook = NegotiationPlaybook(
                    playbook_id=uuid.uuid4(),
                    tenant_id=tenant.tenant_id,
                    vendor_id=None,
                    scenario_type=template_data["scenario_type"],
                    playbook_name=template_data["playbook_name"],
                    description=template_data["description"],
                    is_template=True,
                    steps=template_data["steps"],
                    is_active=True,
                )
                session.add(playbook)
                print(f"  ↳ Created: {template_data['playbook_name']}")

        await session.commit()
        print("✅ System playbook templates seeded successfully.")

    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(seed_templates())
