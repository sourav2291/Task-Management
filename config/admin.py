from django.contrib import admin


class TaskManagerAdminSite(admin.AdminSite):
    site_header = "Task Manager admin"
    site_title = "Task Manager"
    index_title = "Dashboard"

    # Everyday sections first, technical ones last. Unlisted apps go to the end.
    sections = {
        "tasks": "Projects and tasks",
        "employees": "Employees",
        "auth": "Accounts and access",
        "integrations": "Integrations",
        "authtoken": "API tokens",
    }

    def get_app_list(self, request, app_label=None):
        apps = super().get_app_list(request, app_label)
        order = list(self.sections)
        for app in apps:
            app["name"] = self.sections.get(app["app_label"], app["name"])
        return sorted(
            apps,
            key=lambda a: order.index(a["app_label"]) if a["app_label"] in order else len(order),
        )
