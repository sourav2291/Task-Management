from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from tasks.models import Project, Task

from .analytics import employee_stats, rates

User = get_user_model()
PASSWORD = "s3cret-pass!"


def form_data(**extra):
    return {
        "first_name": "Asha", "last_name": "Rao", "email": "asha@example.com",
        "department": "Sales", "job_title": "Executive", "username": "asha",
        "password1": PASSWORD, "password2": PASSWORD, **extra,
    }


class EmployeeTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("boss", password=PASSWORD)
        self.manager = User.objects.create_user("manager", password=PASSWORD)
        self.manager.employee.role = "manager"
        self.manager.employee.save()
        self.worker = User.objects.create_user("worker", password=PASSWORD)

    def test_registration_needs_approval(self):
        self.client.post("/signup/", form_data(role="manager", is_superuser="1"))
        user = User.objects.get(username="asha")
        self.assertEqual(user.employee.status, "Pending approval")
        self.assertEqual(user.employee.department, "Sales")
        self.assertEqual(user.employee.role, "employee")
        self.assertFalse(user.is_superuser)
        self.assertFalse(self.client.login(username="asha", password=PASSWORD))

        self.client.force_login(self.manager)
        self.assertContains(self.client.get("/employees/"), "Approve")
        self.client.post(f"/employees/{user.employee.pk}/active/", {"active": "1"})
        self.client.logout()
        self.assertTrue(self.client.login(username="asha", password=PASSWORD))

    def test_manager_registers_active_employee(self):
        self.client.force_login(self.manager)
        self.client.post("/employees/new/", form_data())
        self.assertTrue(User.objects.get(username="asha").is_active)

    def test_employees_are_kept_out(self):
        self.client.force_login(self.worker)
        for url in ("/employees/", "/employees/new/", "/analytics/"):
            self.assertEqual(self.client.get(url).status_code, 403, url)

    def test_manager_limits(self):
        self.client.force_login(self.manager)
        for user in (self.admin, self.manager):
            url = f"/employees/{user.employee.pk}/"
            self.assertEqual(self.client.post(url + "active/", {"active": "0"}).status_code, 403)
            self.assertEqual(self.client.get(url + "edit/").status_code, 403)
        self.client.post(
            f"/employees/{self.worker.employee.pk}/edit/", {"role": "manager", "department": "IT", "can_assign_tasks": "on"}
        )
        self.worker.employee.refresh_from_db()
        self.assertEqual(self.worker.employee.department, "IT")
        self.assertEqual(self.worker.employee.role, "employee")
        self.assertFalse(self.worker.employee.can_assign_tasks)

    def test_admin_grants_permission_to_assign(self):
        self.client.force_login(self.admin)
        self.client.post(
            f"/employees/{self.worker.employee.pk}/edit/",
            {"role": "employee", "can_assign_tasks": "on"},
        )
        self.client.force_login(self.worker)
        self.assertEqual(self.client.get("/projects/new/").status_code, 200)

    def test_manager_views_but_cannot_edit_other_projects(self):
        project = Project.objects.create(name="P", owner=self.worker)
        self.client.force_login(self.manager)
        self.assertEqual(self.client.get(f"/projects/{project.pk}/").status_code, 200)
        self.assertEqual(self.client.get(f"/projects/{project.pk}/edit/").status_code, 403)

    def test_analytics(self):
        project = Project.objects.create(name="P", owner=self.worker)
        today = timezone.localdate()
        for status, days in [("done", 1), ("done", -1), ("todo", -1), ("in_progress", 1)]:
            Task.objects.create(
                project=project, title="T", assignee=self.worker, status=status,
                due_date=today + timedelta(days),
            )
        stats = employee_stats().get(username="worker")
        self.assertEqual(
            (stats.total_tasks, stats.done_tasks, stats.in_progress_tasks, stats.overdue_tasks),
            (4, 2, 1, 1),
        )
        self.assertEqual(rates(stats), {"completion_rate": 50, "on_time_rate": 50})
        self.client.force_login(self.manager)
        self.assertContains(self.client.get("/analytics/"), "50%")

    def test_admin_can_delete_user(self):
        self.client.force_login(self.admin)
        self.client.post(f"/admin/auth/user/{self.worker.pk}/delete/", {"post": "yes"})
        self.assertFalse(User.objects.filter(username="worker").exists())
