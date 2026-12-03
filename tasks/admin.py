from django.contrib import admin

from .models import Project, Task, Ticket


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = ["name", "owner", "task_count", "progress_percent", "start_date", "due_date"]
    list_filter = ["due_date", "created_at"]
    search_fields = ["name", "description", "owner__username"]
    autocomplete_fields = ["owner", "members"]
    list_select_related = ["owner"]

    def get_queryset(self, request):
        return super().get_queryset(request).with_counts()

    @admin.display(description="Tasks", ordering="total_tasks")
    def task_count(self, obj):
        return obj.total_tasks

    @admin.display(description="Progress")
    def progress_percent(self, obj):
        return f"{obj.progress}%"


@admin.register(Task)
class TaskAdmin(admin.ModelAdmin):
    list_display = ["title", "project", "assignee", "status", "priority", "due_date", "overdue"]
    list_filter = ["status", "priority", "due_date", "project"]
    search_fields = ["title", "description", "project__name", "assignee__username"]
    autocomplete_fields = ["project", "assignee"]
    list_select_related = ["project", "assignee"]
    actions = ["mark_done"]

    @admin.display(boolean=True)
    def overdue(self, obj):
        return obj.is_overdue

    @admin.action(description="Mark selected tasks as done", permissions=["change"])
    def mark_done(self, request, queryset):
        tasks = list(queryset.exclude(status=Task.Status.DONE))
        for task in tasks:  # save() records the completion date and resolves tickets
            task.status = Task.Status.DONE
            task.save()
        self.message_user(request, f"{len(tasks)} task(s) marked as done.")


@admin.register(Ticket)
class TicketAdmin(admin.ModelAdmin):
    list_display = ["id", "task", "project", "kind", "due_date", "status", "created_at", "emailed_at", "whatsapp_at"]
    list_filter = ["status", "kind"]
    search_fields = ["task__title", "project__name", "task__assignee__username"]
    list_select_related = ["task", "project"]
    readonly_fields = ["task", "project", "kind", "due_date", "emailed_at", "whatsapp_at", "resolved_at"]

    def has_add_permission(self, request):
        return False  # tickets are raised automatically
