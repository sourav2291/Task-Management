from django.contrib import admin

from .models import Employee


@admin.register(Employee)
class EmployeeAdmin(admin.ModelAdmin):
    list_display = ["code", "user", "role", "can_assign_tasks", "department", "job_title", "external_id", "status"]
    list_filter = ["role", "can_assign_tasks", "department", "user__is_active"]
    search_fields = ["user__username", "user__first_name", "user__last_name", "external_id"]
    list_select_related = ["user"]

    def get_readonly_fields(self, request, obj=None):
        if request.user.is_superuser:
            return ["user"]
        return ["user", "role", "can_assign_tasks"]

    def has_add_permission(self, request):
        return False  # profiles are created together with the user

    def has_delete_permission(self, request, obj=None):
        # Every user needs a profile. Deleting the user still removes it.
        return request.resolver_match.url_name.startswith("auth_user") and (
            super().has_delete_permission(request, obj)
        )
