import io
import json
import tempfile
import urllib.error
import zipfile
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from employees.models import whatsapp_number

from .models import Project, Task, TaskFile, Ticket
from .tickets import sync_tickets

User = get_user_model()


class Fixtures:
    def setUp(self):
        self.owner, self.member, self.outsider = (
            User.objects.create_user(name, password="s3cret-pass!")
            for name in ("owner", "member", "outsider")
        )
        self.owner.employee.can_assign_tasks = True
        self.owner.employee.save()
        self.project = Project.objects.create(name="P", owner=self.owner)
        self.project.members.add(self.member)
        self.task = Task.objects.create(project=self.project, title="T", assignee=self.member)
        self.today = timezone.localdate()


class ModelTests(Fixtures, TestCase):
    def test_progress(self):
        Task.objects.create(project=self.project, title="T2", status="done")
        self.assertEqual(self.project.progress, 50)
        self.assertEqual(Project.objects.with_counts().get().progress, 50)
        self.assertEqual(Project.objects.create(name="Empty", owner=self.owner).progress, 0)

    def test_removed_member_is_unassigned(self):
        owner_task = Task.objects.create(project=self.project, title="Mine", assignee=self.owner)
        self.project.members.set([])
        self.task.refresh_from_db()
        owner_task.refresh_from_db()
        self.assertIsNone(self.task.assignee)
        self.assertEqual(owner_task.assignee, self.owner)


class TicketTests(Fixtures, TestCase):
    def make_due(self, days):
        self.task.due_date = self.today + timedelta(days)
        self.task.save()

    def unresolved(self):
        return list(
            Ticket.objects.exclude(status="resolved").values_list("kind", flat=True)
        )

    def test_lifecycle(self):
        self.make_due(2)
        self.assertEqual(self.unresolved(), [])
        self.make_due(1)
        self.assertEqual(self.unresolved(), ["due_soon"])
        self.make_due(0)
        self.assertEqual(self.unresolved(), ["due_today"])
        self.make_due(-1)
        self.assertEqual(self.unresolved(), ["overdue"])
        self.task.status = "done"
        self.task.save(update_fields=["status"])
        self.task.refresh_from_db()
        self.assertEqual(self.task.completed_on, self.today)
        self.assertEqual(self.unresolved(), [])
        self.task.status = "todo"
        self.task.save()
        self.assertIsNone(self.task.completed_on)
        self.assertEqual(self.unresolved(), ["overdue"])

    def test_schedule_replaces_due_today_with_overdue(self):
        yesterday = self.today - timedelta(1)
        Task.objects.filter(pk=self.task.pk).update(due_date=yesterday)
        Ticket.objects.create(task=self.task, kind="due_today", due_date=yesterday)
        sync_tickets()
        self.assertEqual(self.unresolved(), ["overdue"])

    def test_project_alerts(self):
        self.project.due_date = self.today
        self.project.save()
        ticket = Ticket.objects.get()
        self.assertEqual((ticket.project, ticket.kind), (self.project, "due_today"))
        self.client.force_login(self.member)
        self.assertEqual(self.client.get(f"/tickets/{ticket.pk}/respond/").status_code, 404)
        self.client.force_login(self.owner)
        page = self.client.get("/")
        self.assertContains(page, "reminder-title")
        self.assertContains(page, "Due today")
        self.assertContains(self.client.get("/tickets/"), "Respond")
        self.client.post(f"/tickets/{ticket.pk}/respond/", {"response": "On it"})
        User.objects.filter(pk=self.owner.pk).update(email="o@example.com")
        self.task.status = "done"
        self.task.save()
        self.assertEqual(self.unresolved(), [])
        self.task.delete()
        self.assertEqual(self.unresolved(), ["due_today"])
        call_command("send_alerts", verbosity=0)
        self.assertEqual([m.to for m in mail.outbox], [["o@example.com"]])
        self.project.delete()
        self.assertEqual(Ticket.objects.count(), 0)

    def test_delete_due_project_that_has_tasks(self):
        self.project.due_date = self.today
        self.project.save()
        self.client.force_login(self.owner)
        self.client.post(f"/projects/{self.project.pk}/delete/")
        self.assertFalse(Project.objects.exists())
        self.assertFalse(Ticket.objects.exists())

    def test_login_raises_alerts_without_a_schedule(self):
        Task.objects.filter(pk=self.task.pk).update(due_date=self.today)
        self.client.force_login(self.outsider)
        self.assertEqual(self.unresolved(), ["due_today"])

    def test_reminder_returns_next_day_while_logged_in(self):
        self.client.force_login(self.member)
        self.assertContains(self.client.get("/"), "reminder-title")
        self.assertNotContains(self.client.get("/"), "reminder-title")
        session = self.client.session
        session["reminded_on"] = "2000-01-01"
        session.save()
        self.assertContains(self.client.get("/"), "reminder-title")

    def test_due_date_is_required_for_new_work(self):
        self.client.force_login(self.owner)
        for url in ("/projects/new/", "/tasks/assign/"):
            response = self.client.post(url, {"name": "X", "title": "X"})
            self.assertIn("due_date", response.context["form"].errors, url)

    def test_emails_sent_once(self):
        User.objects.filter(pk=self.member.pk).update(email="m@example.com")
        self.make_due(-1)
        call_command("send_alerts", verbosity=0)
        call_command("send_alerts", verbosity=0)
        self.assertEqual([m.to for m in mail.outbox], [["m@example.com"]])

    def test_respond_and_visibility(self):
        self.make_due(-1)
        url = f"/tickets/{Ticket.objects.get().pk}/respond/"
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertNotContains(self.client.get("/tickets/"), "Overdue")
        self.client.force_login(self.member)
        self.assertContains(self.client.get("/tickets/"), "Overdue")
        self.client.post(url, {"response": ""})
        self.assertEqual(Ticket.objects.get().status, "open")
        self.client.post(url, {"response": "Waiting for parts"})
        self.assertEqual(Ticket.objects.get().status, "acknowledged")


