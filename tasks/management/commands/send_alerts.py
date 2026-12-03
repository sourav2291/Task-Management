from django.core.management.base import BaseCommand

from tasks.models import Ticket
from tasks.tickets import send_pending_emails, sync_tickets


class Command(BaseCommand):
    help = "Open tickets for due and overdue tasks and email them. Run on a schedule."

    def handle(self, *args, **options):
        sync_tickets()
        sent = send_pending_emails()
        unresolved = Ticket.objects.exclude(status=Ticket.Status.RESOLVED).count()
        self.stdout.write(f"Unresolved tickets: {unresolved}. Emails sent: {sent}.")
