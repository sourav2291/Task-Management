from django.conf import settings
from django.db import models
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.utils import timezone


class Employee(models.Model):
    """Work profile of a user. Created automatically for every account."""

    class Role(models.TextChoices):
        EMPLOYEE = "employee", "Employee"
        MANAGER = "manager", "Manager"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="employee"
    )
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.EMPLOYEE)
    department = models.CharField(max_length=100, blank=True)
    job_title = models.CharField(max_length=100, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    external_id = models.CharField(
        "ERP employee ID", max_length=50, blank=True, db_index=True,
        help_text="This person's ID in your ERP or HR system, used to match records.",
    )
    can_assign_tasks = models.BooleanField(
        "can create projects and assign tasks", default=False,
        help_text="Only an administrator can change this.",
    )
    approved_at = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        ordering = ["user__username"]

    def __str__(self):
        return f"{self.code} {person_label(self.user)}"

    @property
    def code(self):
        return f"EMP{self.user_id:04d}"

    @property
    def status(self):
        if self.user.is_active:
            return "Active"
        return "Deactivated" if self.approved_at else "Pending approval"


def person_label(user):
    name = user.get_full_name()
    return f"{name} ({user.username})" if name else user.username


def is_manager(user):
    if not user.is_authenticated:
        return False
    return user.is_superuser or user.employee.role == Employee.Role.MANAGER


def can_assign(user):
    """Administrators can always assign work; others need their permission."""
    return user.is_superuser or user.employee.can_assign_tasks


def can_edit_project(user, project):
    """Administrators edit every project; permitted employees edit their own."""
    return user.is_superuser or (project.owner_id == user.id and can_assign(user))


def can_manage(manager, employee):
    """Managers manage employees; only a superuser manages managers and superusers."""
    if manager.pk == employee.user_id:
        return False
    if manager.is_superuser:
        return True
    return (
        is_manager(manager)
        and employee.role == Employee.Role.EMPLOYEE
        and not employee.user.is_superuser
    )


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def create_profile(instance, created, raw, **kwargs):
    if created and not raw:
        Employee.objects.create(
            user=instance, approved_at=timezone.now() if instance.is_active else None
        )
