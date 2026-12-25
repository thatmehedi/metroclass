import logging

from django.conf import settings
from django.core.mail import EmailMessage, get_connection

logger = logging.getLogger(__name__)


def send_individual_emails(items):
    """Send one private email per recipient over a single mail connection.

    Each item must be a dict with keys: ``to``, ``subject``, and ``body``.
    Returns the number of emails sent successfully.
    """
    valid_items = [item for item in items if item.get("to")]
    if not valid_items:
        return 0

    from_email = getattr(settings, "DEFAULT_FROM_EMAIL", None)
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
