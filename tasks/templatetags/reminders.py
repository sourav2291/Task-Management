from django import template
from django.db.models import F
from django.utils import timezone

from employees.models import can_assign
from tasks.models import Project, Task, Ticket
from tasks.tickets import sync_tickets

register = template.Library()


@register.simple_tag(takes_context=True)
def my_reminder(context):
    """Reminder data for the page. `show` is true once after login and once each day."""
    request = context["request"]
    user = request.user
    today = timezone.localdate().isoformat()
    by_date = F("due_date").asc(nulls_last=True)
    open_tasks = Task.objects.exclude(status=Task.Status.DONE)
    my_tasks = open_tasks.filter(assignee=user)

    new_day = request.session.get("reminded_on") != today
    if new_day:
        request.session["reminded_on"] = today
        sync_tickets()
    alerts = Ticket.objects.visible_to(user).unresolved().count()
    data = {"count": my_tasks.count(), "alerts": alerts, "show": False}
    if new_day:
        projects = Project.objects.unfinished().filter(owner=user, due_date__isnull=False)
        undated = 0
        if can_assign(user):
            undated = open_tasks.visible_to(user).filter(due_date=None).count()
        data.update(
            tasks=my_tasks.order_by(by_date, "-priority"),
            projects=projects.order_by("due_date"),
            undated=undated,
        )
        data["show"] = bool(data["count"] or alerts or undated or projects.exists())
    return data
