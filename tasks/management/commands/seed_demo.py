from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from tasks.models import Project, Task

PASSWORD = "demo-pass-123"


class Command(BaseCommand):
    help = "Create demo users (alice, bob) and a sample project. Development only."

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("seed_demo uses a publicly known password; it needs DEBUG=True.")
        users = []
        for username in ("alice", "bob"):
            user, created = get_user_model().objects.get_or_create(
                username=username, defaults={"email": f"{username}@example.com"}
            )
            if created:
                user.set_password(PASSWORD)
                user.save()
            users.append(user)
        alice, bob = users
        alice.employee.can_assign_tasks = True
        alice.employee.save()

        today = timezone.localdate()
        project, created = Project.objects.get_or_create(
            name="Website redesign",
            owner=alice,
            defaults={
                "description": "Refresh the company website.",
                "start_date": today,
                "due_date": today + timedelta(days=30),
            },
        )
        if created:
            project.members.add(bob)
            status, priority = Task.Status, Task.Priority
            for title, assignee, task_status, task_priority, days in [
                ("Collect requirements", alice, status.DONE, priority.HIGH, 1),
                ("Design home page", bob, status.IN_PROGRESS, priority.HIGH, 5),
                ("Build contact form", bob, status.TODO, priority.MEDIUM, 10),
                ("Write launch post", None, status.TODO, priority.LOW, 25),
            ]:
                Task.objects.create(
                    project=project,
                    title=title,
                    assignee=assignee,
                    status=task_status,
                    priority=task_priority,
                    due_date=today + timedelta(days=days),
                )
        self.stdout.write(self.style.SUCCESS(f"Demo users: alice, bob (password: {PASSWORD})"))
