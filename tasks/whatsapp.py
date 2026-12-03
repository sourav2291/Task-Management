"""WhatsApp messages through Meta's Cloud API. Off until the keys are set in .env.

WhatsApp only lets a business start a conversation with an approved template, so each
message is a template name plus the values for its {{1}}, {{2}}... placeholders.
"""
import json
import logging
import urllib.error
import urllib.request
from http.client import HTTPException

from django.conf import settings

from employees.models import whatsapp_number

logger = logging.getLogger(__name__)


class WhatsAppError(Exception):
    pass


def is_enabled():
    return bool(settings.WHATSAPP_TOKEN and settings.WHATSAPP_PHONE_NUMBER_ID)


def send_template(number, template, values=(), language=None):
    """Send one template message. Raises WhatsAppError if Meta does not accept it."""
    message = {"name": template, "language": {"code": language or settings.WHATSAPP_LANGUAGE}}
    if values:
        # Line breaks and repeated spaces are not allowed in template values.
        texts = [" ".join(str(value).split())[:200] or "-" for value in values]
        message["components"] = [
            {"type": "body", "parameters": [{"type": "text", "text": text} for text in texts]}
        ]
    request = urllib.request.Request(
        f"https://graph.facebook.com/{settings.WHATSAPP_API_VERSION}"
        f"/{settings.WHATSAPP_PHONE_NUMBER_ID}/messages",
        json.dumps(
            {
                "messaging_product": "whatsapp",
                "to": number,
                "type": "template",
                "template": message,
            }
        ).encode(),
        {
            "Authorization": f"Bearer {settings.WHATSAPP_TOKEN}",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            response.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode(errors="replace")[:500]
        raise WhatsAppError(f"HTTP {exc.code}: {detail}") from exc
    except (OSError, HTTPException) as exc:
        raise WhatsAppError(str(exc)) from exc


def notify(user, template, values):
    """Message an active employee who agreed to it. Returns whether Meta accepted it."""
    if not (is_enabled() and user and user.is_active and user.employee.whatsapp_opt_in):
        return False
    number = whatsapp_number(user.employee.phone)
    if not number:
        return False
    try:
        send_template(number, template, [user.get_full_name() or user.username, *values])
    except WhatsAppError as exc:  # never stop the app because a message failed
        logger.error("WhatsApp message to user %s failed: %s", user.pk, exc)
        return False
    return True


def date_text(value):
    return f"{value:%d %b %Y}" if value else "No due date"


def notify_assigned(task):
    return notify(
        task.assignee, settings.WHATSAPP_ASSIGNED_TEMPLATE, [task.title, date_text(task.due_date)]
    )


def notify_ticket(ticket):
    """Goes to the person responsible, or to the project owner if nobody is assigned."""
    return notify(
        ticket.responsible or ticket.owner,
        settings.WHATSAPP_ALERT_TEMPLATE,
        [ticket.subject, ticket.get_kind_display(), date_text(ticket.due_date)],
    )
