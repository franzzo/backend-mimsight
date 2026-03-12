import asyncio
import logging

from sendgrid import SendGridAPIClient
from sendgrid.helpers.mail import Content, Email, Mail, To

from app.core.config import settings

logger = logging.getLogger(__name__)


def _send_sync(message: Mail) -> int:
    sg = SendGridAPIClient(settings.sendgrid_api_key)
    return sg.send(message).status_code


async def send_email(
    to_email: str,
    to_name: str | None,
    subject: str,
    html_content: str,
) -> bool:
    """Send a single email via SendGrid. Returns True on success, False on failure.

    Silently returns False when sendgrid_api_key is not configured (dev/test).
    """
    if not settings.sendgrid_api_key:
        logger.info("SendGrid not configured — skipping email to %s", to_email)
        return False

    message = Mail(
        from_email=Email(settings.sendgrid_from_email, settings.sendgrid_from_name),
        to_emails=To(to_email, to_name),
        subject=subject,
        html_content=Content("text/html", html_content),
    )

    try:
        status_code = await asyncio.to_thread(_send_sync, message)
        if status_code in (200, 201, 202):
            logger.info("Email sent to %s (status=%s)", to_email, status_code)
            return True
        logger.warning("SendGrid returned %s for %s", status_code, to_email)
        return False
    except Exception:
        logger.exception("Failed to send email to %s", to_email)
        return False
