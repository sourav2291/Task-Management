import uuid
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.signals import user_logged_in
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models import Count, Exists, OuterRef, Q
from django.db.models.signals import m2m_changed, post_delete, post_save, pre_save
from django.dispatch import receiver
from django.urls import reverse
from django.utils import timezone

from employees.models import is_manager


class DueNoteMixin:
    @property
    def due_note(self):
        if not self.due_date:
            return "No due date"
        days = (self.due_date - timezone.localdate()).days
        if days == 0:
            return "Due today"
        if days == 1:
            return "Due tomorrow"
        if days > 1:
            return f"Due in {days} days"
        return f"Overdue by {-days} day{'s' if days < -1 else ''}"


class ProjectQuerySet(models.QuerySet):
    def visible_to(self, user):
        """Projects the user owns or is a member of. Managers can view all of them."""
        if is_manager(user):
            return self.all()
        joined = Project.members.through.objects.filter(user=user).values("project_id")
        return self.filter(Q(owner=user) | Q(pk__in=joined))

    def unfinished(self):
        """Projects that have no tasks yet or still have an open one."""
        tasks = Task.objects.filter(project=OuterRef("pk"))
        return self.filter(~Exists(tasks) | Exists(tasks.exclude(status=Task.Status.DONE)))

    def with_counts(self):
        return self.annotate(
            total_tasks=Count("tasks"),
            done_tasks=Count("tasks", filter=Q(tasks__status=Task.Status.DONE)),
        )


class Project(DueNoteMixin, models.Model):
    name = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="owned_projects"
    )
    members = models.ManyToManyField(
        settings.AUTH_USER_MODEL, blank=True, related_name="joined_projects"
    )
    start_date = models.DateField(null=True, blank=True)
    due_date = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = ProjectQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("project_detail", args=[self.pk])

    def clean(self):
        if self.start_date and self.due_date and self.due_date < self.start_date:
            raise ValidationError({"due_date": "Due date cannot be before the start date."})

    @property
    def team(self):
        """Everyone who can be assigned a task: the owner plus the members."""
        member_ids = Project.members.through.objects.filter(project=self).values("user_id")
        return get_user_model().objects.filter(
            Q(pk=self.owner_id) | Q(pk__in=member_ids)
        ).order_by("username")

    @property
    def progress(self):
        """Percentage of tasks done. Uses with_counts() values when present."""
        if hasattr(self, "total_tasks"):
            total, done = self.total_tasks, self.done_tasks
        else:
            total = self.tasks.count()
            done = self.tasks.filter(status=Task.Status.DONE).count()
        return done * 100 // total if total else 0


class TaskQuerySet(models.QuerySet):
    def visible_to(self, user):
        """Managers see every task; others see their own and those in projects they own."""
        if is_manager(user):
            return self.all()
        return self.filter(Q(assignee=user) | Q(project__owner=user))


class Task(DueNoteMixin, models.Model):
    class Status(models.TextChoices):
        TODO = "todo", "To do"
        IN_PROGRESS = "in_progress", "In progress"
        DONE = "done", "Done"

    class Priority(models.IntegerChoices):
        LOW = 1, "Low"
        MEDIUM = 2, "Medium"
        HIGH = 3, "High"

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="tasks")
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_tasks",
    )
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.TODO, db_index=True
    )
    priority = models.PositiveSmallIntegerField(
        choices=Priority.choices, default=Priority.MEDIUM
    )
    due_date = models.DateField(null=True, blank=True)
    completed_on = models.DateField(null=True, blank=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = TaskQuerySet.as_manager()

    class Meta:
        ordering = ["-priority", "due_date", "id"]

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        if self.status != self.Status.DONE:
            self.completed_on = None
        elif self.completed_on is None:
            self.completed_on = timezone.localdate()
        if kwargs.get("update_fields") is not None:
            kwargs["update_fields"] = {*kwargs["update_fields"], "completed_on"}
        super().save(*args, **kwargs)

    def clean(self):
        """Rules shared by the web forms, the admin and the API."""
        errors = {}
        # The web form sets adds_member because it adds the assignee to the project.
        if self.project_id and self.assignee_id and not getattr(self, "adds_member", False):
            if not self.project.team.filter(pk=self.assignee_id).exists():
                errors["assignee"] = "The assignee must be the project owner or a member."
        if self._state.adding and self.due_date and self.due_date < timezone.localdate():
            errors["due_date"] = "Due date cannot be in the past."
        if errors:
            raise ValidationError(errors)

    @property
    def is_closed(self):
        return self.status == self.Status.DONE

    @property
    def is_overdue(self):
        return bool(
            self.due_date
            and self.status != self.Status.DONE
            and self.due_date < timezone.localdate()
        )


def task_file_path(instance, filename):
    """Store under a random name; the original one is kept in TaskFile.name."""
    return f"task_files/{uuid.uuid4().hex}{Path(filename).suffix.lower()}"


class TaskFile(models.Model):
    """A PDF or Excel file attached to a task. Served only through task_file_download."""

    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="files")
    file = models.FileField(upload_to=task_file_path)
    name = models.CharField(max_length=255, editable=False)
    size = models.PositiveIntegerField(editable=False)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+"
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-uploaded_at", "-id"]

    def __str__(self):
        return self.name


