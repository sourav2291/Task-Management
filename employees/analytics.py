from django.contrib.auth import get_user_model
from django.db.models import Count, F, Q
from django.utils import timezone

from tasks.models import Task, Ticket

from .models import Employee


def employee_stats():
    """Approved employees annotated with their task numbers."""
    done = Q(assigned_tasks__status=Task.Status.DONE)
    has_result = done & Q(
        assigned_tasks__due_date__isnull=False, assigned_tasks__completed_on__isnull=False
    )
    return (
        get_user_model()
        .objects.filter(employee__approved_at__isnull=False)
        .select_related("employee")
        .annotate(
            total_tasks=Count("assigned_tasks"),
            done_tasks=Count("assigned_tasks", filter=done),
            in_progress_tasks=Count(
                "assigned_tasks", filter=Q(assigned_tasks__status=Task.Status.IN_PROGRESS)
            ),
            overdue_tasks=Count(
                "assigned_tasks",
                filter=Q(assigned_tasks__due_date__lt=timezone.localdate()) & ~done,
            ),
            dated_done_tasks=Count("assigned_tasks", filter=has_result),
            on_time_tasks=Count(
                "assigned_tasks",
                filter=has_result
                & Q(assigned_tasks__completed_on__lte=F("assigned_tasks__due_date")),
            ),
        )
        .order_by("username")
    )


def rates(user):
    """Percentages for a user from employee_stats(); None when there is nothing to measure."""
    return {
        "completion_rate": (
            user.done_tasks * 100 // user.total_tasks if user.total_tasks else None
        ),
        "on_time_rate": (
            user.on_time_tasks * 100 // user.dated_done_tasks if user.dated_done_tasks else None
        ),
    }


def organisation_overview():
    """Company-wide numbers for the administrator and manager dashboards."""
    people = list(employee_stats().filter(is_active=True))
    for user in people:
        user.open_tasks = user.total_tasks - user.done_tasks
    busiest = sorted(people, key=lambda u: (-u.open_tasks, -u.overdue_tasks, u.username))[:6]
    unfinished = Task.objects.exclude(status=Task.Status.DONE)
    counts = dict(Task.objects.order_by().values_list("status").annotate(Count("id")))
    return {
        "employees": len(people),
        "pending": Employee.objects.filter(approved_at=None).select_related("user"),
        "open_tasks": unfinished.count(),
        "open_list": unfinished.select_related("project", "assignee").prefetch_related("files").order_by(
            F("due_date").asc(nulls_last=True), "-priority"
        )[:10],
        "unassigned": unfinished.filter(assignee=None).count(),
        "overdue": unfinished.filter(due_date__lt=timezone.localdate()).count(),
        "tickets": Ticket.objects.exclude(status=Ticket.Status.RESOLVED).count(),
        "total_tasks": sum(counts.values()),
        "statuses": [(label, counts.get(value, 0)) for value, label in Task.Status.choices],
        "busiest": [user for user in busiest if user.open_tasks],
    }
