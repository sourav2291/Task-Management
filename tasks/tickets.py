"""Alert tickets for tasks and projects that are due tomorrow, due today or overdue."""
import logging
from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.db.models import Q
from django.utils import timezone

from .models import Project, Task, Ticket
from .whatsapp import is_enabled, notify_ticket

logger = logging.getLogger(__name__)


def alert_kind(due_date, today):
    days = (due_date - today).days
    if days < 0:
        return Ticket.Kind.OVERDUE
    return Ticket.Kind.DUE_SOON if days else Ticket.Kind.DUE_TODAY


def sync_tickets(project_id=None):
    """Open the alerts that should exist and resolve the ones that no longer apply.

    Covers everything, or one project and its tasks when project_id is given.
    """
    today = timezone.localdate()
    tasks = Task.objects.exclude(status=Task.Status.DONE)
    projects = Project.objects.unfinished()
    tickets = Ticket.objects.unresolved()
    if project_id is not None:
        tasks = tasks.filter(project_id=project_id)
        projects = projects.filter(pk=project_id)
        tickets = tickets.filter(Q(project_id=project_id) | Q(task__project_id=project_id))

    soon = today + timedelta(days=1)
    expected = {
        (task_id, None, alert_kind(due, today), due)
        for task_id, due in tasks.filter(due_date__lte=soon).values_list("pk", "due_date")
    } | {
        (None, pk, alert_kind(due, today), due)
        for pk, due in projects.filter(due_date__lte=soon).values_list("pk", "due_date")
    }
    current = {(t.task_id, t.project_id, t.kind, t.due_date): t.pk for t in tickets}

    stale = [pk for key, pk in current.items() if key not in expected]
    Ticket.objects.filter(pk__in=stale).update(
        status=Ticket.Status.RESOLVED, resolved_at=timezone.now()
    )
    for task_id, alert_project_id, kind, due_date in expected - current.keys():
        Ticket.objects.update_or_create(  # reopens the ticket if the work was reopened
            task_id=task_id, project_id=alert_project_id, kind=kind, due_date=due_date,
            defaults={"status": Ticket.Status.OPEN, "resolved_at": None},
        )


def send_pending_emails():
    """Email each open ticket once, to the person responsible and the project owner."""
    sent = 0
    pending = Ticket.objects.filter(status=Ticket.Status.OPEN, emailed_at=None)
    for ticket in pending.select_related(
        "task__project__owner", "task__assignee", "project__owner"
    ):
        responsible = ticket.responsible
        people = [responsible, ticket.owner]
        recipients = sorted({p.email for p in people if p and p.is_active and p.email})
        if not recipients:
            continue
        try:
            send_mail(
                f"[Ticket #{ticket.pk}] {ticket.get_kind_display()}: {ticket.subject}",
                f"{'Task' if ticket.task else 'Project'}: {ticket.subject}\n"
                f"Responsible: {responsible.username if responsible else 'nobody'}\n"
                f"Due date: {ticket.due_date}\n\n"
                f"View your tickets: {settings.SITE_URL}/tickets/\n",
                None,
                recipients,
            )
        except OSError:  # includes SMTP errors; retried on the next run
            logger.exception("Could not email ticket %s", ticket.pk)
            continue
        ticket.emailed_at = timezone.now()
        ticket.save(update_fields=["emailed_at"])
        sent += 1
    return sent


def send_pending_whatsapp():
    """Message each open ticket once. Failed messages are retried on the next run."""
    if not is_enabled():
        return 0
    sent = 0
    pending = Ticket.objects.filter(status=Ticket.Status.OPEN, whatsapp_at=None)
    for ticket in pending.select_related(
        "task__project__owner__employee", "task__assignee__employee", "project__owner__employee"
    ):
        if notify_ticket(ticket):
            ticket.whatsapp_at = timezone.now()
            ticket.save(update_fields=["whatsapp_at"])
            sent += 1
    return sent
