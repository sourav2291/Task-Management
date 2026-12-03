from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import F, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from employees.analytics import organisation_overview
from employees.models import can_assign, can_edit_project, is_manager, person_label

from .forms import AssignTaskForm, ProjectForm, TaskFileForm, TaskForm, TicketForm
from .models import Project, Task, TaskFile, Ticket


def get_editable_project(user, pk):
    """404 if the user cannot see the project, 403 if they can but may not edit it."""
    project = get_object_or_404(Project.objects.visible_to(user), pk=pk)
    if not can_edit_project(user, project):
        raise PermissionDenied
    return project


def get_visible_task(user, pk):
    return get_object_or_404(Task.objects.visible_to(user).select_related("project"), pk=pk)


def get_editable_task(user, pk):
    task = get_visible_task(user, pk)
    if not can_edit_project(user, task.project):
        raise PermissionDenied
    return task


def can_work_on(user, task):
    """The assignee, or anyone who can edit the project."""
    return task.assignee_id == user.id or can_edit_project(user, task.project)


def get_visible_file(user, pk):
    return get_object_or_404(
        TaskFile.objects.filter(task__in=Task.objects.visible_to(user)).select_related(
            "task__project"
        ),
        pk=pk,
    )


def visible_tickets(user):
    return Ticket.objects.visible_to(user).select_related(
        "task__project__owner", "task__assignee", "project__owner"
    )


def edit_form(request, form, title, cancel_url, success_message):
    """Shared create/edit flow: save and go to the project, or show the form."""
    if request.method == "POST" and form.is_valid():
        obj = form.save()
        messages.success(request, success_message)
        return redirect(obj if isinstance(obj, Project) else obj.project)
    return render(
        request, "tasks/form.html", {"form": form, "title": title, "cancel_url": cancel_url}
    )


@login_required
def dashboard(request):
    projects = Project.objects.visible_to(request.user)
    my_tasks = list(
        Task.objects.filter(assignee=request.user, project__in=projects)
        .select_related("project")
        .prefetch_related("files")
    )
    open_tasks = [t for t in my_tasks if t.status != Task.Status.DONE]
    return render(
        request,
        "tasks/dashboard.html",
        {
            "projects": projects.with_counts().select_related("owner"),
            "overview": organisation_overview() if is_manager(request.user) else None,
            "can_assign": can_assign(request.user),
            "open_tasks": open_tasks,
            "done_count": len(my_tasks) - len(open_tasks),
            "overdue_count": sum(t.is_overdue for t in open_tasks),
            "ticket_count": visible_tickets(request.user)
            .exclude(status=Ticket.Status.RESOLVED)
            .count(),
            "statuses": Task.Status.choices,
        },
    )


@login_required
def project_detail(request, pk):
    project = get_object_or_404(
        Project.objects.visible_to(request.user).with_counts().select_related("owner"), pk=pk
    )
    tasks = list(
        project.tasks.visible_to(request.user)
        .select_related("assignee")
        .prefetch_related("files")
    )
    return render(
        request,
        "tasks/project_detail.html",
        {
            "project": project,
            "can_edit": can_edit_project(request.user, project),
            "columns": [
                (value, label, [t for t in tasks if t.status == value])
                for value, label in Task.Status.choices
            ],
            "statuses": Task.Status.choices,
        },
    )


@login_required
def project_create(request):
    if not can_assign(request.user):
        raise PermissionDenied
    form = ProjectForm(request.POST or None, instance=Project(owner=request.user))
    return edit_form(request, form, "New project", reverse("dashboard"), "Project created.")


@login_required
def project_edit(request, pk):
    project = get_editable_project(request.user, pk)
    form = ProjectForm(request.POST or None, instance=project)
    return edit_form(
        request, form, "Edit project", project.get_absolute_url(), "Project updated."
    )


@login_required
def project_delete(request, pk):
    project = get_editable_project(request.user, pk)
    if request.method == "POST":
        project.delete()
        messages.success(request, "Project deleted.")
        return redirect("dashboard")
    return render(
        request,
        "tasks/confirm_delete.html",
        {
            "name": project.name,
            "warning": "All of its tasks will be deleted too.",
            "cancel_url": project.get_absolute_url(),
        },
    )


@login_required
def task_list(request):
    """Managers see everyone's tasks; employees see their own."""
    everyone = is_manager(request.user)
    tasks = Task.objects.select_related("project", "assignee").prefetch_related("files")
    if not everyone:
        tasks = tasks.filter(assignee=request.user)
    closed = Q(status=Task.Status.DONE)
    states = {
        "open": ("Open", tasks.exclude(closed)),
        "closed": ("Closed", tasks.filter(closed)),
        "all": ("All", tasks),
    }
    state = request.GET.get("state")
    if state not in states:
        state = "open"
    return render(
        request,
        "tasks/task_list.html",
        {
            "tasks": states[state][1].order_by(F("due_date").asc(nulls_last=True), "-priority"),
            "tabs": [(value, label, rows.count()) for value, (label, rows) in states.items()],
            "state": state,
            "shows_everyone": everyone,
            "can_assign": can_assign(request.user),
            "can_assign_all": request.user.is_superuser,
            "statuses": Task.Status.choices,
        },
    )


