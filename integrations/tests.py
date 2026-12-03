import re
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APITestCase

from tasks.models import Project, Task

from .models import ApiClient

User = get_user_model()
BASE = "/api/integration/"


class IntegrationTests(APITestCase):
    def setUp(self):
        self.system = ApiClient(name="ERP")
        self.key = self.system.set_new_key()
        self.system.save()
        self.user = User.objects.create_user("asha", password="x")
        self.user.employee.external_id = "ERP-7"
        self.user.employee.save()
        project = Project.objects.create(name="P", owner=self.user)
        Task.objects.create(
            project=project, title="Late", assignee=self.user,
            due_date=timezone.localdate() - timedelta(1),
        )
        Task.objects.create(project=project, title="Unassigned")

    def get(self, path, **kwargs):
        return self.client.get(BASE + path, headers={"X-API-Key": self.key}, **kwargs)

    def test_key_required(self):
        self.assertEqual(self.client.get(BASE + "tasks/").status_code, 401)
        self.client.force_login(self.user)  # an ordinary login is not enough
        self.assertEqual(self.client.get(BASE + "tasks/").status_code, 401)
        self.assertEqual(self.get("tasks/").status_code, 200)
        ApiClient.objects.update(is_active=False)
        self.assertEqual(self.get("tasks/").status_code, 401)

    def test_key_only_works_for_integration_api(self):
        response = self.client.get("/api/tasks/", headers={"X-API-Key": self.key})
        self.assertEqual(response.status_code, 401)

    def test_read_only(self):
        response = self.client.post(BASE + "tasks/", {}, headers={"X-API-Key": self.key})
        self.assertEqual(response.status_code, 405)

    def test_data(self):
        employee = self.get("employees/?external_id=ERP-7").data["results"][0]
        self.assertEqual((employee["total_tasks"], employee["overdue_tasks"]), (1, 1))
        self.assertEqual(self.get("tasks/").data["count"], 2)
        task = self.get("tasks/?external_id=ERP-7").data["results"][0]
        self.assertEqual((task["title"], task["is_overdue"]), ("Late", True))
        self.assertIsNone(self.get("tasks/").data["results"][1]["external_id"])
        ticket = self.get("tickets/?status=open").data["results"][0]
        self.assertEqual((ticket["kind"], ticket["external_id"]), ("overdue", "ERP-7"))
        Project.objects.create(name="Late project", owner=self.user, due_date=timezone.localdate())
        tickets = self.get("tickets/?external_id=ERP-7").data["results"]
        self.assertEqual([t["project_name"] for t in tickets], [None, "Late project"])
        self.assertEqual(self.get("tasks/?updated_since=2999-01-01T00:00:00Z").data["count"], 0)

    def test_admin_shows_working_key_once(self):
        self.client.force_login(User.objects.create_superuser("root", password="x"))
        response = self.client.post(
            "/admin/integrations/apiclient/add/", {"name": "Site", "is_active": "on"}, follow=True
        )
        self.key = re.search(r"tm_[\w-]+", response.content.decode())[0]
        self.assertEqual(self.get("employees/").status_code, 200)
        page = self.client.get("/admin/integrations/apiclient/")
        self.assertNotContains(page, self.key)
