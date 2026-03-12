from app.core.config import settings


def survey_invitation_html(
    recipient_name: str | None,
    campaign_name: str,
    due_date: str,
    survey_url: str,
) -> str:
    name = recipient_name or "Team Member"
    return f"""
    <div style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; max-width: 600px; margin: 0 auto; padding: 20px;">
      <h2 style="color: #1a1a1a;">Usage Survey: {campaign_name}</h2>
      <p>Hi {name},</p>
      <p>You have been invited to complete a usage attestation survey as part of our vendor subscription review.</p>
      <p>Please log in and complete your responses by <strong>{due_date}</strong>.</p>
      <div style="margin: 24px 0;">
        <a href="{survey_url}"
           style="background-color: #2563eb; color: white; padding: 12px 24px; border-radius: 6px; text-decoration: none; font-weight: 500;">
          Complete Survey
        </a>
      </div>
      <p style="color: #666; font-size: 14px;">
        If you cannot click the button, copy and paste this URL into your browser:<br/>
        <a href="{survey_url}" style="color: #2563eb;">{survey_url}</a>
      </p>
      <hr style="border: none; border-top: 1px solid #eee; margin: 24px 0;"/>
      <p style="color: #999; font-size: 12px;">
        This email was sent by {settings.sendgrid_from_name}. If you believe you received this in error, please contact your administrator.
      </p>
    </div>
    """


def survey_invitation_subject(campaign_name: str) -> str:
    return f"Action Required: Complete Usage Survey — {campaign_name}"
