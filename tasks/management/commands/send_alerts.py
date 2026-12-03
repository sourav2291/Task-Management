from django.core.management.base import BaseCommand

from tasks.models import Ticket
from tasks.tickets import send_pending_emails, send_pending_whatsapp, sync_tickets


class Command(BaseCommand):
    help = "Open tickets for due and overdue tasks and send them by email and WhatsApp. Run on a schedule."

    def handle(self, *args, **options):
        sync_tickets()
        sent = send_pending_emails()
        messages = send_pending_whatsapp()
        unresolved = Ticket.objects.exclude(status=Ticket.Status.RESOLVED).count()
        self.stdout.write(
            f"Unresolved tickets: {unresolved}. Emails sent: {sent}. WhatsApp sent: {messages}."
        )