@login_required
def task_assign(request):
    if not can_assign(request.user):
        raise PermissionDenied
    projects = Project.objects.all()
    if not request.user.is_superuser:
        projects = projects.filter(owner=request.user)
    form = AssignTaskForm(request.POST or None, user=request.user, projects=projects)
    if request.method == "POST" and form.is_valid():
        task = form.save()
        messages.success(request, f'"{task.title}" assigned to {person_label(task.assignee)}.')
        return redirect("dashboard" if is_manager(request.user) else task.project)
    return render(
        request,
        "tasks/form.html",
        {"form": form, "title": "Assign task", "cancel_url": reverse("dashboard")},
    )


@login_required
def task_create(request, project_pk):
    project = get_editable_project(request.user, project_pk)
    form = TaskForm(request.POST or None, instance=Task(project=project))
    return edit_form(
        request, form, f"New task in {project.name}", project.get_absolute_url(), "Task created."
    )


@login_required
def task_edit(request, pk):
    task = get_editable_task(request.user, pk)
    form = TaskForm(request.POST or None, instance=task)
    return edit_form(
        request, form, "Edit task", task.project.get_absolute_url(), "Task updated."
    )


@login_required
def task_delete(request, pk):
    task = get_editable_task(request.user, pk)
    if request.method == "POST":
        task.delete()
        messages.success(request, "Task deleted.")
        return redirect(task.project)
    return render(
        request,
        "tasks/confirm_delete.html",
        {"name": task.title, "cancel_url": task.project.get_absolute_url()},
    )


@login_required
@require_POST
def task_status(request, pk):
    """The assignee, or anyone who can edit the project, can change a task's status."""
    task = get_visible_task(request.user, pk)
    if not can_work_on(request.user, task):
        raise PermissionDenied
    status = request.POST.get("status")
    if status in Task.Status.values:
        task.status = status
        task.save(update_fields=["status", "updated_at"])
        messages.success(request, f'"{task.title}" moved to {task.get_status_display()}.')
    else:
        messages.error(request, "Invalid status.")
    page = {"dashboard": "dashboard", "tasks": "task_list"}.get(request.POST.get("from"))
    if page:
        return redirect(page)
    return redirect(task.project)


@login_required
def task_files(request, pk):
    """Everyone who can see the task sees its files; those who work on it can add more."""
    task = get_visible_task(request.user, pk)
    form = None
    if can_work_on(request.user, task):
        form = TaskFileForm(
            request.POST if request.method == "POST" else None,
            request.FILES or None,
            instance=TaskFile(task=task, uploaded_by=request.user),
        )
        if request.method == "POST" and form.is_valid():
            item = form.save()
            messages.success(request, f'"{item.name}" uploaded.')
            return redirect("task_files", pk=task.pk)
    elif request.method == "POST":
        raise PermissionDenied
    editor = can_edit_project(request.user, task.project)
    return render(
        request,
        "tasks/task_files.html",
        {
            "task": task,
            "form": form,
            "rows": [
                (item, editor or item.uploaded_by_id == request.user.id)
                for item in task.files.select_related("uploaded_by")
            ],
            "back_url": task.project.get_absolute_url()
            if editor and not request.user.is_superuser
            else reverse("task_list"),
        },
    )


@login_required
def task_file_download(request, pk):
    item = get_visible_file(request.user, pk)
    try:
        return FileResponse(item.file.open("rb"), as_attachment=True, filename=item.name)
    except FileNotFoundError:
        raise Http404("The stored file is missing.")


@login_required
@require_POST
def task_file_delete(request, pk):
    """Whoever uploaded the file, or anyone who can edit the project."""
    item = get_visible_file(request.user, pk)
    if item.uploaded_by_id != request.user.id and not can_edit_project(
        request.user, item.task.project
    ):
        raise PermissionDenied
    item.delete()
    messages.success(request, f'"{item.name}" deleted.')
    return redirect("task_files", pk=item.task_id)


@login_required
def ticket_list(request):
    tickets = visible_tickets(request.user)
    show_resolved = request.GET.get("resolved") == "1"
    if show_resolved:
        tickets = tickets.filter(status=Ticket.Status.RESOLVED)
    else:
        tickets = tickets.exclude(status=Ticket.Status.RESOLVED)
    return render(
        request,
        "tasks/ticket_list.html",
        {
            "rows": [(ticket, ticket.can_respond(request.user)) for ticket in tickets[:200]],
            "show_resolved": show_resolved,
        },
    )


@login_required
def ticket_respond(request, pk):
    """The person responsible explains the delay. Finishing the work resolves the ticket."""
    ticket = get_object_or_404(visible_tickets(request.user), pk=pk)
    if not ticket.can_respond(request.user):
        raise PermissionDenied
    if ticket.status == Ticket.Status.RESOLVED:
        messages.error(request, "This ticket is already resolved.")
        return redirect("ticket_list")
    form = TicketForm(request.POST or None, instance=ticket)
    if request.method == "POST" and form.is_valid():
        ticket.status = Ticket.Status.ACKNOWLEDGED
        form.save()
        messages.success(request, "Ticket acknowledged.")
        return redirect("ticket_list")
    return render(
        request,
        "tasks/form.html",
        {"form": form, "title": f"Ticket {ticket}", "cancel_url": reverse("ticket_list")},
    )
