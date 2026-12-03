from django.contrib.admin.apps import AdminConfig


class TaskManagerAdminConfig(AdminConfig):
    default_site = "config.admin.TaskManagerAdminSite"