class WebTests(Fixtures, TestCase):
    def test_login_required(self):
        self.assertRedirects(self.client.get("/"), "/accounts/login/?next=/")

    def test_pages_render(self):
        self.client.force_login(self.owner)
        for url in [
            "/", "/projects/new/", f"/projects/{self.project.pk}/",
            f"/projects/{self.project.pk}/edit/", f"/projects/{self.project.pk}/delete/",
            f"/projects/{self.project.pk}/tasks/new/", f"/tasks/{self.task.pk}/edit/",
            f"/tasks/{self.task.pk}/delete/",
        ]:
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_create_project_and_task(self):
        self.client.force_login(self.owner)
        self.client.post("/projects/new/", {
            "name": "New", "members": [self.member.pk], "due_date": self.today,
        })
        project = Project.objects.get(name="New")
        self.assertEqual(project.owner, self.owner)
        self.assertEqual(list(project.members.all()), [self.member])
        self.client.post(f"/projects/{project.pk}/tasks/new/", {
            "title": "Do it", "assignee": self.member.pk, "status": "todo", "priority": 2,
            "due_date": self.today,
        })
        self.assertEqual(project.tasks.get().assignee, self.member)

    def test_form_validation(self):
        self.client.force_login(self.owner)
        response = self.client.post("/projects/new/", {
            "name": "Bad", "start_date": self.today, "due_date": self.today - timedelta(1),
        })
        self.assertContains(response, "cannot be before the start date")
        response = self.client.post(f"/projects/{self.project.pk}/tasks/new/", {
            "title": "Bad", "status": "todo", "priority": 2,
            "due_date": self.today - timedelta(1),
        })
        self.assertIn("due_date", response.context["form"].errors)

    def test_access_rules(self):
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(f"/projects/{self.project.pk}/").status_code, 404)
        self.client.force_login(self.member)
        self.assertEqual(self.client.get(f"/projects/{self.project.pk}/").status_code, 200)
        self.assertEqual(self.client.get(f"/projects/{self.project.pk}/edit/").status_code, 403)
        self.assertEqual(self.client.post(f"/tasks/{self.task.pk}/delete/").status_code, 403)

    def test_assignee_updates_status(self):
        self.client.force_login(self.member)
        self.client.post(f"/tasks/{self.task.pk}/status/", {"status": "done"})
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, "done")

    def test_admin_pages(self):
        self.client.force_login(User.objects.create_superuser("root", password="x"))
        for model, pk in (
            ("project", self.project.pk), ("task", self.task.pk)
        ):
            for path in ("", "add/", f"{pk}/change/"):
                url = f"/admin/tasks/{model}/{path}"
                self.assertEqual(self.client.get(url).status_code, 200, url)


