import zipfile
from pathlib import Path

from django import forms
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q

from employees.models import person_label

from .models import Project, Task, TaskFile, Ticket

User = get_user_model()
MAX_FILE_MB = 10


def date_input():
    return forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"})


class ProjectForm(forms.ModelForm):
    """Expects an instance whose owner is already set."""

    class Meta:
        model = Project
        fields = ["name", "description", "start_date", "due_date", "members"]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 4}),
            "start_date": date_input(),
            "due_date": date_input(),
            "members": forms.CheckboxSelectMultiple,
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.instance.pk:  # every new project needs a date for its alerts
            self.fields["due_date"].required = True
        self.fields["members"].queryset = (
            User.objects.filter(is_active=True)
            .exclude(pk=self.instance.owner_id)
            .order_by("username")
        )
        self.fields["members"].label_from_instance = person_label


class TaskForm(forms.ModelForm):
    """Expects an instance whose project is already set, except in AssignTaskForm."""

    class Meta:
        model = Task
        fields = ["title", "description", "assignee", "status", "priority", "due_date"]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 4}),
            "due_date": date_input(),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.adds_member = True
        self.fields["due_date"].required = True  # alerts depend on it
        self.fields["assignee"].queryset = User.objects.filter(
            Q(is_active=True) | Q(pk=self.instance.assignee_id)
        ).order_by("username")
        self.fields["assignee"].help_text = "They are added to the project if needed."
        self.fields["assignee"].empty_label = "Unassigned"
        self.fields["assignee"].label_from_instance = person_label

    @transaction.atomic
    def save(self, commit=True):
        task = self.instance
        if task.assignee_id and task.assignee_id != task.project.owner_id:
            task.project.members.add(task.assignee_id)
        return super().save(commit)


class AssignTaskForm(TaskForm):
    """Create a task from anywhere. Without a project it goes into "General tasks"."""

    class Meta(TaskForm.Meta):
        fields = ["title", "assignee", "due_date", "priority", "project", "description"]

    def __init__(self, *args, user, projects, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.fields["project"].queryset = projects
        self.fields["project"].required = False
        self.fields["project"].empty_label = "No project"
        self.fields["assignee"].required = True
        self.fields["assignee"].empty_label = "Choose an employee"
        self.fields["assignee"].help_text = ""

    @transaction.atomic
    def save(self, commit=True):
        if not self.instance.project_id:
            general = {"name": "General tasks", "owner": self.user}
            self.instance.project = (
                Project.objects.filter(**general).first() or Project.objects.create(**general)
            )
        return super().save(commit)


def content_matches(upload, extension):
    """Check the content too, because any file can be renamed to .pdf or .xlsx."""
    upload.seek(0)
    try:
        if extension == ".pdf":
            return b"%PDF-" in upload.read(1024)
        if extension == ".xls":
            return upload.read(8) == bytes.fromhex("D0CF11E0A1B11AE1")
        with zipfile.ZipFile(upload) as archive:
            return "xl/workbook.xml" in archive.namelist()
    except (zipfile.BadZipFile, ValueError, NotImplementedError):
        return False
    finally:
        upload.seek(0)


class TaskFileForm(forms.ModelForm):
    """Expects an instance whose task and uploaded_by are already set."""

    class Meta:
        model = TaskFile
        fields = ["file"]
        widgets = {"file": forms.FileInput(attrs={"accept": ".pdf,.xlsx,.xls"})}
        help_texts = {"file": f"PDF, .xlsx or .xls, up to {MAX_FILE_MB} MB."}

    def clean_file(self):
        upload = self.cleaned_data["file"]
        extension = Path(upload.name).suffix.lower()
        if extension not in (".pdf", ".xlsx", ".xls"):
            raise forms.ValidationError("Only PDF and Excel (.xlsx, .xls) files are allowed.")
        if upload.size > MAX_FILE_MB * 1024 * 1024:
            raise forms.ValidationError(f"The file is larger than {MAX_FILE_MB} MB.")
        if not content_matches(upload, extension):
            raise forms.ValidationError(
                "This is not a valid PDF or Excel file, or it is password-protected."
            )
        self.instance.name = upload.name
        self.instance.size = upload.size
        return upload


class TicketForm(forms.ModelForm):
    class Meta:
        model = Ticket
        fields = ["response"]
        widgets = {"response": forms.Textarea(attrs={"rows": 4})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["response"].required = True
