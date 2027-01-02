from email.utils import parseaddr
import json
import logging
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from django.conf import settings
from django.core.mail import EmailMessage, get_connection

logger = logging.getLogger(__name__)

RESEND_API_URL = "https://api.resend.com/emails"
BREVO_API_URL = "https://api.brevo.com/v3/smtp/email"


def _send_via_resend(items, api_key, from_email):
    """Send emails over HTTPS (port 443) via Resend API — works on Render free tier."""
    sender = (from_email or "MetroClass <onboarding@resend.dev>").strip()
    sent_count = 0
    for item in items:
        payload = json.dumps(
            {
                "from": sender,
                "to": [item["to"]],
                "subject": item["subject"],
                "text": item["body"],
            }
        ).encode("utf-8")
        req = Request(
            RESEND_API_URL,
            data=payload,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": "MetroClass/1.0",
            },
            method="POST",
        )
        try:
            with urlopen(req, timeout=10) as resp:
                if 200 <= resp.status < 300:
                    sent_count += 1
                else:
                    logger.error(
                        "Resend API returned status %s for %s", resp.status, item["to"]
                    )
        except (HTTPError, URLError, OSError):
            logger.exception("Failed to send Resend API email to %s", item["to"])
    return sent_count


def _send_via_brevo(items, api_key, from_email):
    """Send emails over HTTPS (port 443) via Brevo API — works on Render free tier."""
    sender_name, sender_addr = parseaddr(from_email or "")
    if not sender_addr:
        logger.error("BREVO_API_KEY is set, but DEFAULT_FROM_EMAIL is missing/invalid.")
        return 0
    sender = {"email": sender_addr}
    if sender_name:
        sender["name"] = sender_name

    sent_count = 0
    for item in items:
        payload = json.dumps(
            {
                "sender": sender,
                "to": [{"email": item["to"]}],
                "subject": item["subject"],
                "textContent": item["body"],
            }
        ).encode("utf-8")
        req = Request(
            BREVO_API_URL,
            data=payload,
            headers={
                "api-key": api_key,
                "content-type": "application/json",
                "accept": "application/json",
            },
            method="POST",
        )
        try:
            with urlopen(req, timeout=10) as resp:
                if 200 <= resp.status < 300:
                    sent_count += 1
                else:
                    logger.error(
                        "Brevo API returned status %s for %s", resp.status, item["to"]
                    )
        except (HTTPError, URLError, OSError):
            logger.exception("Failed to send Brevo API email to %s", item["to"])
    return sent_count


def send_individual_emails(items):
    """Send one private email per recipient.

    Priority:
    1. Resend HTTPS API (when RESEND_API_KEY is set — works on Render free tier)
    2. Brevo HTTPS API (when BREVO_API_KEY is set)
    3. Django's configured EMAIL_BACKEND (Gmail SMTP locally)
    """
    valid_items = [item for item in items if item.get("to")]
    if not valid_items:
        return 0

    resend_key = getattr(settings, "RESEND_API_KEY", "").strip()
    if resend_key:
        resend_from = getattr(
            settings, "RESEND_FROM_EMAIL", "MetroClass <onboarding@resend.dev>"
        )
        return _send_via_resend(valid_items, resend_key, resend_from)

    from_email = getattr(settings, "DEFAULT_FROM_EMAIL", None)
    brevo_key = getattr(settings, "BREVO_API_KEY", "").strip()
    if brevo_key:
        return _send_via_brevo(valid_items, brevo_key, from_email)

    sent_count = 0
    try:
        with get_connection() as connection:
            for item in valid_items:
                try:
                    email = EmailMessage(
                        subject=item["subject"],
                        body=item["body"],
                        from_email=from_email,
                        to=[item["to"]],
                        connection=connection,
                    )
                    sent_count += email.send(fail_silently=False)
                except Exception:
                    logger.exception(
                        "Failed to send notification email to %s", item["to"]
                    )
    except Exception:
        logger.exception("Failed to open email backend connection")

    return sent_count
