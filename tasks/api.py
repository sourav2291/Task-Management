import django_filters
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import filters, permissions, viewsets

from employees.models import can_assign, can_edit_project

from .models import Project, Task
from .serializers import ProjectSerializer, TaskSerializer


class ProjectPermission(permissions.IsAuthenticated):
    """Creating and changing projects needs the administrator's permission."""

    message = "You need the administrator's permission to manage projects."

    def has_permission(self, request, view):
        return super().has_permission(request, view) and (
            request.method != "POST" or can_assign(request.user)
        )

    def has_object_permission(self, request, view, obj):
        return request.method in permissions.SAFE_METHODS or can_edit_project(
            request.user, obj
        )


class TaskPermission(permissions.IsAuthenticated):
    """Whoever can edit the project has full control; an assignee may PATCH the status only."""

    message = "You cannot manage this task. Assignees may only change the status."

    def has_permission(self, request, view):
        return super().has_permission(request, view) and (
            request.method != "POST" or can_assign(request.user)
        )

    def has_object_permission(self, request, view, obj):
        if request.method in permissions.SAFE_METHODS or can_edit_project(
            request.user, obj.project
        ):
            return True
        return (
            request.method == "PATCH"
            and obj.assignee_id == request.user.id
            and set(request.data) == {"status"}
        )


class TaskFilter(django_filters.FilterSet):
    project = django_filters.NumberFilter(field_name="project_id")
    assignee = django_filters.CharFilter(field_name="assignee__username")

    class Meta:
        model = Task
        fields = ["status", "priority"]


class ProjectViewSet(viewsets.ModelViewSet):
    serializer_class = ProjectSerializer
    permission_classes = [ProjectPermission]
    filter_backends = [filters.SearchFilter]
    search_fields = ["name", "description"]

    def get_queryset(self):
        return (
            Project.objects.visible_to(self.request.user)
            .with_counts()
            .select_related("owner")
            .prefetch_related("members")
        )

    def perform_create(self, serializer):
        serializer.save(owner=self.request.user)


class TaskViewSet(viewsets.ModelViewSet):
    serializer_class = TaskSerializer
    permission_classes = [TaskPermission]
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_class = TaskFilter
    search_fields = ["title", "description"]
    ordering_fields = ["due_date", "priority", "created_at"]

    def get_queryset(self):
        return Task.objects.visible_to(self.request.user).select_related("project", "assignee")