class TicketQuerySet(models.QuerySet):
    def unresolved(self):
        return self.exclude(status=Ticket.Status.RESOLVED)

    def visible_to(self, user):
        """Managers see every ticket; others see those for their tasks and their projects."""
        if is_manager(user):
            return self.all()
        return self.filter(
            Q(task__assignee=user) | Q(task__project__owner=user) | Q(project__owner=user)
        )


class Ticket(models.Model):
    """A due-date alert for either a task or a project (exactly one of them is set)."""

    class Kind(models.TextChoices):
        DUE_SOON = "due_soon", "Due tomorrow"
        DUE_TODAY = "due_today", "Due today"
        OVERDUE = "overdue", "Overdue"

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        ACKNOWLEDGED = "acknowledged", "Acknowledged"
        RESOLVED = "resolved", "Resolved"

    task = models.ForeignKey(
        Task, on_delete=models.CASCADE, null=True, blank=True, related_name="tickets"
    )
    project = models.ForeignKey(
        Project, on_delete=models.CASCADE, null=True, blank=True, related_name="tickets"
    )
    kind = models.CharField(max_length=20, choices=Kind.choices)
    due_date = models.DateField()
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.OPEN, db_index=True
    )
    response = models.TextField("reason or update", blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    emailed_at = models.DateTimeField(null=True, blank=True, editable=False)
    whatsapp_at = models.DateTimeField(null=True, blank=True, editable=False)
    resolved_at = models.DateTimeField(null=True, blank=True, editable=False)

    objects = TicketQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["task", "kind", "due_date"], name="one_ticket_per_due_date"
            ),
            models.UniqueConstraint(
                fields=["project", "kind", "due_date"], name="one_project_ticket_per_due_date"
            ),
        ]

    def __str__(self):
        return f"#{self.pk} {self.get_kind_display()}: {self.subject}"

    @property
    def subject(self):
        return self.task or self.project

    @property
    def owner(self):
        return (self.project or self.task.project).owner

    @property
    def responsible(self):
        """The task's assignee, or the owner for a project alert."""
        return self.task.assignee if self.task else self.project.owner

    def can_respond(self, user):
        return user in (self.owner, self.responsible)


@receiver(user_logged_in)
def remind_after_login(request, **kwargs):
    """Refresh all alerts, and show the reminder again (see templatetags/reminders.py)."""
    from .tickets import sync_tickets

    request.session.pop("reminded_on", None)
    sync_tickets()


@receiver(pre_save, sender=Task)
def note_new_assignee(instance, raw, update_fields, **kwargs):
    instance.newly_assigned = bool(
        not raw
        and instance.assignee_id
        and not instance.is_closed
        and (update_fields is None or {"assignee", "assignee_id"} & set(update_fields))
        and not Task.objects.filter(pk=instance.pk, assignee_id=instance.assignee_id).exists()
    )


@receiver(post_save, sender=Task)
def task_saved(instance, raw, **kwargs):
    if not raw:
        from .tickets import sync_tickets
        from .whatsapp import notify_assigned

        sync_tickets(project_id=instance.project_id)
        if instance.newly_assigned:
            transaction.on_commit(lambda: notify_assigned(instance))


@receiver(post_delete, sender=Task)
def task_deleted(instance, origin, **kwargs):
    # When the whole project is being deleted, a new alert for it would block the deletion.
    if getattr(origin, "model", type(origin)) is Task:
        from .tickets import sync_tickets

        sync_tickets(project_id=instance.project_id)


@receiver(post_delete, sender=TaskFile)
def remove_stored_file(instance, **kwargs):
    """Also covers files whose task or project is deleted."""
    stored = instance.file
    transaction.on_commit(lambda: stored.storage.delete(stored.name))


@receiver(post_save, sender=Project)
def project_saved(instance, raw, **kwargs):
    if not raw:
        from .tickets import sync_tickets

        sync_tickets(project_id=instance.pk)


@receiver(m2m_changed, sender=Project.members.through)
def unassign_removed_members(instance, action, reverse, **kwargs):
    """Someone removed from a project should not keep tasks in it."""
    if action in ("post_remove", "post_clear") and not reverse:
        instance.tasks.exclude(assignee__in=instance.team).update(
            assignee=None, updated_at=timezone.now()
        )
