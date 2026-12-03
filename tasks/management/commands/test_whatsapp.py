from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from employees.models import whatsapp_number
from tasks.whatsapp import WhatsAppError, is_enabled, send_template


class Command(BaseCommand):
    help = "Send one WhatsApp test message to check the settings in .env."

    def add_arguments(self, parser):
        parser.add_argument("phone", help="for example +919876543210")
        parser.add_argument(
            "--template", choices=["hello", "assigned", "alert"], default="hello",
            help="hello is Meta's sample and works only from its free test number",
        )

    def handle(self, *args, phone, template, **options):
        if not is_enabled():
            raise CommandError("Set WHATSAPP_TOKEN and WHATSAPP_PHONE_NUMBER_ID in .env first.")
        number = whatsapp_number(phone)
        if not number:
            raise CommandError("That is not a valid phone number.")
        message = {
            "hello": ("hello_world", [], "en_US"),
            "assigned": (
                settings.WHATSAPP_ASSIGNED_TEMPLATE, ["Test", "Sample task", "01 Jan 2030"],
            ),
            "alert": (
                settings.WHATSAPP_ALERT_TEMPLATE,
                ["Test", "Sample task", "Due tomorrow", "01 Jan 2030"],
            ),
        }[template]
        try:
            send_template(number, *message)
        except WhatsAppError as exc:
            raise CommandError(f"Meta did not accept the message. {exc}")
        self.stdout.write("Accepted by Meta. Check the phone.")