class ApiTests(Fixtures, APITestCase):
    def setUp(self):
        super().setUp()
        self.url = f"/api/tasks/{self.task.pk}/"

    def test_token_auth(self):
        self.assertEqual(self.client.get("/api/tasks/").status_code, 401)
        token = self.client.post(
            "/api/auth/token/", {"username": "owner", "password": "s3cret-pass!"}
        ).data["token"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {token}")
        self.assertEqual(self.client.get("/api/tasks/").data["count"], 1)

    def test_owner_crud(self):
        self.client.force_authenticate(self.owner)
        project = self.client.post("/api/projects/", {"name": "A", "members": ["member"]})
        self.assertEqual(project.status_code, 201)
        self.assertEqual(project.data["owner"], "owner")
        task = self.client.post("/api/tasks/", {
            "project": project.data["id"], "title": "X", "assignee": "member",
        })
        self.assertEqual(task.status_code, 201)
        url = f"/api/tasks/{task.data['id']}/"
        self.assertEqual(self.client.patch(url, {"status": "done"}).status_code, 200)
        detail = self.client.get(f"/api/projects/{project.data['id']}/")
        self.assertEqual(detail.data["progress"], 100)
        self.assertEqual(self.client.delete(url).status_code, 204)

    def test_validation(self):
        self.client.force_authenticate(self.owner)
        response = self.client.post("/api/tasks/", {
            "project": self.project.pk, "title": "X", "assignee": "outsider",
            "due_date": self.today - timedelta(1),
        })
        self.assertEqual(response.status_code, 400)
        self.assertEqual(set(response.data), {"assignee", "due_date"})
        other = Project.objects.create(name="Other", owner=self.owner)
        self.assertEqual(self.client.patch(self.url, {"project": other.pk}).status_code, 400)

    def test_member_permissions(self):
        self.client.force_authenticate(self.member)
        self.assertEqual(self.client.patch(self.url, {"status": "done"}).status_code, 200)
        response = self.client.patch(self.url, {"status": "todo", "title": "Y"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.client.delete(self.url).status_code, 403)
        response = self.client.post("/api/tasks/", {"project": self.project.pk, "title": "X"})
        self.assertEqual(response.status_code, 403)
        response = self.client.patch(f"/api/projects/{self.project.pk}/", {"name": "Z"})
        self.assertEqual(response.status_code, 403)

    def test_outsider_sees_nothing(self):
        self.client.force_authenticate(self.outsider)
        self.assertEqual(self.client.get("/api/tasks/").data["count"], 0)
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_filters(self):
        Task.objects.create(project=self.project, title="Done one", status="done", priority=3)
        self.client.force_authenticate(self.owner)
        for query, count in [
            ("status=done", 1), ("priority=3", 1), ("assignee=member", 1),
            (f"project={self.project.pk}", 2), ("search=Done", 1),
        ]:
            self.assertEqual(self.client.get(f"/api/tasks/?{query}").data["count"], count, query)
        self.assertEqual(self.client.get("/api/tasks/?status=bogus").status_code, 400)


class LayoutTests(Fixtures, TestCase):
    def test_login_and_signup_show_forms(self):
        self.assertContains(self.client.get("/accounts/login/"), 'name="password"')
        self.assertContains(self.client.get("/signup/"), 'name="department"')

    def test_error_pages(self):
        self.client.force_login(self.member)
        response = self.client.get(f"/projects/{self.project.pk}/edit/")
        self.assertContains(response, "have access to this page", status_code=403)
        self.assertContains(self.client.get("/nope/"), "Page not found", status_code=404)

    def test_board_is_draggable_only_for_those_who_can_move_tasks(self):
        url = f"/projects/{self.project.pk}/"
        viewer = User.objects.create_user("viewer")
        self.project.members.add(viewer)
        for user, count in [(self.owner, 1), (self.member, 1), (viewer, 0)]:
            self.client.force_login(user)
            response = self.client.get(url)
            self.assertContains(response, 'data-status="in_progress"')
            self.assertContains(response, 'draggable="true"', count=count)


class AssignPermissionTests(Fixtures, APITestCase):
    def urls(self):
        return [
            "/projects/new/", f"/projects/{self.project.pk}/edit/",
            f"/projects/{self.project.pk}/tasks/new/", f"/tasks/{self.task.pk}/edit/",
        ]

    def test_owner_loses_control_without_permission(self):
        self.owner.employee.can_assign_tasks = False
        self.owner.employee.save()
        self.client.force_login(self.owner)
        for url in self.urls():
            self.assertEqual(self.client.get(url).status_code, 403, url)
        self.assertNotContains(self.client.get("/"), "New project")
        for url, data in [
            ("/api/projects/", {"name": "X"}),
            ("/api/tasks/", {"project": self.project.pk, "title": "X"}),
        ]:
            self.assertEqual(self.client.post(url, data).status_code, 403, url)
        response = self.client.patch(f"/api/tasks/{self.task.pk}/", {"assignee": "owner"})
        self.assertEqual(response.status_code, 403)

    def test_admin_manages_every_project(self):
        self.client.force_login(User.objects.create_superuser("root", password="x"))
        for url in self.urls():
            self.assertEqual(self.client.get(url).status_code, 200, url)
        response = self.client.post("/api/tasks/", {"project": self.project.pk, "title": "X"})
        self.assertEqual(response.status_code, 201)

    def test_overview_is_for_managers(self):
        self.client.force_login(self.member)
        self.assertNotContains(self.client.get("/"), "Company overview")
        self.client.force_login(User.objects.create_superuser("root", password="x"))
        self.assertContains(self.client.get("/"), "Company overview")
        self.assertContains(self.client.get("/admin/"), "Company overview")

    def test_admin_lists_everyday_sections_first(self):
        self.client.force_login(User.objects.create_superuser("root", password="x"))
        response = self.client.get("/admin/")
        self.assertContains(response, 'id="nav-sidebar"')
        labels = [app["app_label"] for app in response.context["app_list"]]
        self.assertEqual(labels, ["tasks", "employees", "auth", "integrations", "authtoken"])


class AssignAndRemindTests(Fixtures, TestCase):
    def assign(self, **extra):
        return self.client.post("/tasks/assign/", {
            "title": "Call client", "project": self.project.pk, "assignee": self.outsider.pk,
            "priority": 3, "due_date": self.today + timedelta(1), **extra,
        })

    def test_assigning_adds_member_and_reaches_admin_and_employee(self):
        self.client.force_login(self.owner)
        self.assertRedirects(self.assign(), f"/projects/{self.project.pk}/")
        self.assertIn(self.outsider, self.project.members.all())

        self.client.force_login(User.objects.create_superuser("root", password="x"))
        for url in ("/", "/admin/", "/tasks/"):
            self.assertContains(self.client.get(url), "Call client", msg_prefix=url)

        self.client.force_login(self.outsider)
        first = self.client.get("/")
        self.assertContains(first, "You have 1 open task<")
        self.assertContains(first, "Due tomorrow")
        self.assertNotContains(self.client.get("/"), "You have 1 open task<")

    def test_assign_without_project_and_keep_tasks_private(self):
        self.client.force_login(User.objects.create_superuser("root", password="x"))
        self.assertRedirects(self.assign(project=""), "/")
        self.assign(project="", title="Other work", assignee=self.member.pk)
        general = Project.objects.get(name="General tasks")
        self.assertEqual(general.tasks.count(), 2)

        self.client.force_login(self.outsider)
        page = self.client.get("/")
        self.assertContains(page, "My tasks from admin")
        self.assertNotContains(page, "<h2>Projects</h2>")
        for url in ("/", "/tasks/", f"/projects/{general.pk}/", "/api/tasks/"):
            response = self.client.get(url)
            self.assertContains(response, "Call client", msg_prefix=url)
            self.assertNotContains(response, "Other work", msg_prefix=url)

    def test_invalid_assignment_changes_nothing(self):
        self.client.force_login(self.owner)
        self.assign(due_date=self.today - timedelta(1))
        self.assertNotIn(self.outsider, self.project.members.all())
        other = Project.objects.create(name="Other", owner=self.member)
        self.assertIn("project", self.assign(project=other.pk).context["form"].errors)
        self.client.force_login(self.member)
        self.assertEqual(self.assign().status_code, 403)

    def test_task_list_states(self):
        Task.objects.create(
            project=self.project, title="Finished", assignee=self.member, status="done"
        )
        Task.objects.create(project=self.project, title="Not mine", assignee=self.owner)
        self.client.force_login(self.member)
        for state, titles in [("open", ["T"]), ("closed", ["Finished"]), ("bogus", ["T"])]:
            response = self.client.get(f"/tasks/?state={state}")
            self.assertEqual([t.title for t in response.context["tasks"]], titles)
        self.assertContains(self.client.get("/tasks/?state=closed"), ">Closed</span>")

    def test_no_reminder_without_open_tasks(self):
        self.client.force_login(self.outsider)
        self.assertNotContains(self.client.get("/"), "reminder-title")

    def test_due_notes(self):
        for days, note in [(-2, "Overdue by 2 days"), (-1, "Overdue by 1 day"), (0, "Due today"),
                           (1, "Due tomorrow"), (5, "Due in 5 days")]:
            self.assertEqual(Task(due_date=self.today + timedelta(days)).due_note, note)


class TaskFileTests(Fixtures, TestCase):
    PDF = b"%PDF-1.4 test"

    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        override = self.settings(MEDIA_ROOT=folder.name)
        override.enable()
        self.addCleanup(override.disable)
        self.url = f"/tasks/{self.task.pk}/files/"

    def upload(self, name="report.pdf", content=PDF):
        return self.client.post(self.url, {"file": SimpleUploadedFile(name, content)})

    def stored(self):
        return [p for p in self.folder.rglob("*") if p.is_file()]

    def test_employee_uploads_and_admin_downloads(self):
        self.client.force_login(self.member)
        for page in ("/", "/tasks/", f"/projects/{self.project.pk}/"):
            self.assertContains(self.client.get(page), "Upload file")
        self.assertContains(self.client.get(self.url), "multipart/form-data")
        self.assertRedirects(self.upload(), self.url)
        item = TaskFile.objects.get()
        self.assertEqual((item.name, item.uploaded_by), ("report.pdf", self.member))
        admin = User.objects.create_superuser("boss", password="s3cret-pass!")
        self.client.force_login(admin)
        for page in ("/", "/tasks/", "/admin/"):
            self.assertContains(self.client.get(page), "Files (1)")
        self.assertContains(self.client.get(self.url), "report.pdf")
        response = self.client.get(f"/files/{item.pk}/")
        self.assertEqual(b"".join(response.streaming_content), self.PDF)
        self.assertIn("attachment", response["Content-Disposition"])
        response.close()

    def test_accepts_only_real_pdf_and_excel(self):
        self.client.force_login(self.member)
        book = io.BytesIO()
        with zipfile.ZipFile(book, "w") as archive:
            archive.writestr("xl/workbook.xml", "<workbook/>")
        self.upload("a.XLSX", book.getvalue())
        self.upload("a.xls", bytes.fromhex("D0CF11E0A1B11AE1") + b"data")
        self.assertEqual(TaskFile.objects.count(), 2)
        for name, content in (
            ("a.exe", b"MZ"),
            ("a.html", self.PDF),
            ("fake.pdf", b"<script>"),
            ("fake.xlsx", b"PK not a workbook"),
            ("fake.xls", b"text"),
            ("empty.pdf", b""),
            ("big.pdf", self.PDF + b"0" * 10 * 1024 * 1024),
        ):
            response = self.upload(name, content)
            self.assertIn("file", response.context["form"].errors, name)
        self.assertIn("file", self.client.post(self.url).context["form"].errors)
        self.assertEqual(TaskFile.objects.count(), 2)

    def test_access_rules(self):
        self.client.force_login(self.member)
        self.upload()
        url = f"/files/{TaskFile.objects.get().pk}/"
        self.client.force_login(self.outsider)
        for response in (
            self.client.get(self.url), self.upload(),
            self.client.get(url), self.client.post(url + "delete/"),
        ):
            self.assertEqual(response.status_code, 404)
        self.outsider.employee.role = "manager"  # may look, not change
        self.outsider.employee.save()
        self.assertNotContains(self.client.get(self.url), "multipart/form-data")
        self.assertEqual(self.upload().status_code, 403)
        self.assertEqual(self.client.post(url + "delete/").status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 302)
        self.assertEqual(TaskFile.objects.count(), 1)

    def test_deleting_removes_stored_files(self):
        self.client.force_login(self.member)
        self.upload()
        self.upload()
        self.assertEqual(len(self.stored()), 2)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(f"/files/{TaskFile.objects.first().pk}/delete/")
        self.assertEqual(len(self.stored()), 1)
        with self.captureOnCommitCallbacks(execute=True):
            self.project.delete()
        self.assertEqual(self.stored(), [])


@override_settings(
    WHATSAPP_TOKEN="secret", WHATSAPP_PHONE_NUMBER_ID="123", WHATSAPP_COUNTRY_CODE="91"
)
class WhatsAppTests(Fixtures, TestCase):
    def setUp(self):
        super().setUp()
        patcher = patch("tasks.whatsapp.urllib.request.urlopen")
        self.urlopen = patcher.start()
        self.addCleanup(patcher.stop)
        self.member.employee.phone = "98765 43210"
        self.member.employee.whatsapp_opt_in = True
        self.member.employee.save()

    def assign(self, **extra):
        with self.captureOnCommitCallbacks(execute=True):
            return Task.objects.create(
                project=self.project, assignee=self.member,
                **{"title": "Call\nclient", "due_date": self.today + timedelta(5), **extra},
            )

    def sent(self):
        return [json.loads(call.args[0].data) for call in self.urlopen.call_args_list]

    def test_numbers(self):
        for phone in ("9876543210", "09876543210", "+91 98765-43210", "0091 9876543210"):
            self.assertEqual(whatsapp_number(phone), "919876543210", phone)
        for phone in ("", "12345", "abc", "+12"):
            self.assertEqual(whatsapp_number(phone), "", phone)

    def test_message_when_assigned_only_once(self):
        task = self.assign()
        message = self.sent()[0]
        self.assertEqual(message["to"], "919876543210")
        self.assertEqual(message["template"]["name"], "task_assigned")
        values = [p["text"] for p in message["template"]["components"][0]["parameters"]]
        self.assertEqual(values[:2], ["member", "Call client"])
        request = self.urlopen.call_args.args[0]
        self.assertEqual(request.full_url.split("/")[2:][0], "graph.facebook.com")
        self.assertEqual(request.get_header("Authorization"), "Bearer secret")
        with self.captureOnCommitCallbacks(execute=True):
            task.title = "Changed"
            task.save()
            task.status = "in_progress"
            task.save(update_fields=["status"])
        self.assertEqual(len(self.sent()), 1)

    def test_not_sent_without_consent_or_settings(self):
        with self.settings(WHATSAPP_TOKEN=""):
            self.assign()
        self.member.employee.whatsapp_opt_in = False
        self.member.employee.save()
        self.assign()
        self.urlopen.assert_not_called()

    def test_alert_retried_then_sent_once(self):
        Task.objects.filter(pk=self.task.pk).update(due_date=self.today)
        self.urlopen.side_effect = urllib.error.HTTPError("u", 400, "Bad", {}, io.BytesIO(b"no"))
        with self.assertLogs("tasks.whatsapp", "ERROR") as logs:
            call_command("send_alerts", verbosity=0)
        self.assertNotIn("secret", str(logs.output))
        self.assertIsNone(Ticket.objects.get().whatsapp_at)
        self.urlopen.side_effect = None
        self.urlopen.reset_mock()
        call_command("send_alerts", verbosity=0)
        call_command("send_alerts", verbosity=0)
        self.assertEqual([m["template"]["name"] for m in self.sent()], ["task_due_alert"])

    def test_failure_does_not_stop_assigning(self):
        self.urlopen.side_effect = TimeoutError("slow")
        with self.assertLogs("tasks.whatsapp", "ERROR"):
            task = self.assign()
        self.assertTrue(Task.objects.filter(pk=task.pk).exists())

    def test_signup_consent_needs_a_phone(self):
        data = {
            "first_name": "A", "last_name": "B", "email": "a@example.com", "department": "D",
            "job_title": "J", "username": "newbie", "password1": "s3cret-pass!",
            "password2": "s3cret-pass!", "whatsapp_opt_in": "on",
        }
        self.assertIn("phone", self.client.post("/signup/", data).context["form"].errors)
        self.client.post("/signup/", {**data, "phone": "9876543210"})
        self.assertTrue(User.objects.get(username="newbie").employee.whatsapp_opt_in)

    def test_command(self):
        call_command("test_whatsapp", "+919876543210", stdout=io.StringIO())
        call_command("test_whatsapp", "9876543210", template="alert", stdout=io.StringIO())
        names = [m["template"]["name"] for m in self.sent()]
        self.assertEqual(names, ["hello_world", "task_due_alert"])
