"""Read-only API for external systems, authenticated with an X-API-Key header."""
import django_filters
from django.contrib.auth.models import AnonymousUser
from django.db.models import Q
from django.utils import timezone
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import authentication, exceptions, generics, permissions, serializers

from employees.analytics import employee_stats, rates
from tasks.models import Task, Ticket

from .models import ApiClient, hash_key


class ApiKeyAuthentication(authentication.BaseAuthentication):
    def authenticate(self, request):
        key = request.headers.get("X-API-Key")
        if not key:
            return None
        client = ApiClient.objects.filter(key_hash=hash_key(key), is_active=True).first()
        if client is None:
            raise exceptions.AuthenticationFailed("Invalid API key.")
        ApiClient.objects.filter(pk=client.pk).update(last_used_at=timezone.now())
        return AnonymousUser(), client

    def authenticate_header(self, request):
        return "X-API-Key"


class HasApiKey(permissions.BasePermission):
    def has_permission(self, request, view):
        return isinstance(request.auth, ApiClient)


class EmployeeStatsSerializer(serializers.Serializer):
    employee_code = serializers.CharField(source="employee.code")
    external_id = serializers.CharField(source="employee.external_id")
    username = serializers.CharField()
    name = serializers.CharField(source="get_full_name")
    email = serializers.EmailField()
    department = serializers.CharField(source="employee.department")
    job_title = serializers.CharField(source="employee.job_title")
    is_active = serializers.BooleanField()
    total_tasks = serializers.IntegerField()
    in_progress_tasks = serializers.IntegerField()
    done_tasks = serializers.IntegerField()
    overdue_tasks = serializers.IntegerField()

    def to_representation(self, user):
        return {**super().to_representation(user), **rates(user)}


class TaskExportSerializer(serializers.ModelSerializer):
    project = serializers.CharField(source="project.name")
    project_id = serializers.IntegerField()
    employee_code = serializers.CharField(source="assignee.employee.code", default=None)
    external_id = serializers.CharField(source="assignee.employee.external_id", default=None)
    priority = serializers.CharField(source="get_priority_display")

    class Meta:
        model = Task
        fields = [
            "id", "title", "description", "project_id", "project", "employee_code",
            "external_id", "status", "priority", "due_date", "completed_on", "is_overdue",
            "created_at", "updated_at",
        ]


class TicketExportSerializer(serializers.ModelSerializer):
    task_title = serializers.CharField(source="task.title", default=None)
    project_name = serializers.CharField(source="project.name", default=None)
    employee_code = serializers.CharField(source="responsible.employee.code", default=None)
    external_id = serializers.CharField(
        source="responsible.employee.external_id", default=None
    )

    class Meta:
        model = Ticket
        fields = [
            "id", "task_id", "task_title", "project_id", "project_name",
            "employee_code", "external_id", "kind", "status",
            "due_date", "response", "created_at", "resolved_at",
        ]


class EmployeeFilter(django_filters.FilterSet):
    external_id = django_filters.CharFilter(field_name="employee__external_id")
    department = django_filters.CharFilter(field_name="employee__department")


class TaskExportFilter(django_filters.FilterSet):
    external_id = django_filters.CharFilter(field_name="assignee__employee__external_id")
    username = django_filters.CharFilter(field_name="assignee__username")
    updated_since = django_filters.IsoDateTimeFilter(field_name="updated_at", lookup_expr="gte")

    class Meta:
        model = Task
        fields = ["status"]


class TicketExportFilter(django_filters.FilterSet):
    external_id = django_filters.CharFilter(method="by_external_id")

    def by_external_id(self, queryset, name, value):
        return queryset.filter(
            Q(task__assignee__employee__external_id=value)
            | Q(project__owner__employee__external_id=value)
        )

    class Meta:
        model = Ticket
        fields = ["status", "kind"]


class IntegrationView(generics.ListAPIView):
    authentication_classes = [ApiKeyAuthentication]
    permission_classes = [HasApiKey]
    filter_backends = [DjangoFilterBackend]


class EmployeeStatsView(IntegrationView):
    serializer_class = EmployeeStatsSerializer
    filterset_class = EmployeeFilter

    def get_queryset(self):
        return employee_stats()


class TaskExportView(IntegrationView):
    serializer_class = TaskExportSerializer
    filterset_class = TaskExportFilter
    queryset = Task.objects.select_related("project", "assignee__employee").order_by("id")


class TicketExportView(IntegrationView):
    serializer_class = TicketExportSerializer
    filterset_class = TicketExportFilter
    queryset = Ticket.objects.select_related(
        "task__assignee__employee", "project__owner__employee"
    ).order_by("id")
