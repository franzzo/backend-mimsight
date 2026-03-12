"""Campaign recipient resolution and DATA_USER account provisioning (Phase 1).

Resolves campaign recipients from SubscriptionUserAssignment and auto-provisions
DATA_USER accounts so licensed data users can log in to complete attestation surveys.
"""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.attestations import repository as repo
from app.domains.attestations.models import AttestationCampaignRecipient
from app.domains.attestations.schemas import CampaignRecipient, ProvisioningResult
from app.domains.tenants.models import Role, UserAccount
from app.shared.audit import write_audit_log
from app.shared.models import new_uuid


async def resolve_campaign_recipients(
    session: AsyncSession,
    target_subscriptions: list[str],  # UUID strings from campaign ARRAY column
    target_business_units: list[str] | None,  # optional BU filter
    tenant_id: UUID,
) -> list[CampaignRecipient]:
    """Resolve actual recipients from SubscriptionUserAssignment.

    Returns one CampaignRecipient per (user_email, subscription_id) pair.
    The same user may appear multiple times if assigned to multiple subscriptions
    in the campaign — deduplication happens at account provisioning level only.
    """
    subscription_ids = [UUID(s) for s in target_subscriptions]
    bu_ids = [UUID(b) for b in target_business_units] if target_business_units else None

    assignments = await repo.get_subscription_user_assignments(
        session, subscription_ids, bu_ids,
    )

    recipients = []
    for a in assignments:
        recipients.append(CampaignRecipient(
            user_email=a.user_email,  # type: ignore[arg-type]  # filtered NOT NULL in repo
            user_name=a.user_name,
            user_identifier=a.user_identifier,
            assignment_id=a.assignment_id,
            subscription_id=a.subscription_id,
            subscription_product_name=None,  # populated by Phase 2 enrichment if needed
            business_unit_id=a.business_unit_id,
        ))

    return recipients


async def provision_data_user_accounts(
    session: AsyncSession,
    recipients: list[CampaignRecipient],
    tenant_id: UUID,
    provisioned_by: UUID,  # user_id of campaign creator
) -> ProvisioningResult:
    """Ensure all campaign recipients have active DATA_USER accounts.

    For each unique recipient email:
    - If UserAccount exists and is_active: count as already_active, no action.
    - If UserAccount exists and NOT is_active: reactivate and count as linked.
    - If no UserAccount: create with DATA_USER role and count as created.

    Deduplication is by email — one account per email regardless of how many
    subscription assignments the user has in this campaign.
    """
    # Look up the DATA_USER role — never hardcode UUIDs
    role_result = await session.execute(
        select(Role).where(Role.role_name == "DATA_USER")
    )
    data_user_role = role_result.scalar_one_or_none()
    if not data_user_role:
        raise RuntimeError(
            "DATA_USER role not found — ensure migration p_attestation_data_user_role ran successfully."
        )

    created = 0
    linked = 0
    already_active = 0
    provisioned_user_ids: list[UUID] = []
    seen_emails: set[str] = set()

    for r in recipients:
        if r.user_email in seen_emails:
            continue
        seen_emails.add(r.user_email)

        existing_result = await session.execute(
            select(UserAccount)
            .where(
                UserAccount.email == r.user_email,
                UserAccount.tenant_id == tenant_id,
                UserAccount.deleted_at.is_(None),
            )
            .limit(1)
        )
        existing = existing_result.scalar_one_or_none()

        if existing:
            if existing.is_active:
                already_active += 1
                provisioned_user_ids.append(existing.user_id)
            else:
                # Reactivate dormant account
                existing.is_active = True
                await session.flush()
                linked += 1
                provisioned_user_ids.append(existing.user_id)
                await write_audit_log(
                    session,
                    tenant_id=tenant_id,
                    user_id=provisioned_by,
                    action="data_user.provision",
                    entity_type="USER_ACCOUNT",
                    entity_id=existing.user_id,
                    new_values={"action": "reactivated", "email": r.user_email, "role": "DATA_USER"},
                )
        else:
            # Create new DATA_USER account (no password — will use SSO/magic link)
            bu_ids = [r.business_unit_id] if r.business_unit_id else None
            new_user = UserAccount(
                user_id=new_uuid(),
                tenant_id=tenant_id,
                email=r.user_email,
                full_name=r.user_name,
                role_id=data_user_role.role_id,
                assigned_business_units=bu_ids,
                is_active=True,
                password_hash=None,
            )
            session.add(new_user)
            await session.flush()
            created += 1
            provisioned_user_ids.append(new_user.user_id)
            await write_audit_log(
                session,
                tenant_id=tenant_id,
                user_id=provisioned_by,
                action="data_user.provision",
                entity_type="USER_ACCOUNT",
                entity_id=new_user.user_id,
                new_values={"action": "created", "email": r.user_email, "role": "DATA_USER"},
            )

    return ProvisioningResult(
        created_count=created,
        linked_count=linked,
        already_active_count=already_active,
        total=created + linked + already_active,
        provisioned_user_ids=provisioned_user_ids,
    )


async def store_campaign_recipients(
    session: AsyncSession,
    campaign_id: UUID,
    recipients: list[CampaignRecipient],
    tenant_id: UUID,
) -> None:
    """Persist AttestationCampaignRecipient tracking records for a campaign.

    Called during campaign activation after accounts are provisioned.
    Looks up the user_id by email for each recipient and creates one tracking
    record per (user, subscription, assignment) tuple.
    """
    for r in recipients:
        # Look up the provisioned/existing user account by email
        user_result = await session.execute(
            select(UserAccount)
            .where(
                UserAccount.email == r.user_email,
                UserAccount.tenant_id == tenant_id,
                UserAccount.deleted_at.is_(None),
            )
            .limit(1)
        )
        user = user_result.scalar_one_or_none()
        if user is None:
            # Should not happen after provision_data_user_accounts ran, but skip safely
            continue

        tracking = AttestationCampaignRecipient(
            recipient_id=new_uuid(),
            campaign_id=campaign_id,
            user_id=user.user_id,
            assignment_id=r.assignment_id,
            subscription_id=r.subscription_id,
            tenant_id=tenant_id,
        )
        await repo.create_campaign_recipient(session, tracking)
